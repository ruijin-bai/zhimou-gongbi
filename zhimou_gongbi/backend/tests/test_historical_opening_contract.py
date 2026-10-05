"""Staging preserves source period facts and creates no historical diaries/approvals."""
import asyncio
import uuid
from decimal import Decimal
from sqlalchemy import select, func
import pytest
from tests.test_capture_contract import scenario
from tests.test_value_workbook_parser import workbook
from app.models import DailyLog, ActualEntry
from app.models.historical_value import HistoricalImportBatch, HistoricalPeriodValue
from app.schemas.historical_value import HistoryStageInput
from app.services.value_workbook_parser import ValueWorkbookParser
from app.services.historical_value_service import HistoricalValueService, opening_years
from app.core.exceptions import ConflictException, ForbiddenException, ValidationException
from app.schemas.historical_value import HistoryActivateInput
from app.services.opening_statistics_service import OpeningStatisticsService
from app.services.fact_ledger_service import FactLedgerService
from app.models.fact_ledger import SourceKind
from app.models.historical_value import OpeningBalance, OpeningTaskQuantity
from app.config import settings
from datetime import date, timedelta


def stage_input(preview, task=None, *, resolution="pending", **extra):
    return HistoryStageInput(request_id=uuid.uuid4().hex, source_sha256=preview["source_sha256"], scopes=[{
        "sheet": "LOT-A", "scope_key": "LOT-A", "currency": "USD",
        "task_links": [{"source_key": "LOT-A:5", "work_task_id": task.id}] if task else [],
        "mismatch_resolution": resolution, "resolution_note": "isolated cumulative preference; original weekly values retained" if resolution != "pending" else None}], **extra)


def test_stage_original_source_once_without_diaries_or_amount_to_quantity_inference():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            preview = ValueWorkbookParser.preview(workbook())
            request = stage_input(preview, task)
            first = await HistoricalValueService.stage(db, project_id=str(project.id), data=request, preview=preview, actor_id=str(manager.id))
            same = await HistoricalValueService.stage(db, project_id=str(project.id), data=request, preview=preview, actor_id=str(manager.id))
            again = await HistoricalValueService.stage(db, project_id=str(project.id), data=stage_input(preview, task), preview=preview, actor_id=str(manager.id))
            assert first["id"] == same["id"] == again["id"] and first["state"] == "staged"
            assert first["reconciliation"]["activation_blockers"] == []
            assert await db.scalar(select(func.count()).select_from(HistoricalImportBatch)) == 1
            assert await db.scalar(select(func.count()).select_from(DailyLog)) == 0
            assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 0
            values = (await db.execute(select(HistoricalPeriodValue))).scalars().all()
            assert len([v for v in values if v.kind == "value_summary"]) == 9
            assert all(v.amount is None for v in values if v.kind == "task_quantity")
            assert all(v.quantity is None for v in values if v.kind == "value_summary")
            assert {v.granularity for v in values} == {"year", "month", "week"}
            changed = request.model_copy(deep=True); changed.scopes[0].currency = 'NGN'
            with pytest.raises(ConflictException):
                await HistoricalValueService.stage(db, project_id=str(project.id), data=changed, preview=preview, actor_id=str(manager.id))
    asyncio.run(run())


def test_source_conflict_kept_pending_or_explicitly_resolved_without_rewriting_periods():
    preview = ValueWorkbookParser.preview(workbook(mismatch=True))
    sheet = preview['sheets'][0]
    allocations, complete = opening_years(sheet)
    assert allocations == {'2025': '800.00', '2026': '1400.00'} and not complete
    allocations, complete = opening_years(sheet, prefer_cumulative=True)
    assert allocations == {'2025': '800.00', '2026': '400.00'} and complete
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            pending = await HistoricalValueService.stage(db, project_id=str(project.id), data=stage_input(preview), preview=preview, actor_id=str(manager.id))
            assert pending['reconciliation']['activation_blockers']
            resolved = await HistoricalValueService.stage(db, project_id=str(project.id), data=stage_input(preview, resolution='use_source_cumulative'), preview=preview, actor_id=str(manager.id))
            assert resolved['reconciliation']['activation_blockers'] == []
            original = (await db.execute(select(HistoricalPeriodValue).where(HistoricalPeriodValue.batch_id == resolved['id'], HistoricalPeriodValue.kind == 'value_summary').order_by(HistoricalPeriodValue.period_end.desc()))).scalars().first()
            assert original.amount == 1100  # original contradictory week is still present
    asyncio.run(run())


def test_foreign_or_incompatible_task_and_tampered_source_rejected_atomically():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            preview = ValueWorkbookParser.preview(workbook())
            with pytest.raises(ForbiddenException):
                await HistoricalValueService.stage(db, project_id=str(project.id), data=stage_input(preview, wrong), preview=preview, actor_id=str(manager.id))
            task.unit = 't'
            with pytest.raises(ValidationException, match='单位'):
                await HistoricalValueService.stage(db, project_id=str(project.id), data=stage_input(preview, task), preview=preview, actor_id=str(manager.id))
            data = stage_input(preview); data.source_sha256 = '0' * 64
            with pytest.raises(ConflictException, match='摘要'):
                await HistoricalValueService.stage(db, project_id=str(project.id), data=data, preview=preview, actor_id=str(manager.id))
            assert await db.scalar(select(func.count()).select_from(HistoricalImportBatch)) == 0
    asyncio.run(run())


