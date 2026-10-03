"""运维可观测端点 —— /api/v1/ops（T16）。

覆盖 T16 验收里两条容易漏掉的运维要求：
1. **任务积压可发现**：站内通知 outbox 的待发数、最老待发时间、重试中/已失败数、
   失败样本错误必须能一眼看到，而不是"通知没到，但没人知道为什么"。
2. **失败可见性**：投递失败要留下最后一次错误与尝试次数，并提供手动补投入口。

权限：`ops:view`（仅 admin 持有）。运维面默认最小暴露；不返回收件人正文内容，
只回计数、时间与错误摘要，避免把通知内容再泄露成一个新的读取面。
"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permission_codes import Permissions
from app.core.permissions import require_permission
from app.dependencies import get_db
from app.models.warning import OutboxDelivery, OutboxStatus
from app.schemas.common import ApiResponse
from app.services import outbox_scheduler

router = APIRouter()


@router.get("/outbox")
async def outbox_backlog(
    project_id: Optional[str] = Query(None, description="留空=全部项目"),
    sample_limit: int = Query(5, ge=0, le=20, description="失败样本条数上限"),
    db: AsyncSession = Depends(get_db),
    _=Depends(require_permission(Permissions.OPS_VIEW)),
):
    """站内通知积压与失败可见性（只回计数/时间/错误摘要，不回通知正文）。"""
    base = select(OutboxDelivery)
    if project_id:
        base = base.where(OutboxDelivery.project_id == project_id)

    async def _count(status: OutboxStatus, extra=None) -> int:
        stmt = select(func.count()).select_from(OutboxDelivery).where(OutboxDelivery.status == status)
        if project_id:
            stmt = stmt.where(OutboxDelivery.project_id == project_id)
        if extra is not None:
            stmt = stmt.where(extra)
        return int((await db.execute(stmt)).scalar() or 0)

    pending = await _count(OutboxStatus.pending)
    delivered = await _count(OutboxStatus.delivered)
    failed = await _count(OutboxStatus.failed)

    oldest_pending = (
        await db.execute(
            select(OutboxDelivery.next_attempt_at, OutboxDelivery.created_at)
            .where(OutboxDelivery.status == OutboxStatus.pending)
            .order_by(OutboxDelivery.created_at)
            .limit(1)
        )
    ).first()

    # 重试中：pending 且已尝试过（attempt > 0）——说明投递失败过但还没到重试点或还没超上限
    retrying = int(
        (
            await db.execute(
                select(func.count())
                .select_from(OutboxDelivery)
                .where(
                    OutboxDelivery.status == OutboxStatus.pending,
                    OutboxDelivery.attempt > 0,
                )
            )
        ).scalar()
        or 0
    )

    failed_samples = []
    if sample_limit:
        rows = (
            await db.execute(
                select(OutboxDelivery.channel, OutboxDelivery.attempt, OutboxDelivery.last_error, OutboxDelivery.created_at)
                .where(OutboxDelivery.status == OutboxStatus.failed)
                .order_by(OutboxDelivery.created_at.desc())
                .limit(sample_limit)
            )
        ).all()
        failed_samples = [
            {
                "channel": r[0],
                "attempt": int(r[1] or 0),
                "last_error": (r[2] or "")[:200],
                "created_at": r[3].isoformat() if r[3] else None,
            }
            for r in rows
        ]

    data = {
        "pending": pending,
        "retrying": retrying,
        "delivered": delivered,
        "failed": failed,
        "oldest_pending_created_at": oldest_pending[1].isoformat() if oldest_pending and oldest_pending[1] else None,
        "oldest_pending_next_attempt_at": oldest_pending[0].isoformat() if oldest_pending and oldest_pending[0] else None,
        "failed_samples": failed_samples,
        "scheduler": {
            "enabled": bool(outbox_scheduler.settings.OUTBOX_DISPATCH_ENABLED),
            "interval_seconds": outbox_scheduler.settings.OUTBOX_DISPATCH_INTERVAL_SECONDS,
            "last_dispatch": outbox_scheduler.last_dispatch(),
        },
        "limits": [
            "只统计站内通知（in_app）与其它已入库的投递记录；外部渠道需用户授权后才接入。",
            "最近一次调度结果保存在进程内，多副本部署时每个副本各一份。",
        ],
    }
    return ApiResponse.success(data=data)


@router.post("/outbox/dispatch")
async def dispatch_outbox(
    limit: int = Query(50, ge=1, le=500),
    _=Depends(require_permission(Permissions.OPS_VIEW)),
):
    """手动补投一轮（运维兜底；定时器未开启时也能把积压清掉）。"""
    result = await outbox_scheduler.dispatch_once(limit=limit)
    return ApiResponse.success(
        data=result,
        message=f"投递完成：待发 {result['visited']} 条，成功 {result['delivered']}，失败 {result['failed']}",
    )
