"""Actual app effects routes; fresh sessions, synthetic memory DB and fake logins.

Run with run_isolated_tests.py: no lifespan, seed, .env, business DB, files,
tokens, network/model request or application restart is used.
"""
import asyncio
import csv
import io
import uuid
from types import SimpleNamespace

import httpx
import pytest
from fastapi import Depends, Header
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.exceptions import UnauthorizedException
from app.database import Base
from app.dependencies import get_current_user, get_db
from app.main import app
from app.models.effect_measurement import EffectMeasurement, EffectReview, EffectStudy
from app.models.fact_ledger import ActualEntry, WorkTask
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.models.workpoint import Workpoint
from app.schemas.effect_measurement import TIME_FIELDS


async def _http(scenario):
    assert "/api/v1/effects/participants" in app.openapi()["paths"], "effects must be registered in the actual main app"
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    @event.listens_for(engine.sync_engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
    saved_overrides = dict(app.dependency_overrides)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as db:
            projects = [Project(id=uuid.uuid4(), name=f"synthetic-effects-http-{i}", code=f"EFFECT-HTTP-{i}") for i in range(2)]
            roles = {"tech": UserRole.technician, "other_tech": UserRole.technician,
                     "manager": UserRole.manager, "pm": UserRole.project_manager,
                     "doc": UserRole.documenter, "outsider": UserRole.manager,
                     "unassigned": UserRole.manager, "inactive": UserRole.technician,
                     "admin": UserRole.admin, "member_admin": UserRole.admin}
            users = {name: User(id=uuid.uuid4(), username=f"synthetic-{name}", full_name=f"合成-{name}",
                               password_hash="SYNTHETIC-PASSWORD-HASH-NEVER-RETURN", role=role, is_active=name != "inactive")
                     for name, role in roles.items()}
            db.add_all([*projects, *users.values()])
            await db.flush()
            for name, user in users.items():
                if name not in {"admin", "unassigned"}:
                    db.add(UserProjectLink(user_id=user.id, project_id=projects[1 if name == "outsider" else 0].id))
            points = [Workpoint(id=uuid.uuid4(), project_id=p.id, name="synthetic-effects-point") for p in projects]
            db.add_all(points)
            await db.flush()
            tasks = [WorkTask(id=uuid.uuid4(), project_id=p.id, workpoint_id=point.id,
                              process_code="SYNTHETIC", metric_code="quantity", unit="m3", source_kind="synthetic")
                     for p, point in zip(projects, points)]
            db.add_all(tasks)
            await db.commit()
            user_ids = {name: user.id for name, user in users.items()}
            env = SimpleNamespace(p=str(projects[0].id), q=str(projects[1].id), ids={k: str(v) for k, v in user_ids.items()},
                                  task=str(tasks[0].id), other_task=str(tasks[1].id), factory=factory, sessions=[])

        async def isolated_db():
            async with factory() as db:
                env.sessions.append(id(db))
                try:
                    yield db
                    await db.commit()
                except Exception:
                    await db.rollback()
                    raise

        async def synthetic_login(x_effect_actor: str | None = Header(None), db: AsyncSession = Depends(get_db)):
            actor_id = user_ids.get(x_effect_actor)
            user = await db.get(User, actor_id) if actor_id else None
            if user is None or not user.is_active:
                raise UnauthorizedException("synthetic active login required")
            return user

        app.dependency_overrides[get_db] = isolated_db
        app.dependency_overrides[get_current_user] = synthetic_login
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                     base_url="http://synthetic.invalid") as client:
            async def request(actor, method, path, *, project=None, include_project=True, expected=200, **kwargs):
                params = dict(kwargs.pop("params", {}))
                if include_project:
                    params["project_id"] = project if project is not None else env.p
                headers = {"X-Effect-Actor": actor} if actor is not None else {}
                if actor is None:
                    # Exercise the actual missing-Bearer auth dependency for anonymity.
                    app.dependency_overrides.pop(get_current_user, None)
                try:
                    response = await client.request(method, "/api/v1/effects" + path, params=params, headers=headers, **kwargs)
                finally:
                    if actor is None:
                        app.dependency_overrides[get_current_user] = synthetic_login
                assert response.status_code == expected, f"{actor} {method} {path}: {response.status_code} {response.text}"
                return response
            env.request = request
            await scenario(env)
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(saved_overrides)
        await engine.dispose()


