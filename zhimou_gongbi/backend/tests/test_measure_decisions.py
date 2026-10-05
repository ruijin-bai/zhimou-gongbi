"""C04 synthetic integration counterexamples; never uses product seed or files."""
import asyncio
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base
from app.core.exceptions import AppException, ConflictException, ForbiddenException, ValidationException
from app.models.measure_decision import MeasureDecision, MeasureDecisionReview
from app.models.fact_ledger import ActualEntry, SourceKind, TaskPlanMapping, WorkTask
from app.models.p6 import P6Import, P6Task
from app.models.issue import Issue
from app.models.operation_log import OperationLog
from app.models.warning import OutboxDelivery
from app.schemas.issue import IssueUpdate
from app.services.issue_service import IssueService
from tests.test_issue_warning_closure import _base, _create, _action

OLD = datetime(2026, 9, 1)
DAY = date(2026, 10, 1)
CUTOFF = datetime(2026, 10, 1, 23, 59, 59, tzinfo=timezone.utc)


async def _setup(db):
    ids = await _base(db)
    task = await db.get(WorkTask, ids["task"])
    task.target_quantity = Decimal("100")
    task.created_at = OLD
    plan = P6Import(project_id=ids["project"], file_name="synthetic-decision.xer", sha256="a" * 64,
        imported_at=OLD, created_at=OLD)
    db.add(plan)
    await db.flush()
    activity = P6Task(project_id=ids["project"], import_id=plan.id, task_id="synthetic-1",
        task_code="C04-A", task_name="合成方案作业", source_snapshot={"sha256": "a" * 64}, excluded=False)
    db.add(activity)
    await db.flush()
    mapping = TaskPlanMapping(project_id=ids["project"], import_id=plan.id, p6_task_id=activity.id,
        work_task_id=task.id, allocation_ratio=1, confirmed_by=ids["admin"], confirmed_at=OLD)
    db.add(mapping)
    db.add(ActualEntry(project_id=ids["project"], work_task_id=task.id, metric_code="quantity",
        quantity=Decimal("20"), unit="m", occurrence_date=date(2026, 9, 2), released_at=OLD,
        released_by=ids["admin"], release_key="synthetic-" + uuid4().hex, source_kind=SourceKind.synthetic))
    await db.flush()
    ids.update(plan=str(plan.id), activity=str(activity.id), mapping=str(mapping.id))
    await db.commit()
    return ids


def _run(case):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        @event.listens_for(engine.sync_engine, "connect")
        def transaction(connection, _):
            connection.isolation_level = None
            connection.execute("PRAGMA foreign_keys=ON")
        @event.listens_for(engine.sync_engine, "begin")
        def begin(connection):
            connection.exec_driver_sql("BEGIN")
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            async with async_sessionmaker(engine, expire_on_commit=False)() as db:
                await case(db, await _setup(db))
        finally:
            await engine.dispose()
    asyncio.run(run())


async def _raw_decision(db, ids):
    issue = await _create(db, ids, control_measures="冻结措施")
    decision = MeasureDecision(project_id=ids["project"], workpoint_id=ids["wp"], work_task_id=ids["task"],
        import_id=ids["plan"], p6_task_id=ids["activity"], issue_id=issue["id"], as_of=DAY,
        fact_cutoff=CUTOFF.replace(tzinfo=None), context_snapshot={}, context_sha256="a" * 64,
        comparison_snapshot={}, selected_option_id="one", quantity_basis="manual_assumption",
        quantity_note="合成测试", selection_reason="合成选择", review_goal="合成复查", created_by=ids["admin"],
        request_id=uuid4(), request_sha256="b" * 64)
    db.add(decision)
    await db.flush()
    return decision, issue


@pytest.mark.parametrize("operation", ["edit", "delete", "close", "return"])
def test_linked_issue_cannot_change_frozen_decision_or_bypass_review(operation):
    async def case(db, ids):
        _, issue = await _raw_decision(db, ids)
        if operation in {"close", "return"}:
            await _action(db, ids, issue["id"], "dispatch")
            await _action(db, ids, issue["id"], "start", actor=ids["tech"])
            issue = await _action(db, ids, issue["id"], "submit_review", actor=ids["tech"],
                rectification_note="合成已实施", rectification_image_id=ids["images"][1])
        with pytest.raises(ConflictException, match="决定|复查"):
            if operation == "edit":
                await IssueService.update_issue(issue["id"], IssueUpdate(expected_version=issue["version"],
                    control_measures="悄悄改成另一个措施"), db, ids["admin"])
            elif operation == "delete":
                await IssueService.delete_issue(issue["id"], db)
            else:
                await _action(db, ids, issue["id"], operation, actor=ids["reviewer"],
                    **({"review_note": "绕过决定复查", "review_image_id": ids["images"][2]} if operation == "close" else {"reason": "绕过决定复查"}))
    _run(case)


