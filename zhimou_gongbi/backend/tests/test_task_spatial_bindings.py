"""C08 single-table location confirmation, using only owned synthetic fixtures.

The isolated runner supplies accounts/database. No app lifespan, source assets,
product seed, network requests, or configuration mutations are used here.
Actual PostgreSQL lock contention is covered in the separate PG-only module.
"""
import asyncio
import copy
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select

from app import database
from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.main import app
from app.models.fact_ledger import ActualEntry, SourceKind, TaskPlanMapping, WorkTask, WorkTaskStatus
from app.models.issue import Issue
from app.models.operation_log import OperationLog
from app.models.p6 import P6Import, P6Task
from app.models.project import Project
from app.models.task_spatial_binding import TaskSpatialBinding
from app.models.user import User
from app.models.user_project_link import UserProjectLink
from app.models.warning import Warning, WarningStatus
from app.models.workpoint import NodeType, Workpoint
from app.schemas.spatial import SpatialBindingCreate, SpatialBindingRevoke
from app.services import spatial_binding_service as service
from app.services.fact_ledger_service import FactLedgerService
from app.services.spatial_catalog_service import SpatialCatalogUnavailable
from tests.test_workpoint_tree import BASE, auth_header, login


STAMP = datetime(2026, 6, 30, 12)
DAY = date(2026, 6, 30)
URL = f"{BASE}/spatial"
CATALOG = {
    "catalog_id": "synthetic-reference-route", "asset_sha256": "a" * 64,
    "source": {"sha256": "b" * 64},
    "markers": [
        {"id": "point-a", "name": "Synthetic A", "point": [0.0, 0.0],
         "chainage_m": 100.0, "kind": "chainage", "not_a_snapshot_field": "excluded"},
        {"id": "point-b", "name": "Synthetic B", "point": [0.001, 0.0],
         "chainage_m": 100.0, "kind": "chainage"},
    ],
}
SNAPSHOT_A = {"id": "point-a", "name": "Synthetic A", "point": [0.0, 0.0],
              "chainage_m": 100.0, "kind": "chainage"}
FROZEN_FIELDS = (
    "id", "project_id", "work_task_id", "catalog_id", "asset_sha256", "source_sha256",
    "marker_id", "marker_snapshot", "route_label", "confirmation_note", "source_kind",
    "confirmed_by", "confirmed_at",
)


def _run_async(test):
    """Use the repository's synchronous pytest runner, preserving fixture names."""
    @wraps(test)
    def run(*args, **kwargs):
        return asyncio.run(test(*args, **kwargs))
    return run


@pytest.fixture(autouse=True)
def catalog(monkeypatch):
    state = {"projects": set(), "value": copy.deepcopy(CATALOG), "calls": []}

    def synthetic(project):
        state["calls"].append(str(project.id))
        return copy.deepcopy(state["value"]) if str(project.id) in state["projects"] else None

    monkeypatch.setattr(service, "get_catalog_for_project", synthetic)
    return state


@pytest.fixture(scope="module")
def client_tokens():
    client = TestClient(app)  # Deliberately no lifespan/product seed.
    try:
        yield client, {name: login(client, name, password) for name, password in (
            ("admin", "admin123"), ("leader", "leader123"), ("technician", "tech123"))}
    finally:
        client.close()


