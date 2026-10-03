"""项目词表治理：只读查询、词表替换、证据冻结和真实路由权限。

所有资料为本文件内生成的合成记录，全部 SQLite :memory:。
不启动应用 lifespan、不调用种子、不读取文件原件或外部服务。
"""
import asyncio
import json
from datetime import date, datetime
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import dictionaries, vocabulary
from app.core.exceptions import AppException, app_exception_handler
from app.database import Base
from app.dependencies import get_current_user, get_db
from app.models import (
    ArchiveSignature, DailyLog, DailyLogImage, DailyLogStatus, Project, ProjectDictionary,
    ReportSource, SiteImage, User, UserProjectLink, UserRole, WeeklyReport, Workpoint,
)
from app.services.archive_service import ArchiveService
from app.services.dictionary_service import DictionaryService
from app.services.standard_vocabulary_service import StandardVocabularyService

PROTECTED = (DailyLog, DailyLogImage, SiteImage, ArchiveSignature, WeeklyReport, ReportSource, Workpoint)


async def _snapshot(db, models=PROTECTED):
    with db.no_autoflush:
        result = {}
        for model in models:
            rows = (await db.execute(select(model.__table__).order_by(model.__table__.c.id))).all()
            result[model.__tablename__] = [tuple(row) for row in rows]
        return result


def _writes(world):
    return [sql for sql in world["sql"] if sql.lstrip().upper().startswith(("INSERT ", "UPDATE ", "DELETE "))]


async def _run(scenario):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as db:
            a = Project(name="合成词表A", code="SYN-DICT-A")
            b = Project(name="合成词表B", code="SYN-DICT-B")
            admin = User(username="dictionary-admin", password_hash="synthetic", full_name="合成管理员", role=UserRole.admin)
            actor = User(username="dictionary-reader", password_hash="synthetic", full_name="合成填报人", role=UserRole.technician)
            db.add_all([a, b, admin, actor])
            await db.flush()
            db.add(UserProjectLink(user_id=actor.id, project_id=a.id))
            logs, hashes, workpoints = [], {}, []
            for project in (a, b):
                wp = Workpoint(project_id=project.id, name="旧工序合同分项", code="SYN", quantity_unit="立方米", unit_price=3)
                db.add(wp); await db.flush(); workpoints.append(wp)
                for i, status in enumerate((DailyLogStatus.draft, DailyLogStatus.pending_review, DailyLogStatus.submitted, DailyLogStatus.submitted)):
                    log = DailyLog(project_id=project.id, workpoint_id=wp.id, date=date(2026, 10, i + 1),
                        created_by=actor.id, crew="旧队伍", process="旧工序", quantity_unit="立方米", quantity_done=10,
                        daily_output_value=30, status=status, version=3, revision_number=2, source_kind="synthetic",
                        approved_at=datetime(2026, 10, 5) if i == 3 else None,
                        approved_by=admin.id if i == 3 else None)
                    image = SiteImage(project_id=project.id, workpoint_id=wp.id, uploaded_by=actor.id,
                        file_path="synthetic/not-a-real-image.jpg", content_sha256="a" * 64, source_kind="synthetic")
                    db.add_all([log, image]); await db.flush()
                    db.add(DailyLogImage(daily_log_id=log.id, image_id=image.id)); await db.flush()
                    signature = await ArchiveService.sign(db, log, str(admin.id), note="合成回归留底")
                    hashes[str(log.id)] = signature["sha256"]
                    logs.append(log)
                report = WeeklyReport(project_id=project.id, week_start=date(2026, 9, 28), week_end=date(2026, 10, 4),
                    progress="旧工序合成报告", quantity_unit="立方米", source_state="frozen", source_snapshot="合成固定来源")
                db.add(report); await db.flush()
                db.add(ReportSource(project_id=project.id, report_kind="weekly", report_id=report.id,
                    source_kind="daily_log", source_id=logs[-1].id, source_version=3, content_sha256=hashes[str(logs[-1].id)]))
            await db.commit()
            sql = []
            event.listen(engine.sync_engine, "before_cursor_execute", lambda conn, cursor, statement, parameters, context, many: sql.append(statement))
            await scenario({"db": db, "a": a, "b": b, "admin": admin, "actor": actor, "logs": logs, "hashes": hashes, "wps": workpoints, "sql": sql})
    finally:
        await engine.dispose()


def _app(world, user=None):
    app = FastAPI()
    app.include_router(dictionaries.router, prefix="/projects")
    app.include_router(vocabulary.router, prefix="/vocabulary")
    app.add_exception_handler(AppException, app_exception_handler)
    async def database():
        yield world["db"]
    async def identity():
        return user or world["admin"]
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = identity
    return app


def _client(world, user=None):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=_app(world, user)), base_url="http://synthetic.test")


