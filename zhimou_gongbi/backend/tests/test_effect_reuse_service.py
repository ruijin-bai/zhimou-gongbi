"""E03-R synthetic memory tests; PostgreSQL locking is compiled, not simulated."""
import json
import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.dialects import postgresql

from app.core.exceptions import ForbiddenException
from app.models.effect_measurement import EffectMeasurement, EffectReview, EffectStudy
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.schemas.effect_reuse import CONFIGURATION_STAGES, PortableTemplate, ReuseStudyInput
from app.services.effect_reuse_service import EffectReuseService as Reuse, QUALITY_LABELS
from app.services.effect_measurement_service import EffectMeasurementService as Measurements
from tests.test_effect_measurement_service import _add, _review, _scenario, _study, _timed


async def _dual_membership(env, *roles):
    for role in roles:
        env.db.add(UserProjectLink(user_id=env.users[role].id, project_id=env.q))
    await env.db.commit()


async def _source(env, *, portable=True, template=None, freeze=True, source="synthetic", extra_protocol=None):
    protocol = {"procedure": "合成来源程序，内容不得整段复制", **(extra_protocol or {})}
    if portable:
        protocol["portable_template"] = template if template is not None else PortableTemplate(schema_version=1).model_dump(mode="json")
    return await _study(env, source=source, protocol=protocol, freeze=freeze)


def _copy_data(preview, **changes):
    return {"expected_source_version": preview["source_version"],
            "expected_source_protocol_sha256": preview["source_protocol_sha256"],
            "expected_template_sha256": preview["template_sha256"] or "0" * 64,
            "title": "目标项目新建的合成配置研究", "source_kind": "legacy_unknown", **changes}


async def _target_studies(env):
    return (await env.db.execute(select(EffectStudy).where(EffectStudy.project_id == env.q))).scalars().all()


def test_copy_only_controlled_options_fresh_empty_draft_and_source_unchanged():
    async def scenario(env):
        await _dual_membership(env, "tech", "manager", "documenter")
        source = await _source(env, source="demo", extra_protocol={
            "source_business_id": str(env.tasks[0].id),
            "nested_private": {"operator": str(env.users["other_tech"].id), "private_path": "C:/synthetic/private/never-copy",
                               "api_key": "SYNTHETIC-NEVER-COPY-KEY"},
        })
        source_record = await _add(env, source, actual_cost="42.123456", currency="USD", bill_reference="SYNTHETIC-ORIGINAL-BILL")
        await _review(env, source, source_record)
        preview = await Reuse.preview(env.db, env.users["documenter"], env.p, env.q, source["id"])
        assert preview["available"] is True and preview["configuration_applied"] is False
        assert [item["step_code"] for item in preview["implementation_steps"]] == list(CONFIGURATION_STAGES)
        assert all(item["initial_state"] == "unrecorded" for item in preview["implementation_steps"])
        copied = await Reuse.create_copy(env.db, env.users["manager"], env.p, env.q, source["id"], _copy_data(preview))
        assert copied["id"] != source["id"] and copied["project_id"] == str(env.q)
        assert copied["created_by"] == str(env.users["manager"].id)
        assert copied["purpose"] == "configuration" and copied["status"] == "draft" and copied["version"] == 1
        assert copied["source_kind"] == "legacy_unknown" and copied["source_evidence_status"] == "declared_unverified"
        assert copied["participant_ids"] == [] and copied["work_task_id"] is None
        for field in ("period_start", "period_end", "git_version", "migration_version", "model_version", "prompt_version", "frozen_by", "frozen_at"):
            assert copied[field] is None
        assert copied["protocol_sha256"] != source["protocol_sha256"]
        assert copied["protocol"]["reuse_origin"] == {"source_protocol_sha256": preview["source_protocol_sha256"],
                                                       "template_sha256": preview["template_sha256"]}
        assert copied["quality_criteria"] == list(QUALITY_LABELS.values())
        assert copied["protocol"]["independent_order_control"] is False
        assert len(copied["protocol"]["measurement_steps"]) == 9
        assert all(isinstance(step, str) for step in copied["protocol"]["measurement_steps"])
        rendered = json.dumps({"preview": preview, "copied": copied}, ensure_ascii=False)
        for forbidden in (source["id"], str(env.p), str(env.tasks[0].id), str(env.users["other_tech"].id),
                          "C:/synthetic/private/never-copy", "SYNTHETIC-NEVER-COPY-KEY", "SYNTHETIC-ORIGINAL-BILL", "42.123456", "synthetic-no-model"):
            assert forbidden not in rendered
        assert copied["measurements_copied"] == copied["reviews_copied"] == copied["attachments_copied"] == 0
        assert not (await env.db.execute(select(EffectMeasurement).where(EffectMeasurement.project_id == env.q))).scalars().all()
        assert not (await env.db.execute(select(EffectReview).where(EffectReview.project_id == env.q))).scalars().all()
        original = await Measurements.get_study(env.db, env.users["tech"], env.p, source["id"])
        assert original["version"] == source["version"] and original["status"] == "frozen"
        assert original["protocol"] == source["protocol"] and original["participant_ids"] == source["participant_ids"]
    _scenario(scenario)