async def _base(catalog, count=1):
    async with database.async_session_factory() as db:
        actors = {name: await db.scalar(select(User).where(User.username == name))
                  for name in ("admin", "leader", "technician")}
        assert all(actors.values()), "isolated synthetic accounts are required"
        suffix = uuid.uuid4().hex[:12]
        projects = [Project(name=f"Synthetic spatial {i} {suffix}", code=f"SLOC-{i}-{suffix}",
                            status="active", is_active=True) for i in range(2)]
        db.add_all(projects)
        await db.flush()
        db.add_all([UserProjectLink(user_id=actors[name].id, project_id=projects[0].id)
                    for name in ("leader", "technician")])
        points = [Workpoint(project_id=p.id, code=f"SYN-{i}", name=f"Synthetic workpoint {i}",
                            node_type=NodeType.unit) for i, p in enumerate(projects)]
        db.add_all(points)
        await db.flush()
        tasks = [WorkTask(project_id=projects[0].id, workpoint_id=points[0].id,
                         process_code=f"SYN-{i:04d}", process_name=f"Synthetic operation {i}",
                         metric_code="quantity", unit="m", source_kind=SourceKind.synthetic,
                         status=WorkTaskStatus.open, created_at=STAMP - timedelta(days=30),
                         created_by=actors["leader"].id) for i in range(count)]
        foreign = WorkTask(project_id=projects[1].id, workpoint_id=points[1].id,
                           process_code="FOREIGN", unit="m", source_kind=SourceKind.synthetic)
        db.add_all([*tasks, foreign])
        await db.flush()
        result = SimpleNamespace(pid=str(projects[0].id), other=str(projects[1].id),
            task_ids=[str(t.id) for t in tasks], foreign=str(foreign.id),
            workpoint=str(points[0].id), foreign_workpoint=str(points[1].id),
            actors={name: str(actor.id) for name, actor in actors.items()})
        await db.commit()
    catalog["projects"].add(result.pid)
    return result


def _payload(s, **changes):
    return dict(project_id=s.pid, work_task_id=s.task_ids[0], catalog_id=CATALOG["catalog_id"],
        asset_sha256="a" * 64, source_sha256="b" * 64, marker_id="point-a",
        route_label=" Synthetic route ", confirmation_note=" Explicit synthetic reference check ",
        location_confirmed=True) | changes


async def _create(s, **changes):
    async with database.async_session_factory() as db:
        row = await service.create_binding(db, actor_id=s.actors["leader"],
                                          data=SpatialBindingCreate(**_payload(s, **changes)))
        await db.commit()
        return row


async def _overview(s, **changes):
    async with database.async_session_factory() as db:
        return await service.overview(db, **(dict(project_id=s.pid, catalog_id=CATALOG["catalog_id"],
            actor_id=s.actors["leader"], as_of=DAY, fact_cutoff=STAMP) | changes))


async def _audits(db, binding_id):
    return (await db.execute(select(OperationLog).where(OperationLog.entity_type == "task_spatial_binding",
        OperationLog.entity_id == binding_id).order_by(OperationLog.created_at))).scalars().all()


INVALID_CREATES = [
    {"location_confirmed": False}, {"location_confirmed": 1}, {"location_confirmed": "true"},
    {"route_label": "  "}, {"confirmation_note": "\t "}, {"route_label": "x" * 201},
    {"confirmation_note": "x" * 2001}, {"asset_sha256": "a" * 63}, {"source_sha256": "B" * 64},
    {"point": [12, 34]}, {"marker_snapshot": SNAPSHOT_A}, {"status": "confirmed"},
]


def test_create_schema_rejects_unconfirmed_forged_or_invalid_fields():
    s = SimpleNamespace(pid=str(uuid.uuid4()), task_ids=[str(uuid.uuid4())])
    for changes in INVALID_CREATES:
        with pytest.raises(ValidationError):
            SpatialBindingCreate(**_payload(s, **changes))


INVALID_REVOKES = [
    {"expected_version": True}, {"expected_version": "1"}, {"expected_version": 1.0},
    {"expected_version": 0}, {"reason": " \n "}, {"reason": "x" * 501}, {"status": "revoked"},
]


def test_revoke_schema_requires_strict_cas_and_nonblank_reason():
    for changes in INVALID_REVOKES:
        with pytest.raises(ValidationError):
            SpatialBindingRevoke(**(dict(project_id=uuid.uuid4(), expected_version=1, reason="Checked") | changes))