async def _assert_frozen(world, before):
    world["db"].expire_all()
    assert await _snapshot(world["db"]) == before
    for log_id, expected in world["hashes"].items():
        log = await world["db"].get(DailyLog, log_id)
        assert (await ArchiveService.compute_signature(world["db"], log))["sha256"] == expected


def test_get_missing_categories_does_not_seed_or_derive_history():
    async def scenario(w):
        before = await _snapshot(w["db"])
        for _ in range(2):
            result = await DictionaryService.get_dictionaries(w["db"], str(w["a"].id))
            assert result == {"project_id": str(w["a"].id), "crew": [], "unit": [], "process": []}
        assert await w["db"].scalar(select(func.count()).select_from(ProjectDictionary)) == 0
        assert _writes(w) == []
        await _assert_frozen(w, before)
    asyncio.run(_run(scenario))


def test_get_partial_existing_category_preserves_values_and_timestamps():
    async def scenario(w):
        row = ProjectDictionary(project_id=w["a"].id, category="unit", values=json.dumps(["立方米", "m3", "未知单位"]), updated_by=w["admin"].id)
        w["db"].add(row); await w["db"].commit()
        timestamp = row.updated_at
        w["sql"].clear()
        async with _client(w) as client:
            response = await client.get(f"/projects/{w['a'].id}/dictionaries")
            assert response.status_code == 200
            assert response.json()["data"] == {"project_id": str(w["a"].id), "crew": [], "unit": ["立方米", "m3", "未知单位"], "process": []}
            one = await client.get(f"/projects/{w['a'].id}/dictionaries", params={"category": "unit"})
            assert set(one.json()["data"]) == {"project_id", "unit"}
        assert await w["db"].scalar(select(func.count()).select_from(ProjectDictionary)) == 1
        assert row.updated_at == timestamp and _writes(w) == []
    asyncio.run(_run(scenario))


def test_get_cannot_autoflush_unrelated_pending_records():
    async def scenario(w):
        pending = ProjectDictionary(project_id=w["a"].id, category="crew", values='["未保存输入"]')
        w["db"].add(pending)
        async with _client(w) as client:
            response = await client.get(f"/projects/{w['a'].id}/dictionaries")
        assert response.status_code == 200 and response.json()["data"]["crew"] == []
        assert pending in w["db"].new and _writes(w) == []
        with w["db"].no_autoflush:
            assert await w["db"].scalar(select(func.count()).select_from(ProjectDictionary)) == 0
    asyncio.run(_run(scenario))


def test_put_keeps_frontend_values_contract_without_unit_conversion_or_history_changes():
    async def scenario(w):
        before = await _snapshot(w["db"])
        async with _client(w) as client:
            response = await client.put(f"/projects/{w['a'].id}/dictionaries/unit", json={"values": [" m3 ", "m3", "立方米", ""], "expected_revision": 0})
            assert response.status_code == 200 and response.json()["data"] == {"category": "unit", "values": ["m3", "立方米"], "revision": 1}
            await w["db"].commit()
            result = await client.get(f"/projects/{w['a'].id}/dictionaries")
            assert result.json()["data"]["unit"] == ["m3", "立方米"]
        assert (await DictionaryService.get_dictionaries(w["db"], str(w["b"].id)))["unit"] == []
        await _assert_frozen(w, before)
    asyncio.run(_run(scenario))


@pytest.mark.parametrize("category,source,target", [("crew", "旧队伍", "新队伍"), ("unit", "立方米", "m³"), ("process", "旧工序", "新工序")])
def test_legacy_merge_only_changes_project_words_and_keeps_every_history_state_frozen(category, source, target):
    async def scenario(w):
        for project in (w["a"], w["b"]):
            await DictionaryService.update_dictionary(w["db"], str(project.id), category, [source, target, "保留词条"], str(w["admin"].id), expected_revision=0)
        await w["db"].commit()
        before = await _snapshot(w["db"])
        w["sql"].clear()
        async with _client(w) as client:
            response = await client.post(f"/projects/{w['a'].id}/dictionaries/{category}/merge", json={"source": source, "target": target, "expected_revision": 1})
        assert response.status_code == 200
        body = response.json()
        result = body["data"]
        assert result["scope"] == "project_dictionary_only" and result["dictionary_updated"] is True
        assert result["values"] == [target, "保留词条"]
        assert result["updated_rows"] == result["daily_logs_updated"] == result["images_updated"] == result["signatures_updated"] == result["reports_updated"] == 0
        assert result["unit_conversion_performed"] is False
        assert "仅更新项目词表" in body["message"] and "不进行单位换算" in body["message"]
        assert not any("daily_logs" in sql or "archive_signatures" in sql or "site_images" in sql or "report_sources" in sql for sql in _writes(w))
        await w["db"].commit()
        assert (await DictionaryService.get_dictionaries(w["db"], str(w["b"].id)))[category] == [source, target, "保留词条"]
        await _assert_frozen(w, before)
    asyncio.run(_run(scenario))


