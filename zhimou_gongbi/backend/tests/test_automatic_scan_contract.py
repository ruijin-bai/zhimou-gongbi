"""Automatic scans on independent databases; synthetic inputs are not accuracy labels."""
import asyncio
import json
from datetime import datetime, date, timedelta
from uuid import uuid4
import pytest
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import async_sessionmaker
from app.models import ActualEntry, DailyLog, UserRole
from app.models.p6 import P6Import
from app.models.scan_run import ScanPolicy, ScanRun, ScanTrigger, ScanEpisode
from app.models.warning import Warning, WarningEvent, WarningStatus, OutboxDelivery
from app.schemas.scan_run import ScanPolicyUpdate
from app.services.scan_run_service import ScanRunService, rule_version, policy_view, condition_state
from app.services.scan_scheduler import execute, dispatch_once
from app.core.exceptions import ConflictException, ForbiddenException, ValidationException
from tests.test_capture_contract import scenario
from tests.test_p6_risk_explanations import risk_world, OLD, CUTOFF, AS_OF


async def policy(db, project, user, owner=None):
    plan = P6Import(project_id=project.id, file_name='synthetic.xer', sha256='c'*64, imported_at=OLD)
    db.add(plan); await db.flush()
    await ScanRunService.update_policy(db, project.id, ScanPolicyUpdate(expected_version=0, enabled=True,
        import_id=plan.id, plan_valid_until=date(2027, 1, 1), owner_id=owner.id if owner else None), user)
    return plan


def test_default_off_60_second_merge_daily_local_boundary_and_replays():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, _):
            assert policy_view(None)['enabled'] is False
            assert await ScanRunService.event(db, project.id, 'off', 'actual_published') is None
            await policy(db, project, manager)
            before = datetime(2026, 10, 1, 23, 4, 59) # Lagos00:04:59
            assert await ScanRunService.daily(db, before) == 0
            after = before + timedelta(seconds=1)
            assert await ScanRunService.daily(db, after) == 1
            assert await ScanRunService.daily(db, after + timedelta(seconds=30)) == 0
            daily = await db.scalar(select(ScanRun).where(ScanRun.trigger_event_id.like('daily:%')))
            assert daily.as_of == date(2026, 10, 1)
            one = await ScanRunService.event(db, project.id, 'actual:one', 'actual_published', after)
            two = await ScanRunService.event(db, project.id, 'basis:two', 'plan_confirmed', after + timedelta(seconds=59))
            assert one.id == two.id and one.next_attempt_at == after + timedelta(seconds=60)
            assert (await ScanRunService.event(db, project.id, 'actual:one', 'actual_published', after + timedelta(days=1))).id == one.id
            three = await ScanRunService.event(db, project.id, 'actual:three', 'actual_published', after + timedelta(seconds=61))
            assert three.id != one.id
            ids = set((await db.execute(select(ScanTrigger.event_id).where(ScanTrigger.run_id == one.id))).scalars())
            assert ids == {'actual:one', 'basis:two'}
            assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 0
    asyncio.run(run())


async def frozen_run(db, project, *, state, owner=None, plan_version='same-plan', prior=None):
    item = {'p6_task_id': 'stable-subject', 'task_name': '合成作业', 'total_float_hours': {'violating': 4, 'normal': 12, 'unknown': None}[state]}
    row = ScanRun(project_id=project.id, rule_version=rule_version(), trigger_event_id=uuid4().hex,
        policy_snapshot={'owner_id': str(owner.id) if owner else None}, as_of=AS_OF, fact_cutoff=CUTOFF,
        plan_version=plan_version, next_attempt_at=CUTOFF, state='running', input_snapshot={'cutoff_mode': 'strict',
            'plan_version': plan_version, 'as_of': AS_OF.isoformat(), 'fact_cutoff': CUTOFF.isoformat(),
            'variance': {'items': [item]}, 'data_gaps': []})
    db.add(row); await db.flush(); row.result = await ScanRunService.apply(db, row); row.state = 'succeeded'
    await db.flush(); return row