@_run_async
async def test_confirmation_freezes_server_snapshot_and_same_chainage_does_not_alias(catalog):
    s = await _base(catalog, 2)
    first = await _create(s)
    second = await _create(s, work_task_id=s.task_ids[1], marker_id="point-b")
    assert first["marker_snapshot"] == SNAPSHOT_A
    assert second["marker_snapshot"]["chainage_m"] == first["marker_snapshot"]["chainage_m"]
    assert second["marker_id"] != first["marker_id"]
    assert second["marker_snapshot"]["point"] != first["marker_snapshot"]["point"]
    assert first["route_label"] == "Synthetic route"
    assert first["confirmation_note"] == "Explicit synthetic reference check"
    assert (first["source_kind"], first["status"], first["version"], first["active_slot"]) == (
        "synthetic", "confirmed", 1, 1)
    assert first["confirmed_by"] == s.actors["leader"] and first["confirmed_at"]
    async with database.async_session_factory() as db:
        audits = await _audits(db, first["id"])
        assert len(audits) == 1 and audits[0].action == "confirm"
        assert str(audits[0].operator_id) == s.actors["leader"]
        assert json.loads(audits[0].remark) == dict(project_id=s.pid, work_task_id=s.task_ids[0],
            version=1, reason=first["confirmation_note"])


@_run_async
@pytest.mark.parametrize("case,expected", [
    ("foreign_task", ForbiddenException), ("foreign_workpoint", ForbiddenException),
    ("closed", ConflictException), ("missing", NotFoundException),
    ("asset_hash", ConflictException), ("source_hash", ConflictException),
    ("marker", ValidationException), ("catalog", NotFoundException),
    ("unchecked", ValidationException), ("technician", ForbiddenException),
    ("foreign_project", ForbiddenException), ("inactive", NotFoundException),
])
async def test_creation_rejects_wrong_scope_state_or_evidence(catalog, case, expected):
    s = await _base(catalog)
    data = _payload(s)
    actor = s.actors["leader"]
    async with database.async_session_factory() as db:
        if case == "foreign_task":
            data["work_task_id"] = s.foreign
        elif case == "foreign_workpoint":
            (await db.get(WorkTask, s.task_ids[0])).workpoint_id = uuid.UUID(s.foreign_workpoint)
        elif case == "closed":
            (await db.get(WorkTask, s.task_ids[0])).status = WorkTaskStatus.closed
        elif case == "missing":
            data["work_task_id"] = str(uuid.uuid4())
        elif case in ("asset_hash", "source_hash"):
            data["asset_sha256" if case == "asset_hash" else "source_sha256"] = "c" * 64
        elif case == "marker":
            data["marker_id"] = "not-present"
        elif case == "catalog":
            data["catalog_id"] = "not-present"
        elif case == "unchecked":
            data["location_confirmed"] = False
        elif case == "technician":
            actor = s.actors["technician"]
        elif case == "foreign_project":
            data["project_id"] = s.other
        elif case == "inactive":
            (await db.get(Project, s.pid)).is_active = False
        await db.flush()
        with pytest.raises(expected):
            await service.create_binding(db, actor_id=actor, data=SimpleNamespace(**data))
        assert await db.scalar(select(func.count()).select_from(TaskSpatialBinding).where(
            TaskSpatialBinding.project_id == s.pid)) == 0
        if case in ("technician", "foreign_project", "inactive"):
            assert catalog["calls"] == []
        await db.rollback()