def test_decision_workflow_has_a_dedicated_service_and_http_boundary():
    from app.services import measure_decision_service as service
    from app.api.measure_decisions import router
    assert all(callable(getattr(service, name)) for name in
               ("context", "create_decision", "get_decision", "list_decisions", "by_issue", "create_review"))
    assert len(router.routes) == 6


async def _context(db, ids, **overrides):
    from app.services.measure_decision_service import context
    return await context(db, **dict(project_id=ids["project"], import_id=ids["plan"],
        p6_task_id=ids["activity"], as_of=DAY, fact_cutoff=CUTOFF, actor_id=ids["admin"]) | overrides)


async def _payload(db, ids, **changes):
    from app.schemas.measure_decision import DecisionCreate
    frozen = await _context(db, ids)
    values = dict(project_id=ids["project"], import_id=ids["plan"], p6_task_id=ids["activity"],
        work_task_id=ids["task"], as_of=DAY, fact_cutoff=CUTOFF,
        expected_context_sha256=frozen["context_sha256"], request_id=uuid4(),
        comparison={"remainingQuantity": "80", "unit": "m", "availableShifts": "10", "currency": "USD",
            "measures": [{"id": "one", "name": "合成方案甲", "productivity": "10", "preparationShifts": "1",
                "mobilizationCost": "100", "incrementalCostPerShift": "10", "basis": "岗位假设待复查"},
                {"id": "two", "name": "合成方案乙", "productivity": "20", "preparationShifts": "2",
                "mobilizationCost": None, "incrementalCostPerShift": None, "basis": "未知费用保留"}]},
        selected_option_id="one", quantity_basis="frozen_task", selection_reason="资源组织条件允许", review_goal="核对同量作业日与实际增量费用",
        issue={"title": "相同标题", "owner_id": ids["tech"], "responsibility": "施工班组",
            "discovery_image_id": ids["images"][0], "control_measures": "按所选措施实施"})
    values.update(changes)
    return DecisionCreate(**values)


async def _decision(db, ids, **changes):
    from app.services.measure_decision_service import create_decision
    return await create_decision(db, data=await _payload(db, ids, **changes), actor_id=ids["admin"])


async def _ready_decision(db, ids):
    out = await _decision(db, ids)
    await _action(db, ids, out["issue_id"], "dispatch")
    await _action(db, ids, out["issue_id"], "start", actor=ids["tech"])
    issue = await _action(db, ids, out["issue_id"], "submit_review", actor=ids["tech"],
        rectification_note="合成实施记录", rectification_image_id=ids["images"][1])
    out["issue"] = issue
    return out


def _review_data(ids, decision, **changes):
    from app.schemas.measure_decision import DecisionReviewCreate
    data = dict(request_id=uuid4(), expected_context_sha256=decision["context_sha256"],
        expected_issue_version=decision["issue"]["version"], expected_issue_round=decision["issue"]["round"],
        action="approve_review", assessment="insufficient_evidence", note="岗位独立复查，合成验收",
        review_image_id=ids["images"][2], start_date=date(2026, 10, 2), end_date=date(2026, 10, 3),
        fact_cutoff=datetime(2026, 10, 4, tzinfo=timezone.utc))
    data.update(changes)
    return DecisionReviewCreate(**data)


async def _observed(db, ids, quantity="80", unit="m", source=SourceKind.synthetic, **changes):
    row = ActualEntry(**(dict(project_id=ids["project"], work_task_id=ids["task"], metric_code="quantity",
        quantity=Decimal(quantity), unit=unit, occurrence_date=date(2026, 10, 2),
        released_at=datetime(2026, 10, 3), released_by=ids["admin"],
        source_kind=source, release_key="c04-observed-" + uuid4().hex) | changes))
    db.add(row)
    await db.flush()
    return row


