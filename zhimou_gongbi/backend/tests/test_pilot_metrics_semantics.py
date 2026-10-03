"""使用参考的真实语义；仅独立内存数据库和合成记录，不证明现场成效。"""
import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.services.dashboard_service import DashboardService


async def _run(scenario):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as db:
            project = Project(name="成效口径合成项目", code="PILOT-SEMANTICS")
            actor = User(username="pilot-observer", password_hash="synthetic", full_name="合成采集员", role=UserRole.technician)
            db.add_all([project, actor])
            await db.flush()
            workpoint = Workpoint(project_id=project.id, code="S", name="合成部位")
            db.add(workpoint)
            await db.flush()
            await scenario(db, project, workpoint, actor)
    finally:
        await engine.dispose()


async def _log(db, project, workpoint, actor, **values):
    created = datetime.combine(date.today(), datetime.min.time())
    data = dict(project_id=project.id, workpoint_id=workpoint.id, created_by=actor.id,
                date=date.today(), status=DailyLogStatus.submitted, source_kind="synthetic",
                created_at=created, submitted_at=created + timedelta(minutes=5))
    data.update(values)
    record = DailyLog(**data)
    db.add(record)
    await db.flush()
    return record


def _group(result, source="synthetic"):
    return next(group for group in result["source_groups"] if group["source_kind"] == source)


def test_zero_and_over_24h_are_wall_clock_references_not_filtered_work_hours():
    async def scenario(db, project, workpoint, actor):
        created = datetime.combine(date.today() - timedelta(days=2), datetime.min.time())
        await _log(db, project, workpoint, actor, created_at=created, submitted_at=created)
        await _log(db, project, workpoint, actor, created_at=created, submitted_at=created + timedelta(hours=25))
        await _log(db, project, workpoint, actor, created_at=created, submitted_at=created - timedelta(seconds=1))
        result = await DashboardService.get_pilot_metrics(db, str(project.id))
        group = _group(result)
        assert result["sample_size"] == 3 and group["wall_clock_sample_count"] == 2
        assert group["wall_clock_avg_minutes"] == 750 and group["invalid_timestamp_count"] == 1
        assert result["avg_edit_minutes"] == 750
        assert result["reference_only"] is True and result["active_edit_minutes"] is None
        assert result["paired_savings_percent"] is None and result["can_claim_real_effectiveness"] is False
        assert result["wall_clock_basis"] == "created_at_to_latest_submitted_at"
    asyncio.run(_run(scenario))


def test_identical_text_never_proves_ai_usable_or_accurate():
    async def scenario(db, project, workpoint, actor):
        fields = {field: "未核实但未改动的AI原文" for field in (
            "construction_part", "process", "personnel", "machinery", "materials", "completion", "issues")}
        await _log(db, project, workpoint, actor, ai_generated=True, ai_draft_snapshot=fields, **fields)
        result = await DashboardService.get_pilot_metrics(db, str(project.id))
        assert _group(result)["text_edit_ratio"] == 0
        assert _group(result)["text_compared_field_count"] == 7
        assert result["ai_usable_rate"] is None and result["can_claim_real_effectiveness"] is False
    asyncio.run(_run(scenario))


@pytest.mark.parametrize("snapshot", [None, {}, [], "invalid-json", json.dumps([]),
                                      {"process": "  ", "personnel": None, "machinery": 0}])
def test_missing_blank_and_nontext_ai_input_is_unknown_not_zero_edit(snapshot):
    async def scenario(db, project, workpoint, actor):
        await _log(db, project, workpoint, actor, ai_generated=True, ai_draft_snapshot=snapshot,
                   process="人工补填施工内容")
        result = await DashboardService.get_pilot_metrics(db, str(project.id))
        group = _group(result)
        assert group["ai_draft_count"] == 1 and group["ai_without_comparable_snapshot_count"] == 1
        assert group["text_compared_field_count"] == 0 and group["text_edit_ratio"] is None
        assert result["ai_modified_field_ratio"] is None and result["ai_usable_rate"] is None
    asyncio.run(_run(scenario))


def test_manual_input_is_not_an_ai_comparison_even_if_snapshot_exists():
    async def scenario(db, project, workpoint, actor):
        await _log(db, project, workpoint, actor, ai_generated=False,
                   ai_draft_snapshot={"process": "旧残留值"}, process="人工填报")
        result = await DashboardService.get_pilot_metrics(db, str(project.id))
        assert result["ai_draft_count"] == 0 and _group(result)["text_edit_ratio"] is None
    asyncio.run(_run(scenario))


def test_only_present_ai_text_is_compared_and_current_blank_is_a_text_change():
    async def scenario(db, project, workpoint, actor):
        snapshot = {"process": "AI工序", "materials": " ", "personnel": None}
        record = await _log(db, project, workpoint, actor, ai_generated=True,
                            ai_draft_snapshot=snapshot, process=None)
        result = await DashboardService.get_pilot_metrics(db, str(project.id))
        group = _group(result)
        assert group["text_compared_field_count"] == 1 and group["text_modified_field_count"] == 1
        assert group["text_edit_ratio"] == 100 and group["ai_comparable_draft_count"] == 1
        assert record.ai_draft_snapshot == snapshot and record.process is None
    asyncio.run(_run(scenario))


