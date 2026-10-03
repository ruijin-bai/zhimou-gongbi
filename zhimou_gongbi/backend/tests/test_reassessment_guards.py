"""复评发现的反例：跨项目扫描、规则边界和报告来源完整性。

仅使用 conftest 配置的隔离数据库，不回填或迁移业务数据。
"""
import asyncio
import uuid
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.database import async_session_factory
from app.main import app
from app.core.exceptions import ConflictException
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.report import MonthlyReport, WeeklyReport, ReportStatus
from app.models.report_source import ReportSource
from app.models.warning import Warning
from app.models.workpoint import Workpoint
from app.services.report_source_service import ReportSourceService
from app.services.warning_service import WarningService
from tests.test_t10_warnings import STAMP, _base, _item, _variance
from tests.test_workpoint_tree import BASE, auth_header, create_project, login


@pytest.fixture(scope="module", autouse=True)
def _prepare_tables():
    with TestClient(app) as client:
        login(client, "admin", "admin123")
        yield


def test_same_external_activity_in_two_projects_is_isolated():
    async def run():
        a, _, _ = await _base()
        b, _, _ = await _base()
        async with async_session_factory() as db:
            first = await WarningService.scan_from_variance(
                db, project_id=a, variance=_variance([_item()]), as_of=STAMP,
            )
            second = await WarningService.scan_from_variance(
                db, project_id=b, variance=_variance([_item(actual_percent=20, percent_gap=-80)]), as_of=STAMP,
            )
            await db.commit()
            assert first["created"] == second["created"] == 2
            rows = (await db.execute(select(Warning).where(Warning.project_id.in_([a, b])))).scalars().all()
            assert len(rows) == 4
            assert all("60.0%" in row.detail or "40.0 个百分点" in row.detail for row in rows if str(row.project_id) == a)
    asyncio.run(run())


def test_changed_plan_or_fact_cutoff_keeps_prior_warning_snapshot():
    async def run():
        project, _, _ = await _base()
        async with async_session_factory() as db:
            ids = []
            for plan, cutoff in [("plan-a", STAMP), ("plan-b", STAMP), ("plan-b", STAMP + timedelta(hours=1))]:
                result = await WarningService.scan_from_variance(
                    db, project_id=project, variance=_variance([_item()]),
                    plan_version=plan, as_of=STAMP, fact_cutoff=cutoff,
                )
                assert result["created"] == 2
                ids.extend(result["warning_ids"])
            repeat = await WarningService.scan_from_variance(
                db, project_id=project, variance=_variance([_item()]),
                plan_version="plan-b", as_of=STAMP, fact_cutoff=STAMP + timedelta(hours=1),
            )
            assert repeat["created"] == 0
            assert repeat["updated"] == 2
            assert len(set(ids)) == 6
    asyncio.run(run())


@pytest.mark.parametrize("finish,gap,expected", [
    ("2026-07-10", -11, {"P6_PROGRESS_BEHIND"}),
    ("2026-06-30", -10, set()),
    ("2026-06-29", -5, {"P6_TASK_OVERDUE"}),
    ("invalid", -5, set()),
])
def test_overdue_and_progress_threshold_are_separate(finish, gap, expected):
    async def run():
        project, _, _ = await _base()
        async with async_session_factory() as db:
            result = await WarningService.scan_from_variance(
                db, project_id=project, variance=_variance([_item(planned_finish=finish, percent_gap=gap)]), as_of=STAMP,
            )
            rows = (await db.execute(select(Warning).where(Warning.id.in_(result["warning_ids"])))).scalars().all()
            assert {row.rule_code for row in rows} == expected
    asyncio.run(run())


def test_unstarted_activity_is_not_missing_a_report():
    async def run():
        project, _, _ = await _base()
        async with async_session_factory() as db:
            result = await WarningService.scan_from_variance(
                db, project_id=project, variance=_variance([_item(
                    planned_percent=0, actual_percent=None, percent_gap=None, target_start="2026-07-01",
                )]), as_of=STAMP,
            )
            assert result["created"] == 0
    asyncio.run(run())


def test_baseline_overdue_does_not_depend_on_legacy_status():
    hits = WarningService._rules_for_item(_item(
        status="on_track", planned_finish="2026-07-10", baseline_finish="2026-06-29",
        planned_percent=100, actual_percent=95, percent_gap=-5,
    ), as_of=STAMP.date())
    assert {hit[0] for hit in hits} == {"P6_TASK_OVERDUE"}


def test_scan_uses_same_end_of_day_cutoff_as_variance_page(monkeypatch):
    from app.services import p6_service
    observed = {}

    async def compute(db, project_id, import_id, as_of, **kwargs):
        observed.update(kwargs)
        return _variance([], as_of="2026-06-30")

    monkeypatch.setattr(p6_service, "compute_variance", compute)
    with TestClient(app) as client:
        token = login(client, "admin", "admin123")
        project = create_project(client, token, f"RA-{uuid.uuid4().hex[:8]}")
        result = client.post(f"{BASE}/warnings/scan", headers=auth_header(token), json={
            "project_id": project, "as_of": "2026-06-30", "fact_cutoff": "2026-06-30",
        })
        assert result.json()["code"] == 200
        assert observed["fact_cutoff"] == datetime(2026, 6, 30, 23, 59, 59, 999999)


