"""P6 网络出处治理，全部合成 XER + 独立 SQLite 内存库，无业务文件/迁移执行。"""
import asyncio
import hashlib
import importlib.util
import sys
from types import SimpleNamespace
from datetime import datetime, date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import event, select, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.api import p6
from app.core.exceptions import AppException, ValidationException, NotFoundException, app_exception_handler
from app.database import Base
from app.dependencies import get_db, get_current_user
from app.models import Project, User, UserRole, UserProjectLink, Workpoint
from app.models.p6 import P6Import, P6Task, P6SourceCalendar, P6SourceRelation
from app.services import p6_network_service as svc
from app.utils.xer_parser import parse_xer, parse_decimal, build_wbs_path


def table(name, fields, rows):
    return "\n".join(["%T\t" + name, "%F\t" + "\t".join(fields),
        *["%R\t" + "\t".join(str(v) for v in row) for row in rows], "%E\t" + name])


def source(relations=None, calendars=None, tasks=None, wbs=None):
    parts = [table("TASK", ["task_id", "proj_id", "task_code", "task_name", "clndr_id", "target_drtn_hr_cnt", "target_start_date"],
        tasks or [(str(n), "p1", "A" + str(n), "合成作业" + str(n), "c12", "48", "2026-10-01 07:30:15.000+02:00") for n in range(1, 6)])]
    if relations is not None:
        parts.append(table("TASKPRED", ["task_pred_id", "task_id", "pred_task_id", "pred_type", "lag_hr_cnt", "proj_id", "pred_proj_id", "custom"], relations))
    if calendars is not None:
        parts.append(table("CALENDAR", ["clndr_id", "clndr_name", "day_hr_cnt", "week_hr_cnt", "month_hr_cnt", "year_hr_cnt", "base_clndr_id", "clndr_type", "clndr_data"], calendars))
    if wbs is not None:
        parts.append(table("PROJWBS", ["wbs_id", "parent_wbs_id", "wbs_name"], wbs))
    text = "\n".join(parts)
    sha = hashlib.sha256(text.encode()).hexdigest()
    return parse_xer(text, source_sha256=sha), sha


async def run(scenario, parsed=None, sha=None):
    if parsed is None:
        parsed, sha = source()
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            a, b = Project(name="网络A", code="P6-SYN-A"), Project(name="网络B", code="P6-SYN-B")
            admin = User(username="p6-network-admin", password_hash="synthetic", full_name="合成管理员", role=UserRole.admin)
            reader = User(username="p6-network-reader", password_hash="synthetic", full_name="合成资料员", role=UserRole.documenter)
            forbidden = User(username="p6-network-forbidden", password_hash="synthetic", full_name="合成技术员", role=UserRole.technician)
            db.add_all([a, b, admin, reader, forbidden]); await db.flush()
            db.add_all([UserProjectLink(user_id=reader.id, project_id=a.id), UserProjectLink(user_id=forbidden.id, project_id=a.id)])
            old = datetime(2026, 9, 1, 8)
            imp = P6Import(project_id=a.id, file_name="synthetic.xer", sha256=sha, imported_at=old, created_at=old, updated_at=old)
            other = P6Import(project_id=b.id, file_name="other.xer", sha256=sha, imported_at=old)
            wp = Workpoint(project_id=a.id, name="合成参考分项")
            db.add_all([imp, other, wp]); await db.flush()
            tasks = []
            for row in parsed.get("TASK", []):
                t = P6Task(project_id=a.id, import_id=imp.id, task_id=row["task_id"], task_name=row["task_name"],
                    task_code=row["task_code"], calendar_id=row.get("clndr_id"), planned_start=date(2026, 10, 1),
                    planned_end=date(2026, 10, 10), planned_duration_days=6, planned_quantity=99,
                    quantity_unit="m³", workpoint_id=wp.id, mapping_status="confirmed", align_method="manual",
                    excluded=True, updated_at=old)
                tasks.append(t); db.add(t)
            db.add(P6Task(project_id=b.id, import_id=other.id, task_id="external", task_name="另批作业"))
            await db.commit()
            sql = []
            event.listen(engine.sync_engine, "before_cursor_execute", lambda c, cur, statement, params, ctx, many: sql.append(statement))
            await scenario({"db": db, "a": a, "b": b, "admin": admin, "reader": reader,
                "forbidden": forbidden, "imp": imp, "other": other, "tasks": tasks, "parsed": parsed, "sha": sha, "sql": sql})
    finally:
        await engine.dispose()


def writes(w):
    return [s for s in w["sql"] if s.lstrip().upper().startswith(("INSERT ", "UPDATE ", "DELETE "))]


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Inf", "1e999", "abc"])
def test_nonfinite_number_unknown(value):
    assert parse_decimal(value) is None


