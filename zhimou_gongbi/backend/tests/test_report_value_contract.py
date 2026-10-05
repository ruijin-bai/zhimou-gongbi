"""Value facts are tested against isolated history and net ledger, without daily reconstruction."""
import asyncio
import uuid
from datetime import date, datetime

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.core.time_utils import utcnow_naive
from app.models import DailyLog
from app.models.fact_ledger import ActualEntry, SourceKind
from app.schemas.historical_value import HistoryActivateInput
from app.services.fact_ledger_service import FactLedgerService
from app.services.historical_value_service import HistoricalValueService
from app.services.report_ledger_service import content_digest
from app.services.report_service import ReportService
from app.services.report_source_service import ReportSourceService
from app.services.report_value_service import ReportValueService, combine
from app.services.value_workbook_parser import ValueWorkbookParser
from tests.test_capture_contract import scenario
from tests.test_historical_opening_contract import stage_input
from tests.test_value_workbook_parser import workbook


def test_combining_history_and_missing_price_keeps_known_subtotal_without_complete_total():
    result = combine({"amounts": [{"currency": "USD", "amount": "200.00"}]},
        {"amounts": [], "entries_without_price": 1})
    assert result == [{"currency": "USD", "amount": None, "known_subtotal": "200.00", "missing_amount_records": 1}]


def test_opening_current_year_net_and_history_are_not_double_counted(monkeypatch):
    monkeypatch.setattr(settings, "HISTORICAL_IMPORT_APPLY_ENABLED", True)
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, other):
            preview = ValueWorkbookParser.preview(workbook(weekly_qty=0))
            batch = await HistoricalValueService.stage(db, project_id=str(project.id),
                data=stage_input(preview, task), preview=preview, actor_id=str(manager.id))
            await HistoricalValueService.activate(db, batch_id=batch["id"], data=HistoryActivateInput(), actor_id=str(manager.id))
            for quantity, day, source in ((10, date(2026, 7, 11), SourceKind.real_capture),
                    (50, date(2026, 7, 9), SourceKind.real_capture), (999, date(2026, 7, 12), SourceKind.synthetic)):
                await FactLedgerService.release_actual_entry(db, work_task_id=str(task.id), quantity=quantity,
                    occurrence_date=day, released_by=str(manager.id), unit_price=10, currency="USD", source_kind=source)
            report = await ReportValueService.capture(db, project_id=str(project.id), start_date=date(2026, 7, 1),
                as_of=date(2026, 7, 12), fact_cutoff=utcnow_naive())
            assert report["period"]["amounts"][0]["amount"] == "100.00"
            assert report["cumulative"]["amounts"][0]["amount"] == "1100.00"
            assert report["annual"]["amounts"][0]["amount"] == "300.00"
            assert len(report["period"]["historical"]["record_ids"]) == 2
            assert len(report["overlap_entry_ids"]) == len(report["excluded_demo_synthetic_ids"]) == 1
            assert report["cost"] is report["payment"] is report["client_certification"] is None
            assert report["value_progress_percent"] is None
            snapshot = dict(report); expected = snapshot.pop("content_sha256")
            assert expected == content_digest(snapshot)
            assert await db.scalar(select(func.count()).select_from(DailyLog)) == 0
            generated = await ReportService.generate_monthly_report("2026-07", None, db, project_id=str(project.id),
                as_of=date(2026, 7, 12), fact_cutoff=utcnow_naive())
            frozen = generated["ledger_snapshot"]["value_report"]
            assert frozen["period"]["amounts"][0]["amount"] == "100.00"
            assert frozen["cumulative"]["amounts"][0]["amount"] == "1100.00"
            assert frozen["annual"]["amounts"][0]["amount"] == "300.00"
            kinds = {row["source_kind"] for row in generated["ledger_snapshot"]["records"]}
            assert {"opening_balance", "opening_quantity", "historical_period", "historical_batch"} <= kinds
            assert (await ReportSourceService.verify_integrity(db, report_kind="monthly", report_id=generated["id"]))["verdict"] == "intact"
            assert (await ReportService.submit_monthly_report(generated["id"], db))["status"] == "submitted"
    asyncio.run(run())


