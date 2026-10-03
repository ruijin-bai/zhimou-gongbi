"""Project warning delivery integration contract, using only owned synthetic data.

Run through the existing isolated runner (which prepares accounts and tables).
No lifespan, product seed, real receiver, original files or configuration loading
is performed here. A gateway receipt is delivery acceptance, never user read.
"""
import asyncio
import json
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config import settings
from app.core.exceptions import ConflictException, ForbiddenException, ValidationException
from app.database import async_session_factory
from app.main import app
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.models.warning import OutboxDelivery, OutboxStatus, Warning, WarningEvent, WarningStatus
from app.services import project_warning_delivery_service as gateway
from app.services.warning_service import WarningService
from app.services.webhook_delivery import parse_targets
from tests.test_workpoint_tree import BASE, auth_header, login


STAMP = datetime(2026, 6, 30)
WARN = f"{BASE}/warnings"
SYNTHETIC_SECRET = "synthetic-test-signing-key-not-a-credential"
SYNTHETIC_URL = "https://receiver.example.invalid/notices"
NOTICE_FIELDS = {
    "title", "action", "rule_code", "severity", "subject_type", "subject_id",
    "subject_label", "plan_version", "as_of", "fact_cutoff",
    "evidence_sufficient", "warning_version", "due_date",
}
CONFIGURED_ADAPTER = gateway.deliver_configured_webhook


@pytest.fixture(scope="module")
def client_tokens():
    # Deliberately do not enter TestClient's lifespan: the runner owns bootstrap.
    client = TestClient(app)
    try:
        yield client, login(client, "admin", "admin123"), login(client, "technician", "tech123")
    finally:
        client.close()


@pytest.fixture(autouse=True)
def synthetic_configuration(monkeypatch, client_tokens):
    monkeypatch.setattr(settings, "OUTBOX_WEBHOOK_ENABLED", False)
    monkeypatch.setattr(settings, "OUTBOX_WEBHOOK_TARGETS_JSON", "[]")
    monkeypatch.setattr(gateway, "configured_registry", lambda: parse_targets("[]", enabled=False))
    calls = []

    async def forbidden_send(_db, row):
        calls.append(str(row.id))
        raise AssertionError("This test must not send to a gateway")

    monkeypatch.setattr(gateway, "deliver_configured_webhook", forbidden_send)
    yield calls
    assert not calls, "Enqueue and retry must never dispatch synchronously"


def _configure(monkeypatch, project_id, aliases=("site-gateway",), enabled=True):
    raw = json.dumps([{"project_id": project_id, "recipient_ref": alias,
                       "url": SYNTHETIC_URL, "secret": SYNTHETIC_SECRET}
                      for alias in aliases])
    registry = parse_targets(raw, enabled=enabled)
    assert not registry.invalid
    monkeypatch.setattr(settings, "OUTBOX_WEBHOOK_ENABLED", enabled)
    monkeypatch.setattr(settings, "OUTBOX_WEBHOOK_TARGETS_JSON", raw)
    monkeypatch.setattr(gateway, "configured_registry", lambda: registry)
    return registry


async def _base():
    async with async_session_factory() as db:
        admin = await db.scalar(select(User).where(User.username == "admin"))
        tech = await db.scalar(select(User).where(User.username == "technician"))
        assert admin is not None and admin.role == UserRole.admin
        assert tech is not None and tech.role == UserRole.technician
        suffix = uuid.uuid4().hex[:12]
        project = Project(name=f"Synthetic delivery {suffix}", code=f"DELIVERY-{suffix}",
                          status="active", is_active=True)
        other = Project(name=f"Other delivery {suffix}", code=f"OTHER-{suffix}",
                        status="active", is_active=True)
        db.add_all([project, other])
        await db.flush()
        db.add(UserProjectLink(user_id=tech.id, project_id=project.id))
        await db.commit()
        return str(project.id), str(other.id), str(admin.id), str(tech.id)


