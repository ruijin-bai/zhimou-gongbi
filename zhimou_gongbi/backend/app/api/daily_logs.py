"""日报管理路由 — /daily-logs CRUD + submit/approve/return（注入项目过滤 + 越权校验）"""
import logging
from datetime import date as date_type
from uuid import UUID
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.dependencies import get_db
from app.core.permissions import require_permission, effective_project_id, assert_project_access
from app.models.user import User, UserRole
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.workpoint import Workpoint
from app.models.image import SiteImage
from app.core.exceptions import NotFoundException, ValidationException, ForbiddenException
from app.core.ids import normalize_uuid
from app.schemas.common import ApiResponse
from app.schemas.evidence_review import EvidenceReviewRequest
from app.core.permission_codes import Permissions
from app.schemas.daily_log import (
    DailyLogCreate, DailyLogUpdate, ReturnRequest, BindImagesRequest, BatchReviewRequest, ApproveRequest,
    ConvertIssueRequest,
    CorrectApprovalRequest,
    FillRecognitionRequest,
)
from app.services.daily_log_service import DailyLogService
from app.services.archive_service import ArchiveService
from app.services.report_candidate_service import ReportCandidateService

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/{log_id}/evidence-reviews")
async def review_daily_evidence(
    log_id: str,
    data: "EvidenceReviewRequest",
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.RECOGNITION_EXECUTE)),
):
    """生成追加的任务证据核查；AI只给建议，不修改确认事实和批准实绩。"""
    from app.services.evidence_review_service import EvidenceReviewService
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    result = await EvidenceReviewService.generate(db, log_id, expected_version=data.expected_version,
        actor_id=str(user.id), use_ai=data.use_ai, review_mode=data.review_mode)
    return ApiResponse.success(data=result)


@router.get("/{log_id}/evidence-reviews")
async def list_daily_evidence_reviews(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.DAILY_LOGS_VIEW)),
):
    """查看最近五次固定核查；旧上下文只作历史查看。"""
    from app.services.evidence_review_service import EvidenceReviewService
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    return ApiResponse.success(data=await EvidenceReviewService.history(db, log_id))


@router.get("")
async def list_daily_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    project_id: Optional[UUID] = None,
    workpoint_id: Optional[str] = None,
    status: Optional[DailyLogStatus] = None,
    sort: str = Query("date", pattern="^(date|attention)$",
                      description="date=按日期倒序；attention=卡点优先（证据不全排前面）"),
    source_kind: Optional[str] = Query(
        None, description="按来源性质筛选：real_capture/demo/synthetic/legacy_unknown",
    ),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:view")),
):
    """日报列表（注入后端强制 project 过滤）

     供复核场景使用：证据不全的日报排在最前，
    复核人不必在一堆已完备的记录里翻找真正待处理的。
    """
    eff = await effective_project_id(user, project_id, db)
    result = await DailyLogService.list_daily_logs(
        db, page, page_size, workpoint_id, status, project_id=str(eff) if eff else None,
        sort=sort, source_kind=source_kind,
    )
    return ApiResponse.success(data=result)


@router.post("")
async def create_daily_log(
    data: DailyLogCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:create")),
):
    """创建日报草稿（非 admin 强制分项归属自身项目）"""
    if user.role != UserRole.admin:
        wp = (await db.execute(select(Workpoint).where(Workpoint.id == data.workpoint_id))).scalar_one_or_none()
        if not wp:
            raise NotFoundException("分项不存在")
        await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
    result = await DailyLogService.create_daily_log(data, str(user.id), db)
    return ApiResponse.success(data=result, message="日报草稿创建成功")