def test_legacy_merge_replay_is_idempotent_and_does_not_refresh_word_metadata():
    async def scenario(w):
        args = (w["db"], str(w["a"].id), "crew", "旧队伍", "新队伍", str(w["admin"].id))
        first = await DictionaryService.merge_value(*args, expected_revision=0)
        assert first["dictionary_updated"] is True
        await w["db"].commit()
        before = await _snapshot(w["db"], (ProjectDictionary,))
        w["sql"].clear()
        again = await DictionaryService.merge_value(*args, expected_revision=first["revision"])
        assert again["dictionary_updated"] is False and again["updated_rows"] == 0
        assert await _snapshot(w["db"], (ProjectDictionary,)) == before and _writes(w) == []
    asyncio.run(_run(scenario))


@pytest.mark.parametrize("category,payload", [("unknown", {"source": "旧", "target": "新"}), ("crew", {"source": " ", "target": "新"}), ("unit", {"source": "m³", "target": " m³ "})])
def test_merge_rejects_invalid_operations_without_any_write(category, payload):
    async def scenario(w):
        async with _client(w) as client:
            response = await client.post(f"/projects/{w['a'].id}/dictionaries/{category}/merge", json={**payload, "expected_revision": 0})
        assert response.status_code == 422 and _writes(w) == []
        assert await w["db"].scalar(select(func.count()).select_from(ProjectDictionary)) == 0
    asyncio.run(_run(scenario))


def test_missing_project_and_invalid_get_category_are_explicit_errors_not_empty_or_seed():
    async def scenario(w):
        async with _client(w) as client:
            unknown = await client.get(f"/projects/{uuid4()}/dictionaries")
            invalid = await client.get(f"/projects/{w['a'].id}/dictionaries", params={"category": "unknown"})
            invalid_put = await client.put(f"/projects/{w['a'].id}/dictionaries/unknown", json={"values": ["词条"], "expected_revision": 0})
            missing_put = await client.put(f"/projects/{uuid4()}/dictionaries/crew", json={"values": ["词条"], "expected_revision": 0})
        assert unknown.status_code == missing_put.status_code == 404
        assert invalid.status_code == invalid_put.status_code == 422 and _writes(w) == []
    asyncio.run(_run(scenario))


@pytest.mark.parametrize("role", [UserRole.technician, UserRole.documenter, UserRole.project_manager, UserRole.manager])
def test_non_admin_can_read_own_project_but_cannot_write_or_read_another_project(role):
    async def scenario(w):
        actor = User(id=w["actor"].id, username="synthetic-reader", password_hash="synthetic", role=role)
        async with _client(w, actor) as client:
            own = await client.get(f"/projects/{w['a'].id}/dictionaries")
            other = await client.get(f"/projects/{w['b'].id}/dictionaries")
            put = await client.put(f"/projects/{w['a'].id}/dictionaries/crew", json={"values": ["新队伍"], "expected_revision": 0})
            merge = await client.post(f"/projects/{w['a'].id}/dictionaries/crew/merge", json={"source": "旧队伍", "target": "新队伍", "expected_revision": 0})
        assert own.status_code == 200
        assert other.status_code == put.status_code == merge.status_code == 403
        assert _writes(w) == []
    asyncio.run(_run(scenario))


def test_standard_candidate_search_and_unit_alias_preview_never_write_records(monkeypatch):
    monkeypatch.setattr(StandardVocabularyService, "_cwicr_cache", [])
    async def scenario(w):
        before = await _snapshot(w["db"])
        # GET search must not accidentally flush a pending user edit either.
        w["logs"][0].crew = "尚未保存的输入"
        async with _client(w) as client:
            response = await client.get("/vocabulary/standard-items/match", params={"project_id": str(w["a"].id), "text": "旧工序"})
            units = await client.get("/vocabulary/units")
            normalized = await client.post("/vocabulary/units/normalize", json={"units": ["M3", "未知单位", None]})
        assert response.status_code == units.status_code == normalized.status_code == 200
        result = response.json()["data"]
        assert result["scope"] == "candidates_only" and result["requires_confirmation"] is True
        assert result["writes_business_data"] is False and result["unit_conversion_performed"] is False
        assert result["matches"] and result["matches"][0]["source"] == "boq"
        assert result["matches"][0]["unit"] == "m³" and 0 < result["matches"][0]["score"] <= 1
        assert normalized.json()["data"]["normalized"] == ["m³", "未知单位", None]
        assert "m³" in units.json()["data"]["units"] and _writes(w) == []
        assert w["logs"][0] in w["db"].dirty
        await w["db"].rollback()
        await _assert_frozen(w, before)
        assert await w["db"].scalar(select(func.count()).select_from(ProjectDictionary)) == 0
    asyncio.run(_run(scenario))