def test_same_title_different_decisions_and_same_request_retry_preserve_full_snapshot():
    async def case(db, ids):
        from app.services import measure_decision_service as svc
        data = await _payload(db, ids)
        first = await svc.create_decision(db, data=data, actor_id=ids["admin"])
        retry = await svc.create_decision(db, data=data, actor_id=ids["admin"])
        second = await _decision(db, ids, selection_reason="另一个决定也应留存")
        assert retry["id"] == first["id"] and first["issue_id"] != second["issue_id"]
        assert first["comparison_snapshot"]["input"]["remainingQuantity"] == "80"
        assert first["comparison_snapshot"]["results"][1]["incremental_cost"] is None
        assert first["context_snapshot"]["task_options"][0]["ledger"]["entry_count"] == 1
        assert first["quantity_basis"] == "frozen_task"
        assert await db.scalar(select(func.count()).select_from(Issue)) == 2
        assert await db.scalar(select(func.count()).select_from(OutboxDelivery)) == 2
        assert await db.scalar(select(func.count()).select_from(OperationLog).where(OperationLog.entity_type == "measure_decision")) == 2
        with pytest.raises(ConflictException):
            await svc.create_decision(db, data=data.model_copy(update={"selection_reason": "same key changed"}), actor_id=ids["admin"])
        assert len(await svc.list_decisions(db, project_id=ids["project"], actor_id=ids["tech"], import_id=ids["plan"], p6_task_id=ids["activity"])) == 2
        assert (await svc.by_issue(db, issue_id=first["issue_id"], actor_id=ids["tech"]))["id"] == first["id"]
    _run(case)


def test_context_uses_each_mapped_task_not_p6_aggregate_and_hash_captures_evidence():
    async def case(db, ids):
        a = await _context(db, ids)
        other_task = WorkTask(project_id=ids["project"], workpoint_id=ids["wp"], process_code="second",
            metric_code="quantity", unit="m", target_quantity=200, source_kind=SourceKind.synthetic, created_at=OLD)
        db.add(other_task)
        await db.flush()
        db.add(TaskPlanMapping(project_id=ids["project"], import_id=ids["plan"], p6_task_id=ids["activity"],
            work_task_id=other_task.id, allocation_ratio=1, confirmed_by=ids["admin"], confirmed_at=OLD))
        await db.flush()
        b = await _context(db, ids)
        options = {item["id"]: item for item in b["task_options"]}
        assert options[ids["task"]]["remaining_quantity"] == "80.000"
        assert options[str(other_task.id)]["remaining_quantity"] is None
        assert a["context_sha256"] != b["context_sha256"]
        await _decision(db, ids)
        with pytest.raises(ValidationException, match="剩余量"):
            await _decision(db, ids, work_task_id=other_task.id)
    _run(case)


@pytest.mark.parametrize("mismatch", ["quantity", "unit", "source", "missing", "mapping", "context"])
def test_frozen_quantity_rejects_missing_or_mixed_basis(mismatch):
    async def case(db, ids):
        from app.services.measure_decision_service import create_decision
        data = await _payload(db, ids)
        if mismatch in {"quantity", "unit"}:
            comparison = data.comparison.model_copy(update={"remaining_quantity": Decimal("81")} if mismatch == "quantity" else {"unit": "m3"})
            data = data.model_copy(update={"comparison": comparison})
        elif mismatch == "source":
            await _observed(db, ids, "1", occurrence_date=DAY, released_at=OLD, source=SourceKind.legacy_unknown)
            data = await _payload(db, ids)
        elif mismatch == "missing":
            task = await db.get(WorkTask, ids["task"])
            task.target_quantity = None
            await db.flush()
            data = await _payload(db, ids)
        elif mismatch == "mapping":
            mapping = await db.get(TaskPlanMapping, ids["mapping"])
            mapping.superseded_at = datetime(2026, 9, 20)
            mapping.is_active = False
            await db.flush()
            data = await _payload(db, ids)
        else:
            data = data.model_copy(update={"expected_context_sha256": "0" * 64})
        with pytest.raises((ValidationException, ConflictException)):
            await create_decision(db, data=data, actor_id=ids["admin"])
        assert await db.scalar(select(func.count()).select_from(MeasureDecision)) == 0
        assert await db.scalar(select(func.count()).select_from(Issue)) == 0
    _run(case)


def test_manual_quantity_is_explicit_and_does_not_replace_frozen_task_facts():
    async def case(db, ids):
        task = await db.get(WorkTask, ids["task"])
        task.target_quantity = None
        await db.flush()
        decision = await _decision(db, ids, quantity_basis="manual_assumption", quantity_note="合成岗位估计，不是批准工程量")
        assert decision["context_snapshot"]["task_options"][0]["remaining_quantity"] is None
        assert decision["quantity_basis"] == "manual_assumption"
    _run(case)


