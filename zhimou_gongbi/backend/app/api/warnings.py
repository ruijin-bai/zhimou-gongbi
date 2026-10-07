"""预警与处置路由 —— /api/v1/warnings

设计要点：
- 扫描（scan）只做"把当前偏差转成预警"，幂等，不改变已有生命周期状态；
- 生命周期流转各有独立端点，权限沿用 p6:view / p6:manage（预警来自计划偏差），
  但**关闭**额外要求不是提交复查的那个人（服务层强校验，前端只是提示）；
- 站内通知与预警变更同事务写 outbox；外部渠道投递需用户授权后才接。
"""
import logging
from datetime import date, datetime, time
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenException, ValidationException
from app.core.permission_codes import Permissions
from app.core.permissions import effective_project_id, require_permission
from app.dependencies import get_db, get_current_user
from app.models.user import User
from app.schemas.common import ApiResponse
from app.services import p6_service
from app.services.warning_rules import rule_catalog
from app.services.warning_service import WarningService
from app.services.p6_warning_context_service import enrich_scan
from app.core.time_utils import utcnow_naive
from app.schemas.warning import WarningTransitionRequest, WarningScanRequest, WarningIssueLinkRequest, WarningDeliveryRetryRequest

logger = logging.getLogger(__name__)
router = APIRouter()


async def _require_project(user: User, project_id: UUID, db: AsyncSession) -> str:
    eff = await effective_project_id(user, project_id, db)
    if not eff:
        raise ForbiddenException("无权访问该项目")
    return str(eff)


@router.get("/rules")
async def list_rules(
    user: User = Depends(require_permission(Permissions.P6_VIEW)),
):
    """规则目录（含版本与阈值）：让人能核对"凭什么这么判"。"""
    return ApiResponse.success(data=rule_catalog())


@router.get("")
async def list_warnings(
    project_id: UUID = Query(...),
    status: Optional[str] = Query(None, description="open/acknowledged/in_progress/pending_review/closed/dismissed"),
    severity: Optional[str] = Query(None, description="info/warning/critical"),
    evidence_sufficient: Optional[bool] = Query(
        None, description="True=证据充分；False=证据不足/未报（单列）",
    ),
    owner_id: Optional[UUID] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.P6_VIEW)),
):
    pid = await _require_project(user, project_id, db)
    data = await WarningService.list_warnings(
        db, project_id=pid, status=status, severity=severity,
        evidence_sufficient=evidence_sufficient,
        owner_id=str(owner_id) if owner_id else None,
        page=page, page_size=page_size,
    )
    return ApiResponse.success(data=data)


@router.get("/{warning_id}")
async def get_warning(
    warning_id: str,
    project_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.P6_VIEW)),
):
    pid = await _require_project(user, project_id, db)
    warning = await WarningService.get_warning(db, warning_id)
    if str(warning.project_id) != pid:
        raise ForbiddenException("该预警不属于当前项目")
    result = WarningService.to_dict(warning)
    if warning.linked_issue_id:
        from app.services.issue_service import IssueService
        result["linked_issue"] = await IssueService.get_issue(str(warning.linked_issue_id), db)
        if result["linked_issue"]["project_id"] != pid:
            raise ForbiddenException("关联问题不属于当前项目")
    return ApiResponse.success(data=result)


@router.post("/scan")
async def scan_warnings(
    data: WarningScanRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.P6_MANAGE)),
):
    """扫描当前计划偏差并生成/更新预警。幂等：同一口径重复扫描不新增。"""
    pid = await _require_project(user, data.project_id, db)
    as_of_date = None
    if data.as_of:
        try:
            as_of_date = date.fromisoformat(data.as_of)
        except ValueError:
            return ApiResponse.error(message="as_of 格式应为 YYYY-MM-DD", code=422)
    cutoff_value = utcnow_naive()
    if data.fact_cutoff:
        try:
            cutoff_value = datetime.combine(date.fromisoformat(data.fact_cutoff), time.max)
        except ValueError:
            return ApiResponse.error(message="fact_cutoff 格式应为 YYYY-MM-DD", code=422)

    variance = await p6_service.compute_variance(
        db, pid, str(data.import_id) if data.import_id else None, as_of_date,
        fact_cutoff=cutoff_value, cutoff_mode=data.cutoff_mode,
    )
    variance = await enrich_scan(db, project_id=pid, variance=variance, cutoff=cutoff_value)
    selected_plan = (variance.get("import") or {}).get("id")
    if data.import_id and str(selected_plan) != str(data.import_id):
        return ApiResponse.error(message="指定 P6 导入批次不存在或不属于当前项目，未执行预警扫描", code=409)
    owner_map = {}
    if data.assign_owner_to:
        owner_map = {
            str(item.get("task_id")): {"id": str(data.assign_owner_to), "name": data.owner_name}
            for item in variance.get("items", [])
        }
    result = await WarningService.scan_from_variance(
        db, project_id=pid, variance=variance,
        plan_version=str(selected_plan) if selected_plan else None,
        as_of=datetime.combine(as_of_date, datetime.min.time()) if as_of_date else None,
        fact_cutoff=cutoff_value,
        live_scan=not bool(data.fact_cutoff),
        cutoff_mode=data.cutoff_mode,
        owner_map=owner_map,
    )
    await db.commit()
    return ApiResponse.success(
        data={**result, "as_of": variance.get("as_of"), "notes": variance.get("notes", [])},
        message=f"新增 {result['created']} 条、更新 {result['updated']} 条预警",
    )