@_run_async
async def test_unique_active_slot_revoke_cas_and_new_history_row(catalog):
    s = await _base(catalog)
    original = await _create(s)
    with pytest.raises(ConflictException):
        await _create(s, marker_id="point-b")
    async with database.async_session_factory() as db:
        with pytest.raises(ConflictException):
            await service.revoke_binding(db, binding_id=original["id"], actor_id=s.actors["leader"],
                data=SpatialBindingRevoke(project_id=s.pid, expected_version=2, reason="Stale edit"))
        old = await service.revoke_binding(db, binding_id=original["id"], actor_id=s.actors["leader"],
            data=SpatialBindingRevoke(project_id=s.pid, expected_version=1, reason=" Correct location "))
        assert {k: old[k] for k in FROZEN_FIELDS} == {k: original[k] for k in FROZEN_FIELDS}
        assert (old["status"], old["active_slot"], old["version"]) == ("revoked", None, 2)
        assert old["revocation_reason"] == "Correct location" and old["revoked_at"]
        assert old["revoked_by"] == s.actors["leader"]
        with pytest.raises(ConflictException):
            await service.revoke_binding(db, binding_id=original["id"], actor_id=s.actors["leader"],
                data=SpatialBindingRevoke(project_id=s.pid, expected_version=2, reason="Already withdrawn"))
        await db.commit()
    fresh = await _create(s, marker_id="point-b")
    assert fresh["id"] != original["id"] and fresh["version"] == 1
    visible = await _overview(s)
    assert [x["binding"]["id"] for x in visible["items"]] == [fresh["id"]]
    history = await _overview(s, include_revoked=True)
    assert len(history["items"]) == 2
    withdrawn = next(x for x in history["items"] if x["binding"]["id"] == old["id"])
    assert withdrawn["source_current"] is False and withdrawn["task_context"] is None
    assert withdrawn["pin_state"] == "unavailable"
    async with database.async_session_factory() as db:
        audits = await _audits(db, old["id"])
        assert sorted(a.action for a in audits) == ["confirm", "revoke"]
        assert len(await _audits(db, fresh["id"])) == 1


@_run_async
async def test_create_and_revoke_audit_share_callers_rollback(catalog):
    s = await _base(catalog)
    async with database.async_session_factory() as db:
        created = await service.create_binding(db, actor_id=s.actors["leader"],
                                              data=SpatialBindingCreate(**_payload(s)))
        assert len(await _audits(db, created["id"])) == 1
        await db.rollback()
    async with database.async_session_factory() as db:
        assert await db.get(TaskSpatialBinding, created["id"]) is None
        assert await _audits(db, created["id"]) == []
    committed = await _create(s)
    async with database.async_session_factory() as db:
        await service.revoke_binding(db, binding_id=committed["id"], actor_id=s.actors["leader"],
            data=SpatialBindingRevoke(project_id=s.pid, expected_version=1, reason="Rollback experiment"))
        assert len(await _audits(db, committed["id"])) == 2
        await db.rollback()
    async with database.async_session_factory() as db:
        row = await db.get(TaskSpatialBinding, committed["id"])
        assert (row.status, row.version, row.active_slot) == ("confirmed", 1, 1)
        assert len(await _audits(db, committed["id"])) == 1


@_run_async
async def test_stale_source_or_any_marker_snapshot_change_blocks_overlay(catalog):
    s = await _base(catalog)
    original = await _create(s)
    for changed in ("asset", "source", "marker", "point", "name", "chainage", "kind"):
        catalog["value"] = copy.deepcopy(CATALOG)
        if changed == "asset":
            catalog["value"]["asset_sha256"] = "c" * 64
        elif changed == "source":
            catalog["value"]["source"]["sha256"] = "d" * 64
        elif changed == "marker":
            catalog["value"]["markers"].pop(0)
        else:
            key, value = {"point": ("point", [2, 3]), "name": ("name", "Changed"),
                          "chainage": ("chainage_m", 101), "kind": ("kind", "other")}[changed]
            catalog["value"]["markers"][0][key] = value
        item = (await _overview(s))["items"][0]
        assert item["binding"] == original
        assert item["source_current"] is False and item["task_context"] is None, changed
        assert item["pin_state"] == "unavailable" and item["stale_reason"], changed
    # Withdrawing obsolete history must not require even a readable catalog.
    catalog["value"] = None
    async with database.async_session_factory() as db:
        revoked = await service.revoke_binding(db, binding_id=original["id"], actor_id=s.actors["leader"],
            data=SpatialBindingRevoke(project_id=s.pid, expected_version=1, reason="Obsolete reference"))
        assert revoked["status"] == "revoked"
        await db.commit()


