"""AI 识别任务的创建、完结、查询与人工反馈服务。"""
from typing import Optional

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundException
from app.core.time_utils import utcnow_naive
from app.models.recognition_job import RecognitionJob, RecognitionJobStatus
from app.schemas.recognition import RecognitionJobFeedbackUpdate


def _job_to_dict(job: RecognitionJob) -> dict:
    return {
        "id": str(job.id),
        "project_id": str(job.project_id),
        "image_id": str(job.image_id),
        "recognition_result_id": str(job.recognition_result_id) if job.recognition_result_id else None,
        "created_by": str(job.created_by) if job.created_by else None,
        "status": job.status,
        "retry_of_job_id": str(job.retry_of_job_id) if job.retry_of_job_id else None,
        "attempt": job.attempt,
        "input_bytes": job.input_bytes,
        "cost_cents": job.cost_cents,
        "automation_reference": job.automation_reference,
        "cost_status": "reported" if job.cost_cents is not None else "unreported",
        "image_sha256": job.image_sha256,
        "provider": job.provider,
        "model_name": job.model_name,
        "prompt_version": job.prompt_version,
        "latency_ms": job.latency_ms,
        "failure_code": job.failure_code,
        "failure_reason": job.failure_reason,
        "human_feedback": job.human_feedback,
        "feedback_by": str(job.feedback_by) if job.feedback_by else None,
        "feedback_at": job.feedback_at.isoformat() if job.feedback_at else None,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
    }


class RecognitionJobService:
    @staticmethod
    async def create(
        db: AsyncSession, *, project_id: str, image_id: str, created_by: Optional[str],
        image_sha256: Optional[str], provider: Optional[str], model_name: Optional[str], prompt_version: str, input_bytes: Optional[int] = None,
    ) -> RecognitionJob:
        previous = (await db.execute(
            select(RecognitionJob).where(RecognitionJob.image_id == image_id).order_by(RecognitionJob.created_at.desc()).limit(1)
        )).scalar_one_or_none()
        job = RecognitionJob(
            project_id=project_id,
            image_id=image_id,
            created_by=created_by,
            image_sha256=image_sha256,
            provider=provider,
            model_name=model_name,
            prompt_version=prompt_version,
            status=RecognitionJobStatus.running.value,
            retry_of_job_id=previous.id if previous else None,
            attempt=(previous.attempt or 1) + 1 if previous else 1,
            input_bytes=input_bytes,
            started_at=utcnow_naive(),
        )
        db.add(job)
        await db.flush()
        return job

    @staticmethod
    async def succeed(db: AsyncSession, job: RecognitionJob, recognition_result_id: Optional[str], latency_ms: int) -> None:
        job.status = RecognitionJobStatus.succeeded.value
        job.recognition_result_id = recognition_result_id
        job.latency_ms = latency_ms
        job.completed_at = utcnow_naive()
        await db.flush()

    @staticmethod
    async def fail(db: AsyncSession, job: RecognitionJob, failure_code: str, failure_reason: str, latency_ms: int) -> None:
        job.status = RecognitionJobStatus.failed.value
        job.failure_code = failure_code[:80]
        job.failure_reason = failure_reason
        job.latency_ms = latency_ms
        job.completed_at = utcnow_naive()
        await db.flush()
        from app.services.ai_observation_service import AIObservationService

        await AIObservationService.record_attempt(
            db, project_id=str(job.project_id), job_id=str(job.id), attempt=job.attempt,
            primary_image_id=str(job.image_id),
            input_images=[{"id": str(job.image_id), "sha256": job.image_sha256}],
            provider=job.provider, model_name=job.model_name, prompt_version=job.prompt_version,
            failure_code=job.failure_code, failure_reason=job.failure_reason,
        )

    @staticmethod
    async def get(db: AsyncSession, job_id: str) -> RecognitionJob:
        job = (await db.execute(select(RecognitionJob).where(RecognitionJob.id == job_id))).scalar_one_or_none()
        if not job:
            raise NotFoundException("识别任务不存在")
        return job

    @staticmethod
    async def list(db: AsyncSession, project_id: Optional[str], image_id: Optional[str], status: Optional[str], page: int, page_size: int) -> dict:
        query = select(RecognitionJob).order_by(RecognitionJob.created_at.desc())
        if project_id:
            query = query.where(RecognitionJob.project_id == project_id)
        if image_id:
            query = query.where(RecognitionJob.image_id == image_id)
        if status:
            query = query.where(RecognitionJob.status == status)
        rows = (await db.execute(query.offset((page - 1) * page_size).limit(page_size))).scalars().all()
        return {"items": [_job_to_dict(row) for row in rows], "page": page, "page_size": page_size}

    @staticmethod
    async def update_feedback(db: AsyncSession, job: RecognitionJob, data: RecognitionJobFeedbackUpdate, user_id: str) -> dict:
        job.human_feedback = data.feedback
        job.feedback_by = user_id
        job.feedback_at = utcnow_naive()
        await db.flush()
        return _job_to_dict(job)

    @staticmethod
    def to_dict(job: RecognitionJob) -> dict:
        return _job_to_dict(job)