def test_raw_source_keeps_duplicate_columns_extra_values_and_time():
    parsed = parse_xer("%T\tTASK\n%F\ttask_id\tx\tx\n%R\t1\tfirst\tlast\textra ", source_sha256="s")
    row = parsed.source_rows["TASK"][0]
    assert row["field_names"] == ["task_id", "x", "x"]
    assert row["raw_values"] == ["1", "first", "last", "extra "]
    assert row["raw_line"].endswith("extra ")
    assert parsed["TASK"][0]["x"] == "last"


def test_wbs_cycle_and_deep_chain_are_not_recursive():
    paths = build_wbs_path([{"wbs_id": "a", "parent_wbs_id": "b", "wbs_name": "A"},
        {"wbs_id": "b", "parent_wbs_id": "a", "wbs_name": "B"}])
    assert paths == {"a": "A", "b": "B"}
    assert paths.issues[0]["reason"] == "wbs_cycle"
    chain = [{"wbs_id": str(i), "parent_wbs_id": str(i + 1) if i < 1200 else "", "wbs_name": str(i)} for i in range(1201)]
    assert build_wbs_path(chain)["0"].endswith(" / 0")


@pytest.mark.parametrize("kind", ["PR_FS", "PR_SS", "PR_FF", "PR_SF"])
def test_relation_types_negative_lag_raw_and_same_batch(kind):
    parsed, sha = source([(kind, "2", "1", kind, "-12.5", "p1", "p1", "完整额外字段")])
    async def scenario(w):
        await svc.capture(w["db"], w["imp"], w["parsed"])
        out = await svc.get_network(w["db"], w["a"].id, w["imp"].id, w["tasks"][0].id)
        row = out["relations"][0]
        assert row["relation_type"] == kind[3:]
        assert Decimal(row["lag_hours"]) == Decimal("-12.5")
        assert row["raw_fields"]["fields"]["custom"] == "完整额外字段"
        assert row["predecessor_task_id"] == str(w["tasks"][0].id)
        assert row["successor_task_id"] == str(w["tasks"][1].id)
        assert out["downstream"]["impact_days"] is None and out["downstream"]["critical_path"] is None
        assert len(out["downstream"]["items"]) == 1
        assert out["selected_task"]["source_snapshot"]["row"]["fields"]["target_start_date"] == "2026-10-01 07:30:15.000+02:00"
    asyncio.run(run(scenario, parsed, sha))


@pytest.mark.parametrize("pred,project,kind,lag,reason", [
    ("external", "p2", "PR_FS", "1", "unresolved_predecessor"),
    ("1", "other-source-project", "PR_FS", "1", "unresolved_predecessor"),
    ("1", "p1", "UNKNOWN", "1", "unknown_relation_type"),
    ("1", "p1", "PR_FS", "", "missing_lag"),
])
def test_missing_or_unknown_preserved_without_guess(pred, project, kind, lag, reason):
    parsed, sha = source([("r", "2", pred, kind, lag, "p1", project, "raw")])
    async def scenario(w):
        await svc.capture(w["db"], w["imp"], w["parsed"])
        out = await svc.get_network(w["db"], w["a"].id, w["imp"].id)
        assert reason in out["relations"][0]["reasons"]
        assert out["metadata"]["network_status"] == "partial"
        if reason == "unresolved_predecessor":
            assert out["relations"][0]["predecessor_task_id"] is None
        if reason == "unknown_relation_type":
            assert out["relations"][0]["relation_type"] is None
    asyncio.run(run(scenario, parsed, sha))


def test_cycles_duplicates_and_truncation_are_explicit():
    parsed, sha = source([
        ("r1", "2", "1", "PR_FS", "0", "p1", "p1", "raw"),
        ("r2", "2", "1", "PR_FS", "0", "p1", "p1", "raw"),
        ("r3", "1", "2", "PR_SS", "-2", "p1", "p1", "raw"),
        ("r4", "3", "2", "PR_FF", "1", "p1", "p1", "raw"),
        ("r5", "4", "3", "PR_SF", "2", "p1", "p1", "raw")],
        wbs=[("a", "b", "A"), ("b", "a", "B")])
    async def scenario(w):
        await svc.capture(w["db"], w["imp"], w["parsed"])
        out = await svc.get_network(w["db"], w["a"].id, w["imp"].id, w["tasks"][0].id, limit=1)
        assert out["downstream"]["has_cycle"] and out["downstream"]["truncated"]
        assert len(out["downstream"]["items"]) == 1
        assert out["metadata"]["wbs_issues"][0]["reason"] == "wbs_cycle"
        rows = (await w["db"].execute(select(P6SourceRelation))).scalars().all()
        assert len(rows) == 5 and "duplicate_relation" in rows[0].reasons
        assert "network_cycle" in rows[0].reasons
        assert len(out["metadata"]["cycle_task_ids"]) == 2
    asyncio.run(run(scenario, parsed, sha))


