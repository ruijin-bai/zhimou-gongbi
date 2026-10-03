"""Actual owned PostgreSQL contention and immutable spatial-history contracts."""
import asyncio
import copy
from datetime import datetime, timedelta
import json
import os
from types import SimpleNamespace
import uuid

import pytest


if not os.environ.get("ZHIMOU_TEST_PG_DSN") or os.environ.get("ZHIMOU_TEST_SYNTHETIC_FIXTURES") != "1":
    pytest.skip("requires owned PostgreSQL and explicit synthetic opt-in", allow_module_level=True)

from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import IntegrityError

from app import database
from app.core.exceptions import ConflictException
from app.core.permission_codes import Permissions
from app.core.permissions import check_permission
from app.models.fact_ledger import SourceKind, WorkTask, WorkTaskStatus
from app.models.operation_log import OperationLog
from app.models.project import Project
from app.models.task_spatial_binding import TaskSpatialBinding
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.models.workpoint import NodeType, Workpoint
from app.schemas.spatial import SpatialBindingCreate, SpatialBindingRevoke
from app.services import spatial_binding_service as service
from tests.test_notification_gateway_pg import _owned_target


CATALOG = {
    "catalog_id": "synthetic-spatial-catalog", "asset_sha256": "a" * 64,
    "source": {"sha256": "b" * 64},
    "markers": [
        {"id": "synthetic-marker-a", "name": "Synthetic K0+100 A", "point": [0.0, 0.0],
         "chainage_m": 100.0, "kind": "chainage"},
        {"id": "synthetic-marker-b", "name": "Synthetic K0+100 B", "point": [0.001, 0.0],
         "chainage_m": 100.0, "kind": "chainage"},
    ],
}
FIXED_FIELDS = (
    "id", "project_id", "work_task_id", "catalog_id", "asset_sha256", "source_sha256",
    "marker_id", "route_label", "confirmation_note", "marker_snapshot", "source_kind",
    "confirmed_by", "confirmed_at",
)


@pytest.fixture(autouse=True)
def owned_catalog(monkeypatch):
    projects = set()
    def synthetic_catalog(project):
        return copy.deepcopy(CATALOG) if str(project.id) in projects else None
    monkeypatch.setattr(service, "get_catalog_for_project", synthetic_catalog)
    return projects


async def _scenario(owned_catalog):
    target = _owned_target()
    async with database.async_session_factory() as db:
        actual = (await db.execute(text("SELECT current_database(), current_user"))).one()
        assert actual == (target.database, target.username), "actual PG identity escaped owned target"
        token = uuid.uuid4().hex[:20]
        projects = [Project(name=f"Synthetic spatial {i} {token}", code=f"SPG-{i}-{token}",
                            status="active", is_active=True) for i in range(2)]
        managers = [User(username=f"syn-spatial-{i}-{token}", full_name=f"Synthetic spatial manager {i}",
                         password_hash="synthetic-unusable-password", role=UserRole.manager, is_active=True)
                    for i in range(2)]
        assert all(len(user.username) <= 50 and check_permission(user.role, Permissions.COCKPIT_MANAGE)
                   for user in managers)
        db.add_all([*projects, *managers])
        await db.flush()
        db.add_all([UserProjectLink(project_id=projects[0].id, user_id=user.id) for user in managers])
        workpoints = [Workpoint(project_id=project.id, name=f"Synthetic PG unit {i}",
                               code=f"SYN-SP-{i}", node_type=NodeType.unit) for i, project in enumerate(projects)]
        db.add_all(workpoints)
        await db.flush()
        tasks = [WorkTask(project_id=project.id, workpoint_id=workpoint.id,
                          process_code="SYN-SPATIAL", process_name="Synthetic location task",
                          metric_code="quantity", unit="m", status=WorkTaskStatus.open,
                          source_kind=SourceKind.synthetic, created_by=managers[0].id)
                 for project, workpoint in zip(projects, workpoints)]
        db.add_all(tasks)
        await db.flush()
        result = SimpleNamespace(project_id=str(projects[0].id), other_project_id=str(projects[1].id),
            task_id=str(tasks[0].id), other_task_id=str(tasks[1].id),
            managers=tuple(str(user.id) for user in managers))
        await db.commit()
    owned_catalog.add(result.project_id)
    return result