def test_continued_episode_frozen_warning_single_outbox_unknown_never_recovers():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, _):
            first = await frozen_run(db, project, state='violating', owner=manager)
            assert first.result['evaluation_schema'] == 'scan-conditions-v1'
            assert first.result['conditions'] and all(row['subject_id']=='stable-subject' and row['state'] in ('normal','unknown','violating') for row in first.result['conditions'])
            warning = await db.scalar(select(Warning)); original = (warning.detail, warning.evidence_refs, warning.fact_cutoff, warning.plan_version, warning.version)
            second = await frozen_run(db, project, state='violating', owner=manager)
            assert first.result['conditions'] == second.result['conditions']
            assert second.result['created'] == 0 and second.result['continued'] == 1
            assert await db.scalar(select(func.count()).select_from(OutboxDelivery)) == 1
            assert (warning.detail, warning.evidence_refs, warning.fact_cutoff, warning.plan_version, warning.version) == original
            warning.status = WarningStatus.closed; await db.flush()
            await frozen_run(db, project, state='unknown', owner=manager)
            third = await frozen_run(db, project, state='violating', owner=manager)
            assert third.result['created'] == 0 and warning.status == WarningStatus.closed
            await frozen_run(db, project, state='normal', owner=manager)
            fourth = await frozen_run(db, project, state='violating', owner=manager)
            assert fourth.result['created'] == 1
            warnings = (await db.execute(select(Warning).order_by(Warning.round))).scalars().all()
            assert [w.round for w in warnings] == [1, 2] and warnings[0].status == WarningStatus.closed
            assert json.loads(warnings[1].evidence_refs)['prior_warning_id'] == str(warnings[0].id)
            assert await db.scalar(select(func.count()).select_from(OutboxDelivery)) == 2
            assert await db.scalar(select(func.count()).select_from(WarningEvent)) == 6
            assert await db.scalar(select(func.count()).select_from(DailyLog)) == 0
    asyncio.run(run())


def test_new_plan_version_links_old_episode_without_rewriting_and_missing_owner_queue():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, _):
            old = await frozen_run(db, project, state='violating')
            original = await db.scalar(select(Warning)); refs = original.evidence_refs
            new = await frozen_run(db, project, state='violating', plan_version='new-plan')
            assert len(old.result['owner_configuration_queue']) == len(new.result['owner_configuration_queue']) == 1
            current = await db.scalar(select(Warning).where(Warning.id != original.id))
            assert json.loads(current.evidence_refs)['prior_warning_id'] == str(original.id)
            assert original.evidence_refs == refs and await db.scalar(select(func.count()).select_from(OutboxDelivery)) == 0
    asyncio.run(run())


def test_normal_before_close_followed_by_violation_does_not_allow_spurious_new_round():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, _):
            await frozen_run(db, project, state='violating')
            await frozen_run(db, project, state='normal')
            await frozen_run(db, project, state='violating')
            warning = await db.scalar(select(Warning)); warning.status = WarningStatus.closed; await db.flush()
            result = await frozen_run(db, project, state='violating')
            assert result.result['created'] == 0 and await db.scalar(select(func.count()).select_from(Warning)) == 1
    asyncio.run(run())


def test_actual_approval_trigger_is_atomic_with_publication_and_replay():
    from app.schemas.capture_record import CaptureCreate, CaptureAction
    from app.services.capture_service import CaptureService
    from app.services.daily_log_service import DailyLogService
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, _):
            await policy(db, project, manager)
            capture = await CaptureService.create(db, CaptureCreate(project_id=project.id, client_record_id=uuid4().hex,
                occurrence_date=AS_OF, items=[{'kind': 'quantity_report', 'description': '合成无图填筑', 'quantity': '80', 'unit': 'm3', 'work_task_id': task.id}]), author)
            capture = await CaptureService.act(db, capture['id'], CaptureAction(expected_version=capture['version'], request_id=uuid4().hex,
                selected_item_ids=[capture['items'][0]['id']]), author)
            assert await db.scalar(select(func.count()).select_from(ScanRun)) == 0
            await DailyLogService.approve_daily_log(capture['items'][0]['daily_log_id'], str(manager.id), db)
            entry = await db.scalar(select(ActualEntry)); trigger = await db.scalar(select(ScanTrigger))
            assert trigger.event_id == 'actual:' + str(entry.id)
            assert trigger.kind == 'actual_published'
            # Whole publishing transaction rolls back together, including its queued event.
            await db.rollback()
            assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 0
            assert await db.scalar(select(func.count()).select_from(ScanTrigger)) == 0
    asyncio.run(run())


def test_actual_freeze_selected_old_batch_strict_cutoff_no_linear_warning_and_source_expiry():
    async def run(w):
        db = w['db']; w['project'].timezone = 'Africa/Lagos'
        await ScanRunService.update_policy(db, w['project'].id, ScanPolicyUpdate(expected_version=0, enabled=True,
            import_id=w['plan'].id, plan_valid_until=AS_OF, owner_id=w['reviewer'].id), w['reviewer'])
        known = datetime(2026, 10, 1, 20)
        one = await ScanRunService.event(db, w['project'].id, 'actual:one', 'actual_published', known - timedelta(seconds=60))
        await db.commit(); factory = async_sessionmaker(db.bind, expire_on_commit=False)
        assert await execute(one.id, factory, known)
        await db.refresh(one)
        assert one.state == 'succeeded', one.error_code
        assert one.input_snapshot['selected_import_id'] == str(w['plan'].id)
        assert one.input_snapshot['cutoff_mode'] == 'strict' and one.input_snapshot['trigger_ids'] == ['actual:one']
        warnings = (await db.execute(select(Warning))).scalars().all()
        assert any(w.rule_code == 'P6_FLOAT_EXHAUSTED' for w in warnings)
        assert all(w.rule_code != 'P6_PROGRESS_BEHIND' for w in warnings)
        assert one.input_snapshot['variance']['items'][0]['percent_gap'] is None
        before = [(w.id, w.evidence_refs) for w in warnings]
        late = known + timedelta(days=1)
        two = await ScanRunService.event(db, w['project'].id, 'next', 'plan_confirmed', late - timedelta(seconds=60))
        await db.commit(); await execute(two.id, factory, late); await db.refresh(two)
        assert two.state == 'succeeded' and two.result['created'] == 0 and two.result['data_gaps'] == ['plan_source_expired']
        assert [(w.id, w.evidence_refs) for w in (await db.execute(select(Warning))).scalars()] == before
    asyncio.run(risk_world(run, entries=[('30', AS_OF, OLD)]))