def test_target_reselect_freeze_record_and_independent_review_reuse_existing_domain():
    async def scenario(env):
        await _dual_membership(env, "tech", "manager")
        source = await _source(env)
        preview = await Reuse.preview(env.db, env.users["tech"], env.p, env.q, source["id"])
        target = await Reuse.create_copy(env.db, env.users["tech"], env.p, env.q, source["id"], _copy_data(preview))
        with pytest.raises(HTTPException) as missing_people:
            await Measurements.freeze_study(env.db, env.users["manager"], env.q, target["id"], expected_version=1)
        assert missing_people.value.status_code == 422
        target = await Measurements.update_study(env.db, env.users["tech"], env.q, target["id"], {
            "expected_version": 1, "participant_ids": [str(env.users["tech"].id)],
            "work_task_id": str(env.tasks[1].id), "git_version": "synthetic-target-version",
        })
        target = await Measurements.freeze_study(env.db, env.users["manager"], env.q, target["id"], expected_version=target["version"])
        measurement = await Measurements.add_measurement(env.db, env.users["tech"], env.q, target["id"],
            _timed(target["version"], pair="configuration:dictionary", active=None, wait_minutes=None,
                   review_minutes=None, rework_minutes=None, time_basis={}, actual_cost=None))
        reviewed = await Measurements.review_measurement(env.db, env.users["manager"], env.q, target["id"], measurement["id"], {
            "expected_version": measurement["study_version"], "expected_measurement_sha256": measurement["measurement_sha256"],
            "quality_result": "accepted", "criteria_results": {criterion: True for criterion in target["quality_criteria"]},
            "evidence_reference": "synthetic-target-dictionary-record",
        })
        assert reviewed["measurement_id"] == measurement["id"]
        assert all(measurement[name] is None for name in ("active_minutes", "wait_minutes", "review_minutes", "rework_minutes", "actual_cost", "currency"))
        summary = await Measurements.summary(env.db, env.users["tech"], env.q, target["id"])
        assert summary["queue_count"] == 1 and summary["verified_actual_cost"] is None
        assert summary["strict_savings_percent"] is None and summary["pairs"][0]["comparison_level"] == "insufficient"
    _scenario(scenario)


def test_finite_options_and_planned_parallel_roles_do_not_inherit_actual_independence():
    async def scenario(env):
        portable = PortableTemplate.model_validate({"schema_version": 1, "comparison_control": "parallel_roles", "configuration": {
            "units": ["m3", "kg", "%"], "p6_source": "xer", "ai": "joint_image_p6_review",
            "report_template": "weekly", "backup": "manual_private_backup", "restore": "isolated_validation",
            "trial": "paired_observation",
        }}).model_dump(mode="json")
        source = await _source(env, template=portable)
        preview = await Reuse.preview(env.db, env.users["admin"], env.p, env.q, source["id"])
        copied = await Reuse.create_copy(env.db, env.users["admin"], env.p, env.q, source["id"], _copy_data(preview))
        assert copied["protocol"]["portable_template"] == portable
        assert copied["protocol"]["independent_order_control"] is False
        assert "order_arrangement" not in copied["protocol"]
        assert {row["step_code"]: row["planned_option"] for row in copied["protocol"]["implementation_steps"]} == portable["configuration"]
    _scenario(scenario)


