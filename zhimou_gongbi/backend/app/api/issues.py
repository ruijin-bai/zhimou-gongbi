"""现场问题路由 — /issues CRUD + 状态流转 + 统计"""
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.core.permission_codes import Permissions
from app.core.permissions import effective_project_id, assert_project_access, check_permission, require_permission
from app.core.exceptions import ForbiddenException, ValidationException
from app.models.user import User, UserRole
from app.models.issue import IssueStatus
from app.models.image import SiteImage
from app.schemas.common import ApiResponse
from app.schemas.issue import IssueCreate, IssueUpdate, IssueTransitionRequest
from app.services.issue_service import IssueService

router = APIRouter(dependencies=[Depends(require_permission(Permissions.ISSUES_VIEW))])


def _require_issue_permission(user: User, permission: str) -> None:
    if not check_permission(user.role, permission):
        raise ForbiddenException(f"无权限：需要 {permission} 权限")


@router.get("")
async def list_issues(
    project_id: Optional[UUID] = None,
    status: Optional[IssueStatus] = None,
    workpoint_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """问题列表（注入项目过滤）"""
    _require_issue_permission(user, "issues:view")
    eff = await effective_project_id(user, project_id, db)
    items = await IssueService.list_issues(db, project_id=str(eff) if eff else None, status=status, workpoint_id=workpoint_id)
    return ApiResponse.success(data=items)


@router.get("/handling-records/mobile")
async def mobile_handling_records(project_id: UUID, page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=50),
        db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """本人参与事项：数据库分页，一页固定两次查询，不逐项读取历史。"""
    import json
    from sqlalchemy import func
    from app.models.issue import Issue
    from app.models.operation_log import OperationLog
    from app.services.issue_service import _issue_to_dict
    await assert_project_access(user, str(project_id), db)
    ranked = select(OperationLog.entity_id.label("issue_id"), OperationLog.action,
        OperationLog.remark, OperationLog.created_at,
        func.row_number().over(partition_by=OperationLog.entity_id,
            order_by=(OperationLog.created_at.desc(), OperationLog.id.desc())).label("rank")).join(Issue, Issue.id == OperationLog.entity_id).where(
        Issue.project_id == project_id, OperationLog.entity_type == "issue", OperationLog.operator_id == user.id).subquery()
    conditions = [Issue.project_id == project_id, ranked.c.rank == 1]
    joined = Issue.__table__.join(ranked, Issue.id == ranked.c.issue_id)
    total = await db.scalar(select(func.count()).select_from(joined).where(*conditions))
    returned = select(OperationLog.remark).where(OperationLog.entity_type == "issue",
        OperationLog.entity_id == Issue.id, OperationLog.action == "status:resolved->rectifying").order_by(
        OperationLog.created_at.desc(), OperationLog.id.desc()).limit(1).correlate(Issue).scalar_subquery()
    rows = (await db.execute(select(Issue, ranked.c.action, ranked.c.remark, ranked.c.created_at, returned)
        .join(ranked, Issue.id == ranked.c.issue_id).where(*conditions)
        .order_by(ranked.c.created_at.desc(), Issue.id.desc())
        .offset((page-1)*page_size).limit(page_size))).all()
    items = []
    for issue, action, remark, created_at, return_remark in rows:
        try:
            detail = json.loads(remark or "{}")
        except (ValueError, TypeError):
            detail = {}
        if not isinstance(detail, dict):
            detail = {}
        try:
            return_detail = json.loads(return_remark or "{}")
        except (ValueError, TypeError):
            return_detail = {}
        items.append({"return_reason": return_detail.get("reason") if isinstance(return_detail, dict) else None, "issue": _issue_to_dict(issue), "latest": {
            "actor_id": str(user.id), "action": detail.get("action", action),
            "created_at": created_at.isoformat()+"Z", "detail": detail}})
    return ApiResponse.success(data={"items": items, "total": total,
        "has_more": page*page_size < total})


@router.get("/stats")
async def get_issue_stats(
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """问题状态统计（待整改/整改中/已销项）"""
    _require_issue_permission(user, "issues:view")
    eff = await effective_project_id(user, project_id, db)
    stats = await IssueService.get_stats(db, project_id=str(eff) if eff else None)
    return ApiResponse.success(data=stats)


@router.get("/owners")
async def issue_owner_options(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """登记/派发所需的本项目责任人简表，不扩展用户管理权限。"""
    if not (check_permission(user.role, Permissions.ISSUES_DISPATCH)
            or check_permission(user.role, Permissions.ISSUES_DISCOVER)):
        raise ForbiddenException("无问题登记或派发权限")
    await assert_project_access(user, str(project_id), db)
    from app.models.user_project_link import UserProjectLink
    linked = select(UserProjectLink.user_id).where(UserProjectLink.project_id == project_id)
    conditions = [User.is_active.is_(True), or_(User.id.in_(linked),
        (User.id == user.id) & (User.role == UserRole.admin))]
    rows = (await db.execute(select(User).where(*conditions).order_by(User.full_name, User.id))).scalars().all()
    return ApiResponse.success(data=[{"id": str(row.id), "name": row.full_name or row.username,
        "role": row.role.value} for row in rows if check_permission(row.role, Permissions.ISSUES_RECTIFY)])


@router.get("/my-todo")
async def my_todo(
    project_id: Optional[UUID] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.ISSUES_VIEW)),
):
    """「待我办」：按真实权限口径返回当前角色需要处理的问题（与列表同 project scope）。"""
    eff = await effective_project_id(user, project_id, db)
    if not eff:
        raise ValidationException("请先选择项目")
    data = await IssueService.my_todo(db, str(eff), user, page=page, page_size=page_size)
    return ApiResponse.success(data=data)


@router.post("")
async def create_issue(
    data: IssueCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.ISSUES_DISCOVER)),
):
    """登记问题（非 admin 仅可登记到授权项目）"""
    _require_issue_permission(user, "issues:discover")
    await assert_project_access(user, data.project_id, db)
    issue = await IssueService.create_issue(data, str(user.id), db)
    return ApiResponse.success(data=issue, message="问题已登记")