def test_json_encoded_snapshot_is_supported_without_inventing_empty_fields():
    async def scenario(db, project, workpoint, actor):
        await _log(db, project, workpoint, actor, ai_generated=True,
                   ai_draft_snapshot=json.dumps({"process": " 工序 "}), process="工序")
        result = await DashboardService.get_pilot_metrics(db, str(project.id))
        assert _group(result)["text_compared_field_count"] == 1
        assert _group(result)["text_edit_ratio"] == 0 and result["ai_usable_rate"] is None
    asyncio.run(_run(scenario))


def test_all_sources_are_separate_and_unknown_never_becomes_real():
    async def scenario(db, project, workpoint, actor):
        for source in ("real_capture", "demo", "synthetic", "legacy_unknown", "not-in-demo-list"):
            await _log(db, project, workpoint, actor, source_kind=source, ai_generated=True,
                       ai_draft_snapshot={"process": "AI"}, process="人工")
        result = await DashboardService.get_pilot_metrics(db, str(project.id))
        assert {group["source_kind"]: group["sample_size"] for group in result["source_groups"]} == {
            "real_capture": 1, "demo": 1, "synthetic": 1, "legacy_unknown": 2}
        assert _group(result, "legacy_unknown")["ai_draft_count"] == 2
        assert result["avg_edit_minutes"] is None and result["ai_modified_field_ratio"] is None
        assert result["sample_size"] == 5 and result["ai_draft_count"] == 5
        assert result["can_claim_real_effectiveness"] is False
    asyncio.run(_run(scenario))


def test_missing_submission_timestamp_remains_a_visible_coverage_gap():
    async def scenario(db, project, workpoint, actor):
        await _log(db, project, workpoint, actor, submitted_at=None, status=DailyLogStatus.pending_review)
        result = await DashboardService.get_pilot_metrics(db, str(project.id))
        assert result["sample_size"] == 1 and _group(result)["missing_timestamp_count"] == 1
        assert _group(result)["wall_clock_avg_minutes"] is None and result["avg_edit_minutes"] is None
    asyncio.run(_run(scenario))


def test_missing_creation_timestamp_and_timezone_offsets_are_explicit_reference_cases():
    # 不可空旧模型无法在SQL库造缺created_at；这里只读投影反例，不改schema以通过测试。
    def record(**values):
        row = dict(source_kind="synthetic", created_at=None, submitted_at=datetime(2026, 10, 2),
                   ai_generated=False, ai_draft_snapshot=None)
        row.update(values)
        return SimpleNamespace(**row)
    rows = [record(), record(created_at=datetime(2026, 10, 2, 1, tzinfo=timezone(timedelta(hours=1))),
                             submitted_at=datetime(2026, 10, 2, 0, 1))]
    class ProjectionSession:
        async def execute(self, _):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: rows))
    result = asyncio.run(DashboardService.get_pilot_metrics(ProjectionSession()))
    assert _group(result)["missing_timestamp_count"] == 1
    assert _group(result)["wall_clock_sample_count"] == 1 and _group(result)["wall_clock_avg_minutes"] == 1


def test_project_calendar_window_future_date_and_unsubmitted_draft_are_scoped():
    async def scenario(db, project, workpoint, actor):
        foreign = Project(name="其它合成项目", code="PILOT-OTHER")
        db.add(foreign)
        await db.flush()
        other_wp = Workpoint(project_id=foreign.id, code="F", name="其它部位")
        db.add(other_wp)
        await db.flush()
        await _log(db, foreign, other_wp, actor)
        await _log(db, project, workpoint, actor, date=date.today() - timedelta(days=1))
        await _log(db, project, workpoint, actor, date=date.today() + timedelta(days=1))
        await _log(db, project, workpoint, actor, submitted_at=None, status=DailyLogStatus.draft)
        included = await _log(db, project, workpoint, actor, status=DailyLogStatus.returned)
        result = await DashboardService.get_pilot_metrics(db, str(project.id), days=1)
        assert result["sample_size"] == 1 and result["project_id"] == str(project.id)
        assert result["date_from"] == result["date_to"] == date.today().isoformat()
        assert (await db.execute(select(DailyLog).where(DailyLog.id == included.id))).scalar_one().status == DailyLogStatus.returned
    asyncio.run(_run(scenario))


def test_empty_data_preserves_unknown_metrics_and_source_categories():
    async def scenario(db, project, workpoint, actor):
        result = await DashboardService.get_pilot_metrics(db, str(project.id))
        assert result["sample_size"] == result["ai_draft_count"] == 0
        assert len(result["source_groups"]) == 4
        assert all(group["wall_clock_avg_minutes"] is None and group["text_edit_ratio"] is None
                   for group in result["source_groups"])
        assert result["ai_usable_rate"] is None and result["active_edit_minutes"] is None
        json.dumps(result, allow_nan=False)
    asyncio.run(_run(scenario))
