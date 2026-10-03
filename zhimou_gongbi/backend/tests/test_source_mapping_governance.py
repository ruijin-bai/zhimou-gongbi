"""来源身份/治理修订和词表CAS，独立内存库，全合成，不执行迁移。"""
import asyncio
import json
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy import event, select, func
from sqlalchemy.exc import IntegrityError

from app.api import provenance, dictionaries
from app.core.exceptions import AppException, ConflictException, ValidationException, app_exception_handler
from app.dependencies import get_db, get_current_user
from app.models import User, UserRole, UserProjectLink, ProjectDictionary
from app.models.fact_ledger import WorkTask, ActualEntry, TaskPlanMapping, ProjectSourceMapping, SourceKind
from app.models.p6 import P6Import, P6Task
from app.schemas.source_mapping import SourceMappingRevision
from app.services import source_mapping_service as svc
from app.services.dictionary_service import DictionaryService
from tests.test_dictionary_mainline_governance import _run, _snapshot, _writes, PROTECTED


async def world(scenario):
    async def extended(w):
        db = w["db"]
        manager = User(username="source-manager", password_hash="synthetic", role=UserRole.manager, full_name="合成治理人")
        db.add(manager); await db.flush(); db.add(UserProjectLink(user_id=manager.id, project_id=w["a"].id))
        targets = {}
        for project, wp in ((w["a"], w["wps"][0]), (w["b"], w["wps"][1])):
            task = WorkTask(project_id=project.id, workpoint_id=wp.id, process_code="same-process", process_name="同名工序", metric_code="quantity", unit="m³", target_quantity=100, unit_price=7, currency="USD", price_basis="BOQ-OLD / R1", source_kind=SourceKind.legacy_unknown)
            imp = P6Import(project_id=project.id, file_name="合成出处.xer", sha256="a"*64)
            db.add_all([task, imp]); await db.flush()
            plan = P6Task(project_id=project.id, import_id=imp.id, task_id="source-plan", task_name="同名P6作业", task_code="A1", planned_quantity=100)
            db.add(plan); await db.flush()
            targets[str(project.id)] = {"work_task": task.id, "workpoint": wp.id, "p6_task": plan.id}
            db.add(TaskPlanMapping(project_id=project.id, import_id=imp.id, p6_task_id=plan.id, work_task_id=task.id, allocation_ratio=1, confirmed_by=w["admin"].id, note="原计量分配不可被来源治理改写"))
            db.add(ActualEntry(project_id=project.id, work_task_id=task.id, quantity=12, unit="m³", occurrence_date=date(2026,10,1), unit_price=7, currency="USD", source_kind=SourceKind.legacy_unknown, release_key="syn-"+str(project.id), released_by=w["admin"].id))
        await db.commit(); w["sql"].clear()
        w.update({"manager": manager, "targets": targets})
        await scenario(w)
    await _run(extended)


def request(w, kind="work_task", *, version="R1", revision=0, mapping_id=None, project=None, **extra):
    project = project or w["a"]
    data = {"source_system":"boq", "external_id":"BOQ-001", "source_version":version,
        "target_type":kind, "target_id":w["targets"][str(project.id)][kind],
        "note":"清单编号BOQ-001，合同来源版本"+version+"；人工核对对象身份，不认定价格。",
        "confirmed":True, "expected_revision":revision, "expected_mapping_id":mapping_id}
    data.update(extra)
    return SourceMappingRevision.model_validate(data)


def app(w, actor=None):
    instance = FastAPI(); instance.include_router(provenance.router,prefix="/provenance"); instance.include_router(dictionaries.router,prefix="/projects")
    instance.add_exception_handler(AppException,app_exception_handler)
    async def database(): yield w["db"]
    async def user(): return actor or w["manager"]
    instance.dependency_overrides[get_db]=database; instance.dependency_overrides[get_current_user]=user
    return instance


def client(w, actor=None):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app(w,actor)),base_url="http://synthetic.test")