def test_decision_failure_rolls_back_issue_audit_and_outbox_but_not_neighbors(monkeypatch):
    async def case(db, ids):
        from app.services import measure_decision_service as svc
        neighbor = await _create(db, ids, title="外层事务已做事项")
        before = await db.scalar(select(func.count()).select_from(OperationLog))
        def fail(*args):
            raise RuntimeError("synthetic audit failure")
        monkeypatch.setattr(svc, "_audit", fail)
        with pytest.raises(RuntimeError, match="synthetic"):
            await _decision(db, ids)
        assert await db.scalar(select(func.count()).select_from(MeasureDecision)) == 0
        assert await db.scalar(select(func.count()).select_from(Issue)) == 1
        assert await db.scalar(select(func.count()).select_from(OutboxDelivery)) == 1
        assert await db.scalar(select(func.count()).select_from(OperationLog)) == before
        assert (await IssueService.get_issue(neighbor["id"], db))["title"] == "外层事务已做事项"
    _run(case)


def test_outer_rollback_removes_entire_decision_transaction():
    async def case(db, ids):
        await _decision(db, ids)
        await db.rollback()
        for model in (MeasureDecision, Issue, OutboxDelivery, OperationLog):
            assert await db.scalar(select(func.count()).select_from(model)) == 0
    _run(case)


@pytest.mark.parametrize("case_name", ["cross_project", "technician", "inactive", "wrong_owner", "wrong_image"])
def test_decision_project_role_owner_and_image_boundaries(case_name):
    async def case(db, ids):
        from app.services import measure_decision_service as svc
        from app.models.project import Project
        data = await _payload(db, ids)
        actor = ids["admin"]
        if case_name == "cross_project": actor = ids["outsider"]
        elif case_name == "technician": actor = ids["tech"]
        elif case_name == "inactive":
            project = await db.get(Project, ids["project"])
            project.is_active = False
            await db.flush()
        else:
            key, value = ("owner_id", ids["outsider"]) if case_name == "wrong_owner" else ("discovery_image_id", ids["wrong_image"])
            data = data.model_copy(update={"issue": data.issue.model_copy(update={key: value})})
        with pytest.raises(AppException):
            await svc.create_decision(db, data=data, actor_id=actor)
        assert await db.scalar(select(func.count()).select_from(MeasureDecision)) == 0
        assert await db.scalar(select(func.count()).select_from(Issue)) == 0
    _run(case)


def test_review_freezes_separate_ledger_and_reported_values_with_exact_differences():
    async def case(db, ids):
        from app.services import measure_decision_service as svc
        decision = await _ready_decision(db, ids)
        entry = await _observed(db, ids)
        data = _review_data(ids, decision, assessment="observed_improvement", production_shifts=6,
            preparation_shifts=1, cost_amount="150", currency="USD", cost_scope="incremental_same_basis",
            measurement_basis="合成批准日报与费用登记逐项核对")
        out = await svc.create_review(db, decision_id=decision["id"], data=data, actor_id=ids["reviewer"])
        assert out["issue"]["status"] == "closed" and len(out["reviews"]) == 1
        review = out["reviews"][0]
        assert review["issue_version"] == 4 and review["issue_round"] == 1
        snapshot = review["snapshot"]
        assert snapshot["observation"]["ledger"]["entry_ids"] == [str(entry.id)]
        assert snapshot["reported"]["authority"] == "operator_reported"
        assert snapshot["reported"]["cost_scope"] == "incremental_same_basis"
        assert any("真实实施起止时点尚未独立证明" in gap for gap in snapshot["comparison"]["gaps"])
        assert Decimal(snapshot["comparison"]["production_shifts_delta"]) == -2
        assert Decimal(snapshot["comparison"]["total_shifts_delta"]) == -2
        assert Decimal(snapshot["comparison"]["cost_delta"]) == -30
        assert "不证明因果" in snapshot["comparison"]["notice"]
        retry = await svc.create_review(db, decision_id=decision["id"], data=data, actor_id=ids["reviewer"])
        assert retry["reviews"] == out["reviews"]
        with pytest.raises(ConflictException):
            await svc.create_review(db, decision_id=decision["id"], data=data.model_copy(update={"note": "changed"}), actor_id=ids["reviewer"])
    _run(case)