async def _scan(db, project_id, owner_id=None, task_id="synthetic-task"):
    # One overdue rule; no gap/float rule, hence exactly one warning.
    variance = {"as_of": "2026-06-30", "items": [{
        "task_id": task_id, "task_name": "Synthetic overdue task", "task_code": "SYN-1",
        "planned_finish": "2026-06-29", "actual_percent": 60,
        "planned_percent": 100, "percent_gap": None, "total_float_hours": None,
        "entry_ids": ["synthetic-private-evidence"],
    }]}
    result = await WarningService.scan_from_variance(
        db, project_id=project_id, variance=variance, as_of=STAMP, fact_cutoff=STAMP,
        plan_version="synthetic-plan-v1",
        owner_map={task_id: {"id": owner_id}} if owner_id else {},
    )
    assert len(result["warning_ids"]) == 1
    return await WarningService.get_warning(db, result["warning_ids"][0])


async def _rows(db, project_id):
    return (await db.execute(select(OutboxDelivery).where(
        OutboxDelivery.project_id == project_id))).scalars().all()


async def _delivery(db, project_id, warning_id=None, *, status=OutboxStatus.failed, attempt=3):
    row = OutboxDelivery(project_id=project_id, warning_id=warning_id,
        event_key=f"synthetic:{uuid.uuid4()}", channel="webhook", recipient_ref="site-gateway",
        payload=json.dumps({"title": "Synthetic event"}), status=status, attempt=attempt,
        created_at=STAMP, next_attempt_at=STAMP if status == OutboxStatus.pending else None,
        last_error="synthetic receiver unavailable" if status == OutboxStatus.failed else None)
    db.add(row)
    await db.flush()
    return row


def test_create_transition_fanout_snapshot_and_dedup(monkeypatch):
    async def run():
        pid, _other, admin, tech = await _base()
        _configure(monkeypatch, pid)
        async with async_session_factory() as db:
            warning = await _scan(db, pid, tech)
            wid = str(warning.id)
            rows = await _rows(db, pid)
            assert len(rows) == 2
            inside = next(r for r in rows if r.channel == "in_app")
            external = next(r for r in rows if r.channel == "webhook")
            assert inside.status == OutboxStatus.delivered and inside.read_at is None
            assert inside.recipient_ref == tech and inside.receipt.startswith("in_app:")
            assert external.status == OutboxStatus.pending and external.attempt == 0
            assert external.receipt is None and external.delivered_at is None
            initial = external.payload
            notice = json.loads(initial)
            assert set(notice) == NOTICE_FIELDS
            assert notice["action"] == "create" and notice["warning_version"] == 1
            assert notice["plan_version"] == "synthetic-plan-v1"
            assert notice["fact_cutoff"] == STAMP.isoformat()
            assert notice["evidence_sufficient"] is True
            assert "synthetic-private-evidence" not in initial
            assert SYNTHETIC_SECRET not in initial and SYNTHETIC_URL not in initial
            await db.commit()

            await _scan(db, pid, tech)
            await WarningService.enqueue_notification(db, warning=warning,
                event_key=f"{wid}:create:1", deliver_in_app=True,
                payload={"action": "create", "note": "private note", "url": SYNTHETIC_URL})
            assert len(await _rows(db, pid)) == 2
            # A new target is only eligible for future events, never old replay.
            _configure(monkeypatch, pid, ("site-gateway", "new-gateway"))
            await WarningService.enqueue_notification(db, warning=warning,
                event_key=f"{wid}:create:1", deliver_in_app=True)
            assert len(await _rows(db, pid)) == 2
            changed = await WarningService.transition(db, warning_id=wid,
                action="acknowledge", actor_id=admin, expected_version=1,
                note="private operational note must stay internal")
            assert changed.status == WarningStatus.acknowledged and changed.version == 2
            rows = await _rows(db, pid)
            assert len(rows) == 5
            transitioned = [r for r in rows if r.event_key == f"{wid}:acknowledge:1"]
            assert len(transitioned) == 3
            for row in transitioned:
                if row.channel == "webhook":
                    payload = json.loads(row.payload)
                    assert set(payload) == NOTICE_FIELDS
                    assert payload["action"] == "acknowledge" and payload["warning_version"] == 2
                    assert "private operational" not in row.payload
            await db.refresh(external)
            assert external.payload == initial, "Existing event snapshots must stay immutable"
            await db.commit()
    asyncio.run(run())


