from uuid import UUID
"""日报管理路由 — /daily-logs CRUD + submit/approve/return（注入项目过滤 + 越权校验）"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.dependencies import get_db
from app.core.permissions import require_permission, effective_project_id, assert_project_access
from app.core.evidence_guard import assert_daily_log_deletable, assert_daily_log_evidence_mutable
from app.models.user import User, UserRole
from app.models.daily_log import DailyLogStatus
from app.models.workpoint import Workpoint
from app.models.image import SiteImage
from app.core.exceptions import NotFoundException, ValidationException, ForbiddenException
from app.schemas.common import ApiResponse
from app.schemas.daily_log import DailyLogCreate, DailyLogUpdate, ReturnRequest, BindImagesRequest
from app.services.daily_log_service import DailyLogService
from app.services.recognition_review_service import RecognitionReviewService

router = APIRouter()


async def _combined_readiness(log_id: str, db: AsyncSession) -> dict:
    """把原有证据完整性门禁与 AI 人工复核门禁合并成一个权威结果。"""
    base = await DailyLogService.get_readiness(log_id, db)
    ai_review = await RecognitionReviewService.daily_log_gate(log_id, db)
    missing = list(base.get("missing") or []) + list(ai_review.get("missing") or [])
    return {
        **base,
        "ready": bool(base.get("ready")) and bool(ai_review.get("ready")),
        "missing": missing,
        "ai_review": ai_review,
    }


@router.get("")
async def list_daily_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    project_id: Optional[UUID] = None,
    workpoint_id: Optional[str] = None,
    status: Optional[DailyLogStatus] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:view")),
):
    """日报列表（注入后端强制 project 过滤）"""
    eff = await effective_project_id(user, project_id, db)
    result = await DailyLogService.list_daily_logs(
        db, page, page_size, workpoint_id, status, project_id=str(eff) if eff else None
    )
    return ApiResponse.success(data=result)


@router.post("")
async def create_daily_log(
    data: DailyLogCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:create")),
):
    """创建日报草稿（非 admin 强制分部分项归属自身项目）"""
    if user.role != UserRole.admin:
        wp = (await db.execute(select(Workpoint).where(Workpoint.id == data.workpoint_id))).scalar_one_or_none()
        if not wp:
            raise NotFoundException("分部分项不存在")
        await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
    result = await DailyLogService.create_daily_log(data, str(user.id), db)
    return ApiResponse.success(data=result, message="日报草稿创建成功")


@router.post("/from-recognition")
async def create_from_recognition(
    data: dict,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:create")),
):
    """根据识别结果生成日报草稿；草稿可先生成，正式提交前必须人工确认 AI 来源结果。"""
    image_ids = data.get("image_ids", []) or []
    workpoint_id = data.get("workpoint_id", "") or ""

    if user.role != UserRole.admin:
        if not workpoint_id:
            raise ValidationException("缺少分部分项（workpoint_id），无法生成日报草稿")
        wp = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
        if not wp:
            raise NotFoundException("分部分项不存在")
        await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
        if image_ids:
            img_result = await db.execute(
                select(SiteImage.id).where(
                    SiteImage.id.in_(image_ids),
                    SiteImage.project_id == wp.project_id,
                )
            )
            owned = {str(r[0]) for r in img_result.all()}
            foreign = [i for i in image_ids if str(i) not in owned]
            if foreign:
                raise ForbiddenException("存在不属于本项目分部分项的影像，无法生成草稿")

    result = await DailyLogService.create_from_recognition(
        image_ids, workpoint_id, data.get("date", ""), str(user.id), db
    )
    return ApiResponse.success(data=result, message="AI生成日报草稿成功；正式提交前须完成识别结果人工确认")


@router.get("/{log_id}")
async def get_daily_log(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:view")),
):
    """日报详情（越权 403）"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    return ApiResponse.success(data=log)