def test_calendar_12_hours_and_exception_raw_are_not_days():
    raw = "(0||CalendarData(workday=12;Sunday=off;exception=2026-10-01:off))"
    parsed, sha = source(calendars=[("c12", "12小时班", "12", "72", "288", "3456", "base", "CA_Project", raw)])
    async def scenario(w):
        await svc.capture(w["db"], w["imp"], w["parsed"])
        out = await svc.get_network(w["db"], w["a"].id, w["imp"].id, w["tasks"][0].id)
        calendar = out["calendars"][0]
        assert Decimal(calendar["day_hours"]) == 12
        assert calendar["parse_status"] == "raw_only" and calendar["calendar_data_raw"] == raw
        assert Decimal(out["selected_task"]["planned_duration_hours"]) == 48
        assert w["tasks"][0].planned_duration_days == 6  # legacy plan never overwritten
        assert "calendar_worktimes_not_decoded" in calendar["reasons"]
    asyncio.run(run(scenario, parsed, sha))


@pytest.mark.parametrize("calendar_raw", ["", "unparseable((raw)calendar"])
def test_name_only_or_undecodable_calendar_keeps_raw_only(calendar_raw):
    parsed, sha = source(calendars=[("c12", "只有名称的日历", "", "", "", "", "", "", calendar_raw)])
    async def scenario(w):
        await svc.capture(w["db"], w["imp"], parsed)
        out = await svc.get_network(w["db"], w["a"].id, w["imp"].id, w["tasks"][0].id)
        cal = out["calendars"][0]
        assert cal["day_hours"] is None and cal["parse_status"] == "raw_only"
        assert cal["raw_fields"]["rows"][0]["raw_values"][-1] == calendar_raw
        assert out["downstream"]["impact_days"] is None
    asyncio.run(run(scenario, parsed, sha))


def test_overlong_source_project_does_not_fall_back_to_internal_id():
    parsed, sha = source([("r", "2", "1", "PR_FS", "0", "p1", "x" * 129, "raw")])
    async def scenario(w):
        await svc.capture(w["db"], w["imp"], parsed)
        out = await svc.get_network(w["db"], w["a"].id, w["imp"].id)
        row = out["relations"][0]
        assert row["predecessor_task_id"] is None and "invalid_predecessor_project" in row["reasons"]
        assert row["raw_fields"]["fields"]["pred_proj_id"] == "x" * 129
    asyncio.run(run(scenario, parsed, sha))


def test_duplicate_calendar_preserves_both_original_rows_without_choosing():
    parsed, sha = source(calendars=[("c12", "第一行", "12", "", "", "", "", "", "raw-A"), ("c12", "第二行", "8", "", "", "", "", "", "raw-B")])
    async def scenario(w):
        await svc.capture(w["db"], w["imp"], w["parsed"])
        rows = (await w["db"].execute(select(P6SourceCalendar))).scalars().all()
        assert len(rows) == 1 and len(rows[0].raw_fields["rows"]) == 2
        assert rows[0].day_hours is None and rows[0].name is None
        assert "duplicate_calendar_id" in rows[0].reasons
    asyncio.run(run(scenario, parsed, sha))


def test_legacy_replay_is_idempotent_preserves_all_plan_mapping_and_timestamps():
    parsed, sha = source([("r", "2", "1", "PR_FS", "0", "p1", "p1", "raw")])
    async def scenario(w):
        def protected(t):
            return (t.id, t.import_id, t.task_id, t.planned_start, t.planned_end, t.planned_duration_days,
                t.planned_quantity, t.quantity_unit, t.workpoint_id, t.mapping_status, t.align_method, t.excluded, t.updated_at)
        before = [protected(t) for t in w["tasks"]]
        import_times = (w["imp"].id, w["imp"].imported_at, w["imp"].created_at, w["imp"].updated_at)
        result = await svc.capture(w["db"], w["imp"], parsed, source="legacy_sha_replay")
        await w["db"].commit()
        assert [protected(t) for t in w["tasks"]] == before
        assert (w["imp"].id, w["imp"].imported_at, w["imp"].created_at, w["imp"].updated_at) == import_times
        assert result["source"] == "legacy_sha_replay"
        ids = list((await w["db"].execute(select(P6SourceRelation.id))).scalars())
        w["sql"].clear()
        assert await svc.capture(w["db"], w["imp"], parsed) == result
        assert writes(w) == []
        assert list((await w["db"].execute(select(P6SourceRelation.id))).scalars()) == ids
    asyncio.run(run(scenario, parsed, sha))