def test_rollback_removes_warning_event_and_both_notification_channels(monkeypatch):
    async def run():
        pid, _other, _admin, tech = await _base()
        _configure(monkeypatch, pid)
        async with async_session_factory() as db:
            warning = await _scan(db, pid, tech)
            wid = str(warning.id)
            assert len(await _rows(db, pid)) == 2
            assert await db.scalar(select(func.count()).select_from(WarningEvent).where(
                WarningEvent.warning_id == wid)) == 1
            await db.rollback()
        async with async_session_factory() as db:
            assert await db.get(Warning, wid) is None
            assert await _rows(db, pid) == []
            assert await db.scalar(select(func.count()).select_from(WarningEvent).where(
                WarningEvent.warning_id == wid)) == 0
    asyncio.run(run())


@pytest.mark.parametrize("mode", ["unassigned", "other_project", "disabled"])
def test_no_fabricated_recipient_or_cross_project_target(monkeypatch, mode):
    async def run():
        pid, other, _admin, tech = await _base()
        _configure(monkeypatch, other if mode == "other_project" else pid,
                   enabled=mode != "disabled")
        async with async_session_factory() as db:
            await _scan(db, pid, None if mode == "unassigned" else tech)
            rows = await _rows(db, pid)
            assert len(rows) == (0 if mode == "unassigned" else 1)
            assert all(row.channel == "in_app" for row in rows)
            await db.rollback()
    asyncio.run(run())


def test_async_sender_is_awaited_and_delivery_is_not_read():
    async def run():
        pid, _other, _admin, _tech = await _base()
        async with async_session_factory() as db:
            row = await _delivery(db, pid, status=OutboxStatus.pending, attempt=0)
            entered = []
            async def sender(delivery):
                await asyncio.sleep(0)
                entered.append(str(delivery.id))
                return "webhook:synthetic-accepted"
            await WarningService.deliver_pending(db, now=STAMP, sender=sender)
            assert str(row.id) in entered
            assert row.status == OutboxStatus.delivered and row.attempt == 1
            assert row.receipt == "webhook:synthetic-accepted"
            assert row.delivered_at == STAMP and row.read_at is None
            assert row.next_attempt_at is None and row.last_error is None
            await db.rollback()
    asyncio.run(run())


@pytest.mark.parametrize("receipt", [None, "", "  ", 1, True, {"accepted": True}, "x" * 256])
def test_invalid_sender_receipt_never_marks_delivered(receipt):
    async def run():
        pid, _other, _admin, _tech = await _base()
        async with async_session_factory() as db:
            row = await _delivery(db, pid, status=OutboxStatus.pending, attempt=0)
            async def sender(_delivery):
                return receipt
            await WarningService.deliver_pending(db, now=STAMP, sender=sender)
            assert row.status == OutboxStatus.pending and row.attempt == 1
            assert row.receipt is None and row.delivered_at is None
            assert row.next_attempt_at > STAMP and row.last_error
            await db.rollback()
    asyncio.run(run())