async def _entry(db, s, task_id, *, quantity=5, unit="m", source=SourceKind.synthetic,
                 day=DAY, released=STAMP - timedelta(hours=1), evidence=False):
    db.add(ActualEntry(project_id=s.pid, work_task_id=task_id, metric_code="quantity", quantity=quantity,
        unit=unit, occurrence_date=day, source_kind=source, released_at=released,
        released_by=s.actors["leader"], release_key=f"synthetic-spatial-{uuid.uuid4().hex}",
        evidence_image_ids=json.dumps([str(uuid.uuid4())]) if evidence else None))


@_run_async
async def test_exact_task_context_mixed_units_sources_and_explicit_fact_cutoffs(catalog):
    s = await _base(catalog)
    await _create(s)
    async with database.async_session_factory() as db:
        await _entry(db, s, s.task_ids[0], quantity=5)
        await _entry(db, s, s.task_ids[0], quantity=7, unit="m3")
        await _entry(db, s, s.task_ids[0], quantity=11, source=SourceKind.demo)
        await _entry(db, s, s.task_ids[0], quantity=100, day=DAY + timedelta(days=1))
        await _entry(db, s, s.task_ids[0], quantity=1000, released=STAMP + timedelta(seconds=1))
        await db.commit()
    result = await _overview(s, fact_cutoff=STAMP.replace(tzinfo=timezone.utc))
    context = result["items"][0]["task_context"]
    async with database.async_session_factory() as db:
        expected = await FactLedgerService.task_center(db, project_id=s.pid, as_of=DAY,
            fact_cutoff=STAMP, include_closed=True, task_ids=s.task_ids, limit=1)
    assert context == expected["items"][0]
    assert {(a["unit"], a["source_kind"], a["net_quantity"]) for a in context["actuals"]} == {
        ("m", "synthetic", 5.0), ("m³", "synthetic", 7.0), ("m", "demo", 11.0)}
    assert context["actual_total"] is None and context["target_quantity"] is None
    assert context["pricing"]["unit_price"] is None
    assert result["as_of"] == DAY.isoformat() and result["fact_cutoff"] == STAMP.isoformat()
    assert result["lifecycle_mode"] == "current" and result["limited"] is False
    assert result["items"][0]["pin_state"] == "evidence_gap"


@_run_async
@pytest.mark.parametrize("warning_state,sufficient,complete,expected", [
    ("open", True, False, "attention"), ("open", False, True, "evidence_gap"),
    ("closed", True, True, "no_open_alert"), ("dismissed", True, True, "no_open_alert"),
    (None, False, False, "evidence_gap"), (None, False, True, "no_open_alert"),
])
async def test_pin_state_uses_current_associated_todos_without_calling_missing_data_zero(
        catalog, warning_state, sufficient, complete, expected):
    s = await _base(catalog)
    await _create(s)
    async with database.async_session_factory() as db:
        if complete:
            (await db.get(WorkTask, s.task_ids[0])).target_quantity = 10
            await _entry(db, s, s.task_ids[0], evidence=True)
        if warning_state:
            db.add(Warning(project_id=s.pid, rule_code="SYNTHETIC", rule_version="1",
                subject_type="work_task", subject_id=s.task_ids[0], title="Synthetic reference alert",
                dedup_key=f"synthetic-{uuid.uuid4().hex}", status=WarningStatus(warning_state),
                evidence_sufficient=sufficient))
        # Identical task-id text in another project is not this project's alert.
        db.add(Warning(project_id=s.other, rule_code="SYNTHETIC", rule_version="1",
            subject_type="work_task", subject_id=s.task_ids[0], title="Foreign synthetic alert",
            dedup_key=f"synthetic-{uuid.uuid4().hex}", status=WarningStatus.open, evidence_sufficient=True))
        await db.commit()
    item = (await _overview(s))["items"][0]
    assert item["pin_state"] == expected
    assert all(t["title"] != "Foreign synthetic alert" for t in item["task_context"]["todos"])
    if warning_state in ("closed", "dismissed"):
        assert item["task_context"]["todos"] == []
    if not complete:
        assert item["task_context"]["actual_total"] is None