def _create_data(scenario, marker="synthetic-marker-a"):
    return SpatialBindingCreate(project_id=scenario.project_id, work_task_id=scenario.task_id,
        catalog_id=CATALOG["catalog_id"], asset_sha256=CATALOG["asset_sha256"],
        source_sha256=CATALOG["source"]["sha256"], marker_id=marker,
        route_label=" Synthetic route ", confirmation_note=" Explicit synthetic location check ",
        location_confirmed=True)


async def _create(scenario):
    async with database.async_session_factory() as db:
        result = await service.create_binding(db, actor_id=scenario.managers[0], data=_create_data(scenario))
        await db.commit()
        return result


async def _audits(db, scenario, action):
    return (await db.execute(select(OperationLog).where(OperationLog.entity_type == "task_spatial_binding",
        OperationLog.operator_id.in_(scenario.managers), OperationLog.action == action))).scalars().all()


def _fixed(row):
    return {name: copy.deepcopy(getattr(row, name)) for name in FIXED_FIELDS}


async def _observe_blocking(waiter, holder):
    async with database.async_session_factory() as observer:
        deadline = asyncio.get_running_loop().time() + 6
        while asyncio.get_running_loop().time() < deadline:
            blockers = await observer.scalar(text("SELECT pg_blocking_pids(:pid)"), {"pid": waiter})
            if holder in blockers:
                return
            await asyncio.sleep(0.015)
    pytest.fail("PostgreSQL did not report the expected spatial task-row lock wait")


async def _race(operation, *, binding_id=None):
    ready = [asyncio.Event(), asyncio.Event()]
    start, winner_changed, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    pids = {}

    async def request(index):
        async with database.async_session_factory() as db:
            try:
                await db.execute(text("SET LOCAL statement_timeout = '12s'"))
                pids[index] = await db.scalar(text("SELECT pg_backend_pid()"))
                if binding_id:
                    stale = await db.get(TaskSpatialBinding, binding_id)
                    assert stale.status == "confirmed" and stale.version == 1
                ready[index].set()
                await start.wait()
                if index == 1:
                    await winner_changed.wait()
                try:
                    result = await operation(db, index)
                except ConflictException as exc:
                    assert exc.code == 409
                    await db.rollback()
                    return {"code": 409}
                if index == 0:
                    winner_changed.set()
                    await release.wait()  # Retain the real locks after service/audit flush.
                await db.commit()
                return {"code": 200, "result": result}
            finally:
                await db.rollback()

    tasks = [asyncio.create_task(request(index)) for index in (0, 1)]
    try:
        await asyncio.wait_for(asyncio.gather(*(item.wait() for item in ready)), 6)
        assert pids[0] != pids[1], "requests must have independent PostgreSQL connections"
        start.set()
        await asyncio.wait_for(winner_changed.wait(), 6)
        await _observe_blocking(pids[1], pids[0])
        assert not tasks[1].done(), "loser must wait for the uncommitted winner"
        release.set()
        results = await asyncio.wait_for(asyncio.gather(*tasks), 8)
    finally:
        start.set()
        winner_changed.set()
        release.set()
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    assert [result["code"] for result in results] == [200, 409]
    return results[0]["result"]


def test_actual_pg_two_confirmations_one_binding_one_audit(owned_catalog):
    async def run():
        scenario = await _scenario(owned_catalog)
        async def confirm(db, index):
            return await service.create_binding(db, actor_id=scenario.managers[index], data=_create_data(scenario))
        result = await _race(confirm)
        async with database.async_session_factory() as db:
            rows = (await db.execute(select(TaskSpatialBinding).where(
                TaskSpatialBinding.work_task_id == scenario.task_id))).scalars().all()
            assert len(rows) == 1 and str(rows[0].id) == result["id"]
            row = rows[0]
            assert (row.status, row.active_slot, row.version, row.source_kind) == ("confirmed", 1, 1, "synthetic")
            assert row.marker_snapshot == CATALOG["markers"][0]
            assert str(row.confirmed_by) == scenario.managers[0]
            audits = await _audits(db, scenario, "confirm")
            assert len(audits) == 1 and str(audits[0].entity_id) == result["id"]
            assert str(audits[0].operator_id) == scenario.managers[0]
            assert json.loads(audits[0].remark)["version"] == 1
    asyncio.run(run())