def _scenario(function):
    asyncio.run(_http(function))


def _study_payload(env, *, source="synthetic", **extra):
    result = {"title": "合成HTTP使用研究，非真实成效", "purpose": "daily_log", "source_kind": source,
              "work_task_id": env.task, "participant_ids": [env.ids[key] for key in ("tech", "other_tech", "manager", "pm")],
              "quality_criteria": ["来源引用正确", "达到同一交付标准"],
              "protocol": {"procedure": "synthetic independent measurement", "independent_order_control": "parallel actors"}}
    result.update(extra)
    return result


async def _study(env, *, freeze=True, actor="tech", source="synthetic"):
    response = await env.request(actor, "POST", "/studies", json=_study_payload(env, source=source))
    assert response.headers["cache-control"] == "private, no-store"
    study = response.json()["data"]
    if freeze:
        response = await env.request("manager", "POST", f"/studies/{study['id']}/freeze", json={"expected_version": study["version"]})
        study = response.json()["data"]
    return study


def _measurement_payload(version, *, pair="PAIR-HTTP", method="manual", status="completed", active="10", **extra):
    result = {"expected_version": version, "pair_id": pair, "input_sha256": "a" * 64,
              "method": method, "attempt_status": status,
              "active_minutes": active, "wait_minutes": "0", "review_minutes": "2", "rework_minutes": "0",
              "time_basis": {field: {"kind": "stopwatch", "reference": f"synthetic:{field}"} for field in TIME_FIELDS}}
    result.update(extra)
    return result


async def _measurement(env, study, *, actor="tech", **extra):
    response = await env.request(actor, "POST", f"/studies/{study['id']}/measurements",
                                 json=_measurement_payload(study["version"], **extra))
    result = response.json()["data"]
    study["version"] = result["study_version"]
    return result


def _review_payload(study, measurement, *, result="accepted", **extra):
    payload = {"expected_version": study["version"], "expected_measurement_sha256": measurement["measurement_sha256"],
               "quality_result": result, "criteria_results": {key: True for key in study["quality_criteria"]},
               "evidence_reference": "synthetic-declared-review"}
    payload.update(extra)
    return payload


async def _review(env, study, measurement, *, actor="manager", **extra):
    response = await env.request(actor, "POST", f"/studies/{study['id']}/measurements/{measurement['id']}/reviews",
                                 json=_review_payload(study, measurement, **extra))
    result = response.json()["data"]
    study["version"] = result["study_version"]
    return result


def test_actual_http_create_freeze_measure_pair_review_and_download_roundtrip():
    async def scenario(env):
        study = await _study(env)
        manual = await _measurement(env, study)
        system = await _measurement(env, study, actor="other_tech", method="system", active="4", wait_minutes="40")
        await _review(env, study, manual)
        await _review(env, study, system)
        detail = (await env.request("doc", "GET", f"/studies/{study['id']}")).json()["data"]
        assert detail["version"] == study["version"] and detail["status"] == "frozen"
        summary = (await env.request("doc", "GET", f"/studies/{study['id']}/summary")).json()["data"]
        assert summary["pairs"][0]["recorded_difference_percent"] == "50"
        assert summary["pairs"][0]["comparison_level"] == "paired_recorded_unverified"
        assert summary["strict_savings_percent"] is None and summary["verified_actual_cost"] is None
        for format in ("json", "csv"):
            response = await env.request("doc", "GET", f"/studies/{study['id']}/export", params={"format": format})
            assert response.headers["cache-control"] == "private, no-store"
            assert response.headers["content-disposition"] == f'attachment; filename="effects-study-{study["id"]}.{format}"'
            assert response.headers["x-content-type-options"] == "nosniff"
            if format == "json":
                assert response.headers["content-type"].startswith("application/json")
                exported = response.json()
                assert "code" not in exported and len(exported["measurements"]) == 2
            else:
                assert response.headers["content-type"].startswith("text/csv")
                rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
                assert len(rows) == 2 and {row["method"] for row in rows} == {"manual", "system"}
                assert all(row["verified_actual_cost"] == "" for row in rows)
        async with env.factory() as db:
            assert len((await db.execute(select(EffectStudy))).scalars().all()) == 1
            assert len((await db.execute(select(EffectMeasurement))).scalars().all()) == 2
            assert len((await db.execute(select(EffectReview))).scalars().all()) == 2
            assert not (await db.execute(select(ActualEntry))).scalars().all()
        assert len(env.sessions) >= 10
    _scenario(scenario)