@_run_async
async def test_task_not_yet_known_at_cutoff_has_no_pin_context(catalog):
    s = await _base(catalog)
    await _create(s)
    result = await _overview(s, fact_cutoff=STAMP - timedelta(days=31))
    item = result["items"][0]
    assert item["source_current"] is True and item["task_context"] is None
    assert item["pin_state"] == "unavailable" and item["stale_reason"]


@_run_async
async def test_complete_queue_above_200_and_task_options_exclude_closed_or_foreign(catalog):
    s = await _base(catalog, 201)
    async with database.async_session_factory() as db:
        for task_id in s.task_ids:
            await service.create_binding(db, actor_id=s.actors["leader"],
                data=SpatialBindingCreate(**_payload(s, work_task_id=task_id)))
        (await db.get(WorkTask, s.task_ids[-1])).status = WorkTaskStatus.closed
        await db.commit()
    result = await _overview(s)
    assert len(result["items"]) == 201 and result["limited"] is False
    assert {x["task_context"]["work_task_id"] for x in result["items"]} == set(s.task_ids)
    async with database.async_session_factory() as db:
        # Reopen so the independent options endpoint must also exceed its old 200 cap.
        (await db.get(WorkTask, s.task_ids[-1])).status = WorkTaskStatus.open
        await db.flush()
        options = await service.task_options(db, project_id=s.pid, actor_id=s.actors["leader"])
        assert len(options["items"]) == 201
        assert {x["id"] for x in options["items"]} == set(s.task_ids)
        assert all(x["workpoint_name"] == "Synthetic workpoint 0" for x in options["items"])
        (await db.get(WorkTask, s.task_ids[-1])).status = WorkTaskStatus.closed
        (await db.get(WorkTask, s.task_ids[-2])).workpoint_id = uuid.UUID(s.foreign_workpoint)
        await db.flush()
        filtered = await service.task_options(db, project_id=s.pid, actor_id=s.actors["leader"])
        assert {x["id"] for x in filtered["items"]} == set(s.task_ids[:-2])
        await db.rollback()


@_run_async
async def test_revoke_requires_current_project_manager_and_binding(catalog):
    s = await _base(catalog)
    original = await _create(s)
    for case in ("foreign_binding", "unlinked_actor", "technician", "missing_binding"):
        project, actor, binding = s.pid, s.actors["leader"], original["id"]
        expected = ForbiddenException
        if case == "foreign_binding":
            project, actor = s.other, s.actors["admin"]
        elif case == "unlinked_actor":
            project = s.other
        elif case == "technician":
            actor = s.actors["technician"]
        else:
            binding, expected = str(uuid.uuid4()), NotFoundException
        async with database.async_session_factory() as db:
            with pytest.raises(expected):
                await service.revoke_binding(db, binding_id=binding, actor_id=actor,
                    data=SpatialBindingRevoke(project_id=project, expected_version=1, reason="Scoped withdrawal"))
            row = await db.get(TaskSpatialBinding, original["id"])
            assert row.status == "confirmed" and row.version == 1
            assert len(await _audits(db, original["id"])) == 1


