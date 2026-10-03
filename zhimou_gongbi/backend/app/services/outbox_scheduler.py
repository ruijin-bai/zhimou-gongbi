"""站内通知投递调度（T16：站内通知与失败可见性）。

## 为什么需要它
T10 的 `WarningService.deliver_pending()` 是一次**显式调用**：预警写进了 outbox，
但没有人定时去投递 —— 结果就是"通知永远停在待发"，而界面上看不出来，
现场以为系统没通知是因为没预警。

## 设计取舍
- **默认关闭**（`OUTBOX_DISPATCH_ENABLED=false`）：定时器会周期性写库，
  属于部署侧行为，不能在用户没决定之前自己打开；打开方式写进部署手册。
- 单轮失败不影响下一轮：`dispatch_once()` 把异常收成结构化结果，由调度器记日志。
- 可观测：每次投递写一条 INFO（投递数/失败数/待发积压），
  并保留"最近一次调度结果"供 `/ops/outbox` 查询 —— 积压必须能被发现，而不是靠猜。
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Optional

from app.config import settings
from app.core.time_utils import utcnow_naive

logger = logging.getLogger(__name__)

# 最近一次调度结果（进程内；多副本部署时每个副本各一份，够用且不引入外部依赖）
_last_dispatch: Optional[dict] = None
_task: Optional[asyncio.Task] = None


def last_dispatch() -> Optional[dict]:
    return dict(_last_dispatch) if _last_dispatch else None


async def dispatch_once(limit: int = 50) -> dict:
    """投递一轮待发站内通知，返回结构化结果（永远不抛给调度器）。"""
    global _last_dispatch
    from app.database import async_session_factory
    from app.services.warning_service import WarningService

    started_at = utcnow_naive()
    result: dict = {"started_at": started_at.isoformat(), "delivered": 0, "failed": 0, "visited": 0, "error": None}
    try:
        async with async_session_factory() as db:
            counts = await WarningService.deliver_pending(db, limit=limit)
            await db.commit()
            result.update(counts)
    except Exception as exc:  # noqa: BLE001 —— 投递失败不能让调度器死掉
        result["error"] = str(exc)[:300]
        logger.warning("站内通知投递失败：%s", result["error"])
    result["finished_at"] = utcnow_naive().isoformat()
    _last_dispatch = result
    return result


async def _loop(interval_seconds: int, limit: int) -> None:
    logger.info("📨 站内通知调度已启动：每 %s 秒投递一次（单轮上限 %s）", interval_seconds, limit)
    while True:
        result = await dispatch_once(limit=limit)
        if result["visited"] or result["error"]:
            logger.info(
                "📨 站内通知投递：待发 %s 条，成功 %s，失败 %s%s",
                result["visited"], result["delivered"], result["failed"],
                f"，错误：{result['error']}" if result["error"] else "",
            )
        await asyncio.sleep(interval_seconds)


def start_outbox_scheduler() -> Optional[asyncio.Task]:
    """按配置启动后台投递任务；未启用时返回 None（并明确记一条日志）。"""
    global _task
    if not settings.OUTBOX_DISPATCH_ENABLED:
        logger.info("📨 站内通知定时投递未启用（OUTBOX_DISPATCH_ENABLED=false）；可手动调用 /ops/outbox/dispatch")
        return None
    if _task is not None and not _task.done():
        return _task
    _task = asyncio.create_task(_loop(settings.OUTBOX_DISPATCH_INTERVAL_SECONDS, settings.OUTBOX_DISPATCH_BATCH))
    return _task


async def stop_outbox_scheduler() -> None:
    global _task
    if _task is None:
        return
    _task.cancel()
    try:
        await _task
    except asyncio.CancelledError:
        pass
    except Exception as exc:  # noqa: BLE001
        logger.warning("站内通知调度停止时出现异常：%s", exc)
    _task = None
    logger.info("📨 站内通知调度已停止")
