"""Independent scheduler: event/day enqueue, restart recovery, bounded retries."""
import asyncio
import logging
from datetime import timedelta
from sqlalchemy import select, or_
from app.config import settings
from app.core.time_utils import utcnow_naive
from app.models.scan_run import ScanRun, ScanPolicy
from app.services.scan_run_service import ScanRunService
from app.core.exceptions import ValidationException

logger = logging.getLogger(__name__)
_task = None
_last = None


async def execute(run_id, factory=None, now=None):
    from app.database import async_session_factory
    factory = factory or async_session_factory; now = now or utcnow_naive()
    async with factory() as db:
        run = await db.scalar(select(ScanRun).where(ScanRun.id == str(run_id)).with_for_update())
        if not run or run.state != 'queued' or run.next_attempt_at > now: return False
        policy = await db.get(ScanPolicy, run.project_id)
        if not policy or not policy.enabled:
            run.state = 'cancelled'; run.error_code = 'project_schedule_disabled'; run.finished_at = now
            await db.commit(); return True
        run.state = 'running'; run.attempts += 1; run.started_at = now
        if run.fact_cutoff is None: run.fact_cutoff = now
        await db.commit()
    try:
        async with factory() as db:
            run = await db.get(ScanRun, str(run_id))
            await ScanRunService.freeze(db, run)
            await db.commit()
        async with factory() as db:
            run = await db.scalar(select(ScanRun).where(ScanRun.id == str(run_id)).with_for_update())
            if run.state != 'running' or run.started_at != now: return False
            run.result = await ScanRunService.apply(db, run)
            run.state = 'succeeded'; run.finished_at = utcnow_naive(); run.error_code = None
            await db.commit()
    except Exception as exc:
        async with factory() as db:
            run = await db.scalar(select(ScanRun).where(ScanRun.id == str(run_id)).with_for_update())
            if run and run.state == 'running' and run.started_at == now:
                run.state = 'failed' if run.attempts >= 3 else 'queued'
                run.next_attempt_at = now + timedelta(seconds=60 * 2 ** (run.attempts - 1))
                known = {'rule_version_unavailable', 'as_of_unknown_project_timezone', 'selected_plan_missing'}
                run.error_code = exc.message if isinstance(exc, ValidationException) and exc.message in known else type(exc).__name__
                run.finished_at = utcnow_naive() if run.state == 'failed' else None
                await db.commit()
        logger.warning('自动扫描失败，run=%s type=%s', run_id, type(exc).__name__)
    return True


async def dispatch_once(factory=None, now=None, limit=10):
    global _last
    from app.database import async_session_factory
    factory = factory or async_session_factory; now = now or utcnow_naive()
    result = {'daily_enqueued': 0, 'recovered': 0, 'visited': 0, 'error_code': None, 'at': now.isoformat()}
    try:
        async with factory() as db:
            result['daily_enqueued'] = await ScanRunService.daily(db, now)
            stale = (await db.execute(select(ScanRun).where(ScanRun.state == 'running',
                ScanRun.started_at < now - timedelta(minutes=2)).with_for_update(skip_locked=True))).scalars().all()
            for run in stale:
                run.state = 'failed' if run.attempts >= 3 else 'queued'
                run.error_code = 'interrupted'; run.next_attempt_at = now
                if run.state == 'failed': run.finished_at = now
                result['recovered'] += 1
            await db.commit()
            ids = list((await db.execute(select(ScanRun.id).where(ScanRun.state == 'queued', ScanRun.next_attempt_at <= now)
                .order_by(ScanRun.next_attempt_at, ScanRun.id).limit(limit))).scalars())
        for run_id in ids:
            if await execute(run_id, factory, now): result['visited'] += 1
    except Exception as exc:
        result['error_code'] = type(exc).__name__
        logger.warning('自动扫描调度失败 type=%s', type(exc).__name__)
    _last = result
    return result


def status():
    return {'scheduler_enabled': settings.SCAN_SCHEDULE_ENABLED, 'running': bool(_task and not _task.done()),
        'last_dispatch': _last, 'outbox_dispatch_enabled': settings.OUTBOX_DISPATCH_ENABLED,
        'external_webhook_enabled': settings.OUTBOX_WEBHOOK_ENABLED}


async def _loop():
    while True:
        await dispatch_once()
        await asyncio.sleep(15)


def start_scan_scheduler():
    global _task
    if settings.SCAN_SCHEDULE_ENABLED and (_task is None or _task.done()): _task = asyncio.create_task(_loop())
    return _task


async def stop_scan_scheduler():
    global _task
    if _task:
        _task.cancel()
        try: await _task
        except asyncio.CancelledError: pass
    _task = None