@pytest.mark.parametrize("mismatch", ["quantity", "unit", "source", "currency", "unknown", "after_cutoff"])
def test_review_does_not_fabricate_differences_or_improvement(mismatch):
    async def case(db, ids):
        from app.services import measure_decision_service as svc
        decision = await _ready_decision(db, ids)
        if mismatch != "unknown":
            await _observed(db, ids, quantity="79" if mismatch == "quantity" else "80",
                unit="m3" if mismatch == "unit" else "m",
                source=SourceKind.legacy_unknown if mismatch == "source" else SourceKind.synthetic,
                **({"released_at": datetime(2026, 10, 5)} if mismatch == "after_cutoff" else {}))
        data = _review_data(ids, decision, cost_amount=0, currency="EUR" if mismatch == "currency" else "USD",
            cost_scope="incremental_same_basis", measurement_basis="明确人工记录为零")
        bad = data.model_copy(update={"assessment": "observed_improvement"})
        with pytest.raises(ValidationException, match="改善依据"):
            await svc.create_review(db, decision_id=decision["id"], data=bad, actor_id=ids["reviewer"])
        out = await svc.create_review(db, decision_id=decision["id"], data=data, actor_id=ids["reviewer"])
        comparison = out["reviews"][0]["snapshot"]["comparison"]
        assert comparison["cost_delta"] is None and comparison["production_shifts_delta"] is None
        assert comparison["gaps"]
        assert out["issue"]["status"] == "closed"  # Closure explicitly does not imply measured improvement.
    _run(case)


@pytest.mark.parametrize("invalid", ["version", "round", "hash", "owner", "image", "missing_image"])
def test_review_current_round_scope_independence_and_evidence(invalid):
    async def case(db, ids):
        from app.services import measure_decision_service as svc
        from app.models.user import User, UserRole
        decision = await _ready_decision(db, ids)
        changes = {"version": {"expected_issue_version": 3}, "round": {"expected_issue_round": 2},
            "hash": {"expected_context_sha256": "0" * 64}, "image": {"review_image_id": ids["wrong_image"]},
            "missing_image": {"review_image_id": None}}
        actor = ids["reviewer"]
        if invalid == "owner":
            owner = await db.get(User, ids["tech"])
            owner.role = UserRole.project_manager
            await db.flush()
            actor = ids["tech"]
        if invalid == 'missing_image':
            # Current approved policy: optional photos never block independent closure.
            out=await svc.create_review(db,decision_id=decision['id'],data=_review_data(ids,decision,review_image_id=None),actor_id=actor)
            assert await db.scalar(select(func.count()).select_from(MeasureDecisionReview))==1
            assert out['issue']['status']=='closed' and out['reviews'][0]['review_image_id'] is None
            assert out['reviews'][0]['created_by']==actor
            return
        with pytest.raises(AppException):
            await svc.create_review(db, decision_id=decision["id"], data=_review_data(ids, decision, **changes.get(invalid, {})), actor_id=actor)
        assert await db.scalar(select(func.count()).select_from(MeasureDecisionReview)) == 0
        assert (await IssueService.get_issue(decision["issue_id"], db))["status"] == "resolved"
    _run(case)


def test_return_new_round_and_reopen_keep_old_review_immutable():
    async def case(db, ids):
        from app.services import measure_decision_service as svc
        out = await _ready_decision(db, ids)
        out = await svc.create_review(db, decision_id=out["id"], data=_review_data(ids, out, action="return_review", review_image_id=None), actor_id=ids["reviewer"])
        assert out["issue"]["status"] == "rectifying" and out["issue"]["round"] == 2
        first = out["reviews"][0]
        out["issue"] = await _action(db, ids, out["issue_id"], "submit_review", actor=ids["tech"], rectification_note="第二轮", rectification_image_id=ids["images"][3])
        out = await svc.create_review(db, decision_id=out["id"], data=_review_data(ids, out, review_image_id=ids["images"][4]), actor_id=ids["reviewer"])
        assert len(out["reviews"]) == 2 and out["reviews"][0] == first
        await _action(db, ids, out["issue_id"], "reopen", actor=ids["reviewer"], reason="复查后再次发现问题")
        assert (await svc.get_decision(db, decision_id=out["id"], actor_id=ids["tech"]))["issue"]["round"] == 3
    _run(case)


