"""Synthetic-only dispatch acceptance: no existing database or external provider."""
import asyncio
from datetime import datetime, timedelta
import pytest
from sqlalchemy import select
from tests.test_archive_http_roundtrip import _run_http
from app.services import automation_dispatch as jobs
from app.models.automation_job import AutomationJob
from app.models.ai_automation_policy import AIAutomationPolicy
from app.models.daily_log import DailyLog


def test_late_heartbeat_failure_cleanup_is_safe_and_redacted(caplog):
    async def scenario():
        async def broken():
            raise RuntimeError('private connection detail')
        pulse = asyncio.create_task(broken())
        await asyncio.sleep(0)
        await jobs.stop_heartbeat(pulse, 'synthetic-completed-job', 1)
        pending = asyncio.create_task(asyncio.sleep(3600))
        await jobs.stop_heartbeat(pending, 'synthetic-next-job', 1)
        assert pending.cancelled()
    asyncio.run(scenario())
    assert 'automation heartbeat unavailable' in caplog.text
    assert 'private connection detail' not in caplog.text


def test_dispatch_refreshes_clock_after_long_job(monkeypatch, tmp_path):
    clock = [datetime(2026, 10, 7, 10)]
    monkeypatch.setattr(jobs, 'utcnow_naive', lambda: clock[0])
    starts = []
    async def execute(db, job):
        starts.append(job.started_at)
        clock[0] += timedelta(minutes=20)
        return {'synthetic': True}
    monkeypatch.setattr(jobs, 'execute', execute)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        from app.models.image import SiteImage
        image = await photo()
        async with factory() as db:
            actor = (await db.get(SiteImage, image['id'])).uploaded_by
            for index in range(2):
                await jobs.enqueue(db, image['project_id'], actor, 'daily', f'clock-{index}', {},
                    clock[0] + timedelta(minutes=index * 5))
            await db.commit()
        assert await jobs.dispatch(factory) == 2
        assert starts == [datetime(2026, 10, 7, 10), datetime(2026, 10, 7, 10, 20)]
        async with factory() as db:
            rows = (await db.scalars(select(AutomationJob))).all()
            assert all(row.status == 'succeeded' and row.attempts == 1 for row in rows)
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario, authenticated=True))


def test_heartbeat_failure_rolls_back_and_preserves_remaining_batch(monkeypatch, tmp_path):
    from app.models.image import SiteImage
    pulses = [0]
    source_id = [None]
    original = [None]
    async def pulse(*args):
        pulses[0] += 1
        if pulses[0] == 1:
            raise RuntimeError('synthetic private connection detail must not be logged')
        await asyncio.sleep(3600)
    monkeypatch.setattr(jobs, 'keep_alive', pulse)
    async def execute(db, job):
        source = await db.get(SiteImage, source_id[0])
        assert source.remark == original[0]  # First execution must have rolled back.
        source.remark = 'synthetic uncommitted edit' if job.dedupe_key == 'pulse-first' else 'synthetic committed edit'
        await db.flush()
        await asyncio.sleep(0)
        return {'synthetic': True}
    monkeypatch.setattr(jobs, 'execute', execute)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo(); source_id[0] = image['id']
        async with factory() as db:
            source = await db.get(SiteImage, image['id']); original[0] = source.remark
            for index, key in enumerate(['pulse-first', 'pulse-second']):
                await jobs.enqueue(db, image['project_id'], source.uploaded_by, 'daily', key, {},
                    datetime(2026, 1, 1) + timedelta(seconds=index))
            await db.commit()
        assert await jobs.dispatch(factory) == 2
        async with factory() as db:
            rows = {row.dedupe_key: row for row in (await db.scalars(select(AutomationJob))).all()}
            assert rows['pulse-first'].status == 'blocked'
            assert rows['pulse-first'].failure_code == 'heartbeat_failed_requires_review'
            assert rows['pulse-second'].status == 'succeeded'
            assert (await db.get(SiteImage, image['id'])).remark == 'synthetic committed edit'
        assert await jobs.dispatch(factory) == 0  # Ambiguous external work is not replayed.
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario, authenticated=True))