def test_failure_backoff_three_attempts_then_terminal():
    async def run():
        pid, _other, _admin, _tech = await _base()
        async with async_session_factory() as db:
            row = await _delivery(db, pid, status=OutboxStatus.pending, attempt=0)
            calls = []
            async def fail(delivery):
                calls.append(str(delivery.id))
                raise RuntimeError("synthetic unavailable")
            now = STAMP
            for attempt in (1, 2, 3):
                await WarningService.deliver_pending(db, now=now, sender=fail)
                assert row.attempt == attempt
                assert row.receipt is None and row.delivered_at is None
                if attempt < 3:
                    assert row.status == OutboxStatus.pending and row.next_attempt_at > now
                    due = row.next_attempt_at
                    await WarningService.deliver_pending(db, now=due - timedelta(microseconds=1), sender=fail)
                    assert row.attempt == attempt
                    now = due
            assert row.status == OutboxStatus.failed and row.next_attempt_at is None
            await WarningService.deliver_pending(db, now=now + timedelta(days=1), sender=fail)
            assert row.attempt == 3 and calls.count(str(row.id)) == 3
            await db.rollback()
    asyncio.run(run())


def test_default_webhook_dispatch_awaits_configured_adapter(monkeypatch):
    async def run():
        pid, _other, _admin, _tech = await _base()
        _configure(monkeypatch, pid)
        called = []
        async def adapter(_db, row):
            await asyncio.sleep(0)
            called.append(str(row.id))
            return "webhook:synthetic-adapter"
        monkeypatch.setattr(gateway, "deliver_configured_webhook", adapter)
        async with async_session_factory() as db:
            row = await _delivery(db, pid, status=OutboxStatus.pending, attempt=0)
            await WarningService.deliver_pending(db, now=STAMP)
            assert called == [str(row.id)]
            assert row.status == OutboxStatus.delivered and row.receipt == "webhook:synthetic-adapter"
            await db.rollback()
    asyncio.run(run())


@pytest.mark.parametrize("case", ["disabled_project", "wrong_warning_project", "no_warning"])
def test_configured_adapter_rejects_invalid_scope_before_transport(monkeypatch, case):
    async def run():
        from app.services import webhook_delivery
        pid, other, _admin, _tech = await _base()
        _configure(monkeypatch, pid)
        sent = []
        async def transport(row, registry):
            sent.append(str(row.id))
            return "webhook:must-not-happen"
        monkeypatch.setattr(webhook_delivery, "deliver_webhook", transport)
        monkeypatch.setattr(gateway, "deliver_configured_webhook", CONFIGURED_ADAPTER)
        async with async_session_factory() as db:
            warning = await _scan(db, other if case == "wrong_warning_project" else pid)
            row = await _delivery(db, pid, None if case == "no_warning" else str(warning.id),
                                  status=OutboxStatus.pending, attempt=0)
            if case == "disabled_project":
                project = await db.get(Project, pid)
                project.is_active = False
                await db.flush()
            await WarningService.deliver_pending(db, now=STAMP)
            assert sent == []
            assert row.status == OutboxStatus.pending and row.attempt == 1
            assert row.receipt is None and row.delivered_at is None
            assert row.last_error
            await db.rollback()
    asyncio.run(run())


def test_snapshot_counts_full_project_queue_not_recent_hundred(monkeypatch):
    async def run():
        pid, other, _admin, _tech = await _base()
        _configure(monkeypatch, pid)
        async with async_session_factory() as db:
            for _ in range(103):
                await _delivery(db, pid, status=OutboxStatus.delivered, attempt=1)
            for attempt in (0, 1, 2):
                await _delivery(db, pid, status=OutboxStatus.pending, attempt=attempt)
            for _ in range(4):
                await _delivery(db, pid)
            for _ in range(7):
                await _delivery(db, other)
            snapshot = await gateway.queue_snapshot(db, pid)
            assert snapshot["total"] == 110 and snapshot["pending"] == 3
            assert snapshot["counts"] == {"delivered": 103, "pending": 3, "failed": 4, "retrying": 2}
            assert len(snapshot["items"]) == 100 and snapshot["items_limit"] == 100
            assert snapshot["channels"] == [{"channel": "webhook", "label": "项目通知网关",
                "state": "configured", "target_count": 1}]
            public = json.dumps(snapshot)
            assert SYNTHETIC_URL not in public and SYNTHETIC_SECRET not in public
            assert all("payload" not in item for item in snapshot["items"])
            await db.rollback()
    asyncio.run(run())


