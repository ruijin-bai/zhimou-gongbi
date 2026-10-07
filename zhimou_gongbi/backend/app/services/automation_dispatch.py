"""Opt-in durable triggers. Generate drafts only; never approve or rewrite history."""
import asyncio
import logging
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, update
from app.models.automation_job import AutomationJob as Job
from app.models.ai_automation_policy import AIAutomationPolicy
from app.models.image import SiteImage
from app.models.daily_log import DailyLog
from app.models.report import WeeklyReport, MonthlyReport
from app.models.user import User
from app.core.permissions import assert_project_access, check_permission
from app.core.time_utils import utcnow_naive
from app.services import ai_automation_policy as ai, collection_report_rules as rules

logger = logging.getLogger(__name__)


class HeartbeatUnavailable(Exception):
    """An uncertain lease requires review, never an automatic replay."""


def source_snapshot(image):
    return {key: (value.isoformat() if isinstance(value, datetime) else str(value) if value is not None else None)
            for key in ('id', 'project_id', 'uploaded_by', 'workpoint_id', 'capture_time',
                        'content_sha256', 'file_path', 'remark', 'source_kind')
            for value in [getattr(image, key)]}


async def source_bytes_unchanged(images):
    from app.core.upload_paths import upload_reference_path
    from app.services.recognition_service import _file_sha256
    for image in images:
        path = upload_reference_path(image.file_path)
        if not path or not image.content_sha256:
            return False
        if await asyncio.to_thread(_file_sha256, path) != image.content_sha256:
            return False
    return True


async def enqueue(db, project, actor, kind, key, payload, due):
    if 'image_ids' in payload:
        payload = dict(payload)
        images = [await db.get(SiteImage, image_id) for image_id in dict.fromkeys(payload['image_ids'])]
        payload['source_snapshots'] = [source_snapshot(image) for image in images if image]

    # Native ON CONFLICT keeps enqueue in the upload transaction, including SQLite.
    # A SAVEPOINT without prior SQLite writes would accidentally commit at release.
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    insert = sqlite_insert if db.bind.dialect.name == 'sqlite' else pg_insert
    statement = insert(Job).values(project_id=project, actor_id=actor, kind=kind,
        dedupe_key=key, payload=payload, due_at=due).on_conflict_do_nothing(index_elements=['dedupe_key'])
    result = await db.execute(statement)
    return result.rowcount == 1


async def arrival(db, image_id):
    image = await db.get(SiteImage, image_id)
    if not image or not image.uploaded_by:
        return False
    ref = await ai.reference(db, str(image.project_id))
    policy = ref['payload']
    if not ref['id'] or not policy.get('scheduler_enabled') or not policy.get('arrival_enabled'):
        return False
    if image.created_at < (await ai.active(db, str(image.project_id))).applied_at:
        return False
    return await enqueue(db, str(image.project_id), str(image.uploaded_by), 'arrival',
        'arrival:' + str(image.id), {'image_ids': [str(image.id)], 'policy': ref}, utcnow_naive())


def periods(now, rule):
    """Return the local cutoff and completed periods, independent of host timezone."""
    aware = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now
    # Rule schema currently permits only these two modern, non-DST project zones.
    zones = {'Asia/Shanghai': timezone(timedelta(hours=8)), 'Africa/Lagos': timezone(timedelta(hours=1))}
    local = aware.astimezone(zones[rule['timezone']])
    hour, minute = map(int, rule['cutoff'].split(':'))
    cutoff = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if local < cutoff:
        return None, []
    items = []
    if local.weekday() == 0:
        items.append(('weekly', (local.date() - timedelta(days=7)).isoformat()))
    if local.day == 1:
        items.append(('monthly', (local.date() - timedelta(days=1)).strftime('%Y-%m')))
    return cutoff.astimezone(timezone.utc).replace(tzinfo=None), items


