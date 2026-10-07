"""AI 识别路由 — /recognition recognize/results/status（经 image.project_id 校验归属）"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.core.exceptions import NotFoundException, ConflictException
from app.core.permissions import assert_project_access, require_permission
from app.models.user import User
from app.models.recognition import RecognitionResult
from app.models.image import SiteImage
from app.models.recognition_job import RecognitionJobStatus
from app.schemas.common import ApiResponse
from app.schemas.recognition import RecognizeRequest, RecognizeBatchRequest, RecognitionResultUpdate, RecognitionJobFeedbackUpdate
from app.services.recognition_service import RecognitionService
from app.services.recognition_job_service import RecognitionJobService

router = APIRouter()


@router.get("/status")
async def get_ai_status(user: User = Depends(require_permission("recognition:view"))):
    """获取 AI 服务状态"""
    result = RecognitionService.get_status()
    return ApiResponse.success(data=result)


@router.post("/recognize")
async def recognize(
    request: RecognizeRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("recognition:execute")),
):
    """识别单张影像（校验影像归属，越权 403）"""
    result = await RecognitionService.recognize_single(request.image_id, db, user)
    return ApiResponse.success(data=result, message="识别完成")


@router.post("/recognize-batch")
async def recognize_batch(
    request: RecognizeBatchRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("recognition:execute")),
):
    """批量识别（逐张校验归属）"""
    result = await RecognitionService.recognize_batch(request.image_ids, db, user)
    return ApiResponse.success(data=result, message=f"批量识别完成（{len(request.image_ids)}张）")


@router.get("/results/{image_id}")
async def get_result(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("recognition:view")),
):
    """获取识别结果（校验影像归属，越权 403）"""
    result = await RecognitionService.get_result(image_id, db, user)
    return ApiResponse.success(data=result)


@router.patch("/results/{result_id}")
async def update_result(
    result_id: str,
    data: RecognitionResultUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("recognition:execute")),
):
    """更新识别结果（人工校核）"""
    # F-06：经 result → image 解析归属项目，越权返回 403
    res = await db.execute(select(RecognitionResult).where(RecognitionResult.id == result_id))
    rec = res.scalar_one_or_none()
    if not rec:
        raise NotFoundException("识别结果不存在")
    img_res = await db.execute(select(SiteImage).where(SiteImage.id == rec.image_id))
    img = img_res.scalar_one_or_none()
    await assert_project_access(user, str(img.project_id) if img and img.project_id else None, db)
    result = await RecognitionService.update_result(result_id, data, db, actor_id=str(user.id))
    return ApiResponse.success(data=result, message="识别结果已更新")


@router.get("/jobs")
async def list_jobs(
    project_id: str | None = None,
    image_id: str | None = None,
    status: RecognitionJobStatus | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("recognition:view")),
):
    """识别任务台账；按有效项目过滤，支持按影像和状态回溯。"""
    from app.core.permissions import effective_project_id
    effective = await effective_project_id(user, project_id, db)
    result = await RecognitionJobService.list(
        db, str(effective) if effective else None, image_id,
        status.value if status else None, page, page_size,
    )
    return ApiResponse.success(data=result)


@router.get("/jobs/{job_id}")
async def get_job(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("recognition:view")),
):
    """获取单次识别的模型、时延、失败原因与人工反馈。"""
    job = await RecognitionJobService.get(db, job_id)
    await assert_project_access(user, str(job.project_id), db)
    return ApiResponse.success(data=RecognitionJobService.to_dict(job))


@router.patch("/jobs/{job_id}/feedback")
async def update_job_feedback(
    job_id: str,
    data: RecognitionJobFeedbackUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("recognition:execute")),
):
    """记录人工对本次 AI 识别任务的评价，供模型治理与后续回归测试使用。"""
    job = await RecognitionJobService.get(db, job_id)
    await assert_project_access(user, str(job.project_id), db)
    result = await RecognitionJobService.update_feedback(db, job, data, str(user.id))
    return ApiResponse.success(data=result, message="识别任务反馈已保存")


@router.post("/jobs/{job_id}/retry")
async def retry_job(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("recognition:execute")),
):
    """对失败任务发起一次新的可追溯尝试，不覆盖原失败记录。"""
    job = await RecognitionJobService.get(db, job_id)
    await assert_project_access(user, str(job.project_id), db)
    if job.status != RecognitionJobStatus.failed.value:
        raise NotFoundException("仅失败的识别任务允许重试")
    # 锁定影像后重新核对最近尝试，重复点击旧失败任务不得产生额外模型调用。
    await db.scalar(select(SiteImage).where(SiteImage.id == job.image_id).with_for_update())
    from app.models.recognition_job import RecognitionJob
    latest = await db.scalar(select(RecognitionJob).where(RecognitionJob.image_id == job.image_id)
        .order_by(RecognitionJob.created_at.desc(), RecognitionJob.id.desc()).limit(1))
    if latest is None or str(latest.id) != str(job.id):
        raise ConflictException("该失败任务已有后续尝试，请查看最新记录，不重复重试历史任务")
    result = await RecognitionService.recognize_single(str(job.image_id), db, user)
    return ApiResponse.success(data=result, message="识别重试完成")
