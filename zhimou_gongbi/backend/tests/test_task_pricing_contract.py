"""Frozen prices are independent of P6 allocations and later BOQ revisions."""
import asyncio
import uuid
from datetime import date, timedelta
from decimal import Decimal
import pytest
from sqlalchemy import select, func
from tests.test_capture_contract import scenario
from app.core.exceptions import ConflictException, ForbiddenException, ValidationException
from app.models import ActualEntry
from app.models.task_pricing import TaskPricingVersion, TaskPriceComponent
from app.models.fact_ledger import ActualEntryKind, SourceKind
from app.schemas.task_pricing import PriceVersionInput
from app.schemas.fact_ledger import WorkTaskUpdate
from app.services.task_pricing_service import TaskPricingService, conversion
from app.services.fact_ledger_service import FactLedgerService
from app.services.ledger_statistics_service import LedgerStatisticsService
from app.services.task_configuration_service import TaskConfigurationService

DAY = date(2026, 10, 1)


def price_input(parts=None, **extra):
    return PriceVersionInput(request_id=uuid.uuid4().hex, effective_from=DAY, effective_to=DAY + timedelta(days=30),
        note="Isolated manual BOQ confirmation", components=parts or [
            {"boq_code": "B1", "source_ref": "isolated workbook!F5", "source_version": "1", "unit": "m³", "share": ".75", "rate": "10", "currency": "USD"},
            {"boq_code": "B2", "source_ref": "isolated workbook!F6", "source_version": "1", "unit": "m3", "share": ".25", "rate": "12", "currency": "USD"}], **extra)


async def release(db, task, manager, *, day=DAY, quantity="80", **extra):
    return await FactLedgerService.release_actual_entry(db, work_task_id=str(task.id), quantity=quantity,
        occurrence_date=day, released_by=str(manager.id), unit_price=task.unit_price, currency=task.currency, **extra)


def test_composite_price_freezes_840_and_later_revision_does_not_reprice_or_duplicate():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            data = price_input()
            first = await TaskPricingService.create_version(db, task.id, data, str(manager.id))
            assert Decimal(first["effective_unit_price"]) == Decimal("10.500000") and first["gaps"] == []
            assert (await TaskPricingService.create_version(db, task.id, data, str(manager.id)))["id"] == first["id"]
            entry = await release(db, task, manager)
            assert entry.amount_snapshot == Decimal("840.00")
            assert entry.pricing_basis["version_id"] == first["id"] and len(entry.pricing_basis["components"]) == 2
            frozen = dict(entry.pricing_basis)
            v1 = await db.get(TaskPricingVersion, first["id"])
            cutoff = v1.confirmed_at + timedelta(microseconds=1)
            revision = price_input([{"boq_code": "B1", "source_ref": "new revision", "source_version": "2", "unit": "m3", "share": "1", "rate": "11.123456", "currency": "USD"}], supersedes_id=first["id"])
            second = await TaskPricingService.create_version(db, task.id, revision, str(manager.id))
            assert second["version_number"] == 2 and entry.pricing_basis == frozen
            assert (await release(db, task, manager)).id == entry.id  # durable frozen-price replay
            assert (await TaskPricingService.resolve(db, task, DAY, cutoff=cutoff))["basis"]["version_id"] == first["id"]
            next_entry = await release(db, task, manager, day=DAY + timedelta(days=1))
            assert next_entry.unit_price == Decimal("11.123456") and next_entry.amount_snapshot == Decimal("889.88")
            with pytest.raises(ConflictException):
                await TaskConfigurationService.update_task(db, task_id=str(task.id), data=WorkTaskUpdate(unit_price="99", currency="USD", reason="wrong override"), actor_id=str(manager.id))
            await TaskConfigurationService.update_task(db, task_id=str(task.id), data=WorkTaskUpdate(process_name="New name", reason="rename"), actor_id=str(manager.id))
            assert task.unit_price == 10 and task.price_basis is None  # no retrofit of unknown legacy provenance
            correction = await FactLedgerService.correct_actual_entry(db, entry_id=str(entry.id), corrected_by=str(manager.id), reason="isolated correction", new_quantity="81", propagate_reports=False)
            reversal = await db.get(ActualEntry, correction["reversal_id"])
            replacement = await db.get(ActualEntry, correction["replacement_id"])
            assert reversal.amount_snapshot == Decimal("-840.00") and replacement.amount_snapshot == Decimal("850.50")
            assert replacement.pricing_basis["version_id"] == first["id"] and entry.amount_snapshot == Decimal("840.00")
            stats = await LedgerStatisticsService.snapshot(db, work_task_id=str(task.id))
            assert stats["total_amount"] == Decimal("1740.38")
            assert (await db.scalar(select(func.count()).select_from(TaskPriceComponent))) == 3
    asyncio.run(run())


