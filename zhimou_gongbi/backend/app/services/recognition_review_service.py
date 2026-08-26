"""识别结果人工复核与日报可信 AI 门禁。

原则：
- AI/规则识别结果是“建议”，不是正式工程数据；
- 每次重新识别或人工编辑识别文本后，都必须重新明确确认；
- AI 生成日报可先形成草稿，但进入提交/批准链路前必须通过本服务的后端门禁；
- 当前复核状态保存在 RecognitionResult，历次确认/驳回/撤销同时写 OperationLog，不覆盖历史。
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundException, ValidationException
from app.models.daily_log import DailyLog, DailyLogFieldValue, DailyLogImage
from app.models.image import SiteImage
from app.models.operation_log import OperationLog
from app.models.recognition import RecognitionResult, RecognitionReviewStatus


def recognition_result_to_dict(rec: RecognitionResult) -> dict:
    """稳定输出识别结果，包括人工复核状态。"""
    source = rec.source.value if getattr(rec.source, "value", None) else rec.source
    return {
        "id": str(rec.id),
        "image_id": str(rec.image_id),
        "construction_part": rec.construction_part,
        "process": rec.process,
        "personnel": rec.personnel,
        "machinery": rec.machinery,
        "materials": rec.materials,
        "completion_status": rec.completion_status,
        "issues": rec.issues,
        "confidence": rec.confidence,
        "source": source,
        "ai_provider": rec.ai_provider,
        "original_elements": rec.original_elements,
        "is_demo": bool(rec.is_demo),
        "needs_review": bool(rec.needs_review),
        "review_status": rec.review_status or RecognitionReviewStatus.pending_review.value,
        "reviewed_by": str(rec.reviewed_by) if rec.reviewed_by else None,
        "reviewed_at": rec.reviewed_at.isoformat() if rec.reviewed_at else None,
        "review_note": rec.review_note,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
        "updated_at": rec.updated_at.isoformat() if rec.updated_at else None,
    }


async def _audit_review(
    db: AsyncSession,
    rec: RecognitionResult,
    action: str,
    user_id: str,
    remark: Optional[str],
) -> None:
    """写不可变操作日志，保证当前状态变化后仍可追溯历史确认/驳回。"""
    db.add(OperationLog(
        entity_type="recognition_result",
        entity_id=rec.id,
        action=action,
        operator_id=user_id,
        remark=remark,
    ))
    await db.flush()


class RecognitionReviewService:
    @staticmethod
    async def get_result_model(db: AsyncSession, result_id: str) -> RecognitionResult:
        rec = (await db.execute(
            select(RecognitionResult).where(RecognitionResult.id == result_id)
        )).scalar_one_or_none()
        if not rec:
            raise NotFoundException("识别结果不存在")
        return rec

    @staticmethod
    async def get_result_by_image(db: AsyncSession, image_id: str) -> RecognitionResult:
        rec = (await db.execute(
            select(RecognitionResult).where(RecognitionResult.image_id == image_id)
        )).scalar_one_or_none()
        if not rec:
            raise NotFoundException("识别结果不存在")
        return rec

    @staticmethod
    async def get_image_for_result(db: AsyncSession, rec: RecognitionResult) -> SiteImage:
        image = (await db.execute(
            select(SiteImage).where(SiteImage.id == rec.image_id)
        )).scalar_one_or_none()
        if not image:
            raise NotFoundException("识别结果关联影像不存在")
        return image

    @staticmethod
    async def mark_pending(
        db: AsyncSession,
        rec: RecognitionResult,
        user_id: Optional[str] = None,
        reason: str = "识别结果发生变化，撤销旧人工确认",
    ) -> dict:
        """重新识别/编辑后撤销旧确认，强制再次人工复核。"""
        previous_status = rec.review_status or RecognitionReviewStatus.pending_review.value
        had_review = bool(rec.reviewed_by or rec.reviewed_at)
        if user_id and (previous_status != RecognitionReviewStatus.pending_review.value or had_review):
            await _audit_review(db, rec, "review_reset", user_id, reason)
        rec.review_status = RecognitionReviewStatus.pending_review.value
        rec.reviewed_by = None
        rec.reviewed_at = None
        rec.review_note = None
        await db.flush()
        return recognition_result_to_dict(rec)

    @staticmethod
    async def confirm(
        db: AsyncSession,
        rec: RecognitionResult,
        user_id: str,
        note: Optional[str] = None,
    ) -> dict:
        review_note = note.strip() if note and note.strip() else None
        rec.review_status = RecognitionReviewStatus.confirmed.value
        rec.reviewed_by = user_id
        rec.reviewed_at = datetime.now(timezone.utc)
        rec.review_note = review_note
        await _audit_review(db, rec, "confirm", user_id, review_note or "人工确认识别结果")
        await db.flush()
        return recognition_result_to_dict(rec)

    @staticmethod
    async def reject(
        db: AsyncSession,
        rec: RecognitionResult,
        user_id: str,
        note: str,
    ) -> dict:
        reason = (note or "").strip()
        if not reason:
            raise ValidationException("驳回识别结果必须填写原因")
        rec.review_status = RecognitionReviewStatus.rejected.value
        rec.reviewed_by = user_id
        rec.reviewed_at = datetime.now(timezone.utc)
        rec.review_note = reason
        await _audit_review(db, rec, "reject", user_id, reason)
        await db.flush()
        return recognition_result_to_dict(rec)

    @staticmethod
    async def daily_log_gate(log_id: str, db: AsyncSession) -> dict:
        """检查日报中的 AI 来源数据是否已经获得明确人工确认。

        手工日报不因绑定了“待识别影像”而被误伤；只有 AI 生成日报，或模板字段
        明确标记 source=ai 时才触发该门禁。
        """
        log = (await db.execute(
            select(DailyLog).where(DailyLog.id == log_id)
        )).scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")

        ai_fields = (await db.execute(
            select(DailyLogFieldValue).where(
                DailyLogFieldValue.daily_log_id == log.id,
                DailyLogFieldValue.source == "ai",
                DailyLogFieldValue.is_confirmed.is_(False),
            )
        )).scalars().all()

        missing: list[str] = []
        pending_result_ids: list[str] = []
        rejected_result_ids: list[str] = []
        confirmed_count = 0
        recognition_count = 0

        if log.ai_generated:
            image_ids = list((await db.execute(
                select(DailyLogImage.image_id).where(DailyLogImage.daily_log_id == log.id)
            )).scalars().all())

            recognitions: list[RecognitionResult] = []
            if image_ids:
                recognitions = list((await db.execute(
                    select(RecognitionResult).where(RecognitionResult.image_id.in_(image_ids))
                )).scalars().all())
            recognition_count = len(recognitions)

            if not recognitions:
                missing.append("AI草稿缺少可追溯的识别结果")
            else:
                for rec in recognitions:
                    status = rec.review_status or RecognitionReviewStatus.pending_review.value
                    if status == RecognitionReviewStatus.confirmed.value:
                        confirmed_count += 1
                    elif status == RecognitionReviewStatus.rejected.value:
                        rejected_result_ids.append(str(rec.id))
                    else:
                        pending_result_ids.append(str(rec.id))

                if pending_result_ids:
                    missing.append(f"{len(pending_result_ids)} 条 AI 识别结果尚未人工确认")
                if rejected_result_ids:
                    missing.append(f"{len(rejected_result_ids)} 条 AI 识别结果已被人工驳回")

        if ai_fields:
            labels = "、".join(item.label or item.field_key for item in ai_fields[:5])
            suffix = "等" if len(ai_fields) > 5 else ""
            missing.append(f"AI 模板字段尚未人工确认：{labels}{suffix}")

        return {
            "ready": not missing,
            "missing": missing,
            "ai_generated": bool(log.ai_generated),
            "recognition_count": recognition_count,
            "confirmed_count": confirmed_count,
            "pending_result_ids": pending_result_ids,
            "rejected_result_ids": rejected_result_ids,
            "unconfirmed_ai_field_count": len(ai_fields),
        }

    @staticmethod
    async def assert_daily_log_ready(log_id: str, db: AsyncSession) -> dict:
        result = await RecognitionReviewService.daily_log_gate(log_id, db)
        if not result["ready"]:
            raise ValidationException("AI来源数据尚未通过人工复核：" + "；".join(result["missing"]))
        return result
