"""M06/M09 独立临时内存库与合成文件；不调用业务库或真实模型。"""
import asyncio
import hashlib
import io
import json
import uuid
import zipfile
from contextlib import asynccontextmanager
from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select, update, delete, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

import app.models  # 注册现有模型，独立 Base.metadata 建表。
from app.config import settings
from app.database import Base
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.models.daily_log import DailyLog, DailyLogStatus, DailyLogImage
from app.models.fact_ledger import ActualEntry, ActualEntryKind, SourceKind, WorkTask, TaskPlanMapping
from app.models.p6 import P6Import, P6Task
from app.models.image import SiteImage
from app.models.issue import Issue
from app.models.report import WeeklyReport, MonthlyReport, ReportStatus
from app.models.report_source import ReportSource
from app.services.report_service import ReportService
from app.services.report_source_service import ReportSourceService
from app.services.report_ledger_service import content_digest, record_payload
from app.services.fact_ledger_service import FactLedgerService
from app.services.export_service import ExportService

START, END, CUTOFF = date(2026, 9, 21), date(2026, 9, 27), datetime(2026, 9, 28)
CREATED = datetime(2026, 9, 1)


@asynccontextmanager
async def seeded(tmp_path):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        project = Project(name="报告合成项目", code=uuid.uuid4().hex, status="active", is_active=True)
        admin = User(username=uuid.uuid4().hex, password_hash="synthetic-only", full_name="合成审批人", role=UserRole.admin)
        author = User(username=uuid.uuid4().hex, password_hash="synthetic-only", full_name="合成编制人", role=UserRole.technician)
        db.add_all([project, admin, author]); await db.flush()
        wp = Workpoint(project_id=project.id, name="合成部位", code=uuid.uuid4().hex, node_type="subdivision", status="active")
        db.add(wp); await db.flush()
        task = WorkTask(project_id=project.id, workpoint_id=wp.id, process_code="FILL", process_name="合成填筑",
            unit="m3", target_quantity=100, unit_price=4, currency="USD", price_basis="合成清单 TEST-01",
            source_kind=SourceKind.synthetic, created_by=admin.id, created_at=CREATED, updated_at=CREATED)
        db.add(task); await db.flush()
        image_file = tmp_path / "synthetic.bin"; image_file.write_bytes(b"synthetic-original-only")
        image = SiteImage(project_id=project.id, workpoint_id=wp.id, uploaded_by=author.id,
            original_filename="synthetic.bin", file_path=str(image_file), content_sha256=hashlib.sha256(image_file.read_bytes()).hexdigest(),
            capture_time=datetime(2026, 9, 22, 10), created_at=datetime(2026, 9, 22, 10))
        db.add(image); await db.flush()
        log = DailyLog(project_id=project.id, workpoint_id=wp.id, work_task_id=task.id, created_by=author.id,
            date=date(2026, 9, 22), status=DailyLogStatus.submitted, quantity_done=999, quantity_unit="m3",
            daily_output_value=99999, personnel_count=4, machinery_count=1, completion="合成人工文字",
            output_value_published_at=datetime(2026, 9, 23), source_kind="synthetic", version=3)
        previous = DailyLog(project_id=project.id, workpoint_id=wp.id, work_task_id=task.id, created_by=author.id,
            date=date(2026, 9, 19), status=DailyLogStatus.submitted, quantity_done=5, quantity_unit="m3",
            output_value_published_at=datetime(2026, 9, 20), source_kind="synthetic")
        legacy = DailyLog(project_id=project.id, workpoint_id=wp.id, created_by=author.id, date=date(2026, 9, 24),
            status=DailyLogStatus.submitted, quantity_done=777, quantity_unit="m3", daily_output_value=12345,
            output_value_published_at=datetime(2026, 9, 25), source_kind="legacy_unknown", completion="旧未入账合成记录")
        db.add_all([log, previous, legacy]); await db.flush()
        db.add(DailyLogImage(daily_log_id=log.id, image_id=image.id))
        def entry(quantity, occurrence, source, released):
            return ActualEntry(project_id=project.id, work_task_id=task.id, quantity=quantity, unit="m3",
                occurrence_date=occurrence, source_log_id=source.id, source_revision=source.version, kind=ActualEntryKind.original,
                source_kind=SourceKind.synthetic, evidence_image_ids=json.dumps([str(image.id)]) if source is log else None,
                unit_price=4, currency="USD", pricing_basis={"price_basis": "合成清单 TEST-01", "unit_price": "4", "currency": "USD"},
                released_at=released, created_at=released, released_by=admin.id, release_key=uuid.uuid4().hex)
        actual = entry(10, log.date, log, datetime(2026, 9, 23)); prior = entry(5, previous.date, previous, datetime(2026, 9, 20))
        imp = P6Import(project_id=project.id, file_name="synthetic.xer", sha256="a" * 64, imported_by=admin.id,
            imported_at=CREATED, created_at=CREATED, updated_at=CREATED, network_metadata={"synthetic": True})
        db.add_all([actual, prior, imp]); await db.flush()
        plan = P6Task(project_id=project.id, import_id=imp.id, task_id="P6-SOURCE-1", task_code="S-01", task_name="合成计划",
            planned_start=START, planned_end=END, baseline_start=START, baseline_end=END,
            source_snapshot={"TASK": {"task_id": "P6-SOURCE-1", "source_only": True}}, created_at=CREATED, updated_at=CREATED)
        issue = Issue(project_id=project.id, workpoint_id=wp.id, daily_log_id=log.id, work_task_id=task.id,
                      created_by=author.id, discovery_image_id=image.id, title="合成问题",
                      created_at=datetime(2026, 9, 22), updated_at=datetime(2026, 9, 22))
        db.add_all([plan, issue]); await db.flush()
        mapping = TaskPlanMapping(project_id=project.id, import_id=imp.id, p6_task_id=plan.id, work_task_id=task.id,
            allocation_ratio=Decimal("0.5"), confirmed_by=admin.id, confirmed_at=datetime(2026, 9, 20))
        db.add(mapping); await db.flush()
        yield db, dict(project=project, wp=wp, task=task, actual=actual, prior=prior, log=log, legacy=legacy,
                       image=image, image_file=image_file, plan=plan, imp=imp, mapping=mapping, issue=issue, admin=admin)
    await engine.dispose()