@router.post("/{warning_id}/transition")
async def transition_warning(
    warning_id: str,
    data: WarningTransitionRequest,
    project_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.P6_MANAGE)),
):
    """生命周期流转。非法流转 409；自查自纠 403；缺原因 422。"""
    pid = await _require_project(user, project_id, db)
    existing = await WarningService.get_warning(db, warning_id)
    if str(existing.project_id) != pid:
        raise ForbiddenException("该预警不属于当前项目")
    warning = await WarningService.transition(
        db, warning_id=warning_id, action=data.action, actor_id=str(user.id),
        actor_name=user.full_name or user.username, note=data.note,
        owner_id=str(data.owner_id) if data.owner_id else None,
        owner_name=data.owner_name, due_date=data.due_date,
        expected_version=data.expected_version,
    )
    await db.commit()
    return ApiResponse.success(
        data={"id": str(warning.id), "status": warning.status.value, "round": warning.round, "version": warning.version},
        message="预警状态已更新",
    )


@router.get("/outbox/pending")
async def list_pending_deliveries(
    project_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.P6_MANAGE)),
):
    """项目完整状态计数与最近明细；不暴露网关地址或密钥。"""
    pid = await _require_project(user, project_id, db)
    from app.services.project_warning_delivery_service import queue_snapshot
    return ApiResponse.success(data=await queue_snapshot(db, pid))


@router.post("/outbox/{delivery_id}/retry")
async def retry_delivery(delivery_id: UUID, data: WarningDeliveryRetryRequest,
                         project_id: UUID = Query(...), db: AsyncSession = Depends(get_db),
                         user: User = Depends(require_permission(Permissions.P6_MANAGE))):
    pid = await _require_project(user, project_id, db)
    from app.services.project_warning_delivery_service import requeue_failed
    result = await requeue_failed(db, project_id=pid, delivery_id=str(delivery_id),
        actor_id=str(user.id), expected_attempt=data.expected_attempt, note=data.note)
    await db.commit()
    return ApiResponse.success(data=result, message="已重新排队，尚未投递")


@router.post("/{warning_id}/issue")
async def link_issue(warning_id: str, data: WarningIssueLinkRequest,
                     project_id: UUID = Query(...), db: AsyncSession = Depends(get_db),
                     user: User = Depends(require_permission(Permissions.P6_VIEW))):
    from app.core.permissions import check_permission
    from app.services.issue_warning_service import link_warning_issue
    if not check_permission(user.role, Permissions.ISSUES_DISCOVER):
        raise ForbiddenException("登记或关联问题需要发现权限")
    pid = await _require_project(user, project_id, db)
    warning = await WarningService.get_warning(db, warning_id)
    if str(warning.project_id) != pid:
        raise ForbiddenException("预警不属于当前项目")
    result = await link_warning_issue(db, warning_id=warning_id, actor_id=str(user.id),
        expected_version=data.expected_version, issue_id=str(data.issue_id) if data.issue_id else None,
        create_issue=data.create_issue)
    return ApiResponse.success(data=result, message="预警已进入问题台账")


@router.get("/inbox/messages")
async def personal_messages(project_id: UUID = Query(...), unread_only: bool = False,
                           page: int = Query(1, ge=1), page_size: int = Query(30, ge=1, le=100),
                           db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.services.notification_service import list_personal
    pid = await _require_project(user, project_id, db)
    result = await list_personal(db, project_id=pid, user_id=str(user.id),
        unread_only=unread_only, page=page, page_size=page_size)
    return ApiResponse.success(data=result)


@router.post("/inbox/messages/{delivery_id}/read")
async def read_personal_message(delivery_id: str, project_id: UUID = Query(...),
                                db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    from app.services.notification_service import mark_read
    pid = await _require_project(user, project_id, db)
    result = await mark_read(db, delivery_id=delivery_id, project_id=pid, user_id=str(user.id))
    return ApiResponse.success(data=result)


@router.post("/inbox/read-all")
async def read_all_personal_messages(project_id: UUID = Query(...), db: AsyncSession = Depends(get_db),
                                    user: User = Depends(get_current_user)):
    from sqlalchemy import update
    from app.models.warning import OutboxDelivery, OutboxStatus
    from app.services.notification_service import project_user, mutation_savepoint
    pid = await _require_project(user, project_id, db)
    await project_user(db, pid, str(user.id))
    async with mutation_savepoint(db):
        await db.execute(update(OutboxDelivery).where(OutboxDelivery.project_id == pid,
            OutboxDelivery.channel == "in_app", OutboxDelivery.recipient_ref == str(user.id),
            OutboxDelivery.status == OutboxStatus.delivered, OutboxDelivery.read_at.is_(None))
            .values(read_at=utcnow_naive()))
    return ApiResponse.success(data={"scope": "current_project_personal"})
