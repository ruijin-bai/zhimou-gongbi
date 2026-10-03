"""Actual PostgreSQL concurrency and immutable evidence on an owned target."""
import asyncio
import os

import pytest

if not os.environ.get("ZHIMOU_TEST_PG_DSN") or os.environ.get("ZHIMOU_TEST_SYNTHETIC_FIXTURES") != "1":
    pytest.skip("requires owned PostgreSQL with synthetic opt-in", allow_module_level=True)

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app import database
from app.core.exceptions import ConflictException
from app.models.measure_decision import MeasureDecision, MeasureDecisionReview
from app.models.issue import Issue
from app.models.operation_log import OperationLog
from app.models.warning import OutboxDelivery
from app.services import measure_decision_service as service
from tests.test_notification_gateway_pg import _owned_target
from tests.test_measure_decisions import _setup, _payload, _ready_decision, _review_data


async def _scenario(*, review=False):
    target = _owned_target()
    async with database.async_session_factory() as db:
        actual = (await db.execute(text("SELECT current_database(), current_user"))).one()
        assert actual == (target.database, target.username)
        ids = await _setup(db)
        prepared = await _ready_decision(db, ids) if review else await _payload(db, ids)
        await db.commit()
        return ids, prepared


async def _counts(db, ids):
    return {
        "decisions": await db.scalar(select(func.count()).select_from(MeasureDecision).where(MeasureDecision.project_id == ids["project"])),
        "reviews": await db.scalar(select(func.count()).select_from(MeasureDecisionReview).where(MeasureDecisionReview.project_id == ids["project"])),
        "issues": await db.scalar(select(func.count()).select_from(Issue).where(Issue.project_id == ids["project"])),
        "outbox": await db.scalar(select(func.count()).select_from(OutboxDelivery).where(OutboxDelivery.project_id == ids["project"])),
        "audits": await db.scalar(select(func.count()).select_from(OperationLog).where(
            OperationLog.entity_type == "measure_decision", OperationLog.operator_id.in_([ids["admin"], ids["reviewer"]]))),
    }


async def _blocked(waiter, holder):
    async with database.async_session_factory() as observer:
        deadline = asyncio.get_running_loop().time() + 6
        while asyncio.get_running_loop().time() < deadline:
            queue, seen = [waiter], set()
            while queue:
                current = queue.pop()
                if current in seen:
                    continue
                seen.add(current)
                blockers = await observer.scalar(text("SELECT pg_blocking_pids(:pid)"), {"pid": current})
                if holder in blockers:
                    return
                queue.extend(blockers)
            await asyncio.sleep(.015)
    pytest.fail("PostgreSQL did not report the expected decision/issue lock wait")


async def _race(table, row_id, operation):
    # Only constant table names from these tests; no original connection/IDs.
    assert table in {"projects", "issues"}
    pending, pids = [], {}
    ready = [asyncio.Event(), asyncio.Event()]
    async def request(index):
        async with database.async_session_factory() as db:
            try:
                await db.execute(text("SET LOCAL statement_timeout = '12s'"))
                pids[index] = await db.scalar(text("SELECT pg_backend_pid()"))
                ready[index].set()
                try:
                    result = await operation(db, index)
                    await db.commit()
                    return {"code": 200, "result": result}
                except ConflictException as exc:
                    await db.rollback()
                    assert exc.code == 409
                    return {"code": 409}
            finally:
                await db.rollback()
    try:
        async with database.async_session_factory() as holder:
            holder_pid = await holder.scalar(text("SELECT pg_backend_pid()"))
            await holder.execute(text("SELECT id FROM " + table + " WHERE id=CAST(:id AS uuid) FOR UPDATE"), {"id": row_id})
            pending = [asyncio.create_task(request(i)) for i in range(2)]
            await asyncio.wait_for(asyncio.gather(*(item.wait() for item in ready)), 6)
            await asyncio.gather(*(_blocked(pids[i], holder_pid) for i in range(2)))
            await holder.rollback()
        return await asyncio.wait_for(asyncio.gather(*pending), 15)
    finally:
        for item in pending:
            if not item.done():
                item.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