def test_actual_pg_two_v1_revocations_one_winner_one_audit_fixed_snapshot(owned_catalog):
    async def run():
        scenario = await _scenario(owned_catalog)
        binding = await _create(scenario)
        async with database.async_session_factory() as db:
            before = _fixed(await db.get(TaskSpatialBinding, binding["id"]))
        async def revoke(db, index):
            return await service.revoke_binding(db, binding_id=binding["id"], actor_id=scenario.managers[index],
                data=SpatialBindingRevoke(project_id=scenario.project_id, expected_version=1,
                                          reason=f"Synthetic withdrawal {index}"))
        result = await _race(revoke, binding_id=binding["id"])
        assert result["status"] == "revoked" and result["version"] == 2
        async with database.async_session_factory() as db:
            row = await db.get(TaskSpatialBinding, binding["id"])
            assert _fixed(row) == before and row.active_slot is None and row.version == 2
            assert str(row.revoked_by) == scenario.managers[0] and row.revoked_at is not None
            assert row.revocation_reason == "Synthetic withdrawal 0"
            audits = await _audits(db, scenario, "revoke")
            assert len(audits) == 1 and str(audits[0].entity_id) == binding["id"]
            assert str(audits[0].operator_id) == scenario.managers[0]
            assert json.loads(audits[0].remark)["version"] == 2
            assert len(await _audits(db, scenario, "confirm")) == 1
    asyncio.run(run())


async def _reject_guard(db, statement):
    with pytest.raises(IntegrityError) as caught:
        async with db.begin_nested():
            await db.execute(statement)
    assert getattr(caught.value.orig, "sqlstate", None) == "23514", "expected actual PostgreSQL invariant rejection"