@router.patch("/{issue_id}")
async def update_issue(
    issue_id: str,
    data: IssueUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.ISSUES_RECTIFY)),
):
    """更新问题（状态流转：待整改→整改中→已整改→已销项）"""
    target = await IssueService.get_issue(issue_id, db)
    await assert_project_access(user, target.get("project_id"), db)
    if data.status is not None:
        status_permissions = {
            IssueStatus.dispatched: "issues:dispatch",
            IssueStatus.rectifying: "issues:rectify",
            IssueStatus.resolved: "issues:rectify",
            IssueStatus.closed: "issues:close",
            IssueStatus.voided: "issues:close",
        }
        _require_issue_permission(user, status_permissions.get(data.status, "issues:discover"))
    result = await IssueService.update_issue(issue_id, data, db, str(user.id))
    return ApiResponse.success(data=result, message="问题已更新")


@router.delete("/{issue_id}")
async def delete_issue(
    issue_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.ISSUES_MANAGE)),
):
    """删除问题"""
    target = await IssueService.get_issue(issue_id, db)
    await assert_project_access(user, target.get("project_id"), db)
    await IssueService.delete_issue(issue_id, db)
    return ApiResponse.success(message="问题已删除")


@router.post("/collect-from-logs")
async def collect_issues_from_logs(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.ISSUES_DISCOVER)),
):
    """将日报中的问题文本一次归集为可流转的现场问题。"""
    _require_issue_permission(user, "issues:discover")
    await assert_project_access(user, project_id, db)
    result = await IssueService.auto_collect_from_logs(str(project_id), db, str(user.id))
    return ApiResponse.success(data=result, message="日报问题已归集")


@router.post("/from-recognition/{image_id}")
async def create_issue_from_recognition(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.ISSUES_DISCOVER)),
):
    """将单张影像的 AI 识别问题转入闭环。"""
    _require_issue_permission(user, "issues:discover")
    image_project_id = (await db.execute(
        select(SiteImage.project_id).where(SiteImage.id == image_id)
    )).scalar_one_or_none()
    if image_project_id is not None:
        await assert_project_access(user, image_project_id, db)
    result = await IssueService.create_from_recognition(image_id, str(user.id), db)
    return ApiResponse.success(data=result, message="AI 识别问题已转入闭环")


@router.get("/{issue_id}")
async def get_issue(issue_id: str, db: AsyncSession = Depends(get_db),
                    user: User = Depends(get_current_user)):
    issue = await IssueService.get_issue(issue_id, db)
    await assert_project_access(user, issue["project_id"], db)
    from app.models.warning import Warning
    issue["linked_warning_ids"] = [str(wid) for wid in (await db.execute(
        select(Warning.id).where(Warning.linked_issue_id == issue_id))).scalars().all()]
    return ApiResponse.success(data=issue)


@router.get("/{issue_id}/history")
async def issue_history(issue_id: str, db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_current_user)):
    issue = await IssueService.get_issue(issue_id, db)
    await assert_project_access(user, issue["project_id"], db)
    return ApiResponse.success(data=await IssueService.history(issue_id, db))


@router.post("/{issue_id}/transition")
async def transition_issue(issue_id: str, data: IssueTransitionRequest,
                           db: AsyncSession = Depends(get_db),
                           user: User = Depends(get_current_user)):
    issue = await IssueService.get_issue(issue_id, db)
    await assert_project_access(user, issue["project_id"], db)
    # 处理器逐动作检查原有权限、归属与独立复查，不新增角色权限。
    result = await IssueService.transition_issue(issue_id, data, db, str(user.id))
    return ApiResponse.success(data=result, message="问题状态已更新")