def test_scan_rejects_fallback_from_explicit_plan(monkeypatch):
    from app.services import p6_service

    async def compute(*args, **kwargs):
        return {**_variance([_item()]), "import": {"id": str(uuid.uuid4())}}

    monkeypatch.setattr(p6_service, "compute_variance", compute)
    with TestClient(app) as client:
        token = login(client, "admin", "admin123")
        project = create_project(client, token, f"RA-{uuid.uuid4().hex[:8]}")
        result = client.post(f"{BASE}/warnings/scan", headers=auth_header(token), json={
            "project_id": project, "as_of": "2026-06-30", "import_id": str(uuid.uuid4()),
        })
        assert result.json()["code"] == 409
        listed = client.get(f"{BASE}/warnings", headers=auth_header(token), params={"project_id": project})
        assert listed.json()["data"]["total"] == 0


async def _report_and_log(db):
    project, admin, _ = await _base()
    workpoint = Workpoint(project_id=project, name="复评分项", code="REVIEW", node_type="subdivision", status="active")
    db.add(workpoint)
    await db.flush()
    log = DailyLog(project_id=project, workpoint_id=workpoint.id, date=date(2026, 6, 1),
                   created_by=admin, status=DailyLogStatus.submitted, version=2,
                   quantity_done=100, quantity_unit="m3", completion="已完成")
    report = WeeklyReport(project_id=project, week_start=date(2026, 6, 1), week_end=date(2026, 6, 7),
                          status=ReportStatus.submitted, scope_key="project", revision_number=1)
    db.add_all([log, report])
    await db.flush()
    return project, report, log


def test_report_without_any_sources_is_unverifiable():
    async def run():
        async with async_session_factory() as db:
            _, report, _ = await _report_and_log(db)
            verdict = await ReportSourceService.verify_integrity(db, report_kind="weekly", report_id=str(report.id))
            assert verdict["verdict"] == "unverifiable"
            assert verdict["total_sources"] == 0
    asyncio.run(run())


@pytest.mark.parametrize("change_version", [True, False])
def test_changed_daily_log_is_detected_even_without_version_increment(change_version):
    async def run():
        async with async_session_factory() as db:
            project, report, log = await _report_and_log(db)
            await ReportSourceService.freeze_sources(
                db, report_kind="weekly", report_id=str(report.id), project_id=project,
                report_revision=1, daily_logs=[log],
            )
            assert (await ReportSourceService.verify_integrity(db, report_kind="weekly", report_id=str(report.id)))["verdict"] == "intact"
            log.quantity_done = 200
            if change_version:
                log.version += 1
            await db.flush()
            verdict = await ReportSourceService.verify_integrity(db, report_kind="weekly", report_id=str(report.id))
            assert verdict["verdict"] == "changed"
            assert verdict["intact"] == 0
    asyncio.run(run())


def test_legacy_daily_log_without_digest_is_unverifiable():
    async def run():
        async with async_session_factory() as db:
            project, report, log = await _report_and_log(db)
            db.add(ReportSource(project_id=project, report_kind="weekly", report_id=report.id,
                                source_kind="daily_log", source_id=log.id, source_version=log.version))
            await db.flush()
            verdict = await ReportSourceService.verify_integrity(db, report_kind="weekly", report_id=str(report.id))
            assert verdict["verdict"] == "unverifiable"
    asyncio.run(run())


def test_refreezing_cannot_replace_the_original_snapshot():
    async def run():
        async with async_session_factory() as db:
            project, report, log = await _report_and_log(db)
            args = dict(report_kind="weekly", report_id=str(report.id), project_id=project,
                        report_revision=1, daily_logs=[log])
            await ReportSourceService.freeze_sources(db, **args)
            row = (await db.execute(select(ReportSource).where(ReportSource.report_id == report.id))).scalar_one()
            original_digest = row.content_sha256
            log.version += 1
            log.quantity_done = 200
            with pytest.raises(ConflictException):
                await ReportSourceService.freeze_sources(db, **args)
            assert row.source_version == 2
            assert row.content_sha256 == original_digest
    asyncio.run(run())


def test_report_source_failure_is_not_swallowed(monkeypatch):
    from app.services.report_service import _freeze_report_sources

    async def fail(*args, **kwargs):
        raise ConflictException("模拟来源冻结冲突")

    monkeypatch.setattr(ReportSourceService, "freeze_sources", fail)

    async def run():
        project, _, _ = await _base()
        async with async_session_factory() as db:
            with pytest.raises(ConflictException, match="冻结冲突"):
                await _freeze_report_sources(db, report_kind="weekly", report_id="unused",
                                             project_id=project, report_revision=1, logs=[],
                                             start_date=date(2026, 6, 1), end_date=date(2026, 6, 7))
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
def test_batch_generation_rolls_back_one_failed_report(monkeypatch, kind):
    from app.services.report_service import ReportService
    model = WeeklyReport if kind == "weekly" else MonthlyReport

    async def generate(period, workpoint_id, db, **kwargs):
        workpoint = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one()
        periods = dict(week_start=date(2026, 6, 1), week_end=date(2026, 6, 7)) if kind == "weekly" else dict(month="2026-06")
        db.add(model(project_id=workpoint.project_id, workpoint_id=workpoint.id,
                     scope_key=f"workpoint:{workpoint_id}", status=ReportStatus.draft,
                     revision_number=1, source_state="captured", **periods))
        await db.flush()
        raise ConflictException("来源冻结失败")

    monkeypatch.setattr(ReportService, f"generate_{kind}_report", generate)

    async def run():
        async with async_session_factory() as db:
            project, _, _ = await _report_and_log(db)
            await db.commit()
            count_stmt = select(func.count()).select_from(model).where(model.project_id == project)
            before = await db.scalar(count_stmt)
            period = "2026-06-01" if kind == "weekly" else "2026-06"
            result = await getattr(ReportService, f"generate_all_{kind}")(period, project, db)
            await db.commit()
            assert result == []
            assert await db.scalar(count_stmt) == before, "冻结失败不能遗留 captured 报告"
    asyncio.run(run())
