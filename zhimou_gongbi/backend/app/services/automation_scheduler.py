"""Deployment opt-in dispatcher; approved project policies provide the second gate."""
import asyncio
import logging
from app.config import settings
from app.core.time_utils import utcnow_naive

_task = None
_last = None
logger = logging.getLogger(__name__)


def state():
    return {'enabled': settings.AUTOMATION_DISPATCH_ENABLED, 'last_run': _last}


async def tick(factory):
    global _last
    from app.services.automation_dispatch import schedule, dispatch
    result = {'at': utcnow_naive().isoformat(), 'enqueued': 0, 'visited': 0, 'error': None}
    try:
        async with factory() as db:
            result['enqueued'] = await schedule(db)
            await db.commit()
        result['visited'] = await dispatch(factory)
    except Exception:
        result['error'] = 'scheduler_failed_review_required'
        logger.exception('Automation dispatch failed')
    _last = result
    return result


async def loop():
    from app.database import async_session_factory
    while True:
        await tick(async_session_factory)
        await asyncio.sleep(max(10, settings.AUTOMATION_DISPATCH_INTERVAL_SECONDS))


def start():
    global _task
    if settings.AUTOMATION_DISPATCH_ENABLED and (_task is None or _task.done()):
        _task = asyncio.create_task(loop())


async def stop():
    global _task
    if _task is not None:
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
        _task = None