def test_registered_api_auth_scope_and_commit_then_revoke(catalog, client_tokens):
    client, tokens = client_tokens
    s = asyncio.run(_base(catalog))
    params = {"project_id": s.pid, "catalog_id": CATALOG["catalog_id"]}
    assert client.get(f"{URL}/overview", params=params).status_code == 401
    forbidden = client.post(f"{URL}/bindings", json=_payload(s), headers=auth_header(tokens["technician"]))
    assert forbidden.status_code == 403
    other = client.get(f"{URL}/overview", params=params | {"project_id": s.other},
                       headers=auth_header(tokens["leader"]))
    assert other.status_code == 403
    headers = auth_header(tokens["leader"])
    created = client.post(f"{URL}/bindings", json=_payload(s), headers=headers)
    assert created.status_code == 200, created.text
    assert created.headers["cache-control"] == "private, no-store"
    row = created.json()["data"]
    tasks = client.get(f"{URL}/tasks", params={"project_id": s.pid}, headers=headers)
    assert tasks.status_code == 200 and tasks.headers["cache-control"] == "private, no-store"
    assert [x["id"] for x in tasks.json()["data"]["items"]] == s.task_ids
    overview = client.get(f"{URL}/overview", params=params, headers=headers)
    assert overview.status_code == 200 and overview.headers["cache-control"] == "private, no-store"
    assert overview.json()["data"]["items"][0]["binding"]["id"] == row["id"]
    revoked = client.post(f"{URL}/bindings/{row['id']}/revoke", headers=headers,
        json={"project_id": s.pid, "expected_version": 1, "reason": "Synthetic correction"})
    assert revoked.status_code == 200 and revoked.headers["cache-control"] == "private, no-store"
    assert revoked.json()["data"]["status"] == "revoked"
    assert client.get(f"{URL}/overview", params=params, headers=headers).json()["data"]["items"] == []


@pytest.mark.parametrize("endpoint", ["overview", "bindings"])
def test_api_catalog_failure_is_private_safe_503(catalog, client_tokens, monkeypatch, endpoint):
    client, tokens = client_tokens
    s = asyncio.run(_base(catalog))

    def unavailable(_project):
        raise SpatialCatalogUnavailable("synthetic-private-path-must-not-leak")

    monkeypatch.setattr(service, "get_catalog_for_project", unavailable)
    headers = auth_header(tokens["leader"])
    response = (client.get(f"{URL}/overview", headers=headers,
        params={"project_id": s.pid, "catalog_id": CATALOG["catalog_id"]}) if endpoint == "overview"
        else client.post(f"{URL}/bindings", headers=headers, json=_payload(s)))
    assert response.status_code == 503 and response.headers["cache-control"] == "private, no-store"
    assert "synthetic-private-path-must-not-leak" not in response.text


def test_registered_create_api_enforces_schema(catalog, client_tokens):
    client, tokens = client_tokens
    s = asyncio.run(_base(catalog))
    for changes in ({"location_confirmed": 1}, {"route_label": "  "}, {"marker_snapshot": SNAPSHOT_A}):
        response = client.post(f"{URL}/bindings", headers=auth_header(tokens["leader"]),
                               json=_payload(s, **changes))
        assert response.status_code == 422 and catalog["calls"] == []


def test_registered_revoke_api_enforces_schema(catalog, client_tokens):
    client, tokens = client_tokens
    s = asyncio.run(_base(catalog))
    for changes in ({"expected_version": True}, {"expected_version": "1"}, {"reason": "  "}, {"unexpected": 1}):
        response = client.post(f"{URL}/bindings/{uuid.uuid4()}/revoke", headers=auth_header(tokens["leader"]),
            json=dict(project_id=s.pid, expected_version=1, reason="Synthetic check") | changes)
        assert response.status_code == 422


def test_overview_api_rejects_malformed_scope_and_cutoffs(catalog, client_tokens):
    client, tokens = client_tokens
    s = asyncio.run(_base(catalog))
    for changes in ({"project_id": "invalid"}, {"as_of": "not-a-date"},
                    {"fact_cutoff": "not-a-date"}, {"catalog_id": ""}):
        response = client.get(f"{URL}/overview", headers=auth_header(tokens["leader"]),
            params=dict(project_id=s.pid, catalog_id=CATALOG["catalog_id"]) | changes)
        assert response.status_code == 422