def test_opening_100_plus_10_is_110_and_annual_200_plus_100_is_300(monkeypatch):
    monkeypatch.setattr(settings, 'HISTORICAL_IMPORT_APPLY_ENABLED', True)
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            preview = ValueWorkbookParser.preview(workbook(weekly_qty=0))
            batch = await HistoricalValueService.stage(db, project_id=str(project.id), data=stage_input(preview, task), preview=preview, actor_id=str(manager.id))
            active = await HistoricalValueService.activate(db, batch_id=batch['id'], data=HistoryActivateInput(), actor_id=str(manager.id))
            assert active['state'] == 'activated'
            assert (await HistoricalValueService.activate(db, batch_id=batch['id'], data=HistoryActivateInput(), actor_id=str(manager.id)))['id'] == active['id']
            assert await db.scalar(select(func.count()).select_from(OpeningBalance)) == 1
            assert await db.scalar(select(func.count()).select_from(OpeningTaskQuantity)) == 1
            late = await FactLedgerService.release_actual_entry(db, work_task_id=str(task.id), quantity=500, occurrence_date=date(2026, 7, 9),
                released_by=str(manager.id), unit_price=10, currency='USD', source_kind=SourceKind.real_capture)
            new = await FactLedgerService.release_actual_entry(db, work_task_id=str(task.id), quantity=10, occurrence_date=date(2026, 7, 11),
                released_by=str(manager.id), unit_price=10, currency='USD', source_kind=SourceKind.real_capture)
            stats = await OpeningStatisticsService.snapshot(db, project_id=str(project.id), as_of=date(2026, 7, 11))
            assert stats['cumulative']['amounts'][0]['amount'] == '1100.00'
            assert stats['annual']['amounts'][0]['amount'] == '300.00'
            assert Decimal(stats['quantity_totals'][0]['cumulative_quantity']) == Decimal('110')
            assert stats['overlap_entries'][0]['id'] == str(late.id) and stats['history_included_twice'] is False
            await FactLedgerService.correct_actual_entry(db, entry_id=str(new.id), corrected_by=str(manager.id), reason='isolated net correction', new_quantity=8, propagate_reports=False)
            corrected = await OpeningStatisticsService.snapshot(db, project_id=str(project.id), as_of=date(2026, 7, 11))
            assert corrected['cumulative']['amounts'][0]['amount'] == '1080.00'
            assert corrected['annual']['amounts'][0]['amount'] == '280.00'
            assert Decimal(corrected['quantity_totals'][0]['cumulative_quantity']) == Decimal('108')
            assert await db.scalar(select(func.count()).select_from(DailyLog)) == 0
    asyncio.run(run())


def test_activation_off_by_default_and_duplicate_scope_requires_explicit_replacement(monkeypatch):
    monkeypatch.setattr(settings, 'HISTORICAL_IMPORT_APPLY_ENABLED', False)
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            preview = ValueWorkbookParser.preview(workbook(weekly_qty=0))
            data = stage_input(preview, task)
            batch = await HistoricalValueService.stage(db, project_id=str(project.id), data=data, preview=preview, actor_id=str(manager.id))
            with pytest.raises(ForbiddenException, match='开关'):
                await HistoricalValueService.activate(db, batch_id=batch['id'], data=HistoryActivateInput(), actor_id=str(manager.id))
            monkeypatch.setattr(settings, 'HISTORICAL_IMPORT_APPLY_ENABLED', True)
            await HistoricalValueService.activate(db, batch_id=batch['id'], data=HistoryActivateInput(), actor_id=str(manager.id))
            original = (await db.execute(select(OpeningBalance))).scalars().one()
            original_cutoff = original.activated_at
            change = data.model_copy(deep=True); change.request_id = uuid.uuid4().hex; change.scopes[0].resolution_note = 'explicit new mapping version'
            revised = await HistoricalValueService.stage(db, project_id=str(project.id), data=change, preview=preview, actor_id=str(manager.id))
            with pytest.raises(ConflictException, match='替代'):
                await HistoricalValueService.activate(db, batch_id=revised['id'], data=HistoryActivateInput(), actor_id=str(manager.id))
            await HistoricalValueService.activate(db, batch_id=revised['id'], data=HistoryActivateInput(supersedes_opening_ids=[original.id]), actor_id=str(manager.id))
            assert len(await HistoricalValueService.active_openings(db, str(project.id))) == 1
            historical = await HistoricalValueService.active_openings(db, str(project.id), fact_cutoff=original_cutoff)
            assert len(historical) == 1 and historical[0].id == original.id
            assert original.superseded_at is not None
    asyncio.run(run())