@pytest.mark.parametrize('stamp,zone,expected', [
    ('2026-10-05T09:59:00', 'Asia/Shanghai', None),
    ('2026-10-05T10:00:00', 'Asia/Shanghai', [('weekly', '2026-09-28')]),
    ('2026-10-01T10:00:00', 'Asia/Shanghai', [('monthly', '2026-09')]),
    ('2026-10-05T16:59:00', 'Africa/Lagos', None),
    ('2026-10-05T17:00:00', 'Africa/Lagos', [('weekly', '2026-09-28')]),
    ('2026-10-06T10:00:00', 'Asia/Shanghai', []),
])
def test_project_cutoff_and_completed_periods(stamp, zone, expected):
    due, periods = jobs.periods(datetime.fromisoformat(stamp), {'timezone': zone, 'cutoff': '18:00'})
    assert (periods if due else None) == expected


def test_missed_tick_uses_original_cutoff_not_restart_time():
    triggers = jobs.report_triggers(datetime(2026, 10, 6, 9), {'timezone': 'Asia/Shanghai', 'cutoff': '18:00'})
    assert triggers == [('weekly', '2026-09-28', datetime(2026, 10, 5, 10)),
                        ('monthly', '2026-09', datetime(2026, 10, 1, 10))]
    # A year boundary uses the same calendar contract.
    triggers = jobs.report_triggers(datetime(2027, 1, 1, 10), {'timezone': 'Asia/Shanghai', 'cutoff': '18:00'})
    assert ('monthly', '2026-12', datetime(2027, 1, 1, 10)) in triggers


def test_durable_triggers_protection_and_failures(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo()
        log = await create_log(image_ids=[image['id']])
        detail = await request('manager', 'GET', f"/daily-logs/{log['id']}")
        pid = detail['project_id']
        path = '/ai-automation/' + pid
        async with factory() as db:
            assert not await jobs.arrival(db, image['id'])
        payload = {'scheduler_enabled': True, 'arrival_enabled': True, 'scheduled_reports_enabled': True}
        row = await request('manager', 'POST', path, json={'payload': payload, 'note': '合成调度策略'})
        async def transition(role, action, row):
            return await request(role, 'POST', f"/ai-automation/changes/{row['id']}/transition",
                json={'expected_version': row['version'], 'action': action})
        row = await transition('manager', 'submit', row)
        async with factory() as db:
            assert not await jobs.arrival(db, image['id'])
        row = await transition('pm', 'approve', row)
        async with factory() as db:
            assert not await jobs.arrival(db, image['id'])  # Never backfill historical uploads.
            actor = (await db.get(AIAutomationPolicy, row['id'])).author_id
            assert await jobs.enqueue(db, pid, actor, 'daily', 'rollback-only', {}, datetime(2026, 1, 1))
            await db.rollback()
        async with factory() as db:
            assert not await db.scalar(select(AutomationJob.id).where(AutomationJob.dedupe_key == 'rollback-only'))
        image = await photo()  # Upload route atomically enqueues the new arrival.
        async with factory() as db:
            assert not await jobs.arrival(db, image['id'])
        assert await jobs.dispatch(factory) == 1
        state = await request('manager', 'GET', path)
        assert state['automation_jobs'][0]['failure_code'] == 'existing_draft_requires_review'
        assert state['automation_jobs'][0]['result']['daily_log_id'] == log['id']
        async with factory() as db:
            before = await db.get(DailyLog, log['id'])
            assert before.status.value == 'draft'
            current = await db.get(AIAutomationPolicy, row['id'])
            # Activation after cutoff cannot replay historical periods.
            assert await jobs.schedule(db, datetime(2026, 10, 5, 10)) == 0
            current.applied_at = datetime(2026, 9, 1)
            await db.commit()
        await approve(log)
        # Synthetic approvals precede the scheduled cutoff; no late facts enter the report.
        from app.models.fact_ledger import ActualEntry
        async with factory() as db:
            approved = await db.get(DailyLog, log['id'])
            approved.approved_at = datetime(2026, 10, 2)
            entries = (await db.scalars(select(ActualEntry).where(ActualEntry.source_log_id == log['id']))).all()
            for entry in entries: entry.released_at = datetime(2026, 10, 2)
            await db.commit()
        async with factory() as db:
            assert await jobs.schedule(db, datetime(2026, 10, 5, 10)) == 2
            assert await jobs.schedule(db, datetime(2026, 10, 5, 11)) == 0
            await db.commit()
        assert await jobs.dispatch(factory) == 2
        state = await request('manager', 'GET', path)
        assert next(j for j in state['automation_jobs'] if j['kind'] == 'monthly')['failure_code'] == 'no_approved_sources'
        weekly = next(j for j in state['automation_jobs'] if j['kind'] == 'weekly')
        assert weekly['status'] == 'succeeded' and weekly['result']['draft_only']
        report = await request('manager', 'GET', '/reports/weekly/' + weekly['result']['report_id'])
        assert report['status'] == 'draft'
        async with factory() as db:
            actor = (await db.get(AIAutomationPolicy, row['id'])).author_id
            await jobs.enqueue(db, pid, actor, 'daily', 'synthetic-failure', {}, datetime(2026, 1, 1))
            await db.commit()
        original = jobs.execute
        async def failure(db, job):
            raise RuntimeError('synthetic external failure')
        monkeypatch.setattr(jobs, 'execute', failure)
        for attempt in range(1, 4):
            assert await jobs.dispatch(factory) == 1
            async with factory() as db:
                failed = await db.scalar(select(AutomationJob).where(AutomationJob.dedupe_key == 'synthetic-failure'))
                assert failed.attempts == attempt and failed.status == 'failed'
                assert failed.due_at > datetime.utcnow()
                failed.due_at = datetime(2026, 1, 1)
                await db.commit()
        assert await jobs.dispatch(factory) == 0
        monkeypatch.setattr(jobs, 'execute', original)
        async with factory() as db:
            await jobs.enqueue(db, pid, actor, 'daily', 'synthetic-crash', {}, datetime(2026, 1, 1))
            crash = await db.scalar(select(AutomationJob).where(AutomationJob.dedupe_key == 'synthetic-crash'))
            crash.status = 'running'; crash.started_at = datetime(2026, 1, 1)
            await db.commit()
        assert await jobs.dispatch(factory) == 0
        async with factory() as db:
            crash = await db.scalar(select(AutomationJob).where(AutomationJob.dedupe_key == 'synthetic-crash'))
            assert crash.status == 'blocked' and crash.failure_code == 'interrupted_requires_review'
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario, authenticated=True))