@_run_async
async def test_plan_context_never_combines_activity_with_another_import_hash(catalog):
    s = await _base(catalog, 2)
    for task_id in s.task_ids:
        await _create(s, work_task_id=task_id)
    async with database.async_session_factory() as db:
        batches = [P6Import(project_id=s.pid, file_name=f"synthetic-{i}.xer", sha256=digit * 64,
                            imported_by=s.actors["leader"]) for i, digit in enumerate(("c", "d"))]
        db.add_all(batches)
        await db.flush()
        activity = P6Task(project_id=s.pid, import_id=batches[0].id, task_id="same-source-id",
                          task_code="SYN-P6", task_name="Owned first import activity")
        db.add(activity)
        await db.flush()
        db.add_all([TaskPlanMapping(project_id=s.pid, import_id=batch.id, p6_task_id=activity.id,
            work_task_id=task_id, allocation_ratio=1, version_number=1,
            confirmed_by=s.actors["leader"], confirmed_at=STAMP - timedelta(days=1))
            for task_id, batch in zip(s.task_ids, batches)])
        good_import, good_activity = str(batches[0].id), str(activity.id)
        await db.commit()
    contexts = {x["binding"]["work_task_id"]: x["task_context"] for x in (await _overview(s))["items"]}
    good = contexts[s.task_ids[0]]["plans"]
    assert len(good) == 1
    assert (good[0]["import_id"], good[0]["p6_task_id"], good[0]["source_sha256"], good[0]["task_name"]) == (
        good_import, good_activity, "c" * 64, "Owned first import activity")
    assert contexts[s.task_ids[1]]["plans"] == []


@_run_async
async def test_foreign_issue_reference_cannot_leak_id_or_redirect_task_todo(catalog):
    s = await _base(catalog, 2)
    for task_id in s.task_ids:
        await _create(s, work_task_id=task_id)
    async with database.async_session_factory() as db:
        foreign_issue = Issue(project_id=s.other, work_task_id=s.task_ids[1],
                              title="Synthetic invalid cross-scope issue", created_by=s.actors["leader"])
        own_issue = Issue(project_id=s.pid, work_task_id=s.task_ids[1],
                          title="Synthetic lawful responsibility chain", created_by=s.actors["leader"])
        db.add_all([foreign_issue, own_issue])
        await db.flush()
        bad = Warning(project_id=s.pid, rule_code="SYNTHETIC", rule_version="1",
            subject_type="work_task", subject_id=s.task_ids[0], title="Synthetic malformed issue link",
            dedup_key=f"synthetic-{uuid.uuid4().hex}", linked_issue_id=foreign_issue.id,
            status=WarningStatus.open, evidence_sufficient=True)
        good = Warning(project_id=s.pid, rule_code="SYNTHETIC", rule_version="1",
            subject_type="work_task", subject_id=s.task_ids[0], title="Synthetic lawful issue link",
            dedup_key=f"synthetic-{uuid.uuid4().hex}", linked_issue_id=own_issue.id,
            status=WarningStatus.open, evidence_sufficient=True)
        db.add_all([bad, good])
        await db.flush()
        bad_id, good_id, foreign_id, own_id = map(str, (bad.id, good.id, foreign_issue.id, own_issue.id))
        await db.commit()
    contexts = {x["binding"]["work_task_id"]: x["task_context"] for x in (await _overview(s))["items"]}
    first, second = contexts[s.task_ids[0]]["todos"], contexts[s.task_ids[1]]["todos"]
    assert [t["id"] for t in first] == [bad_id]
    assert first[0]["issue_id"] is None and first[0]["association_basis"] == "work_task"
    assert [t["id"] for t in second] == [good_id]
    assert second[0]["issue_id"] == own_id and second[0]["association_basis"] == "rectification_task"
    assert foreign_id not in json.dumps(contexts)