def report_triggers(now, rule):
    """Recover only the latest completed periods after a missed scheduler tick."""
    zone = timezone(timedelta(hours=8 if rule['timezone'] == 'Asia/Shanghai' else 1))
    local = (now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now).astimezone(zone)
    hour, minute = map(int, rule['cutoff'].split(':'))
    monday = local.date() - timedelta(days=local.weekday())
    first = local.date().replace(day=1)
    candidates = [('weekly', (monday - timedelta(days=7)).isoformat(), monday),
                  ('monthly', (first - timedelta(days=1)).strftime('%Y-%m'), first)]
    result = []
    for kind, period, day in candidates:
        due = datetime.combine(day, datetime.min.time(), tzinfo=zone).replace(hour=hour, minute=minute)
        if local >= due:
            result.append((kind, period, due.astimezone(timezone.utc).replace(tzinfo=None)))
    return result


async def schedule(db, now=None):
    now = now or utcnow_naive()
    projects = (await db.scalars(select(AIAutomationPolicy.project_id).distinct())).all()
    count = 0
    for project in projects:
        current = await ai.active(db, str(project))
        if not current or not current.payload.get('scheduler_enabled'):
            continue
        ref = await ai.reference(db, str(project))
        rule = await rules.reference(db, str(project))
        collection = await rules.active(db, str(project))
        due, _ = periods(now, rule['payload'])
        if current.payload.get('scheduled_reports_enabled'):
            for kind, period, report_due in report_triggers(now, rule['payload']):
                if (current.applied_at and current.applied_at > report_due) or (collection and collection.applied_at > report_due):
                    continue
                count += await enqueue(db, str(project), str(current.author_id), kind,
                    f'{kind}:{project}:{period}', {'period': period, 'policy': ref, 'rule': rule,
                    'fact_cutoff': report_due.isoformat()}, report_due)
        if due is None:
            continue
        # A rule activated after this cutoff must not retroactively trigger it.
        if (current.applied_at and current.applied_at > due) or (collection and collection.applied_at > due):
            continue
        if current.payload.get('daily_draft_enabled'):
            # Use the existing UTC evidence-day contract; no guessed capture dates.
            start = due.replace(hour=0, minute=0, second=0, microsecond=0)
            images = (await db.scalars(select(SiteImage).where(SiteImage.project_id == project,
                SiteImage.created_at <= due, SiteImage.created_at >= current.applied_at,
                SiteImage.uploaded_by.is_not(None), SiteImage.capture_time >= start,
                SiteImage.capture_time < start + timedelta(days=1)))).all()
            grouped = {}
            for image in images:
                grouped.setdefault((str(image.uploaded_by), str(image.workpoint_id)), []).append(str(image.id))
            for (actor, wp), ids in grouped.items():
                count += await enqueue(db, str(project), actor, 'daily',
                    f'daily:{project}:{actor}:{wp}:{start.date()}', {'image_ids': ids, 'policy': ref,
                    'rule': rule, 'date': start.date().isoformat()}, due)
    return count


