import asyncio
import uuid
from datetime import date, timedelta
from decimal import Decimal
import pytest
from tests.test_capture_contract import scenario
from app.models import WorkTask
from app.schemas.progress_basis import ProgressBasisInput
from app.services.progress_basis_service import ProgressBasisService
from app.services.progress_metrics_service import ProgressMetricsService
from app.services.fact_ledger_service import FactLedgerService
from app.core.exceptions import ConflictException, ForbiddenException, ValidationException


def data_for(t1, t2, **extra):
    return ProgressBasisInput(request_id=uuid.uuid4().hex, scope_key='project', scope_name='Isolated confirmed scope', scope_kind='project',
        effective_from='2026-10-01', data_date='2026-10-04', baseline_ref='PB1', weight_method='manual_work_points', source_ref='isolated approved plan',
        tasks=[{'work_task_id': t1.id, 'unit': 'm3', 'target_quantity': '100', 'weight': '60', 'source_ref': 'PB1/T1',
                'plan_points': [{'point_date': '2026-10-04', 'cumulative_planned_quantity': '90', 'source_ref': 'PB1/T1/Oct04'}]},
               {'work_task_id': t2.id, 'unit': 'm', 'target_quantity': '50', 'weight': '40', 'source_ref': 'PB1/T2',
                'plan_points': [{'point_date': '2026-10-04', 'cumulative_planned_quantity': '30', 'source_ref': 'PB1/T2/Oct04'}]}], **extra)


async def second(db, project, task):
    t2 = WorkTask(project_id=project.id, workpoint_id=task.workpoint_id, process_code='DRAIN', unit='m', unit_price=20, currency='USD')
    db.add(t2); await db.flush(); return t2


async def release(db, task, manager, quantity, day=date(2026, 10, 1)):
    return await FactLedgerService.release_actual_entry(db, work_task_id=str(task.id), quantity=quantity,
        occurrence_date=day, released_by=str(manager.id), source_kind='real_capture')


def test_exact_physical_64_plan_78_gap_minus_14_and_later_date_not_interpolated():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, t1, wrong):
            t2 = await second(db, project, t1)
            await release(db, t1, manager, 80); await release(db, t2, manager, 20, date(2026, 10, 3))
            basis = await ProgressBasisService.create(db, project_id=str(project.id), data=data_for(t1, t2), actor_id=str(manager.id))
            result = await ProgressMetricsService.compute(db, project_id=str(project.id), as_of=date(2026, 10, 4))
            assert Decimal(result['actual_percent']) == 64 and Decimal(result['planned_percent']) == 78 and Decimal(result['gap_pp']) == -14
            assert Decimal(result['coverage_percent']) == 100 and result['basis']['id'] == basis['id']
            await release(db, t1, manager, 10, date(2026, 10, 5))
            latest = await ProgressMetricsService.compute(db, project_id=str(project.id), as_of=date(2026, 10, 5))
            assert Decimal(latest['actual_percent']) == 70 and latest['comparison_as_of'] == '2026-10-04'
            assert Decimal(latest['comparison_actual_percent']) == 64 and Decimal(latest['gap_pp']) == -14
            assert latest['comparison_basis'] == 'latest_complete_confirmed_plan_date_with_same_date_actuals'
            t1.unit_price = 10000; t2.unit_price = 1; await db.flush()
            unchanged = await ProgressMetricsService.compute(db, project_id=str(project.id), as_of=date(2026, 10, 4))
            assert Decimal(unchanged['actual_percent']) == 64  # physical weights never price weights
    asyncio.run(run())


