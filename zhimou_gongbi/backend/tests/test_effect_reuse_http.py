"""Actual main ASGI with synthetic sessions and controlled temporary route mount.

Root owns shared registration. Until it is registered, this isolated fixture
mounts only the reuse router, then restores main routes and OpenAPI exactly.
No app lifespan, .env, business DB, uploads, token or network call is used.
"""
import json
import uuid

import pytest
from sqlalchemy import select

from app.api.effect_reuse import router
from app.main import app
from app.models.effect_measurement import EffectStudy
from app.models.user_project_link import UserProjectLink
from app.schemas.effect_reuse import CONFIGURATION_STAGES, PortableTemplate
from tests.test_effect_measurement_http import _measurement, _scenario as _actual_scenario, _study_payload


def _scenario(function):
    saved_routes = list(app.router.routes)
    saved_openapi = app.openapi_schema
    try:
        if "/api/v1/effects/studies/{source_study_id}/reuse-preview" not in app.openapi()["paths"]:
            app.include_router(router, prefix="/api/v1/effects")
            app.openapi_schema = None
        assert "/api/v1/effects/studies/{source_study_id}/reuse" in app.openapi()["paths"]
        _actual_scenario(function)
    finally:
        app.router.routes[:] = saved_routes
        app.openapi_schema = saved_openapi


async def _dual(env, *actors):
    async with env.factory() as db:
        for actor in actors:
            db.add(UserProjectLink(user_id=uuid.UUID(env.ids[actor]), project_id=uuid.UUID(env.q)))
        await db.commit()


async def _source(env, *, freeze=True, template=None, portable=True, extra_protocol=None):
    protocol = {"procedure": "仅合成来源程序", **(extra_protocol or {})}
    if portable:
        protocol["portable_template"] = template if template is not None else PortableTemplate(schema_version=1).model_dump(mode="json")
    response = await env.request("tech", "POST", "/studies", json=_study_payload(env, purpose="configuration", protocol=protocol))
    study = response.json()["data"]
    if freeze:
        study = (await env.request("manager", "POST", f"/studies/{study['id']}/freeze", json={"expected_version": study["version"]})).json()["data"]
    return study


async def _preview(env, source, *, actor="tech", **kwargs):
    response = await env.request(actor, "GET", f"/studies/{source['id']}/reuse-preview", project=env.q,
        params={"source_project_id": env.p}, **kwargs)
    return response, response.json().get("data")


def _payload(preview, **extra):
    return {"expected_source_version": preview["source_version"],
            "expected_source_protocol_sha256": preview["source_protocol_sha256"],
            "expected_template_sha256": preview["template_sha256"] or "a" * 64,
            "title": "目标新配置研究，非已实施结论", "source_kind": "legacy_unknown", **extra}


async def _copy(env, source, preview, *, actor="tech", data=None, **kwargs):
    return await env.request(actor, "POST", f"/studies/{source['id']}/reuse", project=env.q,
        params={"source_project_id": env.p}, json=data if data is not None else _payload(preview), **kwargs)


async def _no_target(env):
    async with env.factory() as db:
        assert not (await db.execute(select(EffectStudy).where(EffectStudy.project_id == uuid.UUID(env.q)))).scalars().all()


def test_actual_main_preview_copy_readback_and_json_csv_download_keep_empty_target_and_no_private_source():
    async def scenario(env):
        await _dual(env, "tech", "manager", "doc")
        source = await _source(env, extra_protocol={"private": {"path": "C:/synthetic/never-copy",
            "secret": "SYNTHETIC-DO-NOT-EXPORT", "task_id": env.task, "user_id": env.ids["other_tech"]}})
        await _measurement(env, source, actual_cost="98.123456", currency="USD", bill_reference="SYNTHETIC-ORIGINAL-RECEIPT")
        response, preview = await _preview(env, source, actor="doc")
        assert response.headers["cache-control"] == "private, no-store"
        assert preview["available"] is True and preview["records_copied"] is False
        assert [step["step_code"] for step in preview["implementation_steps"]] == list(CONFIGURATION_STAGES)
        response = await _copy(env, source, preview, actor="manager")
        assert response.headers["cache-control"] == "private, no-store"
        copied = response.json()["data"]
        assert copied["project_id"] == env.q and copied["created_by"] == env.ids["manager"]
        assert copied["status"] == "draft" and copied["version"] == 1 and copied["purpose"] == "configuration"
        assert copied["participant_ids"] == [] and copied["work_task_id"] is None and copied["source_kind"] == "legacy_unknown"
        for field in ("period_start", "period_end", "git_version", "migration_version", "model_version", "prompt_version"):
            assert copied[field] is None
        assert copied["protocol"]["independent_order_control"] is False
        assert len(copied["protocol"]["measurement_steps"]) == 9
        assert copied["configuration_applied"] is False and copied["measurements_copied"] == 0
        for output in (json.dumps(preview), response.text):
            for private in (env.p, source["id"], env.task, env.ids["other_tech"], "C:/synthetic/never-copy", "SYNTHETIC-DO-NOT-EXPORT", "SYNTHETIC-ORIGINAL-RECEIPT", "98.123456"):
                assert private not in output
        readback = (await env.request("doc", "GET", f"/studies/{copied['id']}", project=env.q)).json()["data"]
        assert readback["protocol"] == copied["protocol"] and readback["source_evidence_status"] == "declared_unverified"
        assert (await env.request("doc", "GET", f"/studies/{copied['id']}/measurements", project=env.q)).json()["data"] == []
        for format in ("json", "csv"):
            exported = await env.request("doc", "GET", f"/studies/{copied['id']}/export", project=env.q, params={"format": format})
            assert exported.headers["cache-control"] == "private, no-store"
            assert exported.headers["content-disposition"].endswith(f'.{format}"')
            assert "SYNTHETIC-ORIGINAL-RECEIPT" not in exported.text and "SYNTHETIC-DO-NOT-EXPORT" not in exported.text
            if format == "json":
                assert exported.json()["measurements"] == []
                assert exported.json()["summary"]["verified_actual_cost"] is None
                assert exported.json()["strict_effectiveness_claim"] is False
    _scenario(scenario)