def test_incomplete_configuration_keeps_quantity_and_blocks_legacy_price_fallback():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            data = price_input([{"boq_code": "B", "source_ref": "partial", "source_version": "1", "unit": "m3", "share": ".6", "currency": "USD"}])
            v = await TaskPricingService.create_version(db, task.id, data, str(manager.id))
            assert v["effective_unit_price"] is None and "share_total_not_one" in v["gaps"]
            entry = await release(db, task, manager)
            assert entry.quantity == Decimal(80) and entry.unit_price is None and entry.amount_snapshot is None
            outside = await release(db, task, manager, day=DAY + timedelta(days=35))
            assert outside.unit_price is None and outside.pricing_basis["gaps"] == ["price_period_missing"]
            stats = await LedgerStatisticsService.snapshot(db, work_task_id=str(task.id))
            assert stats["total_amount"] is None and stats["entries_without_price"] == 2
    asyncio.run(run())


def test_invalid_prices_roll_back_without_retiring_existing_version():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            v = await TaskPricingService.create_version(db, task.id, price_input(), str(manager.id))
            for patch, match in (({"currency": "NGN"}, "混合币种"), ({"unit": "t"}, "同一维度"), ({"share": ".9"}, "超过1"), ({"conversion_factor": "2"}, "精确常数")):
                parts = price_input().model_dump(mode="json")["components"]
                parts[0].update(patch)
                with pytest.raises(ValidationException, match=match):
                    await TaskPricingService.create_version(db, task.id, price_input(parts, supersedes_id=v["id"]), str(manager.id))
            with pytest.raises(ConflictException, match="重叠"):
                await TaskPricingService.create_version(db, task.id, price_input(), str(manager.id))
            original = await db.get(TaskPricingVersion, v["id"])
            assert original.superseded_at is None
            with pytest.raises(ValidationException, match="覆盖"):
                await FactLedgerService.release_actual_entry(db, work_task_id=str(task.id), quantity=80, occurrence_date=DAY,
                    released_by=str(manager.id), unit_price="999", currency="USD")
            assert await db.scalar(select(func.count()).select_from(TaskPricingVersion)) == 1
    asyncio.run(run())