def test_actual_pg_exact_guard_immutable_columns_delete_reactivation_and_repeat(owned_catalog):
    async def run():
        scenario = await _scenario(owned_catalog)
        binding = await _create(scenario)
        async with database.async_session_factory() as db:
            guards = (await db.execute(text("""SELECT t.tgname, t.tgenabled::text, t.tgtype, p.proname,
                    n.nspname = current_schema()
                FROM pg_trigger t JOIN pg_proc p ON p.oid = t.tgfoid JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE t.tgrelid = 'task_spatial_bindings'::regclass AND NOT t.tgisinternal"""))).all()
            assert len(guards) == 1
            name, state, events, function, current_namespace = guards[0]
            assert name == "trg_task_spatial_bindings_guard" and state in {"O", "A"}
            assert events == 27 and function == "zhimou_task_spatial_binding_guard" and current_namespace is True
            row = await db.get(TaskSpatialBinding, binding["id"])
            before = _fixed(row)
            revoke = {"status": "revoked", "active_slot": None, "version": 2,
                      "revoked_by": scenario.managers[0], "revoked_at": datetime(2026, 7, 1),
                      "revocation_reason": "Synthetic direct-SQL guard acceptance"}
            point = copy.deepcopy(before["marker_snapshot"])
            point["point"] = [0.002, 0.0]
            mutations = {
                "id": str(uuid.uuid4()), "project_id": scenario.other_project_id,
                "work_task_id": scenario.other_task_id, "catalog_id": "synthetic-other-catalog",
                "asset_sha256": "c" * 64, "source_sha256": "d" * 64,
                "marker_id": "synthetic-marker-b", "route_label": "Changed synthetic route",
                "confirmation_note": "Changed historical basis", "marker_snapshot": point,
                "source_kind": "demo", "confirmed_by": scenario.managers[1],
                "confirmed_at": before["confirmed_at"] + timedelta(days=1),
            }
            for field, value in mutations.items():
                # A complete valid revocation accompanies each changed fixed
                # field, proving the provenance guard itself rejects the edit.
                await _reject_guard(db, update(TaskSpatialBinding).where(TaskSpatialBinding.id == binding["id"])
                    .values(**(revoke | {field: value})).execution_options(synchronize_session=False))
                await db.refresh(row)
                assert _fixed(row) == before and (row.status, row.active_slot, row.version) == ("confirmed", 1, 1)
            await _reject_guard(db, delete(TaskSpatialBinding).where(TaskSpatialBinding.id == binding["id"]))
            await _reject_guard(db, update(TaskSpatialBinding).where(TaskSpatialBinding.id == binding["id"])
                .values(version=2).execution_options(synchronize_session=False))
            await _reject_guard(db, update(TaskSpatialBinding).where(TaskSpatialBinding.id == binding["id"])
                .values(**(revoke | {"version": 3})).execution_options(synchronize_session=False))
            await db.execute(update(TaskSpatialBinding).where(TaskSpatialBinding.id == binding["id"])
                .values(**revoke).execution_options(synchronize_session=False))
            await db.refresh(row)
            assert _fixed(row) == before and (row.status, row.active_slot, row.version) == ("revoked", None, 2)
            await _reject_guard(db, update(TaskSpatialBinding).where(TaskSpatialBinding.id == binding["id"])
                .values(status="confirmed", active_slot=1, version=3, revoked_by=None,
                        revoked_at=None, revocation_reason=None).execution_options(synchronize_session=False))
            await _reject_guard(db, update(TaskSpatialBinding).where(TaskSpatialBinding.id == binding["id"])
                .values(**(revoke | {"version": 3})).execution_options(synchronize_session=False))
            await _reject_guard(db, delete(TaskSpatialBinding).where(TaskSpatialBinding.id == binding["id"]))
            await db.refresh(row)
            assert _fixed(row) == before and row.version == 2 and row.status == "revoked"
            await db.rollback()  # All direct-SQL guard attempts affect owned synthetic rows only.
    asyncio.run(run())


def test_actual_pg_service_revocation_releases_slot_new_row_keeps_old_history(owned_catalog):
    async def run():
        scenario = await _scenario(owned_catalog)
        first = await _create(scenario)
        async with database.async_session_factory() as db:
            before = _fixed(await db.get(TaskSpatialBinding, first["id"]))
            revoked = await service.revoke_binding(db, binding_id=first["id"], actor_id=scenario.managers[1],
                data=SpatialBindingRevoke(project_id=scenario.project_id, expected_version=1,
                                          reason="  Explicit new synthetic reference point  "))
            assert revoked["version"] == 2 and revoked["active_slot"] is None
            second = await service.create_binding(db, actor_id=scenario.managers[1],
                                                 data=_create_data(scenario, "synthetic-marker-b"))
            await db.commit()
        async with database.async_session_factory() as db:
            old = await db.get(TaskSpatialBinding, first["id"])
            current = await db.get(TaskSpatialBinding, second["id"])
            assert old.id != current.id and _fixed(old) == before
            assert (old.status, old.active_slot, old.version) == ("revoked", None, 2)
            assert old.revocation_reason == "Explicit new synthetic reference point"
            assert (current.status, current.active_slot, current.version, current.source_kind) == ("confirmed", 1, 1, "synthetic")
            assert current.marker_id == "synthetic-marker-b" and current.marker_snapshot == CATALOG["markers"][1]
            assert current.marker_snapshot["chainage_m"] == old.marker_snapshot["chainage_m"]
            assert current.marker_snapshot["point"] != old.marker_snapshot["point"]
            rows = (await db.execute(select(TaskSpatialBinding).where(
                TaskSpatialBinding.work_task_id == scenario.task_id))).scalars().all()
            assert len(rows) == 2 and sum(row.active_slot == 1 for row in rows) == 1
            assert len(await _audits(db, scenario, "confirm")) == 2
            assert len(await _audits(db, scenario, "revoke")) == 1
    asyncio.run(run())