def test_unknown_quantity_known_zero_negative_and_over_target_remain_distinct():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, t1, wrong):
            t2 = await second(db, project, t1); await release(db, t1, manager, 80)
            await ProgressBasisService.create(db, project_id=str(project.id), data=data_for(t1, t2), actor_id=str(manager.id))
            result = await ProgressMetricsService.compute(db, project_id=str(project.id), as_of=date(2026, 10, 4))
            assert result['actual_percent'] is None and result['gap_pp'] is None
            assert Decimal(result['known_subscope_percent']) == 80 and Decimal(result['coverage_percent']) == 60
            entry = await release(db, t2, manager, 0)
            result = await ProgressMetricsService.compute(db, project_id=str(project.id), as_of=date(2026, 10, 4))
            assert Decimal(result['actual_percent']) == 48 and Decimal(result['coverage_percent']) == 100
            await release(db, t1, manager, 40, date(2026, 10, 2))
            result = await ProgressMetricsService.compute(db, project_id=str(project.id), as_of=date(2026, 10, 4))
            row = next(r for r in result['tasks'] if r['work_task_id'] == str(t1.id))
            assert Decimal(row['raw_percent']) == 120 and row['anomalies'] == [{'code': 'above_target', 'excess_quantity': '20.000'}]
            assert Decimal(result['actual_percent']) == 60
            await FactLedgerService.correct_actual_entry(db, entry_id=str(entry.id), corrected_by=str(manager.id), reason='isolated negative correction', new_quantity=-1, propagate_reports=False)
            result = await ProgressMetricsService.compute(db, project_id=str(project.id), as_of=date(2026, 10, 4))
            assert result['actual_percent'] is None and any('negative_net_quantity' in g for g in result['data_gaps'])
    asyncio.run(run())


def test_basis_revision_idempotency_cutoff_and_monotonic_units_foreign_scope():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, t1, wrong):
            t2 = await second(db, project, t1); data = data_for(t1, t2)
            first = await ProgressBasisService.create(db, project_id=str(project.id), data=data, actor_id=str(manager.id))
            assert (await ProgressBasisService.create(db, project_id=str(project.id), data=data, actor_id=str(manager.id)))['id'] == first['id']
            changed = data.model_copy(deep=True); changed.source_ref = 'changed source'
            with pytest.raises(ConflictException):
                await ProgressBasisService.create(db, project_id=str(project.id), data=changed, actor_id=str(manager.id))
            for case in ('foreign', 'unit', 'decreasing', 'over_target'):
                revised = data.model_copy(deep=True); revised.request_id = uuid.uuid4().hex; revised.supersedes_id = uuid.UUID(first['id'])
                if case == 'foreign': revised.tasks[0].work_task_id = wrong.id
                if case == 'unit': revised.tasks[0].unit = 't'
                if case == 'over_target': revised.tasks[0].plan_points[0].cumulative_planned_quantity = Decimal(101)
                if case == 'decreasing':
                    from app.schemas.progress_basis import PlanPointInput
                    revised.tasks[0].plan_points.append(PlanPointInput(point_date='2026-10-05', cumulative_planned_quantity=89, source_ref='bad point'))
                with pytest.raises((ValidationException, ForbiddenException)):
                    await ProgressBasisService.create(db, project_id=str(project.id), data=revised, actor_id=str(manager.id))
            revised = data.model_copy(deep=True); revised.request_id = uuid.uuid4().hex; revised.supersedes_id = uuid.UUID(first['id']); revised.effective_from = date(2026, 10, 6)
            for item in revised.tasks: item.plan_points[0].point_date = date(2026, 10, 6)
            old = await ProgressBasisService.active(db, project_id=str(project.id), scope_key='project', as_of=date(2026, 10, 4))
            cutoff = old.confirmed_at
            new = await ProgressBasisService.create(db, project_id=str(project.id), data=revised, actor_id=str(manager.id))
            assert (await ProgressBasisService.active(db, project_id=str(project.id), scope_key='project', as_of=date(2026, 10, 4))).id == old.id
            assert str((await ProgressBasisService.active(db, project_id=str(project.id), scope_key='project', as_of=date(2026, 10, 6))).id) == new['id']
            assert (await ProgressBasisService.active(db, project_id=str(project.id), scope_key='project', as_of=date(2026, 10, 6), fact_cutoff=cutoff)).id == old.id
    asyncio.run(run())