def test_precise_same_dimension_conversion_and_per_line_rounding_preserve_legacy_rows():
    assert conversion("m³", "cm³") == Decimal(1000000)
    assert conversion("cm3", "m3") == Decimal(".000001")
    assert conversion("kg", "t") == Decimal(".001")
    with pytest.raises(ValidationException):
        conversion("t", "m3")
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            v = await TaskPricingService.create_version(db, task.id, price_input([
                {"boq_code": "B", "source_ref": "per cm3", "source_version": "1", "unit": "cm3", "share": "1", "rate": ".000005", "currency": "USD"}]), str(manager.id))
            assert Decimal(v["effective_unit_price"]) == 5
            one = await release(db, task, manager, quantity=".001")
            two = await release(db, task, manager, quantity=".001", day=DAY + timedelta(days=1))
            assert one.amount_snapshot == two.amount_snapshot == Decimal(".01")
            stats = await LedgerStatisticsService.snapshot(db, work_task_id=str(task.id))
            assert stats["total_amount"] == Decimal(".02")  # not aggregate .01
            for index in range(2):
                db.add(ActualEntry(project_id=project.id, work_task_id=wrong.id, quantity=Decimal(".001"), unit="m3", metric_code="quantity", unit_price=5, currency="USD",
                    occurrence_date=DAY, release_key=f"legacy-{index}", released_by=manager.id, kind=ActualEntryKind.original, source_kind=SourceKind.legacy_unknown))
            await db.flush()
            legacy = await LedgerStatisticsService.snapshot(db, work_task_id=str(wrong.id))
            assert legacy["total_amount"] == Decimal(".01")
            corrected = await FactLedgerService.correct_actual_entry(db, entry_id=str(one.id), reason="reverse", corrected_by=str(manager.id), propagate_reports=False)
            assert (await db.get(ActualEntry, corrected["reversal_id"])).amount_snapshot == Decimal("-.01")
            assert (await LedgerStatisticsService.snapshot(db, work_task_id=str(task.id)))["total_amount"] == Decimal(".01")
    asyncio.run(run())


def test_report_frozen_before_added_column_stays_intact_but_old_field_tampering_fails():
    from app.models.report import WeeklyReport
    from app.services.report_ledger_service import record_payload, content_digest
    from app.services.report_source_service import ReportSourceService
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            entry = ActualEntry(project_id=project.id, work_task_id=task.id, quantity=80, unit="m3", metric_code="quantity", unit_price=10,
                currency="USD", occurrence_date=DAY, release_key="old-report-source", released_by=manager.id, kind=ActualEntryKind.original, source_kind=SourceKind.legacy_unknown)
            report = WeeklyReport(project_id=project.id, week_start=DAY, week_end=DAY + timedelta(days=6), status="submitted", total_output_value=800)
            db.add_all([entry, report]); await db.flush()
            payload = record_payload(entry)
            payload.pop("amount_snapshot")  # genuine former schema did not contain this column
            await ReportSourceService.freeze_record(db, report_kind="weekly", report_id=str(report.id), project_id=str(project.id),
                report_revision=1, item={"source_kind": "actual_entry", "source_id": str(entry.id), "data": payload, "content_sha256": content_digest(payload)})
            integrity = await ReportSourceService.verify_integrity(db, report_kind="weekly", report_id=str(report.id))
            assert integrity["verdict"] == "intact"
            entry.quantity = Decimal(81); await db.flush()
            changed = await ReportSourceService.verify_integrity(db, report_kind="weekly", report_id=str(report.id))
            assert changed["verdict"] == "changed" and changed["changed"]
    asyncio.run(run())


def test_zero_price_is_known_and_excess_quantity_precision_is_rejected():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            await TaskPricingService.create_version(db, task.id, price_input([
                {"boq_code": "B", "source_ref": "zero confirmed", "source_version": "1", "unit": "m3", "share": "1", "rate": "0", "currency": "USD"}]), str(manager.id))
            entry = await release(db, task, manager)
            assert entry.unit_price == 0 and entry.amount_snapshot == Decimal("0.00")
            assert (await LedgerStatisticsService.snapshot(db, work_task_id=str(task.id)))["total_amount"] == Decimal("0.00")
            with pytest.raises(ValidationException, match="三位"):
                await release(db, task, manager, day=DAY + timedelta(days=1), quantity=".0005")
            with pytest.raises(ValidationException, match="三位"):
                await FactLedgerService.correct_actual_entry(db, entry_id=str(entry.id), reason="bad precision", corrected_by=str(manager.id), new_quantity=".0005", propagate_reports=False)
            assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 1
    asyncio.run(run())
