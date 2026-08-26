"""正式工程证据的物理删除保护。

业务原则：一旦记录进入审批/闭环，或影像已被业务实体引用，就不能再通过普通
DELETE 物理抹除。需要纠错时应走退回、作废等显式状态流转并保留审计记录。
"""
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationException
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.issue import Issue


async def assert_daily_log_deletable(log_id: str, db: AsyncSession) -> None:
    """仅从未进入复核链路的草稿允许物理删除。"""
    status = (await db.execute(
        select(DailyLog.status).where(DailyLog.id == log_id)
    )).scalar_one_or_none()
    if status is None:
        return
    if status != DailyLogStatus.draft:
        raise ValidationException(
            "日报已进入复核/审批链路，不允许物理删除；请保留记录并按业务流程处理"
        )


async def assert_daily_log_evidence_mutable(log_id: str, db: AsyncSession) -> None:
    """待复核或已批准日报的证据绑定被冻结。"""
    status = (await db.execute(
        select(DailyLog.status).where(DailyLog.id == log_id)
    )).scalar_one_or_none()
    if status in {DailyLogStatus.pending_review, DailyLogStatus.submitted}:
        raise ValidationException("日报已提交复核，现场证据已冻结，不允许增删影像")


async def assert_image_deletable(image_id: str, db: AsyncSession) -> None:
    """被日报或问题闭环引用的现场影像禁止物理删除。"""
    log_ref = (await db.execute(
        select(DailyLogImage.id).where(DailyLogImage.image_id == image_id).limit(1)
    )).scalar_one_or_none()
    if log_ref is not None:
        raise ValidationException(
            "该影像已被施工日报引用，属于现场证据，不能物理删除；如绑定错误请先在允许编辑的日报中解除关联"
        )

    issue_ref = (await db.execute(
        select(Issue.id).where(
            or_(
                Issue.discovery_image_id == image_id,
                Issue.rectification_image_id == image_id,
                Issue.review_image_id == image_id,
            )
        ).limit(1)
    )).scalar_one_or_none()
    if issue_ref is not None:
        raise ValidationException("该影像已被问题发现/整改/复查闭环引用，属于正式证据，不能物理删除")