@pytest.mark.parametrize("kind",["work_task","workpoint","p6_task"])
def test_source_target_types_are_explicit_and_do_not_touch_facts_prices_or_plan_mapping(kind):
    async def scenario(w):
        before=await _snapshot(w["db"],PROTECTED+(WorkTask,ActualEntry,TaskPlanMapping,P6Task))
        result=await svc.append_revision(w["db"],str(w["a"].id),request(w,kind),str(w["manager"].id))
        assert result["scope"]=="source_identity_only" and result["mapping"]["governance_revision"]==1
        assert result["mapping"]["confirmation_status"]=="confirmed"
        assert result["mapping"]["confirmed_by"]==str(w["manager"].id)
        assert await _snapshot(w["db"],PROTECTED+(WorkTask,ActualEntry,TaskPlanMapping,P6Task))==before
        assert all("actual_entries" not in sql and "work_tasks" not in sql and "task_plan_mappings" not in sql for sql in _writes(w))
    asyncio.run(world(scenario))


def test_same_source_version_appends_governance_revision_and_retains_every_old_field():
    async def scenario(w):
        first=(await svc.append_revision(w["db"],str(w["a"].id),request(w),str(w["manager"].id)))["mapping"]
        second=(await svc.append_revision(w["db"],str(w["a"].id),request(w,"workpoint",revision=1,mapping_id=first["id"],note="明确修正内部指向，旧关联保留"),str(w["admin"].id)))["mapping"]
        records=(await svc.list_mappings(w["db"],str(w["a"].id)))["items"]
        assert len(records)==2 and second["governance_revision"]==2 and second["supersedes_id"]==first["id"]
        old=next(row for row in records if row["id"]==first["id"])
        assert {k:v for k,v in old.items() if k!="is_active"}=={k:v for k,v in first.items() if k!="is_active"}
        assert old["is_active"] is False and second["is_active"] is True
        assert len((await svc.list_mappings(w["db"],str(w["a"].id),include_history=False))["items"])==1
    asyncio.run(world(scenario))


def test_different_physical_source_versions_keep_their_active_identity():
    async def scenario(w):
        r1=await svc.append_revision(w["db"],str(w["a"].id),request(w,version="R1"),str(w["manager"].id))
        r2=await svc.append_revision(w["db"],str(w["a"].id),request(w,version="R2"),str(w["manager"].id))
        rows=(await svc.list_mappings(w["db"],str(w["a"].id),include_history=False))["items"]
        assert len(rows)==2 and {r["source_version"] for r in rows}=={"R1","R2"}
        assert all(r["governance_revision"]==1 for r in rows)
    asyncio.run(world(scenario))


@pytest.mark.parametrize("revision,wrong_id",[(0,False),(1,True),(2,False)])
def test_stale_revision_or_wrong_mapping_id_409_without_any_write(revision,wrong_id):
    async def scenario(w):
        first=(await svc.append_revision(w["db"],str(w["a"].id),request(w),str(w["manager"].id)))["mapping"]
        w["sql"].clear()
        with pytest.raises(ConflictException) as err:
            await svc.append_revision(w["db"],str(w["a"].id),request(w,revision=revision,mapping_id=uuid4() if wrong_id else first["id"]),str(w["manager"].id))
        assert err.value.data["current"]["id"]==first["id"] and _writes(w)==[]
        assert await w["db"].scalar(select(func.count()).select_from(ProjectSourceMapping))==1
    asyncio.run(world(scenario))


@pytest.mark.parametrize("kind",["work_task","workpoint","p6_task"])
def test_cross_project_target_rejected_no_partial_head_update(kind):
    async def scenario(w):
        w["sql"].clear()
        with pytest.raises(ValidationException):
            await svc.append_revision(w["db"],str(w["a"].id),request(w,kind,project=w["b"]),str(w["manager"].id))
        assert _writes(w)==[]
    asyncio.run(world(scenario))


def test_legacy_revision_one_does_not_gain_artificial_confirmation():
    async def scenario(w):
        row=ProjectSourceMapping(project_id=w["a"].id,source_system="boq",external_id="BOQ-001",source_version="R1",target_type="workpoint",target_id=w["wps"][0].id,note="旧说明",created_by=w["admin"].id)
        w["db"].add(row);await w["db"].commit()
        old=(await svc.list_mappings(w["db"],str(w["a"].id)))["items"][0]
        assert old["governance_revision"]==1 and old["confirmation_status"]=="legacy_unknown" and old["confirmed_at"] is None
        new=await svc.append_revision(w["db"],str(w["a"].id),request(w,revision=1,mapping_id=row.id),str(w["manager"].id))
        rows=(await svc.list_mappings(w["db"],str(w["a"].id)))["items"]
        legacy=next(r for r in rows if r["id"]==old["id"])
        assert legacy["confirmed_at"] is None and legacy["note"]=="旧说明"
    asyncio.run(world(scenario))