def test_month_only_history_cannot_become_week_and_cross_week_is_not_apportioned(monkeypatch):
    monkeypatch.setattr(settings, "HISTORICAL_IMPORT_APPLY_ENABLED", True)
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, other):
            preview = ValueWorkbookParser.preview(workbook(weekly_qty=0))
            batch = await HistoricalValueService.stage(db, project_id=str(project.id), data=stage_input(preview),
                preview=preview, actor_id=str(manager.id))
            await HistoricalValueService.activate(db, batch_id=batch["id"], data=HistoryActivateInput(), actor_id=str(manager.id))
            for start, end, granularity in ((date(2026, 6, 8), date(2026, 6, 14), "month"),
                    (date(2026, 7, 1), date(2026, 7, 5), "week")):
                report = await ReportValueService.capture(db, project_id=str(project.id), start_date=start,
                    as_of=end, fact_cutoff=utcnow_naive())
                assert report["period"]["state"] == "partial"
                assert report["period"]["amounts"][0]["amount"] is None
                assert report["period"]["historical"]["overlapping_periods"][0]["granularity"] == granularity
            month = await ReportValueService.capture(db, project_id=str(project.id), start_date=date(2026, 6, 1),
                as_of=date(2026, 6, 30), fact_cutoff=utcnow_naive())
            assert month["period"]["amounts"][0]["amount"] == "200.00"
            assert month["cumulative"]["amounts"][0]["amount"] == "1000.00"
            assert month["annual"]["amounts"][0]["amount"] == "200.00"
    asyncio.run(run())


def test_value_only_opening_does_not_invent_workpoint_allocation(monkeypatch):
    monkeypatch.setattr(settings, "HISTORICAL_IMPORT_APPLY_ENABLED", True)
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, other):
            preview = ValueWorkbookParser.preview(workbook(weekly_qty=0))
            batch = await HistoricalValueService.stage(db, project_id=str(project.id), data=stage_input(preview),
                preview=preview, actor_id=str(manager.id))
            await HistoricalValueService.activate(db, batch_id=batch["id"], data=HistoryActivateInput(), actor_id=str(manager.id))
            await FactLedgerService.release_actual_entry(db, work_task_id=str(task.id), quantity=10,
                occurrence_date=date(2026, 7, 11), released_by=str(manager.id), unit_price=10, currency="USD", source_kind=SourceKind.real_capture)
            report = await ReportValueService.capture(db, project_id=str(project.id), workpoint_id=str(task.workpoint_id),
                start_date=date(2026, 7, 1), as_of=date(2026, 7, 12), fact_cutoff=utcnow_naive())
            assert report["cumulative"]["amounts"][0]["amount"] is None
            assert report["cumulative"]["amounts"][0]["known_subtotal"] == "100.00"
            assert "project_opening_value_not_allocated_to_workpoint" in report["data_gaps"]
    asyncio.run(run())


def test_no_record_differs_from_explicit_zero_and_missing_price_stays_unknown():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, other):
            args = dict(project_id=str(project.id), start_date=date(2026, 10, 1), as_of=date(2026, 10, 4))
            empty = await ReportValueService.capture(db, **args, fact_cutoff=utcnow_naive())
            assert empty["period"]["state"] == "no_records" and empty["period"]["amounts"] == []
            await FactLedgerService.release_actual_entry(db, work_task_id=str(task.id), quantity=0,
                occurrence_date=date(2026, 10, 1), released_by=str(manager.id), unit_price=10, currency="USD", source_kind=SourceKind.real_capture)
            zero = await ReportValueService.capture(db, **args, fact_cutoff=utcnow_naive())
            assert zero["period"]["state"] == "known" and zero["period"]["amounts"][0]["amount"] == "0.00"
            db.add(ActualEntry(project_id=project.id, work_task_id=task.id, quantity=1, unit="m3",
                occurrence_date=date(2026, 10, 2), source_kind=SourceKind.real_capture,
                released_by=manager.id, released_at=datetime(2026, 10, 3), release_key=uuid.uuid4().hex))
            await db.flush()
            missing = await ReportValueService.capture(db, **args, fact_cutoff=utcnow_naive())
            assert missing["period"]["state"] == "partial"
            assert missing["period"]["amounts"][0]["amount"] is None
            assert missing["period"]["entries_without_price"] == 1
    asyncio.run(run())