async def generate(db, c, kind="weekly", **kwargs):
    if kind == "weekly":
        return await ReportService.generate_weekly_report(START.isoformat(), None, db, project_id=str(c["project"].id), fact_cutoff=CUTOFF, **kwargs)
    return await ReportService.generate_monthly_report("2026-09", None, db, project_id=str(c["project"].id), fact_cutoff=CUTOFF, **kwargs)


@pytest.fixture(autouse=True)
def safe_files(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))


@pytest.mark.parametrize("kind,quantity", [("weekly", 10), ("monthly", 15)])
def test_report_uses_frozen_ledger_not_daily_quantity_or_value(tmp_path, kind, quantity):
    async def run():
        async with seeded(tmp_path) as (db, c):
            report = await generate(db, c, kind)
            assert report["total_quantity"] == quantity
            assert report["total_output_value"] == quantity * 4
            assert report["cumulative_quantity"] == 15
            assert report["metric_version"] == "report-ledger-v2"
            snapshot = report["ledger_snapshot"]
            expected = dict(snapshot); digest = expected.pop("content_sha256")
            assert content_digest(expected) == digest
            assert snapshot["period"]["approved_logs_without_ledger"][0]["id"] == str(c["legacy"].id)
            kinds = {item["source_kind"] for item in snapshot["records"]}
            assert {"actual_entry", "p6_task", "p6_import", "task_plan_mapping", "work_task", "daily_log", "image", "issue"} <= kinds
            entry = next(item for item in snapshot["records"] if item["source_id"] == str(c["actual"].id))
            assert entry["data"]["quantity"] == "10" and entry["data"]["pricing_basis"]["currency"] == "USD"
            assert entry["data"]["released_at"] and entry["data"]["occurrence_date"] == "2026-09-22"
            await db.refresh(c["actual"])
            assert content_digest(record_payload(c["actual"])) == entry["content_sha256"]
            result = await ReportSourceService.verify_integrity(db, report_kind=kind, report_id=report["id"])
            assert result["verdict"] == "intact", result
    asyncio.run(run())