def test_source_reads_search_are_no_dml_and_do_not_seed_candidates():
    async def scenario(w):
        w["sql"].clear()
        async with client(w,w["actor"]) as c:
            r=await c.get('/provenance/sources',params={"project_id":str(w["a"].id)})
            assert r.status_code==200 and r.json()["data"]["items"]==[]
            for kind in ("work_task","workpoint","p6_task"):
                r=await c.get('/provenance/sources/targets',params={"project_id":str(w["a"].id),"target_type":kind})
                assert r.status_code==200 and len(r.json()["data"]["items"])==1
                assert r.json()["data"]["items"][0]["id"]==str(w["targets"][str(w["a"].id)][kind])
            assert (await c.get('/provenance/sources',params={"project_id":str(w["b"].id)})).status_code==403
        assert _writes(w)==[]
    asyncio.run(world(scenario))


@pytest.mark.parametrize("role",[UserRole.project_manager,UserRole.technician,UserRole.documenter])
def test_source_write_roles_rejected_while_scope_read_allowed(role):
    async def scenario(w):
        actor=User(id=w["actor"].id,username="synthetic",password_hash="synthetic",role=role)
        async with client(w,actor) as c:
            assert (await c.get('/provenance/sources',params={"project_id":str(w["a"].id)})).status_code==200
            r=await c.post('/provenance/sources',params={"project_id":str(w["a"].id)},json=request(w).model_dump(mode="json"))
            assert r.status_code==403
        assert _writes(w)==[]
    asyncio.run(world(scenario))


def test_confirmation_and_full_identity_required_no_real_source_side_effect():
    async def scenario(w):
        data=request(w).model_dump(mode="json")
        async with client(w) as c:
            for key,value in (("confirmed",False),("note"," "),("source_version"," "),("external_id"," "),("source_kind","real_capture")):
                bad={**data,key:value}
                r=await c.post('/provenance/sources',params={"project_id":str(w["a"].id)},json=bad)
                assert r.status_code==422
        assert _writes(w)==[]
    asyncio.run(world(scenario))


def test_dictionary_first_zero_then_exact_revision_and_old_candidate_shape():
    async def scenario(w):
        async with client(w,w["admin"]) as c:
            url=f"/projects/{w['a'].id}/dictionaries"
            initial=await c.get(url+'/config-view'); assert all(v["revision"]==0 for v in initial.json()["data"]["categories"].values())
            assert _writes(w)==[]
            saved=await c.put(url+'/unit',json={"values":["m³"],"expected_revision":0})
            assert saved.status_code==200 and saved.json()["data"]["revision"]==1
            current=await c.get(url+'/config-view'); assert current.json()["data"]["categories"]["unit"]['revision']==1
            legacy=await c.get(url); assert set(legacy.json()["data"])=={"project_id","crew","unit","process"}
            assert legacy.json()["data"]["unit"]==["m³"]
    asyncio.run(world(scenario))


@pytest.mark.parametrize("verb",["put","merge"])
def test_dictionary_missing_token_422_stale409_without_history_or_word_loss(verb):
    async def scenario(w):
        await DictionaryService.update_dictionary(w["db"],str(w["a"].id),"unit",["旧","保留"],str(w["admin"].id),expected_revision=0)
        before=await _snapshot(w["db"],PROTECTED+(WorkTask,ActualEntry,TaskPlanMapping,ProjectDictionary))
        w["sql"].clear()
        async with client(w,w["admin"]) as c:
            url=f"/projects/{w['a'].id}/dictionaries/unit"+('/merge' if verb=='merge' else '')
            body={"source":"旧","target":"新"} if verb=='merge' else {"values":["新"]}
            method=c.post if verb=='merge' else c.put
            assert (await method(url,json=body)).status_code==422
            stale=await method(url,json={**body,"expected_revision":0})
            assert stale.status_code==409
        assert _writes(w)==[] and await _snapshot(w["db"],PROTECTED+(WorkTask,ActualEntry,TaskPlanMapping,ProjectDictionary))==before
    asyncio.run(world(scenario))


