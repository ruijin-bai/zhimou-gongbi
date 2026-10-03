"""P6 快照保护：合成 XER + 每例独立内存 SQLite，不连接业务服务。"""
import asyncio
from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.exceptions import ConflictException
from app.database import Base
from app.models.fact_ledger import WorkTask
from app.models.p6 import P6Import, P6Task
from app.models.project import Project
from app.models.warning import Warning, WarningStatus
from app.models.workpoint import Workpoint
from app.services import p6_service as svc


def _xer(name="Synthetic activity"):
    lines = [
        "%T\tPROJECT", "%F\tproj_id\tproj_name", "%R\t1\tSnapshot test",
        "%T\tTASK", "%F\ttask_id\ttask_code\ttask_name",
        f"%R\tT1\tA1\t{name}", "%E",
    ]
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")


async def _run(scenario):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as db:
            project = Project(name="Synthetic snapshot test", code="P6-SNAPSHOT")
            db.add(project)
            await db.flush()
            await scenario(db, project)
    finally:
        await engine.dispose()


async def _import(db, project, raw=None):
    result = await svc.import_xer(db, str(project.id), raw or _xer(), "original.xer", None)
    task = (await db.execute(select(P6Task).where(P6Task.import_id == result["id"]))).scalar_one()
    return result, task


async def _map_task(db, project, task):
    workpoint = Workpoint(project_id=project.id, name="Synthetic front", code="FRONT")
    db.add(workpoint)
    await db.flush()
    work_task = WorkTask(
        project_id=project.id, workpoint_id=workpoint.id,
        process_code="EXCAVATION", metric_code="quantity", unit="m³",
    )
    db.add(work_task)
    await db.flush()
    task.workpoint_id = workpoint.id
    task.work_task_id = work_task.id
    task.allocation_rule = "sole"
    task.allocation_ratio = Decimal("1")
    task.mapping_status = "confirmed"
    task.mapping_confirmed_at = datetime(2026, 10, 1)
    await db.flush()


def test_same_hash_reuses_snapshot_and_preserves_confirmed_mapping():
    async def scenario(db, project):
        original, task = await _import(db, project)
        await _map_task(db, project, task)
        frozen = (task.id, task.work_task_id, task.workpoint_id, task.mapping_confirmed_at)
        repeated = await svc.import_xer(db, str(project.id), _xer(), "renamed.xer", None)
        assert repeated["id"] == original["id"]
        assert repeated["replaced_import_id"] is None
        assert repeated["file_name"] == "original.xer"
        assert repeated["imported_at"] == original["imported_at"]
        await db.flush()
        assert await db.scalar(select(func.count()).select_from(P6Import)) == 1
        assert await db.scalar(select(func.count()).select_from(P6Task)) == 1
        preserved = (await db.execute(select(P6Task))).scalar_one()
        assert (preserved.id, preserved.work_task_id, preserved.workpoint_id,
                preserved.mapping_confirmed_at) == frozen
        assert preserved.mapping_status == "confirmed"
        assert preserved.allocation_ratio == Decimal("1")
    asyncio.run(_run(scenario))


def test_same_hash_is_isolated_between_projects():
    async def scenario(db, project):
        first, _ = await _import(db, project)
        second_project = Project(name="Second synthetic project", code="P6-SECOND")
        db.add(second_project)
        await db.flush()
        second, second_task = await _import(db, second_project)
        repeated = await svc.import_xer(db, str(second_project.id), _xer(), "again.xer", None)
        assert first["id"] != second["id"]
        assert repeated["id"] == second["id"]
        assert str(second_task.project_id) == str(second_project.id)
        assert await db.scalar(select(func.count()).select_from(P6Import)) == 2
        assert await db.scalar(select(func.count()).select_from(P6Task)) == 2
    asyncio.run(_run(scenario))


def test_changed_xer_adds_snapshot_without_rewriting_previous_mapping():
    async def scenario(db, project):
        first, first_task = await _import(db, project)
        await _map_task(db, project, first_task)
        mapped_id = first_task.work_task_id
        second, _ = await _import(db, project, _xer("Updated activity"))
        assert second["id"] != first["id"]
        await db.refresh(first_task)
        assert first_task.work_task_id == mapped_id
        assert first_task.task_name == "Synthetic activity"
        assert await db.scalar(select(func.count()).select_from(P6Import)) == 2
    asyncio.run(_run(scenario))


@pytest.mark.parametrize("reference", ["work_task", "confirmed"])
def test_referenced_mapping_blocks_delete(reference):
    async def scenario(db, project):
        imported, task = await _import(db, project)
        if reference == "work_task":
            await _map_task(db, project, task)
            task.mapping_status = "pending"
        else:
            task.mapping_status = "confirmed"
        await db.flush()
        with pytest.raises(ConflictException, match="引用") as caught:
            await svc.delete_import(db, imported["id"])
        assert caught.value.code == 409
        assert await db.scalar(select(func.count()).select_from(P6Import)) == 1
        assert await db.scalar(select(func.count()).select_from(P6Task)) == 1
    asyncio.run(_run(scenario))


@pytest.mark.parametrize("status", [WarningStatus.open, WarningStatus.closed, WarningStatus.dismissed])
@pytest.mark.parametrize("compact_id", [False, True])
def test_warning_plan_version_blocks_delete_even_after_closure(status, compact_id):
    async def scenario(db, project):
        imported, task = await _import(db, project)
        db.add(Warning(
            project_id=project.id, rule_code="P6_TASK_OVERDUE", rule_version="v1",
            plan_version=imported["id"].replace("-", "") if compact_id else imported["id"],
            subject_type="p6_task", subject_id=str(task.id),
            title="Synthetic warning", dedup_key="snapshot-warning", status=status,
        ))
        await db.flush()
        with pytest.raises(ConflictException, match="引用"):
            await svc.delete_import(db, imported["id"])
        assert await db.scalar(select(func.count()).select_from(P6Import)) == 1
        assert await db.scalar(select(func.count()).select_from(P6Task)) == 1
        assert await db.scalar(select(func.count()).select_from(Warning)) == 1
    asyncio.run(_run(scenario))


def test_unreferenced_import_can_still_be_deleted():
    async def scenario(db, project):
        imported, _ = await _import(db, project)
        await svc.delete_import(db, imported["id"])
        assert await db.scalar(select(func.count()).select_from(P6Import)) == 0
        assert await db.scalar(select(func.count()).select_from(P6Task)) == 0
        await svc.delete_import(db, imported["id"])
    asyncio.run(_run(scenario))