def test_arrival_generates_unapproved_draft_and_pause_blocks(monkeypatch, tmp_path):
    from app.ai.factory import AIServiceFactory
    from app.ai.base_provider import RecognitionElements
    calls = []
    class Synthetic:
        model = 'synthetic-model'
        def get_provider_name(self): return 'synthetic'
        async def recognize(self, path, metadata):
            calls.append(path)
            return RecognitionElements(process='合成填筑观察', ai_provider='synthetic', rationale='合成依据')
    monkeypatch.setattr(AIServiceFactory, 'get_active_provider', classmethod(lambda cls: Synthetic()))
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        initial = await photo()
        pid = initial['project_id']
        path = '/ai-automation/' + pid
        async def apply(payload):
            row = await request('manager', 'POST', path, json={'payload': payload, 'note': '合成触发策略'})
            for role, action in [('manager', 'submit'), ('pm', 'approve')]:
                row = await request(role, 'POST', f"/ai-automation/changes/{row['id']}/transition",
                    json={'expected_version': row['version'], 'action': action})
        await apply({'scheduler_enabled': True, 'arrival_enabled': True})
        await photo()
        assert await jobs.dispatch(factory) == 1
        state = await request('manager', 'GET', path)
        job = state['automation_jobs'][0]
        assert job['status'] == 'succeeded' and len(calls) == 1
        draft = await request('manager', 'GET', '/daily-logs/' + job['result']['daily_log_id'])
        assert draft['status'] == 'draft' and draft['quantity_done'] is None
        assert draft['work_task_id'] is None
        assert draft['ai_draft_snapshot']['automation_refs'][0]['id'] == state['active']['id']
        await photo()
        await apply({'scheduler_enabled': False})
        assert await jobs.dispatch(factory) == 1
        state = await request('manager', 'GET', path)
        assert state['automation_jobs'][0]['status'] == 'blocked'
        assert len(calls) == 1
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario, authenticated=True))


def test_scheduler_default_off_and_failures_visible(monkeypatch):
    from app.services import automation_scheduler as scheduler
    monkeypatch.setattr(scheduler.settings, 'AUTOMATION_DISPATCH_ENABLED', False)
    scheduler.start()
    assert scheduler._task is None
    assert scheduler.state()['enabled'] is False
    def broken_factory(): raise RuntimeError('synthetic connection unavailable')
    result = asyncio.run(scheduler.tick(broken_factory))
    assert result['error'] == 'scheduler_failed_review_required'
    assert scheduler.state()['last_run'] == result


