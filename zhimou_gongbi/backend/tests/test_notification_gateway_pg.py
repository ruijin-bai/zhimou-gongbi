"""Actual PostgreSQL lock acceptance for notification retry and dispatch.

Only the explicitly opted-in, executor-owned synthetic PostgreSQL target is
allowed. SQLite substitution and mock locks are forbidden. No network sender,
lifespan, product seed, settings mutation or original data is used here.
"""
import asyncio
from datetime import datetime
import json
import os
from pathlib import Path
from types import SimpleNamespace
import uuid

import pytest


if not os.environ.get("ZHIMOU_TEST_PG_DSN") or os.environ.get("ZHIMOU_TEST_SYNTHETIC_FIXTURES") != "1":
    pytest.skip("requires owned PostgreSQL DSN and explicit synthetic fixture opt-in", allow_module_level=True)

from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from app import database
from app.core.exceptions import ConflictException
from app.core.permission_codes import Permissions
from app.core.permissions import check_permission
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.models.warning import OutboxDelivery, OutboxStatus, Warning, WarningEvent, WarningStatus
from app.services.project_warning_delivery_service import requeue_failed
from app.services.warning_service import WarningService
from tests.test_project_warning_delivery import _base, _delivery, _scan


DISPATCH_TIME = datetime(1991, 1, 1)


def _owned_target():
    expected = make_url(os.environ["ZHIMOU_TEST_PG_DSN"])
    assert expected.get_backend_name() == "postgresql", "requires actual PostgreSQL"
    assert expected.host == "127.0.0.1", "requires executor-owned loopback target"
    assert expected.database and expected.database.startswith(("m11_", "notification_")), "requires owned temporary database"
    assert expected.username and expected.username.startswith(("m11_", "notification_")), "requires owned temporary PG user"
    assert database.engine.url == expected, "bound factory target differs from owned target"
    assert database.engine.dialect.name == "postgresql", "SQLite cannot exercise this contract"
    assert isinstance(database.engine.pool, NullPool), "independent loops require isolated NullPool"
    raw_runtime = os.environ.get("ZHIMOU_TEST_RUNTIME_ROOT")
    assert raw_runtime, "requires owned runtime directory"
    runtime = Path(raw_runtime).resolve()
    assert runtime.is_relative_to(Path(__file__).resolve().parents[3] / ".runtime"), "runtime escaped repository"
    assert runtime.name.startswith(("mainline-pg-", "notification-pg-")), "requires isolated run directory"
    return expected


async def _scenario(*, pending=False):
    target = _owned_target()
    async with database.async_session_factory() as db:
        actual = (await db.execute(text("SELECT current_database(), current_user"))).one()
        assert actual == (target.database, target.username), "actual PG identity differs from owned target"
    project_id, _other, _admin, _tech = await _base()
    async with database.async_session_factory() as db:
        token = uuid.uuid4().hex[:20]
        managers = [User(username=f"syn-notify-{i}-{token}", full_name=f"Synthetic notification manager {i}",
            password_hash="synthetic-unusable-password", role=UserRole.manager, is_active=True) for i in range(2)]
        assert all(check_permission(user.role, Permissions.P6_MANAGE) for user in managers)
        db.add_all(managers)
        await db.flush()
        db.add_all([UserProjectLink(project_id=project_id, user_id=user.id) for user in managers])
        warning = await _scan(db, project_id)  # No owner: no automatic transport rows.
        row = await _delivery(db, project_id, str(warning.id),
            status=OutboxStatus.pending if pending else OutboxStatus.failed,
            attempt=0 if pending else 5)
        if pending:
            row.created_at = DISPATCH_TIME
            row.next_attempt_at = DISPATCH_TIME
        result = SimpleNamespace(project_id=project_id, warning_id=str(warning.id), delivery_id=str(row.id),
            managers=tuple(str(user.id) for user in managers), warning_version=warning.version,
            warning_status=warning.status, warning_round=warning.round)
        await db.commit()
        return result


async def _connection_pid(db):
    await db.execute(text("SET LOCAL statement_timeout = '12s'"))
    return await db.scalar(text("SELECT pg_backend_pid()"))


async def _observe_blocking(waiter_pid, holder_pid):
    # Observe a real PostgreSQL waiter; scheduling two coroutines alone is not
    # evidence of lock contention. No service or SQL interception is involved.
    async with database.async_session_factory() as observer:
        deadline = asyncio.get_running_loop().time() + 6
        while asyncio.get_running_loop().time() < deadline:
            blockers = await observer.scalar(text("SELECT pg_blocking_pids(:pid)"), {"pid": waiter_pid})
            if holder_pid in blockers:
                return
            await asyncio.sleep(0.015)
    pytest.fail("PostgreSQL did not report the expected delivery-row lock holder")


async def _cancel_unfinished(tasks):
    for task in tasks:
        if not task.done():
            task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