def test_participants_are_only_active_actual_members_and_never_password_or_other_project_data():
    async def scenario(env):
        response = await env.request("doc", "GET", "/participants")
        participants = response.json()["data"]
        ids = {item["id"] for item in participants}
        assert env.ids["member_admin"] in ids
        assert not ids & {env.ids[key] for key in ("outsider", "inactive", "unassigned", "admin")}
        assert all(set(item) == {"id", "full_name", "username", "role"} for item in participants)
        assert "SYNTHETIC-PASSWORD" not in response.text and "password_hash" not in response.text
        other = (await env.request("admin", "GET", "/participants", project=env.q)).json()["data"]
        assert {item["id"] for item in other} == {env.ids["outsider"]}
        await env.request("outsider", "GET", "/participants", expected=403)
        await env.request("unassigned", "GET", "/participants", expected=403)
        await env.request("inactive", "GET", "/participants", expected=401)
    _scenario(scenario)


@pytest.mark.parametrize("method,path,body", [
    ("GET", "/participants", None), ("GET", "/studies", None),
    ("POST", "/studies", "study"), ("GET", "/studies/{study}", None),
    ("PATCH", "/studies/{study}", {"expected_version": 1, "title": "test"}),
    ("POST", "/studies/{study}/freeze", {"expected_version": 1}),
    ("POST", "/studies/{study}/close", {"expected_version": 1}),
    ("GET", "/studies/{study}/measurements", None),
    ("POST", "/studies/{study}/measurements", "measurement"),
    ("POST", "/studies/{study}/measurements/{measurement}/revisions", "revision"),
    ("POST", "/studies/{study}/measurements/{measurement}/reviews", "review"),
    ("GET", "/studies/{study}/summary", None), ("GET", "/studies/{study}/export", None),
])
def test_every_route_requires_actual_login_and_explicit_valid_project_uuid(method, path, body):
    async def scenario(env):
        path_value = path.format(study=uuid.uuid4(), measurement=uuid.uuid4())
        if body == "study": payload = _study_payload(env)
        elif body == "measurement": payload = _measurement_payload(1)
        elif body == "revision": payload = {**_measurement_payload(1), "expected_measurement_sha256": "a" * 64}
        elif body == "review": payload = {"expected_version": 1, "expected_measurement_sha256": "a" * 64, "quality_result": "insufficient"}
        else: payload = body
        kwargs = {"json": payload} if payload is not None else {}
        await env.request(None, method, path_value, expected=401, **kwargs)
        await env.request("manager", method, path_value, include_project=False, expected=422, **kwargs)
        await env.request("manager", method, path_value, project="not-a-uuid", expected=422, **kwargs)
    _scenario(scenario)