@router.patch("/{log_id}")
async def update_daily_log(
    log_id: str,
    data: DailyLogUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:edit")),
):
    """更新日报（越权 403；禁止将分部分项指配到其他项目）"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    if data.workpoint_id:
        wp = (await db.execute(select(Workpoint).where(Workpoint.id == data.workpoint_id))).scalar_one_or_none()
        if not wp:
            raise NotFoundException("分部分项不存在")
        if wp.project_id is not None and str(wp.project_id) != str(log.get("project_id")):
            raise ForbiddenException("不能将日报指向其他项目的分部分项")
    result = await DailyLogService.update_daily_log(log_id, data, str(user.id), db)
    return ApiResponse.success(data=result, message="日报已保存")


@router.delete("/{log_id}")
async def delete_daily_log(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:edit")),
):
    """仅允许物理删除从未进入复核链路的草稿日报。"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    await assert_daily_log_deletable(log_id, db)
    await DailyLogService.delete_daily_log(log_id, db)
    return ApiResponse.success(message="日报草稿删除成功")


@router.post("/{log_id}/submit")
async def submit_daily_log(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:submit")),
):
    """提交复核；AI来源数据必须已经在服务器端明确人工确认。"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    await RecognitionReviewService.assert_daily_log_ready(log_id, db)
    result = await DailyLogService.submit_daily_log(log_id, str(user.id), db)
    return ApiResponse.success(data=result, message="日报已提交复核")


@router.get("/{log_id}/readiness")
async def get_daily_log_readiness(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:view")),
):
    """提交/审批前权威闭环检查：结构化数据、影像证据和 AI 人工复核。"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    return ApiResponse.success(data=await _combined_readiness(log_id, db))


@router.post("/{log_id}/approve")
async def approve_daily_log(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:approve")),
):
    """审核通过；审批端再次执行 AI 人工确认门禁。"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    await RecognitionReviewService.assert_daily_log_ready(log_id, db)
    result = await DailyLogService.approve_daily_log(log_id, str(user.id), db)
    return ApiResponse.success(data=result, message="日报审核通过")


@router.post("/{log_id}/return")
async def return_daily_log(
    log_id: str,
    data: ReturnRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:return")),
):
    """退回修改"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    result = await DailyLogService.return_daily_log(log_id, data.reason, str(user.id), db)
    return ApiResponse.success(data=result, message="日报已退回")


@router.post("/{log_id}/images")
async def bind_images(
    log_id: str,
    data: BindImagesRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:edit")),
):
    """绑定影像；待复核/已批准日报的证据绑定被冻结。"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    await assert_daily_log_evidence_mutable(log_id, db)
    if data.image_ids:
        img_result = await db.execute(
            select(SiteImage.id, SiteImage.capture_time).where(
                SiteImage.id.in_(data.image_ids),
                SiteImage.project_id == log.get("project_id"),
            )
        )
        img_rows = img_result.all()
        owned = {str(r[0]) for r in img_rows}
        foreign = [i for i in data.image_ids if str(i) not in owned]
        if foreign:
            raise ForbiddenException("存在不属于本项目分部分项的影像，无法绑定")
        log_date = log.get("date", "")
        from datetime import date as _date
        if log_date:
            ld = _date.fromisoformat(log_date) if isinstance(log_date, str) else log_date
            late = [
                str(r[0]) for r in img_rows
                if r[1] and r[1].date() and (r[1].date() - ld).days > 1
            ]
            if late:
                raise ValidationException("存在采集时间晚于日报日期 1 天以上的影像，请核对采集时间")
    await DailyLogService.bind_images(log_id, data.image_ids, db)
    return ApiResponse.success(message="影像绑定成功")


@router.delete("/{log_id}/images/{image_id}")
async def unbind_image(
    log_id: str,
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:edit")),
):
    """解绑影像；待复核/已批准日报的证据绑定被冻结。"""
    log = await DailyLogService.get_daily_log(log_id, db)
    await assert_project_access(user, log.get("project_id"), db)
    await assert_daily_log_evidence_mutable(log_id, db)
    await DailyLogService.unbind_image(log_id, image_id, db)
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