@pytest.mark.parametrize("mode", ["same_request", "same_title", "conflicting_content"])
def test_real_project_lock_serializes_atomic_decision_requests(mode):
    async def run():
        from uuid import uuid4
        ids, data = await _scenario()
        second = data if mode == "same_request" else data.model_copy(update={
            "selection_reason": "第二项独立选择",
            **({"request_id": uuid4()} if mode == "same_title" else {})})
        async def operation(db, index):
            return await service.create_decision(db, data=(data, second)[index], actor_id=ids["admin"])
        results = await _race("projects", ids["project"], operation)
        assert sorted(item["code"] for item in results) == ([200, 409] if mode == "conflicting_content" else [200, 200])
        if mode == "same_request":
            assert results[0]["result"]["id"] == results[1]["result"]["id"]
        if mode == "same_title":
            assert results[0]["result"]["issue_id"] != results[1]["result"]["issue_id"]
        async with database.async_session_factory() as db:
            expected = 2 if mode == "same_title" else 1
            assert await _counts(db, ids) == dict(decisions=expected, reviews=0, issues=expected, outbox=expected, audits=expected)
    asyncio.run(run())


@pytest.mark.parametrize("same_request", [True, False])
def test_real_issue_lock_review_retry_and_compare_and_swap(same_request):
    async def run():
        from uuid import uuid4
        ids, decision = await _scenario(review=True)
        data = _review_data(ids, decision)
        second = data if same_request else data.model_copy(update={"request_id": uuid4()})
        async def operation(db, index):
            return await service.create_review(db, decision_id=decision["id"],
                data=(data, second)[index], actor_id=ids["reviewer"])
        results = await _race("issues", decision["issue_id"], operation)
        assert sorted(item["code"] for item in results) == ([200, 200] if same_request else [200, 409])
        async with database.async_session_factory() as db:
            issue = await db.get(Issue, decision["issue_id"])
            assert issue.status.value == "closed" and issue.version == 5 and issue.round == 1
            counts = await _counts(db, ids)
            assert counts["decisions"] == counts["reviews"] == counts["issues"] == 1
            assert counts["audits"] == 2
            assert counts["outbox"] == 5
            assert await db.scalar(select(func.count()).select_from(OutboxDelivery).where(
                OutboxDelivery.event_key == f"issue:{issue.id}:5:close")) == 1
            rows = (await db.execute(select(MeasureDecisionReview).where(MeasureDecisionReview.decision_id == decision["id"]))).scalars().all()
            assert rows[0].assessment == "insufficient_evidence" and rows[0].issue_version == 4
    asyncio.run(run())


@pytest.mark.parametrize("table,operation", [
    (table, operation) for table in ("measure_decisions", "measure_decision_reviews") for operation in ("UPDATE", "DELETE")])
def test_native_append_only_triggers_reject_even_raw_sql(table, operation):
    async def run():
        ids, decision = await _scenario(review=True)
        async with database.async_session_factory() as db:
            reviewed = await service.create_review(db, decision_id=decision["id"], actor_id=ids["reviewer"], data=_review_data(ids, decision))
            await db.commit()
            row_id = decision["id"] if table == "measure_decisions" else reviewed["reviews"][0]["id"]
            field = "selection_reason" if table == "measure_decisions" else "note"
            sql = ("UPDATE " + table + " SET " + field + "=" + field if operation == "UPDATE" else "DELETE FROM " + table) + " WHERE id=CAST(:id AS uuid)"
            with pytest.raises(IntegrityError) as failed:
                async with db.begin_nested():
                    await db.execute(text(sql), {"id": row_id})
            assert failed.value.orig.sqlstate == "23514"
            assert await db.scalar(text("SELECT count(*) FROM " + table + " WHERE id=CAST(:id AS uuid)"), {"id": row_id}) == 1
    asyncio.run(run())


@pytest.mark.parametrize("table,key", [("issues", "issue_id"), ("work_tasks", "task"), ("p6_imports", "plan"), ("p6_tasks", "activity")])
def test_native_restrict_foreign_keys_preserve_decision_dependencies(table, key):
    async def run():
        ids, data = await _scenario()
        async with database.async_session_factory() as db:
            decision = await service.create_decision(db, data=data, actor_id=ids["admin"])
            await db.commit()
            row_id = decision["issue_id"] if key == "issue_id" else ids[key]
            with pytest.raises(IntegrityError) as failed:
                async with db.begin_nested():
                    await db.execute(text("DELETE FROM " + table + " WHERE id=CAST(:id AS uuid)"), {"id": row_id})
            assert failed.value.orig.sqlstate == "23503"
            assert await db.get(MeasureDecision, decision["id"]) is not None
    asyncio.run(run())