@pytest.mark.parametrize("method,suffix,kind", [
    ("GET", "", None), ("PATCH", "", "update"), ("POST", "/freeze", "version"),
    ("POST", "/close", "version"), ("GET", "/measurements", None),
    ("POST", "/measurements", "measurement"), ("POST", "/measurements/{measurement}/revisions", "revision"),
    ("POST", "/measurements/{measurement}/reviews", "review"),
    ("GET", "/summary", None), ("GET", "/export", None),
])
def test_resources_never_resolve_across_projects_even_for_global_admin(method, suffix, kind):
    async def scenario(env):
        study = await _study(env)
        measurement = await _measurement(env, study)
        suffix_value = suffix.format(measurement=measurement["id"])
        if kind == "update": payload = {"expected_version": study["version"], "title": "cross project"}
        elif kind == "version": payload = {"expected_version": study["version"]}
        elif kind == "measurement": payload = _measurement_payload(study["version"])
        elif kind == "revision": payload = {**_measurement_payload(study["version"]), "expected_measurement_sha256": measurement["measurement_sha256"]}
        elif kind == "review": payload = _review_payload(study, measurement)
        else: payload = None
        kwargs = {"json": payload} if payload is not None else {}
        path = f"/studies/{study['id']}" + suffix_value
        await env.request("outsider", method, path, expected=403, **kwargs)
        await env.request("outsider", method, path, project=env.q, expected=404, **kwargs)
        await env.request("admin", method, path, project=env.q, expected=404, **kwargs)
        queue = (await env.request("doc", "GET", f"/studies/{study['id']}/measurements")).json()["data"]
        assert len(queue) == 1 and queue[0]["id"] == measurement["id"]
    _scenario(scenario)


def test_documenter_cannot_write_but_can_read_queue_summary_and_download_both_formats():
    async def scenario(env):
        draft = await _study(env, freeze=False)
        study = await _study(env)
        measurement = await _measurement(env, study)
        write_requests = [
            ("POST", "/studies", _study_payload(env)),
            ("PATCH", f"/studies/{draft['id']}", {"expected_version": draft["version"], "title": "not allowed"}),
            ("POST", f"/studies/{draft['id']}/freeze", {"expected_version": draft["version"]}),
            ("POST", f"/studies/{study['id']}/close", {"expected_version": study["version"]}),
            ("POST", f"/studies/{study['id']}/measurements", _measurement_payload(study["version"])),
            ("POST", f"/studies/{study['id']}/measurements/{measurement['id']}/revisions", {**_measurement_payload(study["version"]), "expected_measurement_sha256": measurement["measurement_sha256"]}),
            ("POST", f"/studies/{study['id']}/measurements/{measurement['id']}/reviews", _review_payload(study, measurement)),
        ]
        for method, path, payload in write_requests:
            await env.request("doc", method, path, json=payload, expected=403)
        for path in ("/participants", "/studies", f"/studies/{study['id']}", f"/studies/{study['id']}/measurements", f"/studies/{study['id']}/summary"):
            await env.request("doc", "GET", path)
        for format in ("json", "csv"):
            await env.request("doc", "GET", f"/studies/{study['id']}/export", params={"format": format})
        async with env.factory() as db:
            assert len((await db.execute(select(EffectStudy))).scalars().all()) == 2
            assert len((await db.execute(select(EffectMeasurement))).scalars().all()) == 1
            assert not (await db.execute(select(EffectReview))).scalars().all()
    _scenario(scenario)