@pytest.mark.parametrize("actor,project_missing", [("tech", "target"), ("outsider", "source")])
def test_both_project_permissions_required_for_preview_and_copy(actor, project_missing):
    async def scenario(env):
        source = await _source(env)
        for method in ("preview", "copy"):
            with pytest.raises(ForbiddenException):
                if method == "preview":
                    await Reuse.preview(env.db, env.users[actor], env.p, env.q, source["id"])
                else:
                    await Reuse.create_copy(env.db, env.users[actor], env.p, env.q, source["id"], {
                        "expected_source_version": source["version"], "expected_source_protocol_sha256": source["protocol_sha256"],
                        "expected_template_sha256": "a" * 64, "title": "合成目标", "source_kind": "synthetic"})
        assert not await _target_studies(env)
    _scenario(scenario)


def test_documenter_can_preview_but_never_copy():
    async def scenario(env):
        await _dual_membership(env, "documenter")
        source = await _source(env)
        preview = await Reuse.preview(env.db, env.users["documenter"], env.p, env.q, source["id"])
        with pytest.raises(HTTPException) as denied:
            await Reuse.create_copy(env.db, env.users["documenter"], env.p, env.q, source["id"], _copy_data(preview))
        assert denied.value.status_code == 403 and not await _target_studies(env)
    _scenario(scenario)


@pytest.mark.parametrize("case", ["same_project", "wrong_source_project", "missing_source", "draft_source"])
def test_resource_binding_and_eligible_source_states(case):
    async def scenario(env):
        source = await _source(env, freeze=case != "draft_source")
        source_project = env.q if case == "wrong_source_project" else env.p
        target_project = env.p if case in {"same_project", "wrong_source_project"} else env.q
        source_id = uuid.uuid4() if case == "missing_source" else source["id"]
        expected = 422 if case == "same_project" else 409 if case == "draft_source" else 404
        with pytest.raises(HTTPException) as failure:
            await Reuse.preview(env.db, env.users["admin"], source_project, target_project, source_id)
        assert failure.value.status_code == expected and not await _target_studies(env)
    _scenario(scenario)


@pytest.mark.parametrize("case", ["version", "protocol_sha", "template_sha"])
def test_stale_source_conditions_create_no_target(case):
    async def scenario(env):
        await _dual_membership(env, "tech")
        source = await _source(env)
        preview = await Reuse.preview(env.db, env.users["tech"], env.p, env.q, source["id"])
        field = {"version": "expected_source_version", "protocol_sha": "expected_source_protocol_sha256", "template_sha": "expected_template_sha256"}[case]
        changes = {field: preview["source_version"] + 1 if case == "version" else "f" * 64}
        with pytest.raises(HTTPException) as conflict:
            await Reuse.create_copy(env.db, env.users["tech"], env.p, env.q, source["id"], _copy_data(preview, **changes))
        assert conflict.value.status_code == 409 and not await _target_studies(env)
    _scenario(scenario)


@pytest.mark.parametrize("template", [None, {}, [], {"schema_version": 2}, {"schema_version": 1, "secret": "SYNTHETIC-SECRET"},
    {"schema_version": 1, "configuration": {"ai": "SYNTHETIC-MODEL-NAME"}},
    {"schema_version": 1, "configuration": {"p6_source": "C:/synthetic/private.xer"}}])
def test_missing_or_unsafe_portable_template_never_falls_back(template):
    async def scenario(env):
        await _dual_membership(env, "tech")
        source = await _source(env, portable=template is not None, template=template)
        preview = await Reuse.preview(env.db, env.users["tech"], env.p, env.q, source["id"])
        assert preview["available"] is False and preview["portable_template"] is None and preview["template_sha256"] is None
        assert preview["implementation_steps"] == [] and "先建立" in preview["message"]
        assert "SYNTHETIC-SECRET" not in json.dumps(preview) and "private.xer" not in json.dumps(preview)
        with pytest.raises(HTTPException) as rejected:
            await Reuse.create_copy(env.db, env.users["tech"], env.p, env.q, source["id"], _copy_data(preview))
        assert rejected.value.status_code == 422 and not await _target_studies(env)
    _scenario(scenario)


