"""C02-A只读风险反例：全部合成、独立SQLite内存库，不使用业务文件。"""
import asyncio
from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base
from app.models import Project, User, UserRole, UserProjectLink, Workpoint
from app.models.fact_ledger import ActualEntry, ActualEntryKind, SourceKind, TaskPlanMapping, WorkTask
from app.models.p6 import P6Import, P6Task, P6SourceCalendar, P6SourceRelation
from app.services.p6_risk_service import assess

AS_OF = date(2026, 10, 1)
CUTOFF = datetime(2026, 10, 1, 23, 59, 59)
OLD = datetime(2026, 9, 1, 8)


def snapshot(task_type="TT_Task", row=1):
    return {"sha256": "a" * 64, "row": {"table_row_number": row,
        "field_names": ["task_type"], "fields": {"task_type": task_type}}}


async def risk_world(scenario, *, entries=(), kind="FS", lag="0", calendar=True, milestone="TT_FinMile"):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    @event.listens_for(engine.sync_engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            project, other = Project(name="合成风险项目", code="SYN-RISK-A"), Project(name="其他合成项目", code="SYN-RISK-B")
            owner = User(username="synthetic-risk-owner", password_hash="synthetic", full_name="合成编制人", role=UserRole.technician)
            reviewer = User(username="synthetic-risk-pm", password_hash="synthetic", full_name="合成批准人", role=UserRole.project_manager)
            admin = User(username="synthetic-risk-admin", password_hash="synthetic", full_name="合成管理员", role=UserRole.admin)
            db.add_all([project, other, owner, reviewer, admin]); await db.flush()
            db.add_all([UserProjectLink(user_id=owner.id, project_id=project.id), UserProjectLink(user_id=reviewer.id, project_id=project.id)])
            plan = P6Import(project_id=project.id, file_name="synthetic.xer", sha256="a" * 64,
                imported_at=OLD, created_at=OLD, data_date=OLD.date())
            new_plan = P6Import(project_id=project.id, file_name="synthetic-new.xer", sha256="b" * 64,
                imported_at=datetime(2026, 10, 5), created_at=datetime(2026, 10, 5))
            other_plan = P6Import(project_id=other.id, file_name="other.xer", sha256="a" * 64, imported_at=OLD)
            wp = Workpoint(project_id=project.id, name="合成填筑部位")
            db.add_all([plan, new_plan, other_plan, wp]); await db.flush()
            a = P6Task(project_id=project.id, import_id=plan.id, task_id="1", task_code="A", task_name="合成填筑",
                planned_start=OLD.date(), planned_end=date(2026, 10, 2), baseline_end=date(2026, 9, 30),
                target_end=date(2026, 10, 2), calendar_id="c", total_float_hours=4, is_critical=True,
                source_snapshot=snapshot(), excluded=False)
            b = P6Task(project_id=project.id, import_id=plan.id, task_id="2", task_code="B", task_name="合成交接节点",
                calendar_id="c", source_snapshot=snapshot(milestone, 2), excluded=False)
            later = P6Task(project_id=project.id, import_id=new_plan.id, task_id="1", task_code="A", task_name="新版同编号",
                source_snapshot={"sha256": "b" * 64}, excluded=False)
            stable = WorkTask(project_id=project.id, workpoint_id=wp.id, process_code="SYN-FILL", process_name="合成填筑",
                unit="m3", target_quantity=100, source_kind=SourceKind.synthetic, created_at=OLD, updated_at=OLD)
            db.add_all([a, b, later, stable]); await db.flush()
            mapping = TaskPlanMapping(project_id=project.id, import_id=plan.id, p6_task_id=a.id,
                work_task_id=stable.id, allocation_ratio=1, confirmed_by=reviewer.id, confirmed_at=OLD)
            relation = P6SourceRelation(project_id=project.id, import_id=plan.id, source_row_number=1,
                predecessor_task_id=a.id, successor_task_id=b.id, predecessor_source_id="1", successor_source_id="2",
                relation_type=kind, relation_type_raw="PR_" + kind, lag_hours=Decimal(lag) if lag is not None else None,
                lag_raw=lag, parse_status="resolved" if lag is not None else "partial",
                reasons=[] if lag is not None else ["missing_lag"], raw_fields={"synthetic": True})
            db.add_all([mapping, relation])
            if calendar:
                db.add(P6SourceCalendar(project_id=project.id, import_id=plan.id, source_row_number=1,
                    source_calendar_id="c", name="合成12小时日历", day_hours=12, parse_status="raw_only",
                    reasons=["calendar_worktimes_not_decoded"], raw_fields={"synthetic": True}, calendar_data_raw="exception=off"))
            rows = []
            for quantity, occurrence, released in entries:
                row = ActualEntry(project_id=project.id, work_task_id=stable.id, metric_code="quantity", quantity=Decimal(quantity),
                    unit="m3", occurrence_date=occurrence, released_at=released, released_by=reviewer.id,
                    kind=ActualEntryKind.original if Decimal(quantity) >= 0 else ActualEntryKind.reversal,
                    corrects_entry_id=rows[0].id if rows and Decimal(quantity) < 0 else None,
                    release_key="synthetic-risk-" + uuid4().hex, source_kind=SourceKind.synthetic)
                db.add(row); await db.flush(); rows.append(row)
            await db.commit()
            statements = []
            event.listen(engine.sync_engine, "before_cursor_execute", lambda c, cur, sql, p, ctx, many: statements.append(sql))
            async def read(**overrides):
                return await assess(db, **{"project_id": project.id, "import_id": plan.id, "p6_task_id": a.id,
                    "as_of": AS_OF, "fact_cutoff": CUTOFF, **overrides})
            await scenario(dict(db=db, project=project, other=other, owner=owner, reviewer=reviewer, admin=admin,
                plan=plan, new_plan=new_plan, other_plan=other_plan, a=a, b=b, later=later, stable=stable,
                mapping=mapping, relation=relation, entries=rows, read=read, statements=statements))
    finally:
        await engine.dispose()


def codes(result):
    return {reason.code for reason in result.reasons}


def test_unknown_is_not_zero_and_float_stays_authoritative_reference():
    async def scenario(w):
        out = await w["read"]()
        assert out.actual.net_quantity is None and out.actual.evidence_status == "missing"
        assert "FACT_MISSING" in codes(out) and "P6_TASK_OVERDUE" not in codes(out)
        assert "P6_FLOAT_EXHAUSTED" in codes(out)
        assert out.authority.impact_days is None and out.authority.percent_gap is None
        assert out.authority.calendar_status == "raw_only"
        assert out.authority.total_float_hours == 4
    asyncio.run(risk_world(scenario))


def test_reversal_net_zero_is_known_and_uses_baseline_finish():
    async def scenario(w):
        out = await w["read"]()
        assert out.actual.net_quantity == 0 and out.actual.actual_percent == 0
        assert out.actual.evidence_status == "known" and "P6_TASK_OVERDUE" in codes(out)
        assert set(out.evidence_refs.entry_ids) == {str(row.id) for row in w["entries"]}
        assert "基线完成日 2026-09-30" in next(r.detail for r in out.reasons if r.code == "P6_TASK_OVERDUE")
    asyncio.run(risk_world(scenario, entries=[("10", AS_OF, datetime(2026, 10, 1, 8)), ("-10", AS_OF, datetime(2026, 10, 1, 9))]))


def test_occurrence_and_release_cutoff_exclude_later_information():
    async def scenario(w):
        out = await w["read"]()
        assert out.actual.net_quantity == 10
        assert out.evidence_refs.entry_ids == [str(w["entries"][0].id)]
        earlier = await w["read"](fact_cutoff=datetime(2026, 10, 1, 7))
        assert earlier.actual.net_quantity is None
    asyncio.run(risk_world(scenario, entries=[("10", AS_OF, datetime(2026, 10, 1, 8)),
        ("20", date(2026, 10, 2), datetime(2026, 10, 1, 9)), ("30", AS_OF, datetime(2026, 10, 2, 9))]))


def test_plan_unknown_at_cutoff_does_not_use_newer_same_source_id():
    async def scenario(w):
        out = await w["read"](import_id=w["new_plan"].id, p6_task_id=w["later"].id)
        assert out.import_id == str(w["new_plan"].id)
        assert not out.authority.plan_known_at_cutoff and out.actual.net_quantity is None
        assert "PLAN_NOT_KNOWN" in codes(out) and not out.successors
    asyncio.run(risk_world(scenario))


@pytest.mark.parametrize("kind,event", [("FS", "完成关联后作业开始"), ("SS", "开始关联后作业开始"),
                                      ("FF", "完成关联后作业完成"), ("SF", "开始关联后作业完成")])
def test_relation_semantics_negative_lag_and_explicit_milestone(kind, event):
    async def scenario(w):
        out = await w["read"]()
        successor = out.successors[0]
        assert event in successor.path[0].statement and successor.path[0].lag_hours == -12
        assert successor.is_milestone is True and successor.milestone_type == "finish"
        assert successor.path[0].relation_id == str(w["relation"].id)
        if kind in ("SS", "SF"):
            assert "完成落后不能直接判定" in successor.implication
        assert out.authority.forecast_finish is None
        assert any(a.code == "CHECK_MILESTONES" for a in out.manager_actions)
    asyncio.run(risk_world(scenario, kind=kind, lag="-12"))


def test_names_do_not_make_milestones_and_calendar_missing_stays_unknown():
    async def scenario(w):
        out = await w["read"]()
        assert out.successors[0].is_milestone is None
        assert out.authority.calendar_status == "missing"
        assert "该作业的工作日历出处" in out.missing_inputs
    asyncio.run(risk_world(scenario, calendar=False, milestone="UNKNOWN"))


def test_unit_mismatch_does_not_claim_delay():
    async def scenario(w):
        w["entries"][0].unit = "t"
        await w["db"].commit()
        out = await w["read"]()
        assert out.actual.evidence_status == "incomparable" and out.actual.actual_percent is None
        assert "P6_TASK_OVERDUE" not in codes(out) and "FACT_INCOMPARABLE" in codes(out)
    asyncio.run(risk_world(scenario, entries=[("10", AS_OF, datetime(2026, 10, 1, 8))]))


def test_cycles_unknown_endpoints_and_truncation_explicit():
    async def scenario(w):
        c = P6Task(project_id=w["project"].id, import_id=w["plan"].id, task_id="3", task_name="合成第三节点")
        w["db"].add(c); await w["db"].flush()
        for index, pred, succ, kind in [(2, w["b"].id, w["a"].id, "SS"), (3, w["b"].id, c.id, "FF"), (4, None, c.id, None)]:
            w["db"].add(P6SourceRelation(project_id=w["project"].id, import_id=w["plan"].id, source_row_number=index,
                predecessor_task_id=pred, successor_task_id=succ, relation_type=kind,
                parse_status="resolved" if pred else "partial", reasons=[] if pred else ["unresolved_predecessor"], raw_fields={}))
        await w["db"].commit()
        out = await w["read"](limit=1)
        assert out.network.has_cycle and out.network.truncated
        assert out.network.unresolved_relation_count == 1 and len(out.successors) == 1
        assert "NETWORK_REVIEW" in codes(out)
    asyncio.run(risk_world(scenario))


def test_target_missing_never_substitutes_one_item_or_date_curve():
    async def scenario(w):
        w["stable"].target_quantity = None
        await w["db"].commit()
        out = await w["read"]()
        assert out.actual.target_quantity is None and out.actual.actual_percent is None
        assert out.authority.plan_curve_status == "unavailable" and out.authority.percent_gap is None
        assert "PLAN_CURVE_UNAVAILABLE" in codes(out)
    asyncio.run(risk_world(scenario))


def test_mapping_confirmed_after_cutoff_is_not_historical_evidence():
    async def scenario(w):
        w["mapping"].confirmed_at = datetime(2026, 10, 2, 8)
        await w["db"].commit()
        out = await w["read"]()
        assert out.actual.net_quantity is None and out.evidence_refs.entry_ids == []
        assert out.evidence_refs.mapping_ids == [] and out.evidence_refs.work_task_ids == []
        assert "P6_TASK_OVERDUE" not in codes(out)
    asyncio.run(risk_world(scenario, entries=[("10", AS_OF, datetime(2026, 10, 1, 8))]))


def test_missing_task_unit_and_source_do_not_become_known_values():
    async def scenario(w):
        w["stable"].unit = None
        w["a"].source_snapshot = None
        w["a"].is_critical = None
        w["a"].total_float_hours = None
        await w["db"].commit()
        out = await w["read"]()
        assert out.actual.unit is None and out.actual.actual_percent is None
        assert out.authority.source_verification == "legacy_unknown"
        assert out.authority.is_critical is None and out.authority.total_float_hours is None
        assert out.severity == "info" and "P6_TASK_OVERDUE" not in codes(out)
    asyncio.run(risk_world(scenario, entries=[("10", AS_OF, datetime(2026, 10, 1, 8))]))


def test_excluded_task_does_not_create_risk_from_export_float():
    async def scenario(w):
        w["a"].excluded = True
        await w["db"].commit()
        out = await w["read"]()
        assert out.actual.evidence_status == "excluded" and out.severity == "info"
        assert not ({"P6_TASK_OVERDUE", "P6_FLOAT_EXHAUSTED"} & codes(out))
    asyncio.run(risk_world(scenario))


def test_later_data_date_does_not_promote_historical_risk_with_later_criticality():
    async def scenario(w):
        w["plan"].data_date = date(2026, 10, 2)
        await w["db"].commit()
        out = await w["read"]()
        assert "PLAN_DATA_DATE_LATER" in codes(out) and "P6_FLOAT_EXHAUSTED" not in codes(out)
        assert out.severity == "warning" and out.authority.total_float_hours == 4
    asyncio.run(risk_world(scenario, entries=[("10", AS_OF, datetime(2026, 10, 1, 8))]))


def test_transitive_milestone_path_is_auditable_not_a_delay_prediction():
    async def scenario(w):
        w["b"].source_snapshot = snapshot("TT_Task", 2)
        c = P6Task(project_id=w["project"].id, import_id=w["plan"].id, task_id="3", task_name="合成最终里程碑",
                   source_snapshot=snapshot("TT_Mile", 3))
        w["db"].add(c); await w["db"].flush()
        relation = P6SourceRelation(project_id=w["project"].id, import_id=w["plan"].id, source_row_number=2,
            predecessor_task_id=w["b"].id, successor_task_id=c.id, relation_type="SS", lag_hours=0,
            parse_status="resolved", reasons=[], raw_fields={"synthetic": True})
        w["db"].add(relation); await w["db"].commit()
        out = await w["read"]()
        node = next(s for s in out.successors if s.p6_task_id == str(c.id))
        assert node.is_milestone is True and node.milestone_type == "start"
        assert [step.relation_type for step in node.path] == ["FS", "SS"]
        assert set(out.evidence_refs.relation_ids) == {str(w["relation"].id), str(relation.id)}
        assert out.authority.impact_days is None and "延期天数尚未判定" in node.implication
    asyncio.run(risk_world(scenario))