def test_failed_decision_audit_rolls_back_issue_outbox_and_decision(monkeypatch):
    async def run():
        ids, data = await _scenario()
        def reject(*args, **kwargs):
            raise RuntimeError("synthetic audit storage failure")
        monkeypatch.setattr(service, "_audit", reject)
        async with database.async_session_factory() as db:
            with pytest.raises(RuntimeError, match="synthetic audit"):
                await service.create_decision(db, data=data, actor_id=ids["admin"])
            await db.commit()
        async with database.async_session_factory() as db:
            assert await _counts(db, ids) == dict(decisions=0, reviews=0, issues=0, outbox=0, audits=0)
    asyncio.run(run())


def test_failed_review_audit_rolls_back_review_transition_and_notification(monkeypatch):
    async def run():
        ids, decision = await _scenario(review=True)
        def reject(*args, **kwargs):
            raise RuntimeError("synthetic review audit failure")
        monkeypatch.setattr(service, "_audit", reject)
        async with database.async_session_factory() as db:
            before = await _counts(db, ids)
            with pytest.raises(RuntimeError, match="synthetic review audit"):
                await service.create_review(db, decision_id=decision["id"], data=_review_data(ids, decision), actor_id=ids["reviewer"])
            await db.commit()
        async with database.async_session_factory() as db:
            assert await _counts(db, ids) == before
            issue = await db.get(Issue, decision["issue_id"])
            assert issue.status.value == "resolved" and issue.version == 4 and issue.round == 1
    asyncio.run(run())


def test_schema_reader_preserves_declared_composite_key_order():
    async def run():
        from tools.pg_schema_diff import _pg_schema
        _owned_target()
        async with database.async_session_factory() as db:
            # PostgreSQL transactional DDL is rolled back; no extra table enters a backup.
            await db.execute(text("CREATE TABLE public.c04_schema_source (a integer, b integer, UNIQUE (b,a))"))
            await db.execute(text("CREATE TABLE public.c04_schema_child (a integer, b integer, FOREIGN KEY (b,a) REFERENCES public.c04_schema_source (b,a))"))
            await db.execute(text("CREATE INDEX c04_schema_reverse ON public.c04_schema_child (b,a)"))
            connection = await db.connection()
            raw = await connection.get_raw_connection()
            result = await _pg_schema(raw.driver_connection)
            assert result["c04_schema_source"]["uniques"] == {("b", "a")}
            assert result["c04_schema_child"]["fks"] == {("b,a", "c04_schema_source", "b,a", "NO ACTION")}
            assert result["c04_schema_child"]["indexes"]["c04_schema_reverse"] == ("b", "a")
            await db.rollback()
    asyncio.run(run())


@pytest.mark.parametrize("history", ["current_exact", "historical_exact", "historical_float_ambiguous"])
def test_native_decimal_task_quantity_is_exact_or_explicitly_unknown(history):
    async def run():
        import json
        from datetime import datetime
        from decimal import Decimal
        from app.models.fact_ledger import WorkTask
        from app.services.task_configuration_service import task_dict
        from tests.test_measure_decisions import _context
        ids, _ = await _scenario()
        exact = Decimal("99999999999999.999")  # Valid legacy Numeric(18,3), not a new API limit.
        async with database.async_session_factory() as db:
            task = await db.get(WorkTask, ids["task"])
            if history == "current_exact":
                task.target_quantity = exact
            else:
                before = task_dict(task)
                before["target_quantity"] = str(exact) if history == "historical_exact" else float(exact)
                task.target_quantity = Decimal("150")
                db.add(OperationLog(entity_type="work_task", entity_id=task.id, action="configure",
                    operator_id=ids["admin"], created_at=datetime(2026, 10, 2),
                    remark=json.dumps({"before": before, "after": task_dict(task)})))
            await db.commit()
        async with database.async_session_factory() as db:
            frozen = await _context(db, ids)
            option = frozen["task_options"][0]
            if history == "historical_float_ambiguous":
                assert option["remaining_quantity"] is None and option["precision_gaps"]
            else:
                assert Decimal(option["remaining_quantity"]) == exact - Decimal("20")
                assert Decimal(option["configuration"]["target_quantity"]) == exact
    asyncio.run(run())