def test_multiple_tasks_units_currencies_and_source_kinds_do_not_scalar_mix(tmp_path):
    async def run():
        async with seeded(tmp_path) as (db, c):
            task = WorkTask(project_id=c["project"].id, workpoint_id=c["wp"].id, process_code="OTHER", unit="m2",
                            source_kind=SourceKind.demo, created_at=CREATED, updated_at=CREATED)
            db.add(task); await db.flush()
            db.add(ActualEntry(project_id=c["project"].id, work_task_id=task.id, quantity=20, unit="m2", occurrence_date=START,
                source_kind=SourceKind.demo, unit_price=3, currency="EUR", release_key=uuid.uuid4().hex, released_by=c["admin"].id,
                released_at=datetime(2026, 9, 23)))
            await db.flush()
            report = await generate(db, c)
            assert report["total_quantity"] is None and report["total_output_value"] is None
            assert len(report["ledger_snapshot"]["period"]["actuals"]) == 2
            assert {row["currency"] for row in report["ledger_snapshot"]["period"]["amounts"]} == {"USD", "EUR"}
            assert report["workpoint_breakdown"]["items"][0]["quantity"] is None
    asyncio.run(run())


def test_occurrence_and_publication_cutoffs_apply_separately(tmp_path):
    async def run():
        async with seeded(tmp_path) as (db, c):
            db.add(ActualEntry(project_id=c["project"].id, work_task_id=c["task"].id, quantity=300, unit="m3",
                occurrence_date=date(2026, 9, 26), source_kind=SourceKind.synthetic, unit_price=4, currency="USD",
                release_key=uuid.uuid4().hex, released_by=c["admin"].id, released_at=datetime(2026, 9, 27)))
            db.add(ActualEntry(project_id=c["project"].id, work_task_id=c["task"].id, quantity=400, unit="m3",
                occurrence_date=date(2026, 9, 23), source_kind=SourceKind.synthetic, unit_price=4, currency="USD",
                release_key=uuid.uuid4().hex, released_by=c["admin"].id, released_at=datetime(2026, 9, 29)))
            await db.flush()
            report = await generate(db, c, as_of=date(2026, 9, 24))
            assert report["total_quantity"] == 10
            ids = report["ledger_snapshot"]["cumulative"]["entry_ids"]
            assert set(ids) == {str(c["actual"].id), str(c["prior"].id)}
    asyncio.run(run())


def test_amount_can_sum_same_currency_and_source_across_different_units(tmp_path):
    async def run():
        async with seeded(tmp_path) as (db, c):
            for entry in (c["actual"], c["prior"]):
                entry.currency = "CNY"; entry.pricing_basis = {"synthetic": True, "currency": "CNY"}
            task = WorkTask(project_id=c["project"].id, workpoint_id=c["wp"].id, process_code="OTHER", unit="m2",
                            source_kind=SourceKind.synthetic, created_at=CREATED, updated_at=CREATED)
            db.add(task); await db.flush()
            db.add(ActualEntry(project_id=c["project"].id, work_task_id=task.id, quantity=20, unit="m2", occurrence_date=START,
                source_kind=SourceKind.synthetic, unit_price=3, currency="CNY", release_key=uuid.uuid4().hex,
                released_by=c["admin"].id, released_at=datetime(2026, 9, 23)))
            await db.flush()
            report = await generate(db, c)
            assert report["total_quantity"] is None
            assert report["total_output_value"] == 100
            assert report["workpoint_breakdown"]["items"][0]["output_value"] == "100"
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
def test_bulk_generation_includes_ledger_only_workpoint(tmp_path, kind):
    async def run():
        async with seeded(tmp_path) as (db, c):
            wp = Workpoint(project_id=c["project"].id, name="只有账本的合成部位", code=uuid.uuid4().hex,
                           node_type="subdivision", status="active")
            db.add(wp); await db.flush()
            task = WorkTask(project_id=c["project"].id, workpoint_id=wp.id, process_code="LEDGER-ONLY", unit="m2",
                            source_kind=SourceKind.synthetic, created_at=CREATED, updated_at=CREATED)
            db.add(task); await db.flush()
            db.add(ActualEntry(project_id=c["project"].id, work_task_id=task.id, quantity=7, unit="m2", occurrence_date=START,
                source_kind=SourceKind.synthetic, unit_price=3, currency="USD", release_key=uuid.uuid4().hex,
                released_by=c["admin"].id, released_at=datetime(2026, 9, 23)))
            await db.flush()
            if kind == "weekly":
                reports = await ReportService.generate_all_weekly(START.isoformat(), str(c["project"].id), db)
            else:
                reports = await ReportService.generate_all_monthly("2026-09", str(c["project"].id), db)
            report = next(item for item in reports if item["workpoint_id"] == str(wp.id))
            assert report["total_quantity"] == 7 and report["total_output_value"] == 21
    asyncio.run(run())