def test_retry_preserves_attempts_and_business_state_appends_actor_event():
    async def run():
        pid, _other, admin, _tech = await _base()
        async with async_session_factory() as db:
            warning = await _scan(db, pid)
            row = await _delivery(db, pid, str(warning.id), attempt=5)
            before = (warning.version, warning.status, warning.round)
            result = await gateway.requeue_failed(db, project_id=pid, delivery_id=str(row.id),
                actor_id=admin, expected_attempt=5, note="  synthetic receiver restored  ")
            assert result == {"id": str(row.id), "status": "pending", "attempt": 5, "sent": False}
            await db.refresh(row)
            await db.refresh(warning)
            assert (warning.version, warning.status, warning.round) == before
            assert row.attempt == 5 and row.status == OutboxStatus.pending
            assert row.next_attempt_at is not None and row.delivered_at is None
            events = (await db.execute(select(WarningEvent).where(
                WarningEvent.warning_id == warning.id, WarningEvent.action == "notification_retry"))).scalars().all()
            assert len(events) == 1
            event = events[0]
            assert str(event.actor_id) == admin and event.actor_name
            assert event.from_status == event.to_status == warning.status.value
            assert event.round == warning.round
            assert json.loads(event.note) == {"delivery_id": str(row.id), "channel": "webhook",
                "attempt": 5, "reason": "synthetic receiver restored"}
            with pytest.raises(ConflictException):
                await gateway.requeue_failed(db, project_id=pid, delivery_id=str(row.id),
                    actor_id=admin, expected_attempt=5, note="duplicate click")
            assert await db.scalar(select(func.count()).select_from(WarningEvent).where(
                WarningEvent.warning_id == warning.id, WarningEvent.action == "notification_retry")) == 1
            # A later attempt remains cumulative; manual retry does not grant a fresh budget.
            async def fail(_row):
                raise RuntimeError("synthetic receiver still unavailable")
            # Move only our synthetic row to the isolated historical dispatch window.
            row.next_attempt_at = STAMP
            await db.flush()
            await WarningService.deliver_pending(db, now=STAMP, sender=fail)
            assert row.attempt == 6 and row.status == OutboxStatus.failed
            await db.rollback()
    asyncio.run(run())


@pytest.mark.parametrize("case", ["delivered", "pending", "stale_attempt", "cross_project",
                                     "unassigned_actor", "technician", "no_warning", "wrong_warning"])
def test_retry_rejects_wrong_state_scope_and_actor(case):
    async def run():
        pid, other, admin, tech = await _base()
        async with async_session_factory() as db:
            warning = await _scan(db, other if case == "wrong_warning" else pid)
            row = await _delivery(db, pid, None if case == "no_warning" else str(warning.id),
                status=OutboxStatus(case) if case in {"pending", "delivered"} else OutboxStatus.failed)
            actor = admin
            if case == "technician":
                actor = tech
            elif case == "unassigned_actor":
                outsider = User(username=f"delivery-outsider-{uuid.uuid4().hex}", full_name="Synthetic outsider",
                    password_hash="not-a-login-credential", role=UserRole.manager, is_active=True)
                db.add(outsider)
                await db.flush()
                actor = str(outsider.id)
            exception = (ConflictException if case in {"pending", "delivered", "stale_attempt"}
                         else ValidationException if case == "no_warning" else ForbiddenException)
            before = (row.status, row.attempt, warning.version, warning.status)
            with pytest.raises(exception):
                await gateway.requeue_failed(db, project_id=other if case == "cross_project" else pid,
                    delivery_id=str(row.id), actor_id=actor,
                    expected_attempt=2 if case == "stale_attempt" else 3, note="synthetic reason")
            await db.refresh(row)
            await db.refresh(warning)
            assert (row.status, row.attempt, warning.version, warning.status) == before
            assert await db.scalar(select(func.count()).select_from(WarningEvent).where(
                WarningEvent.warning_id == warning.id, WarningEvent.action == "notification_retry")) == 0
            await db.rollback()
    asyncio.run(run())