def test_review_failure_rolls_back_review_transition_audit_and_outbox(monkeypatch):
    async def case(db, ids):
        from app.services import measure_decision_service as svc
        decision = await _ready_decision(db, ids)
        counts = [await db.scalar(select(func.count()).select_from(model)) for model in (OperationLog, OutboxDelivery)]
        def fail(*args): raise RuntimeError("synthetic review failure")
        monkeypatch.setattr(svc, "_audit", fail)
        with pytest.raises(RuntimeError):
            await svc.create_review(db, decision_id=decision["id"], data=_review_data(ids, decision), actor_id=ids["reviewer"])
        assert await db.scalar(select(func.count()).select_from(MeasureDecisionReview)) == 0
        assert (await IssueService.get_issue(decision["issue_id"], db))["version"] == 4
        assert [await db.scalar(select(func.count()).select_from(model)) for model in (OperationLog, OutboxDelivery)] == counts
    _run(case)


def test_http_schema_auth_scope_full_readback_and_no_public_review_bypass():
    async def case(db, ids):
        import httpx
        from fastapi import FastAPI
        from app.api.measure_decisions import router
        from app.api.issues import router as issues_router
        from app.core.exceptions import app_exception_handler
        from app.dependencies import get_db, get_current_user
        from app.models.user import User
        app = FastAPI()
        app.include_router(router, prefix="/decisions")
        app.include_router(issues_router, prefix="/issues")
        app.add_exception_handler(AppException, app_exception_handler)
        identity = {"id": ids["admin"]}
        async def user(): return await db.get(User, identity["id"])
        async def session(): yield db
        app.dependency_overrides[get_current_user] = user
        app.dependency_overrides[get_db] = session
        params = dict(project_id=ids["project"], import_id=ids["plan"], p6_task_id=ids["activity"], as_of=DAY.isoformat(), fact_cutoff=CUTOFF.isoformat())
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://synthetic") as client:
            result = await client.get("/decisions/context", params=params)
            assert result.status_code == 200 and result.headers["cache-control"] == "private, no-store"
            assert (await client.get("/decisions/context", params=params | {"fact_cutoff": "2026-10-01T12:00:00"})).status_code == 422
            assert (await client.get("/decisions/context", params=params | {"fact_cutoff": "1790000000"})).status_code == 422
            data = (await _payload(db, ids)).model_dump(mode="json", by_alias=True)
            assert (await client.post("/decisions", json=data | {"client_result": {}})).status_code == 422
            response = await client.post("/decisions", json=data)
            assert response.status_code == 200, response.text
            decision = response.json()["data"]
            assert (await client.get("/decisions", params={"project_id": ids["project"]})).json()["data"][0]["id"] == decision["id"]
            identity["id"] = ids["tech"]
            assert (await client.get(f"/decisions/by-issue/{decision['issue_id']}")).json()["data"]["id"] == decision["id"]
            assert (await client.post("/decisions", json=data)).status_code == 403
            identity["id"] = ids["outsider"]
            assert (await client.get(f"/decisions/{decision['id']}")).status_code == 403
            assert (await client.get(f"/decisions/by-issue/{decision['issue_id']}")).status_code == 403
            identity["id"] = ids["admin"]
            await _action(db, ids, decision["issue_id"], "dispatch")
            await _action(db, ids, decision["issue_id"], "start", actor=ids["tech"])
            decision["issue"] = await _action(db, ids, decision["issue_id"], "submit_review", actor=ids["tech"], rectification_note="合成提交", rectification_image_id=ids["images"][1])
            identity["id"] = ids["reviewer"]
            bypass = await client.post(f"/issues/{decision['issue_id']}/transition", json={"action": "approve_review", "expected_version": 4, "review_note": "不能绕过", "review_image_id": ids["images"][2], "_decision_review_id": str(uuid4())})
            assert bypass.status_code == 409
            review = _review_data(ids, decision).model_dump(mode="json")
            assert (await client.post(f"/decisions/{decision['id']}/reviews", json=review | {"expected_issue_version": True})).status_code == 422
            reviewed = await client.post(f"/decisions/{decision['id']}/reviews", json=review)
            assert reviewed.status_code == 200, reviewed.text
            assert reviewed.json()["data"]["issue"]["status"] == "closed"
            del app.dependency_overrides[get_current_user]
            assert (await client.get(f"/decisions/{decision['id']}")).status_code == 401
    _run(case)