@pytest.mark.parametrize("scope", ["incremental_same_basis", "total_cost", "unspecified"])
def test_native_cost_scope_preserves_amount_without_inventing_comparability(scope):
    async def run():
        from decimal import Decimal
        from app.core.exceptions import ValidationException
        from tests.test_measure_decisions import _observed
        ids, decision = await _scenario(review=True)
        async with database.async_session_factory() as db:
            await _observed(db, ids)
            data = _review_data(ids, decision, cost_amount="150", currency="USD", cost_scope=scope,
                measurement_basis="合成费用范围声明与岗位记录", assessment="observed_improvement")
            if scope != "incremental_same_basis":
                with pytest.raises(ValidationException):
                    await service.create_review(db, decision_id=decision["id"], data=data, actor_id=ids["reviewer"])
                assert await db.scalar(select(func.count()).select_from(MeasureDecisionReview).where(
                    MeasureDecisionReview.decision_id == decision["id"])) == 0
                data = data.model_copy(update={"assessment": "insufficient_evidence"})
            result = await service.create_review(db, decision_id=decision["id"], data=data, actor_id=ids["reviewer"])
            await db.commit()
        async with database.async_session_factory() as db:
            saved = await service.get_decision(db, decision_id=decision["id"], actor_id=ids["reviewer"])
            review = saved["reviews"][0]
            assert Decimal(review["cost_amount"]) == Decimal("150")
            assert review["snapshot"]["reported"]["cost_scope"] == scope
            delta = review["snapshot"]["comparison"]["cost_delta"]
            assert Decimal(delta) == Decimal("-30") if scope == "incremental_same_basis" else delta is None
            assert result["id"] == saved["id"]
    asyncio.run(run())


def test_native_schema_and_exact_append_only_guards():
    async def run():
        _owned_target()
        async with database.async_session_factory() as db:
            assert await db.scalar(text("SELECT version_num FROM alembic_version")) == "046_measure_decisions"
            rows = (await db.execute(text("SELECT table_name, udt_name FROM information_schema.columns WHERE table_schema='public' AND column_name='id' AND table_name IN ('measure_decisions','measure_decision_reviews')"))).all()
            assert set(rows) == {("measure_decisions", "uuid"), ("measure_decision_reviews", "uuid")}
            rows = (await db.execute(text("SELECT c.relname,t.tgname,p.proname,t.tgtype,t.tgenabled::text FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_proc p ON p.oid=t.tgfoid WHERE NOT t.tgisinternal AND c.relname IN ('measure_decisions','measure_decision_reviews')"))).all()
            assert len(rows) == 2
            for table, trigger, function, kind, enabled in rows:
                assert trigger == "trg_" + table + "_append_only"
                assert function == "zhimou_measure_decision_append_only" and kind == 27 and enabled in {"O", "A"}
            rows = (await db.execute(text("SELECT child.relname, ca.attname, parent.relname, pa.attname, c.confdeltype::text "
                "FROM pg_constraint c JOIN pg_class child ON child.oid=c.conrelid JOIN pg_class parent ON parent.oid=c.confrelid "
                "JOIN pg_attribute ca ON ca.attrelid=c.conrelid AND ca.attnum=c.conkey[1] "
                "JOIN pg_attribute pa ON pa.attrelid=c.confrelid AND pa.attnum=c.confkey[1] "
                "WHERE c.contype='f' AND child.relname IN ('measure_decisions','measure_decision_reviews')"))).all()
            expected = {
                "measure_decisions": {"project_id": "projects", "workpoint_id": "workpoints", "work_task_id": "work_tasks",
                    "import_id": "p6_imports", "p6_task_id": "p6_tasks", "issue_id": "issues", "supersedes_decision_id": "measure_decisions", "created_by": "users"},
                "measure_decision_reviews": {"decision_id": "measure_decisions", "project_id": "projects", "issue_id": "issues", "review_image_id": "site_images", "created_by": "users"},
            }
            assert set(rows) == {(child, column, parent, "id", "r") for child, fks in expected.items() for column, parent in fks.items()}
    asyncio.run(run())