@pytest.mark.parametrize("body", [
    {"note": "reason"}, {"expected_attempt": True, "note": "reason"},
    {"expected_attempt": "3", "note": "reason"}, {"expected_attempt": 3.0, "note": "reason"},
    {"expected_attempt": -1, "note": "reason"}, {"expected_attempt": 3, "note": " \t "},
    {"expected_attempt": 3, "note": ""}, {"expected_attempt": 3, "note": "x" * 501},
    {"expected_attempt": 3, "note": "reason", "recipient_ref": "arbitrary-target"},
])
def test_retry_http_strict_schema(client_tokens, body):
    client, admin, _tech = client_tokens
    pid, _other, _aid, _tid = asyncio.run(_base())
    response = client.post(f"{WARN}/outbox/{uuid.uuid4()}/retry", headers=auth_header(admin),
        params={"project_id": pid}, json=body)
    assert response.status_code == 422, response.text


def test_registered_http_queue_retry_permissions_and_no_send(client_tokens, monkeypatch):
    client, admin_token, tech_token = client_tokens
    pid, other, _admin, _tech = asyncio.run(_base())
    _configure(monkeypatch, pid)
    async def prepare():
        async with async_session_factory() as db:
            warning = await _scan(db, pid)
            row = await _delivery(db, pid, str(warning.id))
            await db.commit()
            return str(row.id), str(warning.id), warning.version
    delivery_id, warning_id, version = asyncio.run(prepare())
    path = f"{WARN}/outbox/{delivery_id}/retry"
    payload = {"expected_attempt": 3, "note": " synthetic receiver checked "}
    for method, url, kwargs in [
        (client.get, f"{WARN}/outbox/pending", {}),
        (client.post, path, {"json": payload}),
    ]:
        denied = method(url, headers=auth_header(tech_token), params={"project_id": pid}, **kwargs)
        assert denied.status_code == 403, denied.text
        missing_auth = method(url, params={"project_id": pid}, **kwargs)
        assert missing_auth.status_code == 401, missing_auth.text
    wrong = client.post(path, headers=auth_header(admin_token), params={"project_id": other}, json=payload)
    assert wrong.status_code == 403, wrong.text
    listed = client.get(f"{WARN}/outbox/pending", headers=auth_header(admin_token), params={"project_id": pid})
    assert listed.status_code == 200, listed.text
    assert listed.json()["data"]["counts"]["failed"] == 1
    assert SYNTHETIC_URL not in listed.text and SYNTHETIC_SECRET not in listed.text
    response = client.post(path, headers=auth_header(admin_token), params={"project_id": pid}, json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["data"] == {"id": delivery_id, "status": "pending", "attempt": 3, "sent": False}
    duplicate = client.post(path, headers=auth_header(admin_token), params={"project_id": pid}, json=payload)
    assert duplicate.status_code == 409, duplicate.text
    async def inspect():
        async with async_session_factory() as db:
            row = await db.get(OutboxDelivery, delivery_id)
            warning = await db.get(Warning, warning_id)
            assert row.status == OutboxStatus.pending and row.attempt == 3
            assert row.receipt is None and row.delivered_at is None
            assert warning.version == version and warning.status == WarningStatus.open
    asyncio.run(inspect())
    schema = client.get("/openapi.json").json()
    assert "get" in schema["paths"][f"{WARN}/outbox/pending"]
    assert "post" in schema["paths"][f"{WARN}/outbox/{{delivery_id}}/retry"]
    request_schema = schema["components"]["schemas"]["WarningDeliveryRetryRequest"]
    assert request_schema["additionalProperties"] is False
    assert set(request_schema["required"]) == {"expected_attempt", "note"}