async def execute(db, job):
    actor = await db.get(User, job.actor_id)
    if not actor or not actor.is_active:
        return {'blocked': 'actor_unavailable'}
    from app.core.exceptions import ForbiddenException
    try:
        await assert_project_access(actor, str(job.project_id), db)
    except ForbiddenException:
        return {'blocked': 'project_access_revoked'}
    policy = (await ai.reference(db, str(job.project_id)))['payload']
    if job.kind == 'arrival' and not policy.get('arrival_enabled'):
        return {'blocked': 'arrival_paused'}
    if not policy.get('scheduler_enabled'):
        return {'blocked': 'policy_paused'}
    if job.kind in ('weekly', 'monthly'):
        if not policy.get('scheduled_reports_enabled') or not check_permission(actor.role, 'reports:generate'):
            return {'blocked': 'report_permission_or_policy'}
        from app.services.report_service import ReportService
        period = job.payload['period']
        model = WeeklyReport if job.kind == 'weekly' else MonthlyReport
        field = model.week_start if job.kind == 'weekly' else model.month
        value = datetime.fromisoformat(period).date() if job.kind == 'weekly' else period
        await rules.lock_project(db, str(job.project_id), actor)
        existing = await db.scalar(select(model.id).where(model.project_id == job.project_id,
            model.scope_key == 'project', field == value))
        if existing:
            return {'report_id': str(existing), 'preserved_existing': True}
        import calendar
        start = value if job.kind == 'weekly' else datetime.fromisoformat(period + '-01').date()
        end = start + timedelta(days=6 if job.kind == 'weekly' else calendar.monthrange(start.year, start.month)[1] - 1)
        # Legacy 'submitted' is the independently approved/frozen state in this system.
        source = await db.scalar(select(DailyLog.id).where(DailyLog.project_id == job.project_id,
            DailyLog.date >= start, DailyLog.date <= end, DailyLog.status == 'submitted',
            DailyLog.approved_at <= datetime.fromisoformat(job.payload['fact_cutoff'])).limit(1))
        if source is None:
            return {'blocked': 'no_approved_sources'}
        method = ReportService.generate_weekly_report if job.kind == 'weekly' else ReportService.generate_monthly_report
        result = await method(period, None, db, project_id=str(job.project_id),
            fact_cutoff=datetime.fromisoformat(job.payload['fact_cutoff']))
        return {'report_id': result['id'], 'draft_only': True}
    if not policy.get('daily_draft_enabled') or not check_permission(actor.role, 'daily_logs:create'):
        return {'blocked': 'daily_permission_or_policy'}
    # Check the currently approved limit before any recognition or draft write.
    # Keep every source in the durable payload; never silently truncate a batch.
    image_ids = list(dict.fromkeys(job.payload['image_ids']))
    batch_limit = policy.get('batch_limit', 20)
    if len(image_ids) > batch_limit:
        return {'blocked': 'approved_batch_limit_exceeded', 'source_count': len(image_ids),
                'approved_batch_limit': batch_limit, 'sources_preserved': True}
    images = [await db.get(SiteImage, image_id) for image_id in image_ids]
    if not images or any(not image or str(image.project_id) != str(job.project_id) or not image.workpoint_id or
                         not image.capture_time or str(image.uploaded_by) != str(job.actor_id) for image in images):
        return {'blocked': 'source_requires_manual_context'}
    snapshots = job.payload.get('source_snapshots')
    if not snapshots or snapshots != [source_snapshot(image) for image in images]:
        return {'blocked': 'source_changed_requires_review', 'sources_preserved': True}
    if not await source_bytes_unchanged(images):
        return {'blocked': 'source_changed_requires_review', 'sources_preserved': True}
    first = images[0]
    day = first.capture_time.date()
    if any(image.capture_time.date() != day or image.workpoint_id != first.workpoint_id for image in images):
        return {'blocked': 'mixed_source_context'}
    existing = await db.scalar(select(DailyLog.id).where(DailyLog.project_id == job.project_id,
        DailyLog.workpoint_id == first.workpoint_id, DailyLog.created_by == job.actor_id, DailyLog.date == day))
    if existing:
        return {'blocked': 'existing_draft_requires_review', 'daily_log_id': str(existing), 'preserved_existing': True}
    from app.services.recognition_service import RecognitionService
    from app.services.daily_log_service import DailyLogService
    for image in images:
        if getattr(image.recognition_status, 'value', image.recognition_status) != 'recognized':
            if not policy.get('recognition_enabled'):
                return {'blocked': 'recognition_paused'}
            await RecognitionService.recognize_single(str(image.id), db, actor)
    for image in images:
        await db.refresh(image)
    if snapshots != [source_snapshot(image) for image in images]:
        return {'blocked': 'source_changed_requires_review', 'sources_preserved': True}
    if not await source_bytes_unchanged(images):
        return {'blocked': 'source_changed_requires_review', 'sources_preserved': True}
    await rules.lock_project(db, str(job.project_id), actor)
    lease = await db.scalar(select(Job.id).where(Job.id == job.id, Job.status == 'running', Job.attempts == job.attempts))
    if lease is None:
        return {'blocked': 'interrupted_requires_review', 'sources_preserved': True}
    existing = await db.scalar(select(DailyLog.id).where(DailyLog.project_id == job.project_id,
        DailyLog.workpoint_id == first.workpoint_id, DailyLog.created_by == job.actor_id, DailyLog.date == day))
    if existing:
        return {'blocked': 'existing_draft_requires_review', 'daily_log_id': str(existing), 'preserved_existing': True}
    result = await DailyLogService.create_from_recognition(image_ids, str(first.workpoint_id),
        day.isoformat(), str(actor.id), db)
    return {'daily_log_id': result['id'], 'draft_only': True, 'task_requires_manual_confirmation': True}