def test_context_restores_configuration_and_excludes_later_occurrence_or_release():
    async def case(db, ids):
        import json
        from app.services.task_configuration_service import task_dict
        task = await db.get(WorkTask, ids["task"])
        before = task_dict(task)
        initial = await _context(db, ids)
        task.target_quantity = 150
        db.add(OperationLog(entity_type="work_task", entity_id=task.id, action="configure",
            operator_id=ids["admin"], created_at=datetime(2026, 10, 2),
            remark=json.dumps({"before": before, "after": task_dict(task)})))
        await _observed(db, ids, "30", occurrence_date=DAY, released_at=datetime(2026, 10, 2))
        await _observed(db, ids, "40", occurrence_date=date(2026, 10, 2), released_at=OLD)
        current = await _context(db, ids)
        assert current["task_options"] == initial["task_options"]
        assert current["context_sha256"] == initial["context_sha256"]
    _run(case)


@pytest.mark.parametrize("changes", [
    {"start_date": DAY}, {"fact_cutoff": datetime(2026, 9, 30, tzinfo=timezone.utc)},
    {"end_date": date(2026, 10, 6)}, {"assessment": "not_improved"},
])
def test_review_cannot_relabel_predecision_facts_or_unknown_as_measured_result(changes):
    async def case(db, ids):
        from app.services import measure_decision_service as svc
        decision = await _ready_decision(db, ids)
        with pytest.raises(ValidationException):
            await svc.create_review(db, decision_id=decision["id"], actor_id=ids["reviewer"], data=_review_data(ids, decision, **changes))
        assert await db.scalar(select(func.count()).select_from(MeasureDecisionReview)) == 0
    _run(case)


def test_reported_half_working_day_is_retained_without_rounding_or_claiming_causality():
    async def case(db, ids):
        from app.services import measure_decision_service as svc
        decision = await _ready_decision(db, ids)
        await _observed(db, ids)
        result = await svc.create_review(db, decision_id=decision["id"], actor_id=ids["reviewer"],
            data=_review_data(ids, decision, production_shifts="6.5", preparation_shifts="0.5",
                measurement_basis="合成岗位工时逐项折算半日", assessment="observed_improvement"))
        await db.commit()
        reread = await svc.get_decision(db, decision_id=result["id"], actor_id=ids["tech"])
        assert reread["reviews"] == result["reviews"]
        review = reread["reviews"][0]
        assert review["production_shifts"] == "6.5" and review["preparation_shifts"] == "0.5"
        assert review["snapshot"]["comparison"]["production_shifts_delta"] == "-1.5"
        assert review["snapshot"]["comparison"]["total_shifts_delta"] == "-2"
        assert review["snapshot"]["comparison"]["cost_delta"] is None
    _run(case)


def test_review_differences_preserve_small_remainder_in_large_explicit_assumption():
    from decimal import localcontext
    from app.services.measure_decision_service import _difference
    # A tiny positive rate can yield a very large comparison duration. The
    # actual half-day must survive comparison instead of rounding into equality.
    with localcontext() as context:
        context.prec = 6
        assert str(_difference("6.5", "800000000000000000000000000000")) == "-799999999999999999999999999993.5"
        assert str(_difference("150", "8000000000000000000000000000100")) == "-7999999999999999999999999999950"


def test_exact_task_dictionary_does_not_round_numeric_target_through_float():
    from types import SimpleNamespace
    from app.models.fact_ledger import WorkTaskStatus
    from app.services.task_configuration_service import task_dict
    task = SimpleNamespace(id=uuid4(), project_id=uuid4(), workpoint_id=uuid4(), process_code="exact",
        process_name=None, metric_code="quantity", unit="m", target_quantity=Decimal("99999999999999.999"),
        unit_price=Decimal("1234567890123456.78"), currency="USD", price_basis="synthetic", status=WorkTaskStatus.open)
    exact = task_dict(task, exact_numbers=True)
    assert exact["target_quantity"] == "99999999999999.999"
    assert Decimal(exact["target_quantity"]) - Decimal("20") == Decimal("99999999999979.999")
    assert exact["unit_price"] == "1234567890123456.78"
    assert isinstance(task_dict(task)["target_quantity"], float)