@router.post("/from-recognition")
async def create_from_recognition(
    data: dict,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:create")),
):
    """根据识别结果生成日报草稿（非 admin 强制分项归属 + 影像归属）"""
    image_ids = data.get("image_ids", []) or []
    workpoint_id = data.get("workpoint_id", "") or ""

    if user.role != UserRole.admin:
        # 分项必须存在且归属自身项目（缺失则无法确定项目归属，拒绝而非 500）
        if not workpoint_id:
            raise ValidationException("缺少分项（workpoint_id），无法生成日报草稿")
        wp = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
        if not wp:
            raise NotFoundException("分项不存在")
        await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
        # 影像必须归属同一项目（杜绝借他人项目识别结果造草稿）
        if image_ids:
            img_result = await db.execute(
                select(SiteImage.id).where(
                    SiteImage.id.in_(image_ids),
                    SiteImage.project_id == wp.project_id,
                )
            )
            # 两侧都必须归一化：库里是无连字符 hex，ORM 结果与入参可能是带连字符形式
            owned = {normalize_uuid(r[0]) for r in img_result.all()}
            foreign = [i for i in image_ids if normalize_uuid(i) not in owned]
            if foreign:
                raise ForbiddenException("存在不属于本项目分项的影像，无法生成草稿")

    result = await DailyLogService.create_from_recognition(
        image_ids, workpoint_id, data.get("date", ""), str(user.id), db,
        work_task_id=data.get("work_task_id"),
    )
    return ApiResponse.success(data=result, message="AI生成日报草稿成功")