@pytest.mark.parametrize("kind", ["anonymous", "missing_target", "missing_source", "bad_target", "bad_source", "bad_resource", "same_project", "wrong_source_project"])
def test_actual_main_required_projects_auth_and_exact_source_binding(kind):
    async def scenario(env):
        await _dual(env, "tech")
        source = await _source(env)
        route = f"/studies/{source['id']}/reuse-preview"
        args = {"project": env.q, "params": {"source_project_id": env.p}}
        actor = "tech"
        expected = 422
        if kind == "anonymous": actor, expected = None, 401
        if kind == "missing_target": args = {"include_project": False, "params": {"source_project_id": env.p}}
        if kind == "missing_source": args = {"project": env.q}
        if kind == "bad_target": args["project"] = "bad-uuid"
        if kind == "bad_source": args["params"]["source_project_id"] = "bad-uuid"
        if kind == "bad_resource": route = "/studies/bad-uuid/reuse-preview"
        if kind == "same_project": args["project"] = env.p
        if kind == "wrong_source_project":
            actor, expected = "admin", 404
            args = {"project": env.p, "params": {"source_project_id": env.q}}
        await env.request(actor, "GET", route, expected=expected, **args)
        await _no_target(env)
    _scenario(scenario)


@pytest.mark.parametrize("actor", ["tech", "outsider", "doc"])
def test_actual_main_single_project_or_read_only_actor_never_creates_target(actor):
    async def scenario(env):
        if actor == "doc": await _dual(env, "doc")
        source = await _source(env)
        _, preview = await _preview(env, source, actor="admin")
        if actor == "doc":
            _, allowed = await _preview(env, source, actor="doc")
            assert allowed["available"] is True
        else:
            await _preview(env, source, actor=actor, expected=403)
        await _copy(env, source, preview, actor=actor, expected=403)
        await _no_target(env)
    _scenario(scenario)


@pytest.mark.parametrize("extra", [{"created_by": "00000000-0000-0000-0000-000000000001"},
    {"participant_ids": []}, {"work_task_id": None}, {"model_version": "SYNTHETIC-MODEL"}, {"protocol": {}}, {"portable_template": {}}])
def test_actual_main_identity_source_bindings_and_arbitrary_template_injection_rejected(extra):
    async def scenario(env):
        await _dual(env, "tech")
        source = await _source(env)
        _, preview = await _preview(env, source)
        await _copy(env, source, preview, data=_payload(preview, **extra), expected=422)
        await _no_target(env)
    _scenario(scenario)


@pytest.mark.parametrize("kind", ["source_version", "source_protocol", "template"])
def test_actual_main_stale_copy_conditions_return_conflict_with_no_target(kind):
    async def scenario(env):
        await _dual(env, "tech")
        source = await _source(env)
        _, preview = await _preview(env, source)
        change = {"source_version": {"expected_source_version": preview["source_version"] + 1},
                  "source_protocol": {"expected_source_protocol_sha256": "f" * 64},
                  "template": {"expected_template_sha256": "f" * 64}}[kind]
        await _copy(env, source, preview, data=_payload(preview, **change), expected=409)
        await _no_target(env)
    _scenario(scenario)


@pytest.mark.parametrize("kind", ["missing_portable", "unsafe_portable", "draft_source"])
def test_actual_main_unavailable_template_and_unfrozen_source_never_fall_back(kind):
    async def scenario(env):
        await _dual(env, "tech")
        source = await _source(env, portable=kind != "missing_portable", freeze=kind != "draft_source",
            template={"schema_version": 1, "api_key": "SYNTHETIC-SECRET"} if kind == "unsafe_portable" else None)
        if kind == "draft_source":
            await _preview(env, source, expected=409)
            preview = {"source_version": source["version"], "source_protocol_sha256": source["protocol_sha256"], "template_sha256": "a" * 64}
            await _copy(env, source, preview, expected=409)
        else:
            response, preview = await _preview(env, source)
            assert preview["available"] is False and preview["portable_template"] is None
            assert "SYNTHETIC-SECRET" not in response.text
            await _copy(env, source, preview, expected=422)
        await _no_target(env)
    _scenario(scenario)


def test_isolated_fixture_restores_actual_main_routes_openapi_and_login_overrides():
    saved_routes = list(app.router.routes)
    saved_openapi = app.openapi_schema
    saved_overrides = dict(app.dependency_overrides)
    async def scenario(env):
        await _dual(env, "tech")
        source = await _source(env)
        await _preview(env, source)
    _scenario(scenario)
    assert app.router.routes == saved_routes and app.openapi_schema is saved_openapi
    assert app.dependency_overrides == saved_overrides