def test_three_attempt_backoff_restart_retains_input_and_admin_retry(monkeypatch):
    async def broken(db, run): raise RuntimeError('synthetic failure')
    monkeypatch.setattr(ScanRunService, 'freeze', broken)
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, _):
            await policy(db, project, manager)
            now = CUTOFF
            row = await ScanRunService.event(db, project.id, 'one', 'actual_published', now)
            await db.commit(); factory = async_sessionmaker(db.bind, expire_on_commit=False)
            for attempt, seconds in enumerate((60, 120, 240), 1):
                await db.refresh(row); due = row.next_attempt_at
                assert await execute(row.id, factory, due)
                await db.refresh(row); assert row.attempts == attempt
                assert row.next_attempt_at == due + timedelta(seconds=seconds)
            assert row.state == 'failed' and not await execute(row.id, factory, now + timedelta(days=1))
            with pytest.raises(ForbiddenException): await ScanRunService.retry(db, row.id, manager)
            manager.role = UserRole.admin; await db.flush()
            await ScanRunService.retry(db, row.id, manager)
            assert row.state == 'queued' and len(row.retry_audit) == 1 and row.fact_cutoff == now + timedelta(seconds=60)
            row.state = 'running'; row.attempts = 1; row.started_at = now - timedelta(minutes=5)
            db.add(ScanTrigger(project_id=project.id, rule_version=rule_version(), run_id=row.id, event_id='restart', kind='actual_published'))
            await db.commit()
            result = await dispatch_once(factory, now, limit=0)
            await db.refresh(row)
            assert result['recovered'] == 1 and row.state == 'queued' and row.attempts == 1
    asyncio.run(run())


def test_permission_scope_cas_and_timezone_failure_does_not_block_manual_publication():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, foreign):
            with pytest.raises(ForbiddenException):
                await ScanRunService.update_policy(db, project.id, ScanPolicyUpdate(expected_version=0, enabled=False), author)
            with pytest.raises(ForbiddenException):
                await ScanRunService.update_policy(db, foreign.project_id, ScanPolicyUpdate(expected_version=0, enabled=False), manager)
            await policy(db, project, manager)
            with pytest.raises(ConflictException):
                await ScanRunService.update_policy(db, project.id, ScanPolicyUpdate(expected_version=0, enabled=False), manager)
            project.timezone = None; await db.flush()
            row = await ScanRunService.event(db, project.id, 'still-publish', 'actual_published')
            assert row.as_of is None
            with pytest.raises(ValidationException): await ScanRunService.freeze(db, row)
            assert condition_state('P6_TASK_OVERDUE', {'actual_percent': None, 'planned_finish': '2026-09-01'}, AS_OF) == 'unknown'
            assert condition_state('P6_PROGRESS_BEHIND', {'percent_gap': -14, 'comparison_as_of': '2026-09-30'}, AS_OF) == 'unknown'
            assert condition_state('P6_PROGRESS_BEHIND', {'percent_gap': -14, 'comparison_as_of': AS_OF.isoformat()}, AS_OF) == 'violating'
    asyncio.run(run())


def test_scan_opening_replaces_overlap_and_missing_opening_is_unknown_not_zero():
    from app.services.scan_run_service import apply_quantity_basis
    item = {'mappings': [{'work_task_id': 'stable', 'target_quantity': '100', 'unit': 'm3', 'allocation_ratio': 1}],
        'entry_ids': ['old', 'post', 'synthetic'], 'actual_percent': 5, 'percent_gap': -95}
    variance = {'items': [item]}
    opening = {'basis': 'opening_plus_net_actual', 'opening_ids': ['opening'],
        'quantity_totals': [{'work_task_id': 'stable', 'metric_code': 'quantity', 'unit': 'm3', 'cumulative_quantity': '100'}],
        'overlap_entries': [{'id': 'old'}], 'excluded_demo_synthetic_ids': ['synthetic']}
    apply_quantity_basis(variance, opening)
    assert item['actual_percent'] == 100 and item['entry_ids'] == ['post'] and item['percent_gap'] is None
    assert item['opening_ids'] == ['opening'] and item['fact_presence_known'] is True
    opening['quantity_totals'][0]['cumulative_quantity'] = None
    apply_quantity_basis(variance, opening)
    assert item['actual_percent'] is None and item['actual_quantity'] is None and item['fact_presence_known'] is False