def test_monthly_next_plan_is_frozen_without_guessing_currency(tmp_path):
    async def run():
        from app.models.production_plan import WeeklyPlanTask
        async with seeded(tmp_path) as (db, c):
            plan = WeeklyPlanTask(project_id=c["project"].id, workpoint_id=c["wp"].id, week_start=date(2026, 10, 5),
                name="合成下月目标", target_quantity=12, quantity_unit="m3", target_output_value=48,
                created_at=CREATED, updated_at=CREATED)
            db.add(plan); await db.flush()
            report = await generate(db, c, "monthly")
            assert str(plan.id) in report["ledger_snapshot"]["next_month_plan_ids"]
            assert "原记录未提供币种" in report["next_month_plan"] and "¥" not in report["next_month_plan"]
            assert (await ReportSourceService.verify_integrity(db, report_kind="monthly", report_id=report["id"]))["verdict"] == "intact"
            plan.name = "合成变动"; await db.flush()
            assert (await ReportSourceService.verify_integrity(db, report_kind="monthly", report_id=report["id"]))["verdict"] == "changed"
    asyncio.run(run())


def test_missing_price_and_empty_ledger_are_unknown_not_zero(tmp_path):
    async def run():
        async with seeded(tmp_path) as (db, c):
            c["actual"].unit_price = None; c["actual"].currency = None
            await db.flush()
            report = await generate(db, c)
            assert report["total_quantity"] == 10 and report["total_output_value"] is None
            assert report["ledger_snapshot"]["period"]["entries_without_price"] == 1
            empty_project = Project(name="无账本合成项目", code=uuid.uuid4().hex, status="active")
            db.add(empty_project); await db.flush()
            empty = await ReportService.generate_weekly_report(START.isoformat(), None, db, project_id=str(empty_project.id), fact_cutoff=CUTOFF)
            assert empty["total_quantity"] is None and empty["total_output_value"] is None
    asyncio.run(run())


@pytest.mark.parametrize("source", ["actual", "plan", "issue"])
def test_integrity_checks_actual_p6_and_issue_full_content(tmp_path, source):
    async def run():
        async with seeded(tmp_path) as (db, c):
            report = await generate(db, c)
            if source == "actual": c[source].pricing_basis = {"tampered": True}
            elif source == "plan": c[source].source_snapshot = {"tampered": True}
            else: c[source].title = "tampered issue"
            await db.flush()
            result = await ReportSourceService.verify_integrity(db, report_kind="weekly", report_id=report["id"])
            assert result["verdict"] == "changed"
            assert any(row["source_id"] == str(c[source].id) for row in result["changed"])
    asyncio.run(run())


def test_manual_revision_preserves_original_statistics_and_sources(tmp_path):
    async def run():
        async with seeded(tmp_path) as (db, c):
            base = await generate(db, c)
            await ReportService.submit_weekly_report(base["id"], db)
            c["actual"].quantity = 33; await db.flush()
            revision = await ReportService.create_weekly_revision(base["id"], "人工文字修订", db)
            assert revision["ledger_snapshot"] == base["ledger_snapshot"]
            assert revision["total_quantity"] == 10
            original_sources = await ReportSourceService.list_sources(db, report_kind="weekly", report_id=base["id"])
            copied_sources = await ReportSourceService.list_sources(db, report_kind="weekly", report_id=revision["id"])
            assert copied_sources == original_sources
            assert (await ReportSourceService.verify_integrity(db, report_kind="weekly", report_id=revision["id"]))["verdict"] == "changed"
    asyncio.run(run())