def test_month_or_cross_month_week_not_apportioned_and_unknown_task_opening_not_zero(monkeypatch):
    monkeypatch.setattr(settings, 'HISTORICAL_IMPORT_APPLY_ENABLED', True)
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            preview = ValueWorkbookParser.preview(workbook(weekly_qty=0))
            batch = await HistoricalValueService.stage(db, project_id=str(project.id), data=stage_input(preview), preview=preview, actor_id=str(manager.id))
            await HistoricalValueService.activate(db, batch_id=batch['id'], data=HistoryActivateInput(), actor_id=str(manager.id))
            opens = await HistoricalValueService.active_openings(db, str(project.id))
            week_in_month = await OpeningStatisticsService.history_period(db, openings=opens, start_date=date(2026, 6, 8), end_date=date(2026, 6, 14))
            assert week_in_month['amounts'][0]['amount'] is None and week_in_month['overlapping_periods'][0]['granularity'] == 'month'
            cut_week = await OpeningStatisticsService.history_period(db, openings=opens, start_date=date(2026, 7, 1), end_date=date(2026, 7, 5))
            assert cut_week['amounts'][0]['amount'] is None and cut_week['overlapping_periods']
            await FactLedgerService.release_actual_entry(db, work_task_id=str(task.id), quantity=10, occurrence_date=date(2026, 7, 11),
                released_by=str(manager.id), unit_price=10, currency='USD', source_kind=SourceKind.real_capture)
            stats = await OpeningStatisticsService.snapshot(db, project_id=str(project.id), as_of=date(2026, 7, 11))
            assert stats['cumulative']['amounts'][0]['amount'] == '1100.00'  # value remains usable without task mappings
            assert Decimal(stats['quantity_totals'][0]['net_increment']) == Decimal('10') and stats['quantity_totals'][0]['cumulative_quantity'] is None
    asyncio.run(run())


def test_annual_rounding_allocations_equal_opening_and_preserve_prior_year_cents():
    sheet = {'opening_preview': {'raw_amount': '2.005', 'cutoff_date': '2026-01-31'}, 'periods': [
        {'period_start': '2025-01-01', 'period_end': '2025-12-31', 'raw_amount': '1.005'},
        {'period_start': '2026-01-01', 'period_end': '2026-01-31', 'raw_amount': '1'}]}
    allocations, complete = opening_years(sheet)
    assert complete and allocations == {'2025': '1.01', '2026': '1.00'}
    assert sum(map(Decimal, allocations.values())) == Decimal('2.01')


def test_opening_protects_task_unit_and_unknown_history_amount_keeps_partial(monkeypatch):
    monkeypatch.setattr(settings, 'HISTORICAL_IMPORT_APPLY_ENABLED', True)
    async def run():
        from app.schemas.fact_ledger import WorkTaskUpdate
        from app.services.task_configuration_service import TaskConfigurationService
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            preview = ValueWorkbookParser.preview(workbook(weekly_qty=0))
            batch = await HistoricalValueService.stage(db, project_id=str(project.id), data=stage_input(preview, task), preview=preview, actor_id=str(manager.id))
            await HistoricalValueService.activate(db, batch_id=batch['id'], data=HistoryActivateInput(), actor_id=str(manager.id))
            task.unit_price = None; task.currency = None; await db.flush()
            with pytest.raises(ConflictException, match='单位'):
                await TaskConfigurationService.update_task(db, task_id=str(task.id), data=WorkTaskUpdate(unit='t', reason='isolated wrong dimension'), actor_id=str(manager.id))
            openings = await HistoricalValueService.active_openings(db, str(project.id))
            row = (await db.execute(select(HistoricalPeriodValue).where(HistoricalPeriodValue.kind == 'value_summary',
                HistoricalPeriodValue.period_start == date(2026, 1, 1)))).scalar_one()
            row.amount = None; await db.flush()
            result = await OpeningStatisticsService.history_period(db, openings=openings, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31))
            assert result['state'] == 'partial' and result['amounts'][0]['amount'] is None
            assert result['data_gaps'][0]['code'] == 'historical_amount_unknown'
    asyncio.run(run())


def test_history_write_and_raw_batch_endpoints_deny_viewer():
    from fastapi.testclient import TestClient
    from types import SimpleNamespace
    from app.main import app
    from app.dependencies import get_current_user
    from app.models import UserRole
    user = SimpleNamespace(id=uuid.uuid4(), role=UserRole.viewer, is_active=True)
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        with TestClient(app) as client:
            key = str(uuid.uuid4()); base = '/api/v1/historical-values'
            assert client.post(base + '/batches', data={'project_id': key, 'mapping': '{}'}, files={'file': ('a.xlsx', workbook())}).status_code == 403
            assert client.post(base + f'/batches/{key}/activate', json={}).status_code == 403
            assert client.get(base + '/batches', params={'project_id': key}).status_code == 403
            assert client.get(base + f'/batches/{key}').status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)
