"""AI 识别路由 — 识别、人工复核、任务审计（经 image.project_id 校验归属）。"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.core.exceptions import NotFoundException
from app.core.permissions import assert_project_access, require_permission
from app.models.user import User
from app.models.recognition_job import RecognitionJobStatus
from app.schemas.common import ApiResponse
from app.schemas.recognition import (
    RecognizeRequest,
    RecognizeBatchRequest,
    RecognitionResultUpdate,
    RecognitionJobFeedbackUpdate,
    RecognitionReviewRequest,
    RecognitionRejectRequest,
)
from app.services.recognition_service import RecognitionService
from app.services.recognition_job_service import RecognitionJobService
from app.services.recognition_review_service import RecognitionReviewService, recognition_result_to_dict

router = APIRouter()


async def _authorized_result(result_id: str, db: AsyncSession, user: User):
    """读取识别结果并校验其关联影像的项目权限。"""
    rec = await RecognitionReviewService.get_result_model(db, result_id)
    image = await RecognitionReviewService.get_image_for_result(db, rec)
    await assert_project_access(user, str(image.project_id) if image.project_id else None, db)
    return rec


async def _authorized_result_by_image(image_id: str, db: AsyncSession, user: User):
    rec = await RecognitionReviewService.get_result_by_image(db, image_id)
    image = await RecognitionReviewService.get_image_for_result(db, rec)
    await assert_project_access(user, str(image.project_id) if image.project_id else None, db)
    return rec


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
    """识别单张影像；新结果只作为 AI 建议，默认待人工确认。"""
    await RecognitionService.recognize_single(request.image_id, db, user)
    rec = await _authorized_result_by_image(request.image_id, db, user)
    result = await RecognitionReviewService.mark_pending(
        db, rec, str(user.id), "重新识别结果，撤销旧人工确认"
    )
    return ApiResponse.success(data=result, message="识别完成，待人工确认")


@router.post("/recognize-batch")
async def recognize_batch(
    request: RecognizeBatchRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("recognition:execute")),
):
    """批量识别；成功项统一重置为待人工确认。"""
    raw_results = await RecognitionService.recognize_batch(request.image_ids, db, user)
    results: list[dict] = []
    for image_id, raw in zip(request.image_ids, raw_results):
        if isinstance(raw, dict) and raw.get("error"):
            results.append(raw)
            continue
        rec = await _authorized_result_by_image(image_id, db, user)
        results.append(await RecognitionReviewService.mark_pending(
            db, rec, str(user.id), "批量重新识别结果，撤销旧人工确认"
        ))
    return ApiResponse.success(data=results, message=f"批量识别完成（{len(request.image_ids)}张），成功结果待人工确认")


@router.get("/results/{image_id}")
async def get_result(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("recognition:view")),
):
    """获取识别结果及服务器端人工复核状态。"""
    rec = await _authorized_result_by_image(image_id, db, user)
    return ApiResponse.success(data=recognition_result_to_dict(rec))


@router.patch("/results/{result_id}")
async def update_result(
    result_id: str,
    data: RecognitionResultUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("recognition:execute")),
):
    """人工编辑识别结果；任何文本修改都会撤销旧确认，要求重新确认。"""
    rec = await _authorized_result(result_id, db, user)
    await RecognitionService.update_result(result_id, data, db)
    result = await RecognitionReviewService.mark_pending(
        db, rec, str(user.id), "人工编辑识别内容，撤销旧人工确认"
    )
    return ApiResponse.success(data=result, message="识别结果已更新，请重新人工确认")


@router.post("/results/{result_id}/confirm")
async def confirm_result(
    result_id: str,
    data: RecognitionReviewRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("recognition:execute")),
):
    """明确人工确认：该识别结果可作为 AI 来源数据进入正式日报。"""
    rec = await _authorized_result(result_id, db, user)
    result = await RecognitionReviewService.confirm(db, rec, str(user.id), data.note)
    return ApiResponse.success(data=result, message="识别结果已人工确认")


@router.post("/results/{result_id}/reject")
async def reject_result(
    result_id: str,
    data: RecognitionRejectRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("recognition:execute")),
):
    """明确人工驳回：保留识别结果和原因，但禁止其进入正式日报。"""
    rec = await _authorized_result(result_id, db, user)
    result = await RecognitionReviewService.reject(db, rec, str(user.id), data.note)
    return ApiResponse.success(data=result, message="识别结果已驳回并留痕")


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
    """对失败任务发起新的可追溯尝试；成功后重新进入待人工确认。"""
    job = await RecognitionJobService.get(db, job_id)
    await assert_project_access(user, str(job.project_id), db)
    if job.status != RecognitionJobStatus.failed.value:
        raise NotFoundException("仅失败的识别任务允许重试")
    await RecognitionService.recognize_single(str(job.image_id), db, user)
    rec = await _authorized_result_by_image(str(job.image_id), db, user)
    result = await RecognitionReviewService.mark_pending(
        db, rec, str(user.id), "识别重试产生新结果，撤销旧人工确认"
    )
    return ApiResponse.success(data=result, message="识别重试完成，结果待人工确认")