async def heartbeat(factory, job_id, attempt):
    # started_at is the lease's last activity. Attempt is the stable fencing token.
    async with factory() as db:
        changed = await db.execute(update(Job).where(Job.id == job_id, Job.status == 'running',
            Job.attempts == attempt).values(started_at=utcnow_naive()))
        await db.commit()
        return changed.rowcount == 1


async def keep_alive(factory, job_id, attempt):
    while True:
        await asyncio.sleep(30)
        if not await heartbeat(factory, job_id, attempt):
            return


async def stop_heartbeat(pulse, job_id, attempt):
    pulse.cancel()
    with suppress(asyncio.CancelledError):
        try:
            await pulse
        except Exception:
            # Never leak DB exception text or undo an already committed result.
            logger.warning('automation heartbeat unavailable; job=%s attempt=%s', job_id, attempt)


async def dispatch(factory, limit=10):
    done = 0
    for _ in range(limit):
        now = utcnow_naive()
        async with factory() as db:
            # Ambiguous crash during an external call requires manual review, not blind replay.
            await db.execute(update(Job).where(Job.status == 'running', Job.started_at < now - timedelta(minutes=15))
                .values(status='blocked', failure_code='interrupted_requires_review'))
            job = await db.scalar(select(Job).where(Job.status.in_(['queued', 'failed']), Job.due_at <= now,
                Job.attempts < 3).order_by(Job.due_at, Job.id).with_for_update(skip_locked=True).limit(1))
            if job is None:
                await db.commit()
                break
            claimed = await db.execute(update(Job).where(Job.id == job.id, Job.status == job.status,
                Job.attempts == job.attempts).values(status='running', attempts=job.attempts + 1, started_at=now))
            job_id = str(job.id)
            leased_attempt = job.attempts
            await db.commit()
            if claimed.rowcount != 1:
                continue
        pulse = asyncio.create_task(keep_alive(factory, job_id, leased_attempt))
        try:
            async with factory() as db:
                job = await db.get(Job, job_id)
                result = await execute(db, job)
                if pulse.done() and not pulse.cancelled():
                    if pulse.exception() is not None:
                        raise HeartbeatUnavailable()
                changed = await db.execute(update(Job).where(Job.id == job_id, Job.status == 'running',
                    Job.attempts == leased_attempt).values(result=result,
                    status='blocked' if result.get('blocked') else 'succeeded', failure_code=result.get('blocked')))
                if changed.rowcount == 1:
                    await db.commit()
                else:
                    await db.rollback()  # A stale worker cannot overwrite an interruption alert.
        except HeartbeatUnavailable:
            # The execution transaction rolled back. External calls may have occurred;
            # do not retry them or replace an already committed/fenced terminal state.
            async with factory() as db:
                await db.execute(update(Job).where(Job.id == job_id, Job.status == 'running',
                    Job.attempts == leased_attempt).values(status='blocked',
                    failure_code='heartbeat_failed_requires_review',
                    result={'blocked': 'heartbeat_failed_requires_review'}))
                await db.commit()
        except Exception:
            async with factory() as db:
                await db.execute(update(Job).where(Job.id == job_id, Job.status == 'running',
                    Job.attempts == leased_attempt).values(status='failed',
                    failure_code='execution_failed_review_evidence',
                    due_at=utcnow_naive() + timedelta(minutes=2 ** leased_attempt)))
                await db.commit()
        finally:
            await stop_heartbeat(pulse, job_id, leased_attempt)
        done += 1
    return done