def test_heartbeat_source_change_and_unresolved_pagination(monkeypatch, tmp_path):
    from app.models.image import SiteImage
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo()
        pid = image['project_id']
        path = '/ai-automation/' + pid
        row = await request('manager', 'POST', path, json={'payload': {'scheduler_enabled': True}, 'note': '合成保护'})
        for role, action in [('manager', 'submit'), ('pm', 'approve')]:
            row = await request(role, 'POST', f"/ai-automation/changes/{row['id']}/transition", json={'action': action, 'expected_version': row['version']})
        async with factory() as db:
            actor = (await db.get(SiteImage, image['id'])).uploaded_by
            await jobs.enqueue(db, pid, actor, 'daily', 'source-change', {'image_ids': [image['id']]}, datetime(2026, 1, 1))
            source = await db.get(SiteImage, image['id']); source.remark = '合成人工修改'
            await jobs.enqueue(db, pid, actor, 'daily', 'alive', {}, datetime(2026, 1, 1))
            alive = await db.scalar(select(AutomationJob).where(AutomationJob.dedupe_key == 'alive'))
            alive.status = 'running'; alive.attempts = 1; alive.started_at = datetime(2026, 1, 1)
            alive_id = str(alive.id); await db.commit()
        assert await jobs.heartbeat(factory, alive_id, 1)
        assert not await jobs.heartbeat(factory, alive_id, 2)
        assert await jobs.dispatch(factory) == 1
        async with factory() as db:
            alive = await db.get(AutomationJob, alive_id)
            assert alive.status == 'running'
            changed = await db.scalar(select(AutomationJob).where(AutomationJob.dedupe_key == 'source-change'))
            assert changed.failure_code == 'source_changed_requires_review'
            for index in range(101):
                await jobs.enqueue(db, pid, actor, 'daily', f'new-success-{index}', {}, datetime(2026, 1, 1))
            await db.flush()
            rows = (await db.scalars(select(AutomationJob).where(AutomationJob.dedupe_key.like('new-success-%')))).all()
            for item in rows: item.status = 'succeeded'; item.created_at = datetime(2099, 1, 1)
            await db.commit()
        state = await request('manager', 'GET', path)
        assert state['automation_unresolved_total'] == 1
        assert len(state['automation_jobs']) == 100
        unresolved = await request('manager', 'GET', path + '?job_unresolved=true')
        assert unresolved['automation_job_total'] == 1
        assert unresolved['automation_jobs'][0]['failure_code'] == 'source_changed_requires_review'
        page2 = await request('manager', 'GET', path + '?job_page=2')
        assert len(page2['automation_jobs']) == 3
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario, authenticated=True))


@pytest.mark.parametrize('kind', ['daily', 'arrival'])
def test_batch_limit_rechecked_before_calls_and_all_sources_preserved(monkeypatch, tmp_path, kind):
    from app.services.recognition_service import RecognitionService
    from app.services.daily_log_service import DailyLogService
    async def forbidden_call(*args, **kwargs):
        pytest.fail('Oversized jobs must not recognize or create a draft')
    monkeypatch.setattr(RecognitionService, 'recognize_single', forbidden_call)
    monkeypatch.setattr(DailyLogService, 'create_from_recognition', forbidden_call)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo()
        pid = image['project_id']
        path = '/ai-automation/' + pid
        row = await request('manager', 'POST', path,
            json={'payload': {'scheduler_enabled': True, 'arrival_enabled': True, 'batch_limit': 1},
                  'note': '合成批量上限'})
        for role, action in [('manager', 'submit'), ('pm', 'approve')]:
            row = await request(role, 'POST', f"/ai-automation/changes/{row['id']}/transition",
                json={'expected_version': row['version'], 'action': action})
        async with factory() as db:
            actor = (await db.get(AIAutomationPolicy, row['id'])).author_id
            source_ids = [image['id'], '00000000-0000-0000-0000-000000000001']
            # Queued policy allowed more; the newly approved limit must govern execution.
            await jobs.enqueue(db, pid, actor, kind, 'synthetic-oversized',
                {'image_ids': source_ids, 'policy': {'payload': {'batch_limit': 20}}}, datetime(2026, 1, 1))
            await db.commit()
        assert await jobs.dispatch(factory) == 1
        async with factory() as db:
            job = await db.scalar(select(AutomationJob).where(AutomationJob.dedupe_key == 'synthetic-oversized'))
            assert job.status == 'blocked'
            assert job.failure_code == 'approved_batch_limit_exceeded'
            assert job.payload['image_ids'] == source_ids
            assert job.result['source_count'] == 2 and job.result['approved_batch_limit'] == 1
            assert job.result['sources_preserved'] is True
        assert await jobs.dispatch(factory) == 0
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario, authenticated=True))