def test_http_rejects_actor_forgery_cas_stale_hash_and_self_review_without_writing():
    async def scenario(env):
        study = await _study(env)
        before_version = study["version"]
        await env.request("tech", "POST", f"/studies/{study['id']}/measurements", expected=422,
                          json={**_measurement_payload(before_version), "operator_id": env.ids["other_tech"]})
        original = await _measurement(env, study, actor="manager")
        await env.request("tech", "POST", f"/studies/{study['id']}/measurements", expected=409,
                          json=_measurement_payload(before_version))
        await env.request("manager", "POST", f"/studies/{study['id']}/measurements/{original['id']}/reviews", expected=403,
                          json=_review_payload(study, original))
        await env.request("pm", "POST", f"/studies/{study['id']}/measurements/{original['id']}/reviews", expected=422,
                          json={**_review_payload(study, original), "reviewed_by": env.ids["manager"]})
        await env.request("pm", "POST", f"/studies/{study['id']}/measurements/{original['id']}/reviews", expected=409,
                          json={**_review_payload(study, original), "expected_measurement_sha256": "f" * 64})
        reviewed = await _review(env, study, original, actor="pm")
        revised = (await env.request("manager", "POST", f"/studies/{study['id']}/measurements/{original['id']}/revisions",
                                    json={**_measurement_payload(study["version"], active="15"), "expected_measurement_sha256": original["measurement_sha256"]})).json()["data"]
        study["version"] = revised["study_version"]
        await env.request("pm", "POST", f"/studies/{study['id']}/measurements/{original['id']}/reviews", expected=409,
                          json=_review_payload(study, original))
        queue = (await env.request("doc", "GET", f"/studies/{study['id']}/measurements")).json()["data"]
        assert queue[0]["quality_review"]["id"] == reviewed["id"] and not queue[0]["current_revision"]
        assert queue[1]["quality_review"] is None and queue[1]["current_revision"]
        assert queue[1]["revision"] == 2 and queue[1]["supersedes_id"] == original["id"]
    _scenario(scenario)


def test_http_entire_failed_refused_not_run_queue_remains_in_json_and_csv_denominator():
    async def scenario(env):
        study = await _study(env, source="demo")
        for status in ("completed", "failed", "refused", "not_run"):
            await _measurement(env, study, method="system", pair=f"={status}", status=status)
        summary = (await env.request("doc", "GET", f"/studies/{study['id']}/summary")).json()["data"]
        assert summary["queue_count"] == 4 and summary["source_groups"]["demo"]["statuses"] == {status: 1 for status in ("completed", "failed", "refused", "not_run")}
        exported = (await env.request("tech", "GET", f"/studies/{study['id']}/export", params={"format": "json"})).json()
        assert len(exported["measurements"]) == 4 and len(exported["source_groups"]["demo"]) == 4
        csv_result = await env.request("tech", "GET", f"/studies/{study['id']}/export", params={"format": "csv"})
        rows = list(csv.DictReader(io.StringIO(csv_result.content.decode("utf-8-sig"))))
        assert {row["attempt_status"] for row in rows} == {"completed", "failed", "refused", "not_run"}
        assert all(row["pair_id"].startswith("'=") for row in rows)
        assert all(row["source_kind"] == "demo" for row in rows)
        await env.request("doc", "GET", f"/studies/{study['id']}/export", params={"format": "xlsx"}, expected=422)
    _scenario(scenario)


def test_draft_patch_close_and_frozen_source_protection_use_existing_service_rules():
    async def scenario(env):
        study = await _study(env, freeze=False)
        updated = (await env.request("tech", "PATCH", f"/studies/{study['id']}",
                                    json={"expected_version": study["version"], "title": "合成修改"})).json()["data"]
        assert updated["version"] == 2 and updated["protocol_sha256"] != study["protocol_sha256"]
        await env.request("tech", "PATCH", f"/studies/{study['id']}", json={"expected_version": 1, "title": "stale"}, expected=409)
        await env.request("tech", "PATCH", f"/studies/{study['id']}", json={"expected_version": 2, "source_kind": "real_capture"}, expected=422)
        await env.request("tech", "POST", f"/studies/{study['id']}/freeze", json={"expected_version": 2}, expected=403)
        frozen = (await env.request("pm", "POST", f"/studies/{study['id']}/freeze", json={"expected_version": 2})).json()["data"]
        await env.request("tech", "PATCH", f"/studies/{study['id']}", json={"expected_version": frozen["version"], "title": "frozen"}, expected=409)
        closed = (await env.request("manager", "POST", f"/studies/{study['id']}/close", json={"expected_version": frozen["version"]})).json()["data"]
        assert closed["status"] == "closed"
        await env.request("tech", "POST", f"/studies/{study['id']}/measurements", json=_measurement_payload(closed["version"]), expected=409)
        assert (await env.request("doc", "GET", f"/studies/{study['id']}/export")).json()["measurements"] == []
    _scenario(scenario)