def test_legacy_float_audit_marks_irrecoverable_target_unknown():
    async def case(db, ids):
        import json
        from app.services.task_configuration_service import task_dict, task_config_at
        task = await db.get(WorkTask, ids["task"])
        historical = task_dict(task)
        historical["target_quantity"] = float(Decimal("99999999999999.999"))
        db.add(OperationLog(entity_type="work_task", entity_id=task.id, action="configure",
            operator_id=ids["admin"], created_at=datetime(2026, 10, 2),
            remark=json.dumps({"before": historical, "after": task_dict(task)})))
        await db.flush()
        exact = await task_config_at(db, task, CUTOFF.replace(tzinfo=None), exact_numbers=True)
        assert exact["target_quantity"] is None
        assert any("target_quantity" in gap for gap in exact["precision_gaps"])
        frozen = await _context(db, ids)
        assert frozen["task_options"][0]["remaining_quantity"] is None
        assert frozen["task_options"][0]["precision_gaps"]
        assert isinstance((await task_config_at(db, task, CUTOFF.replace(tzinfo=None)))["target_quantity"], float)
    _run(case)


@pytest.mark.parametrize("scope", ["total_cost", "unspecified"])
def test_reported_total_or_unconfirmed_cost_cannot_become_incremental_savings(scope):
    async def case(db, ids):
        from app.services import measure_decision_service as svc
        decision = await _ready_decision(db, ids)
        await _observed(db, ids)
        data = _review_data(ids, decision, cost_amount="150", currency="USD", cost_scope=scope,
            measurement_basis="岗位实际费用记录，其口径不可冒称同口径增量", assessment="observed_improvement")
        with pytest.raises(ValidationException, match="改善依据"):
            await svc.create_review(db, decision_id=decision["id"], actor_id=ids["reviewer"], data=data)
        result = await svc.create_review(db, decision_id=decision["id"], actor_id=ids["reviewer"],
            data=data.model_copy(update={"assessment": "insufficient_evidence"}))
        snapshot = result["reviews"][0]["snapshot"]
        assert snapshot["reported"]["cost_scope"] == scope
        assert snapshot["reported"]["cost_amount"] == "150"
        assert snapshot["comparison"]["cost_delta"] is None
        assert any("费用口径" in gap for gap in snapshot["comparison"]["gaps"])
    _run(case)


def test_task_update_audit_preserves_exact_strings_and_legacy_numeric_response():
    async def case(db, ids):
        import json
        from app.schemas.fact_ledger import WorkTaskUpdate
        from app.services.task_configuration_service import TaskConfigurationService, task_config_at
        before_stamp = datetime.now(timezone.utc).replace(tzinfo=None)
        response = await TaskConfigurationService.update_task(db, task_id=ids["task"], actor_id=ids["admin"],
            data=WorkTaskUpdate(target_quantity=Decimal("123456789.123"), unit_price=Decimal("12345678.91"),
                currency="USD", price_basis="合成单价明确依据", reason="合成审计精度"))
        assert isinstance(response["target_quantity"], float) and isinstance(response["unit_price"], float)
        row = await db.scalar(select(OperationLog).where(OperationLog.entity_type == "work_task", OperationLog.action == "configure"))
        audit = json.loads(row.remark)
        assert audit["before"]["target_quantity"] == "100"
        assert audit["after"]["target_quantity"] == "123456789.123"
        assert audit["after"]["unit_price"] == "12345678.91"
        task = await db.get(WorkTask, ids["task"])
        historical = await task_config_at(db, task, before_stamp, exact_numbers=True)
        assert historical["target_quantity"] == "100" and historical["unit_price"] is None
        assert isinstance((await task_config_at(db, task, before_stamp))["target_quantity"], float)
    _run(case)


def test_future_explicit_mapping_does_not_remove_known_legacy_option_or_change_its_hash():
    async def case(db, ids):
        mapping = await db.get(TaskPlanMapping, ids["mapping"])
        # This synthetic fixture begins with only an explicitly confirmed legacy mapping.
        await db.delete(mapping)
        activity = await db.get(P6Task, ids["activity"])
        activity.work_task_id = ids["task"]
        activity.mapping_status = "confirmed"
        activity.mapping_confirmed_at = OLD
        activity.mapping_confirmed_by = ids["admin"]
        await db.flush()
        before = await _context(db, ids)
        assert len(before["task_options"]) == 1
        db.add(TaskPlanMapping(project_id=ids["project"], import_id=ids["plan"], p6_task_id=ids["activity"],
            work_task_id=ids["task"], allocation_ratio=1, confirmed_by=ids["admin"],
            confirmed_at=datetime(2026, 10, 5)))
        await db.flush()
        after = await _context(db, ids)
        assert after["task_options"] == before["task_options"]
        assert after["context_sha256"] == before["context_sha256"]
    _run(case)