def test_accepted_capture_to_independent_approval_to_frozen_report_source_and_viewer_redaction():
    from app.services.capture_service import CaptureService
    from app.services.daily_log_service import DailyLogService
    from tests.test_capture_contract import input_for, action
    from app.api.reports import _readonly_report_payload, get_weekly_report, list_report_sources, check_report_integrity
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, other):
            data = input_for(project, [{"kind": "quantity_report", "description": "Fill completed", "quantity": "80",
                "unit": "m3", "work_task_id": task.id}], raw_text="private original capture text")
            capture = await CaptureService.create(db, data, author)
            accepted = await CaptureService.act(db, capture["id"], action(capture), author)
            await DailyLogService.approve_daily_log(accepted["items"][0]["daily_log_id"], str(manager.id), db)
            report = await ReportService.generate_weekly_report("2026-09-28", None, db, project_id=str(project.id),
                as_of=date(2026, 10, 4), fact_cutoff=utcnow_naive())
            assert report["ledger_snapshot"]["value_report"]["period"]["amounts"][0]["amount"] == "800.00"
            revisions = [r for r in report["ledger_snapshot"]["records"] if r["source_kind"] == "capture_revision"]
            assert len(revisions) == 1 and revisions[0]["data"]["record_id"] == capture["id"]
            assert "private original capture text" in str(revisions[0]["data"])
            assert (await ReportSourceService.verify_integrity(db, report_kind="weekly", report_id=report["id"]))["verdict"] == "intact"
            assert (await ReportService.submit_weekly_report(report["id"], db))["status"] == "submitted"
            view = _readonly_report_payload(dict(report), viewer)
            assert "private original capture text" not in str(view)
            assert view["ledger_snapshot"]["value_report"]["period"]["amounts"][0]["amount"] == "800.00"
            assert revisions[0]["data"]["snapshot"]  # manager/original payload was not mutated
            detail = (await get_weekly_report(report["id"], db, viewer)).data
            assert "private original capture text" not in str(detail)
            sources = (await list_report_sources("weekly", report["id"], db, viewer)).data
            assert sources["items"] and all(row["note"] is None and row["link"] is None for row in sources["items"])
            facts = (await check_report_integrity("weekly", report["id"], db, viewer, facts_only=True)).data
            assert facts["verification_scope"] == "report_facts" and facts["intact"] == facts["expected_fact_sources"]
    asyncio.run(run())


def test_confirmed_progress_and_plan_sources_freeze_without_price_weights():
    from tests.test_progress_metrics_contract import second, data_for, release
    from app.services.progress_basis_service import ProgressBasisService
    async def run():
        async with scenario() as (db, project, author, manager, viewer, t1, other):
            t2 = await second(db, project, t1)
            await release(db, t1, manager, 80)
            await release(db, t2, manager, 20, date(2026, 10, 3))
            basis = await ProgressBasisService.create(db, project_id=str(project.id), data=data_for(t1, t2), actor_id=str(manager.id))
            report = await ReportService.generate_weekly_report("2026-09-28", None, db, project_id=str(project.id),
                as_of=date(2026, 10, 4), fact_cutoff=utcnow_naive())
            progress = report["ledger_snapshot"]["physical_progress"]
            assert float(progress["actual_percent"]) == 64 and float(progress["planned_percent"]) == 78
            assert float(progress["gap_pp"]) == -14
            kinds = {r["source_kind"] for r in report["ledger_snapshot"]["records"]}
            assert {"progress_basis", "progress_weight", "plan_quantity"} <= kinds
            revised = data_for(t1, t2, supersedes_id=basis["id"])
            await ProgressBasisService.create(db, project_id=str(project.id), data=revised, actor_id=str(manager.id))
            integrity = await ReportSourceService.verify_integrity(db, report_kind="weekly", report_id=report["id"])
            assert integrity["verdict"] == "intact", integrity  # later supersession is lifecycle, not numeric edit
    asyncio.run(run())


def test_empty_project_freezes_unknown_snapshot_and_can_submit_without_invented_sources():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, other):
            await db.delete(task)
            await db.flush()
            report = await ReportService.generate_weekly_report("2026-09-28", None, db, project_id=str(project.id),
                as_of=date(2026, 10, 4), fact_cutoff=utcnow_naive())
            assert report["value_report"]["period"]["state"] == "no_records"
            assert report["value_report"]["period"]["amounts"] == []
            assert report["ledger_snapshot"]["records"] == []
            assert report["total_output_value"] is None
            assert (await ReportSourceService.verify_integrity(db, report_kind="weekly", report_id=report["id"],
                include_optional_images=False))["verdict"] == "intact"
            assert (await ReportService.submit_weekly_report(report["id"], db))["status"] == "submitted"
    asyncio.run(run())