@pytest.mark.parametrize("lag", ["NaN", "Infinity", "invalid", "1e30", "0.1234567"])
def test_invalid_lag_rejected_before_any_capture_write(lag):
    parsed, sha = source([("r1", "2", "1", "PR_FS", "0", "p1", "p1", "raw"), ("r2", "3", "2", "PR_FS", lag, "p1", "p1", "raw")])
    async def scenario(w):
        with pytest.raises(ValidationException):
            await svc.capture(w["db"], w["imp"], parsed)
        assert writes(w) == [] and w["imp"].network_metadata is None
        assert all(t.source_snapshot is None for t in w["tasks"])
    asyncio.run(run(scenario, parsed, sha))


def test_wrong_sha_and_plain_dict_rejected_and_legacy_get_does_not_repair():
    async def scenario(w):
        with pytest.raises(ValidationException):
            await svc.capture(w["db"], w["imp"], w["parsed"], source_sha256="wrong")
        with pytest.raises(ValidationException):
            await svc.capture(w["db"], w["imp"], dict(w["parsed"]), source_sha256=w["sha"])
        out = await svc.get_network(w["db"], w["a"].id, w["imp"].id, w["tasks"][0].id)
        assert out["source_status"] == "legacy_unknown" and out["relations"] == [] and out["calendars"] == []
        assert writes(w) == []
    asyncio.run(run(scenario))


def test_export_criticality_conflict_is_not_local_cpm():
    async def scenario(w):
        t = w["tasks"][0]; t.is_critical = True; t.total_float_hours = Decimal("12")
        await w["db"].commit()
        await svc.capture(w["db"], w["imp"], w["parsed"])
        out = await svc.get_network(w["db"], w["a"].id, w["imp"].id, t.id)
        assert out["selected_task"]["criticality"]["basis"] == "p6_export"
        assert out["selected_task"]["criticality"]["potential_conflict"] is True
        assert out["selected_task"]["criticality"]["is_critical"] is True
        assert out["downstream"]["critical_path"] is None
    asyncio.run(run(scenario))


def test_real_route_permission_project_batch_task_isolation_and_get_no_writes():
    async def scenario(w):
        app = FastAPI(); app.include_router(p6.router, prefix="/p6")
        app.add_exception_handler(AppException, app_exception_handler)
        identity = {"user": w["reader"]}
        async def db(): yield w["db"]
        async def user(): return identity["user"]
        app.dependency_overrides[get_db] = db; app.dependency_overrides[get_current_user] = user
        url = f"/p6/imports/{w['imp'].id}/network"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://synthetic.test") as client:
            assert (await client.get(url, params={"project_id": str(w["a"].id), "p6_task_id": str(w["tasks"][0].id)})).status_code == 200
            assert (await client.get(url, params={"project_id": str(w["b"].id)})).status_code == 403
            identity["user"] = w["admin"]
            assert (await client.get(url, params={"project_id": str(w["b"].id)})).status_code == 404
            assert (await client.get(url, params={"project_id": str(w["a"].id), "p6_task_id": str(uuid4())})).status_code == 404
            assert (await client.get(url, params={"project_id": str(w["a"].id), "limit": 501})).status_code == 422
            identity["user"] = w["forbidden"]
            assert (await client.get(url, params={"project_id": str(w["a"].id)})).status_code == 403
        assert writes(w) == []
    asyncio.run(run(scenario))


def test_migration_038_parent_and_columns_compile_without_running_it(monkeypatch):
    # CI环境没有Alembic runtime时仍检查真实upgrade结构，op完全mock无DB连接。
    class MockOp:
        tables, columns, indexes = {}, [], []
        def get_bind(self): return SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))
        def add_column(self, table, column): self.columns.append((table, column.name))
        def create_table(self, name, *columns): self.tables[name] = columns
        def create_index(self, name, table, columns): self.indexes.append((name, table, columns))
    op = MockOp()
    monkeypatch.setitem(sys.modules, "alembic", SimpleNamespace(op=op))
    spec = importlib.util.spec_from_file_location("p6_network_migration", Path(__file__).parents[1] / "alembic/versions/038_p6_network_sources.py")
    migration = importlib.util.module_from_spec(spec); spec.loader.exec_module(migration)
    assert migration.down_revision == "037_mainline_binding"
    assert migration.revision == "038_p6_network_sources"
    migration.upgrade()
    assert ("p6_imports", "network_metadata") in op.columns
    assert ("p6_tasks", "planned_duration_hours") in op.columns
    for model in (P6SourceRelation, P6SourceCalendar):
        columns = [c for c in op.tables[model.__tablename__] if hasattr(c, "name") and c.name in model.__table__.c]
        assert {c.name for c in columns} == set(model.__table__.c.keys())
    assert len(op.indexes) == 6
    assert P6SourceRelation.__table__.c.lag_hours.type.scale == 6
    assert P6SourceCalendar.__table__.c.day_hours.nullable
    assert P6Task.__table__.c.source_snapshot.nullable