def test_two_managers_retry_one_failed_delivery_exactly_once():
    async def run():
        scenario = await _scenario()
        ready = [asyncio.Event(), asyncio.Event()]
        start = asyncio.Event()
        winner_changed = asyncio.Event()
        release_commit = asyncio.Event()
        pids = {}

        async def request(index):
            async with database.async_session_factory() as db:
                try:
                    pids[index] = await _connection_pid(db)
                    initial = await db.get(OutboxDelivery, scenario.delivery_id)
                    assert initial.status == OutboxStatus.failed and initial.attempt == 5
                    ready[index].set()
                    await start.wait()
                    if index == 1:
                        await winner_changed.wait()
                    try:
                        result = await requeue_failed(db, project_id=scenario.project_id,
                            delivery_id=scenario.delivery_id, actor_id=scenario.managers[index],
                            expected_attempt=5, note=f"Synthetic manager {index} checked receiver")
                    except ConflictException as exc:
                        await db.rollback()
                        return {"code": exc.code, "actor": scenario.managers[index]}
                    if index == 0:
                        winner_changed.set()
                        # The UPDATE and audit have completed, but retain the
                        # real row lock until the second request is observed.
                        await release_commit.wait()
                    await db.commit()
                    return {"code": 200, "actor": scenario.managers[index], "result": result}
                finally:
                    await db.rollback()

        tasks = [asyncio.create_task(request(i)) for i in (0, 1)]
        try:
            await asyncio.wait_for(asyncio.gather(*(item.wait() for item in ready)), 6)
            assert pids[0] != pids[1], "requests must use independent PG connections"
            start.set()
            await asyncio.wait_for(winner_changed.wait(), 6)
            await _observe_blocking(pids[1], pids[0])
            assert not tasks[1].done(), "loser must wait for the uncommitted winner"
            release_commit.set()
            results = await asyncio.wait_for(asyncio.gather(*tasks), 8)
        finally:
            start.set()
            release_commit.set()
            await _cancel_unfinished(tasks)
        assert sorted(item["code"] for item in results) == [200, 409]
        winner = next(item for item in results if item["code"] == 200)
        assert winner["actor"] == scenario.managers[0]
        assert winner["result"] == {"id": scenario.delivery_id, "status": "pending", "attempt": 5, "sent": False}
        async with database.async_session_factory() as db:
            row = await db.get(OutboxDelivery, scenario.delivery_id)
            warning = await db.get(Warning, scenario.warning_id)
            assert row.status == OutboxStatus.pending and row.attempt == 5
            assert row.next_attempt_at is not None and row.receipt is None and row.delivered_at is None
            assert (warning.version, warning.status, warning.round) == (
                scenario.warning_version, scenario.warning_status, scenario.warning_round)
            events = (await db.execute(select(WarningEvent).where(
                WarningEvent.warning_id == scenario.warning_id,
                WarningEvent.action == "notification_retry"))).scalars().all()
            assert len(events) == 1
            assert str(events[0].actor_id) == scenario.managers[0]
            assert events[0].from_status == events[0].to_status == WarningStatus.open.value
            note = json.loads(events[0].note)
            assert note["delivery_id"] == scenario.delivery_id and note["attempt"] == 5
    asyncio.run(run())


def test_two_dispatchers_skip_locked_delivery_until_first_receipt_commits():
    async def run():
        scenario = await _scenario(pending=True)
        async with database.async_session_factory() as db:
            # A historical dispatch window selects only this test's row; do not
            # consume pending synthetic rows left by unrelated regression tests.
            eligible = await db.scalar(select(func.count()).select_from(OutboxDelivery).where(
                OutboxDelivery.status == OutboxStatus.pending,
                (OutboxDelivery.next_attempt_at.is_(None)) | (OutboxDelivery.next_attempt_at <= DISPATCH_TIME)))
            assert eligible == 1, "historical dispatch window contains unrelated pending data"
        sender_entered = asyncio.Event()
        release_sender = asyncio.Event()
        calls = []
        pids = {}

        async def sender(row):
            assert str(row.id) == scenario.delivery_id
            assert str(row.project_id) == scenario.project_id
            calls.append(str(row.id))
            sender_entered.set()
            await release_sender.wait()
            return "webhook:synthetic-pg-receipt"

        async def dispatch(index):
            async with database.async_session_factory() as db:
                try:
                    pids[index] = await _connection_pid(db)
                    result = await WarningService.deliver_pending(db, now=DISPATCH_TIME, limit=1, sender=sender)
                    await db.commit()
                    return result
                finally:
                    await db.rollback()

        first = asyncio.create_task(dispatch(0))
        tasks = [first]
        try:
            await asyncio.wait_for(sender_entered.wait(), 6)
            assert not first.done(), "sender must hold the first transaction open"
            second = asyncio.create_task(dispatch(1))
            tasks.append(second)
            second_result = await asyncio.wait_for(asyncio.shield(second), 4)
            assert pids[0] != pids[1], "dispatchers must use independent PG connections"
            assert second_result == {"visited": 0, "delivered": 0, "failed": 0}
            assert calls == [scenario.delivery_id]
            assert not first.done(), "SKIP LOCKED must return before the first sender is released"
            release_sender.set()
            first_result = await asyncio.wait_for(asyncio.shield(first), 6)
        finally:
            release_sender.set()
            await _cancel_unfinished(tasks)
        assert first_result == {"visited": 1, "delivered": 1, "failed": 0}
        async with database.async_session_factory() as db:
            row = await db.get(OutboxDelivery, scenario.delivery_id)
            warning = await db.get(Warning, scenario.warning_id)
            assert row.status == OutboxStatus.delivered and row.attempt == 1
            assert row.receipt == "webhook:synthetic-pg-receipt" and row.delivered_at == DISPATCH_TIME
            assert row.next_attempt_at is None and row.last_error is None and row.read_at is None
            assert (warning.version, warning.status, warning.round) == (
                scenario.warning_version, scenario.warning_status, scenario.warning_round)
            final = await WarningService.deliver_pending(db, now=DISPATCH_TIME, limit=1, sender=sender)
            assert final == {"visited": 0, "delivered": 0, "failed": 0}
            await db.commit()
        assert calls == [scenario.delivery_id], "one locked delivery must yield one sender invocation"
    asyncio.run(run())