async def correct_and_propagate(db, c):
    await FactLedgerService.correct_actual_entry(db, entry_id=str(c["actual"].id), reason="合成复核更正为8", corrected_by=str(c["admin"].id), new_quantity=8, propagate_reports=False)
    return await ReportSourceService.propagate_correction(db, original_entry_id=str(c["actual"].id), correction_reason="合成复核更正为8", actor_id=str(c["admin"].id))


def test_correction_recomputes_net_and_repeated_propagation_is_idempotent(tmp_path):
    async def run():
        async with seeded(tmp_path) as (db, c):
            base = await generate(db, c); await ReportService.submit_weekly_report(base["id"], db)
            c["issue"].title = "更正时的合成问题"; await db.flush()
            result = await correct_and_propagate(db, c)
            draft_id = result["created_revisions"][0]["new_revision_id"]
            draft = await ReportService.get_weekly_report(draft_id, db)
            assert draft["total_quantity"] == 8 and draft["cumulative_quantity"] == 13
            assert draft["total_output_value"] == 32
            assert draft["issue_stats"]["items"][0]["title"] == "更正时的合成问题"
            assert len(draft["ledger_snapshot"]["period"]["entry_ids"]) == 3
            assert (await ReportService.get_weekly_report(base["id"], db))["total_quantity"] == 10
            assert (await ReportSourceService.correction_impact(db, report_kind="weekly", report_id=base["id"]))["affected"]
            again = await ReportSourceService.propagate_correction(db, original_entry_id=str(c["actual"].id), correction_reason="重复合成回放", actor_id=str(c["admin"].id))
            assert not again["created_revisions"] and again["existing_revisions"][0]["new_revision_id"] == draft_id
    asyncio.run(run())


def test_batch_corrections_reuse_revision_covering_other_original_event(tmp_path):
    async def run():
        async with seeded(tmp_path) as (db, c):
            base = await generate(db, c); await ReportService.submit_weekly_report(base["id"], db)
            for entry in (c["actual"], c["prior"]):
                await FactLedgerService.correct_actual_entry(db, entry_id=str(entry.id), reason="同一批合成撤回",
                    corrected_by=str(c["admin"].id), propagate_reports=False)
            first = await ReportSourceService.propagate_correction(db, original_entry_id=str(c["actual"].id),
                correction_reason="同一批合成撤回", actor_id=str(c["admin"].id))
            second = await ReportSourceService.propagate_correction(db, original_entry_id=str(c["prior"].id),
                correction_reason="同一批合成撤回", actor_id=str(c["admin"].id))
            draft_id = first["created_revisions"][0]["new_revision_id"]
            assert second["existing_revisions"][0]["new_revision_id"] == draft_id
            assert not second["created_revisions"] and not second["needs_manual_revision"]
            assert await db.scalar(select(func.count()).select_from(WeeklyReport)) == 2
            draft = await ReportService.get_weekly_report(draft_id, db)
            assert draft["total_quantity"] == 0 and draft["cumulative_quantity"] == 0
    asyncio.run(run())


def test_manual_pending_revision_is_preserved_without_blocking_correction(tmp_path):
    async def run():
        async with seeded(tmp_path) as (db, c):
            base = await generate(db, c); await ReportService.submit_weekly_report(base["id"], db)
            manual = await ReportService.create_weekly_revision(base["id"], "已有人工稿", db)
            row = await db.get(WeeklyReport, uuid.UUID(manual["id"])); row.progress = "人工内容应保留"
            result = await correct_and_propagate(db, c)
            assert result["needs_manual_revision"][0]["draft_report_id"] == manual["id"]
            assert not result["created_revisions"] and row.progress == "人工内容应保留"
            assert row.total_quantity == 10
            assert await db.scalar(select(func.count()).select_from(ActualEntry).where(ActualEntry.corrects_entry_id == c["actual"].id)) == 2
    asyncio.run(run())