# ⚠️ 必须注册在 GET /{log_id} 之前：否则 "report-candidates" 会被当成 log_id
# 去解析 UUID，端点永远不可达（详见 tests/test_route_shadowing.py）
@router.get("/report-candidates")
async def report_candidates(
    date: Optional[str] = Query(None, description="填报日期，默认今天"),
    project_id: Optional[UUID] = None,
    limit: int = Query(8, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:view")),
):
    """今日待填分项候选 —— 让技术员「确认」而不是「检索」。

    莱基项目 548 个末级分项、名称是整句英文 BOQ 描述，每天从下拉里找一条
    是纯粹的检索负担。本接口按施工连续性推导最可能要填的几项：
    昨日填过 > 最近计划周涉及 > 本人近期高频，并标注今日是否已填、
    给出建议日量（计划剩余量 ÷ 剩余天数）。
    """
    eff = await effective_project_id(user, project_id, db)
    if not eff:
        raise ValidationException("请先选择项目")
    target = date_type.fromisoformat(date) if date else date_type.today()
    result = await ReportCandidateService.candidates(
        db, str(eff), str(user.id), target, limit=limit
    )
    return ApiResponse.success(data=result)


# ⚠️ 同样必须注册在 GET /{log_id} 之前：否则 "verification-summary" 会被当成 log_id
@router.get("/verification-summary")
async def daily_log_verification_summary(
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:view")),
):
    """项目留底覆盖率 —— 「你的数据有多少是可举证的」。

    对全部已批准日报重算内容哈希并与留底签名比对，回答
    「数据有没有被改过」：intact（一致）/ tampered（被检出改动）/ unsigned（未留底）。
    """
    eff = await effective_project_id(user, project_id, db)
    if not eff:
        raise ValidationException("请先选择项目")
    result = await ArchiveService.summary(db, str(eff))
    return ApiResponse.success(data=result)


@router.get("/status-counts")
async def daily_log_status_counts(
    project_id: Optional[UUID] = None,
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:view")),
):
    """各状态日报计数（Tabs 用）——一次聚合返回，避免每个 Tab 一次请求。

    口径与列表严格一致：同一 project scope + 同一日期范围 + 同一数据源。
    """
    eff = await effective_project_id(user, project_id, db)
    if not eff:
        raise ValidationException("请先选择项目")
    data = await DailyLogService.status_counts(
        db, str(eff), start_date=start_date, end_date=end_date
    )
    return ApiResponse.success(data=data)


@router.get("/{log_id}")
async def get_daily_log(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:view")),
):
    """日报详情（越权 403）"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)

    # 详情额外返回 AI 草稿原始快照：填报工作台要做「AI 原稿 vs 当前稿」的逐字段对照，
    # 让技术员看得见哪些字段是 AI 写的、哪些被人工改过。
    # ⚠️ 只在这里返回，不进列表接口 —— 快照含 7 段文本，列表 × 100 条会明显加大响应体积。
    # 口径与看板「AI 字段修改率」保持一致（同一份 snapshot，同样按 strip 后比较），
    # 否则会出现"工作台说没改、看板说改了"的自相矛盾。
    snapshot = (await db.execute(
        select(DailyLog.ai_draft_snapshot).where(DailyLog.id == log_id)
    )).scalar_one_or_none()
    log["ai_draft_snapshot"] = snapshot if isinstance(snapshot, dict) else None
    return ApiResponse.success(data=log)


@router.patch("/{log_id}")
async def update_daily_log(
    log_id: str,
    data: DailyLogUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:edit")),
):
    """更新日报（越权 403；禁止将分项指配到其他项目）"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    # 防跨项目指配：新 workpoint 必须归属日报当前项目
    if data.workpoint_id:
        wp = (await db.execute(select(Workpoint).where(Workpoint.id == data.workpoint_id))).scalar_one_or_none()
        if not wp:
            raise NotFoundException("分项不存在")
        if wp.project_id is not None and str(wp.project_id) != str(log.get("project_id")):
            raise ForbiddenException("不能将日报指向其他项目的分项")
    result = await DailyLogService.update_daily_log(log_id, data, str(user.id), db)
    return ApiResponse.success(data=result, message="日报已保存")


@router.delete("/{log_id}")
async def delete_daily_log(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:edit")),
):
    """删除日报（越权 403）"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    await DailyLogService.delete_daily_log(log_id, db)
    return ApiResponse.success(message="日报删除成功")


@router.post("/{log_id}/submit")
async def submit_daily_log(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:submit")),
):
    """提交复核"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    result = await DailyLogService.submit_daily_log(log_id, str(user.id), db)
    return ApiResponse.success(data=result, message="日报已提交复核")


@router.post("/{log_id}/correct-approval")
async def correct_approval(
    log_id: str,
    data: CorrectApprovalRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:approve")),
):
    """正式更正：撤回一次已批准的正式记录（保留全部历史，含原批准人/时间/签名/审批日志）。

    场景：误批准、批准后发现事实错误。不是普通编辑——目标状态回退为 returned，
    产值发布标记清空（统计口径恢复），并写更正审计轨迹。
    """
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    result = await DailyLogService.correct_approval(log_id, data.reason, str(user.id), db)
    return ApiResponse.success(data=result, message="已完成正式更正（原批准记录保留可追溯）")


@router.get("/{log_id}/readiness")
async def get_daily_log_readiness(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:view")),
):
    """提交/审批前闭环检查：结构化数据、施工内容和现场影像。"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    return ApiResponse.success(data=await DailyLogService.get_readiness(log_id, db))


@router.post("/{log_id}/approve")
async def approve_daily_log(
    log_id: str,
    data: ApproveRequest = ApproveRequest(),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:approve")),
):
    """审核通过"""
    # F-06：校验日报归属项目，越权返回 403
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    result = await DailyLogService.approve_daily_log(
        log_id, str(user.id), db, expected_version=data.expected_version
    )
    return ApiResponse.success(data=result, message="日报审核通过")


@router.post("/{log_id}/return")
async def return_daily_log(
    log_id: str,
    data: ReturnRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:return")),
):
    """退回修改"""
    # F-06：校验日报归属项目，越权返回 403
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    result = await DailyLogService.return_daily_log(
        log_id, data.reason, str(user.id), db, expected_version=data.expected_version
    )
    return ApiResponse.success(data=result, message="日报已退回")


@router.post("/{log_id}/copy-from-previous")
async def copy_from_previous_daily_log(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.DAILY_LOGS_EDIT)),
):
    """复制同一分项上一条日报的常用字段（天气/部位/工序/班组/机械/次日计划）。

    只带"每天都在"的字段；完成情况、工程量、产值、问题留空待填，避免把昨天实绩算到今天。
    """
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    result = await DailyLogService.copy_from_previous(log_id, db)
    return ApiResponse.success(
        data=result,
        message=f"已复制 {result['source_date']} 的日报内容（{len(result['copied_fields'])} 项），当日实绩请照实填写",
    )


@router.post("/{log_id}/fill-from-recognition")
async def fill_from_recognition(
    log_id: str,
    data: FillRecognitionRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.DAILY_LOGS_EDIT)),
    _viewer: User = Depends(require_permission(Permissions.RECOGNITION_VIEW)),
):
    """显式把已绑定影像的固定识别文字补入空白栏目，不覆盖人工内容。"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    result = await DailyLogService.fill_from_recognition(log_id, data.expected_version, str(user.id), db)
    return ApiResponse.success(data=result, message="已补充识别文字，请人工核对")


@router.post("/{log_id}/convert-issue")
async def convert_log_issue(
    log_id: str,
    data: ConvertIssueRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.ISSUES_DISCOVER)),
):
    """把日报「现场问题」登记为问题台账条目（打通发现→登记→整改→销项闭环）。"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    result = await DailyLogService.convert_issue_to_tracking(log_id, data, str(user.id), db)
    msg = "现场问题已登记到问题台账" if result["created"] else "该日报的现场问题已在台账中"
    return ApiResponse.success(data=result, message=msg)


@router.post("/batch-review")
async def batch_review_daily_logs(
    data: BatchReviewRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:approve")),
):
    """批量复核日报（通过 / 退回）。

    项目经理最高频的管理动作：一周几十篇日报逐条点开审核不现实。
    逐条独立处理，单条失败不影响整体，返回成功/失败明细便于催办。
    """
    if not data.log_ids:
        raise ValidationException("请先选择要处理的日报")
    if data.action == "return" and not (data.reason or "").strip():
        raise ValidationException("批量退回必须填写退回原因")

    succeeded: list = []
    failed: list = []
    # 权限整批预检：不允许先成功写本项目，再吞掉后续越权请求。
    scope_rows = (await db.execute(select(DailyLog.project_id).where(DailyLog.id.in_(data.log_ids)))).scalars().all()
    for project_id in set(scope_rows):
        await assert_project_access(user, str(project_id), db)
    for log_id in data.log_ids:
        try:
            async with db.begin_nested():
                log = await DailyLogService.get_daily_log(log_id, db)
                await assert_project_access(user, log.get("project_id"), db)
                version = data.expected_versions.get(log_id)
                if data.action == "approve":
                    await DailyLogService.approve_daily_log(log_id, str(user.id), db, expected_version=version)
                else:
                    await DailyLogService.return_daily_log(log_id, data.reason.strip(), str(user.id), db, expected_version=version)
            succeeded.append(log_id)
        except Exception as exc:  # noqa: BLE001
            failed.append({"id": log_id, "reason": str(exc)})
            logger.warning("批量复核失败 log=%s: %s", log_id, exc)

    verb = "通过" if data.action == "approve" else "退回"
    return ApiResponse.success(
        data={"succeeded": succeeded, "failed": failed},
        message=f"已{verb} {len(succeeded)} 篇" + (f"，失败 {len(failed)} 篇" if failed else ""),
    )


@router.post("/{log_id}/images")
async def bind_images(
    log_id: str,
    data: BindImagesRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:edit")),
):
    """绑定影像（越权 403；影像须归属本项目/本分项，且为施工日期当天）

    归属与日期校验**只保留服务层一份**（DailyLogService._validate_image_bindings，
    已有单测覆盖）。路由层此前重复实现了一份，用 str(UUID)（带连字符）与库内
    无连字符 hex 直接比较，导致同一张影像只要传「无连字符」写法就被误判
    「不属于本项目分项」→ 403。删除副本后两种写法结果一致。
    """
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    await DailyLogService.bind_images(log_id, data.image_ids, db, str(user.id))
    return ApiResponse.success(message="影像绑定成功")


@router.delete("/{log_id}/images/{image_id}")
async def unbind_image(
    log_id: str,
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:edit")),
):
    """解绑影像（越权 403）"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    await DailyLogService.unbind_image(log_id, image_id, db, str(user.id))
    return ApiResponse.success(message="影像解绑成功")


@router.get("/{log_id}/images")
async def get_bound_images(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:view")),
):
    """获取日报绑定的影像（越权 403）"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    result = await DailyLogService.get_bound_images(log_id, db)
    return ApiResponse.success(data=result)


@router.get("/{log_id}/versions")
async def get_daily_log_versions(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:view")),
):
    """日报历史版本（留痕回看，越权 403）"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    versions = await DailyLogService.list_versions(log_id, db)
    return ApiResponse.success(data=versions)


@router.get("/{log_id}/verification")
async def verify_daily_log(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:view")),
):
    """内容完整性校验 + 留底修订链（越权 403）。

    重算内容哈希并与留底签名比对：
      - intact   ：与留底一致
      - tampered ：**与留底不一致** —— 内容在签署后被改动（绕过系统的改动会在此暴露）
      - unsigned ：该日报尚无留底签名（历史数据或尚未批准）
    """
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    entity = await db.get(DailyLog, log_id)
    if not entity:
        raise NotFoundException("日报不存在")
    verification = await ArchiveService.verify(db, entity)
    verification["history"] = await ArchiveService.history(
        db, "daily_log", log_id
    )
    return ApiResponse.success(data=verification)