def test_source_nested_failure_preserves_neighbor_transaction_and_active_history():
    async def scenario(w):
        first=(await svc.append_revision(w["db"],str(w["a"].id),request(w),str(w["manager"].id)))["mapping"]
        await w["db"].commit()
        w["b"].description="同事务旁边的合法未提交修改"
        once={"fail":True}
        def fail_source(conn,cursor,statement,params,context,many):
            if once["fail"] and statement.lstrip().upper().startswith("INSERT INTO PROJECT_SOURCE_MAPPINGS"):
                once["fail"]=False
                raise IntegrityError(statement,params,RuntimeError("synthetic failure"))
        event.listen(w["db"].bind.sync_engine,"before_cursor_execute",fail_source)
        with pytest.raises(ConflictException):
            await svc.append_revision(w["db"],str(w["a"].id),request(w,"workpoint",revision=1,mapping_id=first["id"]),str(w["manager"].id))
        assert w["b"].description=="同事务旁边的合法未提交修改"
        from app.models.project import Project
        assert (await w["db"].execute(select(Project.description).where(Project.id==w["b"].id))).scalar_one()=="同事务旁边的合法未提交修改"
        rows=(await svc.list_mappings(w["db"],str(w["a"].id)))["items"]
        assert len(rows)==1 and rows[0]["id"]==first["id"] and rows[0]["is_active"]
    asyncio.run(world(scenario))

@pytest.mark.parametrize("kind", ["work_task", "p6_task"])
def test_target_with_cross_project_parent_is_not_selectable_or_writable(kind):
    async def scenario(w):
        target_id = w["targets"][str(w["a"].id)][kind]
        model = WorkTask if kind == "work_task" else P6Task
        row = (await w["db"].execute(select(model).where(model.id == target_id))).scalar_one()
        if kind == "work_task":
            row.workpoint_id = w["wps"][1].id
        else:
            other = (await w["db"].execute(select(P6Import).where(P6Import.project_id == w["b"].id))).scalar_one()
            row.import_id = other.id
            row.task_id = "malformed-parent-source"
        await w["db"].commit(); w["sql"].clear()
        candidates = await svc.list_targets(w["db"], str(w["a"].id), kind)
        assert str(target_id) not in {item["id"] for item in candidates["items"]}
        with pytest.raises(ValidationException):
            await svc.append_revision(w["db"], str(w["a"].id), request(w, kind), str(w["manager"].id))
        assert not _writes(w)
    asyncio.run(world(scenario))


def test_042_ddl_retains_old_rows_without_fabricated_confirmation_and_refuses_lossy_downgrade(monkeypatch):
    import importlib.util
    from pathlib import Path
    from unittest.mock import Mock
    import sys
    from types import ModuleType
    operations = Mock()
    operations.get_bind.return_value.dialect.name = "postgresql"
    # No installed Alembic/runtime is needed: record DDL arguments only.
    module = ModuleType("alembic"); module.op = operations
    monkeypatch.setitem(sys.modules, "alembic", module)
    path = Path(__file__).parents[1] / "alembic" / "versions" / "042_source_mapping_versions.py"
    spec = importlib.util.spec_from_file_location("synthetic_migration_042", path)
    migration = importlib.util.module_from_spec(spec); spec.loader.exec_module(migration)
    assert migration.revision == "042_source_mapping_versions"
    assert migration.down_revision == "041_report_ledger_snapshot"
    monkeypatch.setattr(migration, "op", operations)
    migration.upgrade()
    columns = {(call.args[0], call.args[1].name): call.args[1] for call in operations.add_column.call_args_list}
    assert columns[("project_source_mappings", "governance_revision")].server_default.arg == "1"
    assert columns[("project_dictionaries", "revision")].server_default.arg == "1"
    assert all(columns[("project_source_mappings", name)].nullable and columns[("project_source_mappings", name)].server_default is None for name in ("confirmed_by", "confirmed_at", "supersedes_id"))
    assert operations.execute.call_count == 0
    operations.create_unique_constraint.assert_called_once_with("uq_source_mapping_governance_revision", "project_source_mappings", ["project_id", "source_system", "external_id", "source_version", "governance_revision"])
    index = operations.create_index.call_args
    assert index.args[2] == ["project_id", "source_system", "external_id", "source_version"]
    assert index.kwargs["unique"] is True and str(index.kwargs["postgresql_where"]) == "is_active"
    operations.reset_mock()
    operations.get_bind.return_value.execute.return_value.scalar.return_value = True
    with pytest.raises(RuntimeError, match="历史修订"):
        migration.downgrade()
    assert operations.drop_column.call_count == 0 and operations.drop_constraint.call_count == 0