def test_missing_weights_unweighted_task_no_curve_and_late_known_facts():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, t1, wrong):
            t2 = await second(db, project, t1); t1.target_quantity = 100
            initial = await ProgressMetricsService.compute(db, project_id=str(project.id), as_of=date(2026, 10, 4))
            assert initial['actual_percent'] is None and initial['value_report_blocked'] is False and initial['level'] == 'L0'
            first_entry = await release(db, t1, manager, 80)
            await release(db, t2, manager, 20, date(2026, 10, 3))
            data = data_for(t1, t2)
            for item in data.tasks: item.plan_points = []
            created = await ProgressBasisService.create(db, project_id=str(project.id), data=data, actor_id=str(manager.id))
            result = await ProgressMetricsService.compute(db, project_id=str(project.id), as_of=date(2026, 10, 4))
            assert Decimal(result['actual_percent']) == 64 and result['planned_percent'] is None and result['gap_pp'] is None
            assert 'authoritative_common_plan_point_missing' in result['data_gaps']
            db.add(WorkTask(project_id=project.id, workpoint_id=t1.workpoint_id, process_code='NEW', unit='m3')); await db.flush()
            expanded = await ProgressMetricsService.compute(db, project_id=str(project.id), as_of=date(2026, 10, 4))
            assert expanded['actual_percent'] is None and 'project_scope_has_unweighted_tasks' in expanded['data_gaps']
            before_release = first_entry.released_at - timedelta(microseconds=1)
            historic = await ProgressMetricsService.compute(db, project_id=str(project.id), as_of=date(2026, 10, 4), fact_cutoff=before_release)
            assert historic['basis'] is None and all(r['quantity'] is None for r in historic['tasks'])
    asyncio.run(run())


def test_physical_actual_includes_opening_but_never_included_historical_entries(monkeypatch):
    from app.config import settings
    from tests.test_value_workbook_parser import workbook
    from tests.test_historical_opening_contract import stage_input
    from app.services.value_workbook_parser import ValueWorkbookParser
    from app.services.historical_value_service import HistoricalValueService
    from app.schemas.historical_value import HistoryActivateInput
    monkeypatch.setattr(settings, 'HISTORICAL_IMPORT_APPLY_ENABLED', True)
    async def run():
        async with scenario() as (db, project, author, manager, viewer, t1, wrong):
            t2 = await second(db, project, t1)
            preview = ValueWorkbookParser.preview(workbook(weekly_qty=0))
            batch = await HistoricalValueService.stage(db, project_id=str(project.id), data=stage_input(preview, t1), preview=preview, actor_id=str(manager.id))
            await HistoricalValueService.activate(db, batch_id=batch['id'], data=HistoryActivateInput(), actor_id=str(manager.id))
            await release(db, t1, manager, 500, date(2026, 7, 9))
            await release(db, t1, manager, 10, date(2026, 7, 11)); await release(db, t2, manager, 20, date(2026, 7, 11))
            data = data_for(t1, t2); data.effective_from = date(2026, 7, 1); data.data_date = date(2026, 7, 11)
            data.tasks[0].target_quantity = Decimal(200)
            for item in data.tasks: item.plan_points[0].point_date = date(2026, 7, 11)
            data.tasks[0].plan_points[0].cumulative_planned_quantity = Decimal(150)
            await ProgressBasisService.create(db, project_id=str(project.id), data=data, actor_id=str(manager.id))
            result = await ProgressMetricsService.compute(db, project_id=str(project.id), as_of=date(2026, 7, 11))
            row1 = next(r for r in result['tasks'] if r['work_task_id'] == str(t1.id))
            row2 = next(r for r in result['tasks'] if r['work_task_id'] == str(t2.id))
            assert Decimal(row1['quantity']) == 110 and row2['quantity'] is None  # unknown T2 opening is not implicitly zero
            assert result['actual_percent'] is None and Decimal(result['known_subscope_percent']) == 55
            assert Decimal(result['coverage_percent']) == 60 and Decimal(result['planned_percent']) == 69
    asyncio.run(run())