def test_postgresql_lock_statement_only_source_and_closed_source_supported(monkeypatch):
    async def scenario(env):
        source = await _source(env)
        source = await Measurements.close_study(env.db, env.users["manager"], env.p, source["id"], expected_version=source["version"])
        preview = await Reuse.preview(env.db, env.users["admin"], env.p, env.q, source["id"])
        original_execute = env.db.execute
        locks = []
        async def capture(statement, *args, **kwargs):
            if getattr(statement, "_for_update_arg", None) is not None:
                locks.append(str(statement.compile(dialect=postgresql.dialect())))
            return await original_execute(statement, *args, **kwargs)
        monkeypatch.setattr(env.db, "execute", capture)
        target = await Reuse.create_copy(env.db, env.users["admin"], env.p, env.q, source["id"], _copy_data(preview, source_kind="real_capture"))
        assert len(locks) == 1 and "FOR UPDATE OF effect_studies" in locks[0]
        assert "FROM effect_studies" in locks[0] and "JOIN" not in locks[0]
        assert target["status"] == "draft" and target["source_kind"] == "real_capture"
        assert target["source_evidence_status"] == "declared_unverified"
        original = await Measurements.get_study(env.db, env.users["admin"], env.p, source["id"])
        assert original["status"] == "closed" and original["version"] == source["version"]
    _scenario(scenario)


def test_forged_role_or_revoked_membership_cannot_supply_second_project_access():
    async def scenario(env):
        source = await _source(env)
        forged = SimpleNamespace(id=env.users["tech"].id, role=UserRole.admin, is_active=True)
        with pytest.raises(ForbiddenException):
            await Reuse.preview(env.db, forged, env.p, env.q, source["id"])
        await env.db.execute(update(User).where(User.id == env.users["admin"].id).values(is_active=False))
        await env.db.commit()
        with pytest.raises(HTTPException) as inactive:
            await Reuse.preview(env.db, env.users["admin"], env.p, env.q, source["id"])
        assert inactive.value.status_code == 403 and not await _target_studies(env)
    _scenario(scenario)


@pytest.mark.parametrize("bad", [{"schema_version": True}, {"schema_version": 1.0}, {"schema_version": "1"},
    {"quality_codes": ["target_scope", "target_scope"]}, {"quality_codes": ["SYNTHETIC-CUSTOM-TEXT"]},
    {"configuration": {"units": ["m", "m"]}}, {"configuration": {"units": ["SYNTHETIC-UNIT"]}},
    {"configuration": {"units": []}}, {"configuration": {"user_id": "00000000-0000-0000-0000-000000000001"}},
    {"configuration": {"model_name": "SYNTHETIC-MODEL"}}, {"configuration": {"backup": "https://synthetic.invalid"}},
    {"configuration": {"restore": "\\\\synthetic.invalid\\share"}}, {"steps": ["dictionary"]}])
def test_template_schema_accepts_only_exact_safe_finite_options(bad):
    with pytest.raises(ValidationError):
        PortableTemplate.model_validate({"schema_version": 1, **bad})


@pytest.mark.parametrize("extra", [{"created_by": "00000000-0000-0000-0000-000000000001"},
    {"participant_ids": []}, {"work_task_id": None}, {"model_version": "SYNTHETIC-SOURCE-MODEL"},
    {"portable_template": {}}, {"protocol": {}}, {"expected_source_version": True}, {"source_kind": None}])
def test_copy_input_cannot_override_fresh_target_or_impersonate(extra):
    with pytest.raises(ValidationError):
        ReuseStudyInput.model_validate({"expected_source_version": 2, "expected_source_protocol_sha256": "a" * 64,
            "expected_template_sha256": "b" * 64, "title": "合成新标题", "source_kind": "synthetic", **extra})