def test_reversal_only_recomputes_known_zero_without_inventing_absent_facts(tmp_path):
    async def run():
        async with seeded(tmp_path) as (db, c):
            base = await generate(db, c); await ReportService.submit_weekly_report(base["id"], db)
            await FactLedgerService.correct_actual_entry(db, entry_id=str(c["actual"].id), reason="合成撤回", corrected_by=str(c["admin"].id), propagate_reports=False)
            result = await ReportSourceService.propagate_correction(db, original_entry_id=str(c["actual"].id), correction_reason="合成撤回", actor_id=str(c["admin"].id))
            draft = await ReportService.get_weekly_report(result["created_revisions"][0]["new_revision_id"], db)
            assert draft["total_quantity"] == 0 and draft["total_output_value"] == 0
            assert draft["cumulative_quantity"] == 5
    asyncio.run(run())


def test_changed_report_statistics_snapshot_is_not_integrity_passed(tmp_path):
    async def run():
        async with seeded(tmp_path) as (db, c):
            report = await generate(db, c)
            row = await db.get(WeeklyReport, uuid.UUID(report["id"]))
            changed = json.loads(json.dumps(row.ledger_snapshot))
            changed["period"]["actuals"][0]["net_quantity"] = "5000"
            row.ledger_snapshot = changed; await db.flush()
            result = await ReportSourceService.verify_integrity(db, report_kind="weekly", report_id=report["id"])
            assert result["verdict"] == "changed"
            assert any("统计快照" in item["reason"] for item in result["changed"])
    asyncio.run(run())


def test_propagation_failure_rolls_back_outer_savepoint_without_global_rollback(tmp_path, monkeypatch):
    async def run():
        async with seeded(tmp_path) as (db, c):
            base = await generate(db, c); await ReportService.submit_weekly_report(base["id"], db)
            await db.commit()
            unrelated = Project(name="保存点外合成修改", code=uuid.uuid4().hex, status="active")
            db.add(unrelated); await db.flush()
            async def fail(*_args, **_kwargs): raise RuntimeError("synthetic freeze failure")
            monkeypatch.setattr(ReportSourceService, "freeze_record", fail)
            with pytest.raises(RuntimeError, match="synthetic freeze failure"):
                async with db.begin_nested():
                    await correct_and_propagate(db, c)
            assert await db.get(Project, unrelated.id) is not None
            assert await db.scalar(select(func.count()).select_from(ActualEntry).where(ActualEntry.corrects_entry_id == c["actual"].id)) == 0
            assert await db.scalar(select(func.count()).select_from(WeeklyReport)) == 1
    asyncio.run(run())


def test_zip_contains_complete_payload_hashes_files_and_revision_basis(tmp_path):
    async def run():
        async with seeded(tmp_path) as (db, c):
            base = await generate(db, c)
            payload = await ExportService.export_report_package(base["id"], "weekly", db)
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                manifest = json.loads(archive.read("manifest.json"))
                assert manifest["integrity"]["verdict"] == "intact"
                assert manifest["ledger_snapshot"]["scope"]["fact_cutoff"] == CUTOFF.isoformat()
                assert manifest["report"]["data"]["revision_number"] == 1
                for item in manifest["sources"]:
                    assert item["frozen_data"] is not None
                    assert content_digest(item["frozen_data"]) == item["snapshot_sha256"]
                for item in manifest["file_mapping"]:
                    if item["packaged"]: assert hashlib.sha256(archive.read(item["archive_path"])).hexdigest() == item["sha256"]
                assert any(item.get("source_id") == str(c["image"].id) and item["packaged"] for item in manifest["file_mapping"])
    asyncio.run(run())


@pytest.mark.parametrize("failure", ["changed_bytes", "missing_file", "outside_root", "missing_record"])
def test_zip_never_passes_missing_changed_or_out_of_root_evidence(tmp_path, monkeypatch, failure):
    async def run():
        async with seeded(tmp_path) as (db, c):
            base = await generate(db, c)
            if failure == "changed_bytes": c["image_file"].write_bytes(b"changed-synthetic-only")
            elif failure == "missing_file": c["image_file"].unlink()
            elif failure == "outside_root": monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "different-allowed-root"))
            else: await db.execute(delete(SiteImage).where(SiteImage.id == c["image"].id)); await db.flush()
            payload = await ExportService.export_report_package(base["id"], "weekly", db)
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                manifest = json.loads(archive.read("manifest.json"))
                assert manifest["integrity"]["verdict"] != "intact"
                assert manifest["missing"]
                assert not any(name.startswith("images/") for name in archive.namelist())
    asyncio.run(run())
