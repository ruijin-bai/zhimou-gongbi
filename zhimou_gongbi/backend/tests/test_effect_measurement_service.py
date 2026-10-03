"""E01/E02 callable domain regressions: synthetic memory DB only, no model/files/network."""
import asyncio
import csv
import io
import json
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, event, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.exceptions import ForbiddenException
from app.database import Base
from app.models.effect_measurement import EffectMeasurement, EffectReview, EffectStudy
from app.models.fact_ledger import ActualEntry, WorkTask
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.models.workpoint import Workpoint
from app.schemas.effect_measurement import MeasurementInput, MeasurementReview, StudyCreate, StudyUpdate, TIME_FIELDS
from app.services.effect_measurement_service import EffectMeasurementService as Service


async def _run(scenario):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    @event.listens_for(engine.sync_engine, "connect")
    def enable_fk(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            projects = [Project(id=uuid.uuid4(), name=f"synthetic-project-{i}", code=f"EFFECT-{i}") for i in range(2)]
            db.add_all(projects)
            await db.flush()
            roles = {"tech": UserRole.technician, "other_tech": UserRole.technician,
                     "manager": UserRole.manager, "other_manager": UserRole.project_manager,
                     "outsider": UserRole.manager, "admin": UserRole.admin, "documenter": UserRole.documenter}
            users = {name: User(id=uuid.uuid4(), username=f"synthetic-{name}", full_name=name,
                               password_hash="unusable-synthetic-hash", role=role, is_active=True)
                     for name, role in roles.items()}
            db.add_all(users.values())
            await db.flush()
            for name, user in users.items():
                if name != "admin":
                    db.add(UserProjectLink(user_id=user.id, project_id=projects[1 if name == "outsider" else 0].id))
            points = [Workpoint(id=uuid.uuid4(), project_id=project.id, name="synthetic-point") for project in projects]
            db.add_all(points)
            await db.flush()
            tasks = [WorkTask(id=uuid.uuid4(), project_id=project.id, workpoint_id=point.id,
                              process_code="SYNTHETIC", metric_code="quantity", unit="m3")
                     for project, point in zip(projects, points)]
            db.add_all(tasks)
            await db.commit()
            env = SimpleNamespace(db=db, factory=factory, p=projects[0].id, q=projects[1].id,
                                  users=users, tasks=tasks)
            await scenario(env)
    finally:
        await engine.dispose()


def _scenario(function):
    asyncio.run(_run(function))


async def _study(env, *, source="synthetic", protocol=None, freeze=True, participants=None):
    study = await Service.create_study(env.db, env.users["tech"], env.p, {
        "title": "合成使用研究，不是实际成效", "purpose": "daily_log", "source_kind": source,
        "work_task_id": str(env.tasks[0].id),
        "participant_ids": [str(env.users[key].id) for key in (participants or ["tech", "other_tech", "manager"])],
        "quality_criteria": ["引用可核对", "同一工作输出标准"],
        "protocol": protocol or {"procedure": "冻结输入/独立岗位/人工计时", "independent_order_control": "parallel actors"},
        "git_version": "synthetic-git", "model_version": "synthetic-no-model", "prompt_version": "synthetic-v1",
    })
    if freeze:
        study = await Service.freeze_study(env.db, env.users["manager"], env.p, study["id"], expected_version=study["version"])
    return study


def _timed(version, *, method="manual", status="completed", pair="PAIR-1", active="10", **extra):
    values = {"expected_version": version, "pair_id": pair, "input_sha256": "a" * 64,
              "method": method, "attempt_status": status,
              "active_minutes": active, "wait_minutes": "0", "review_minutes": "2", "rework_minutes": "0",
              "time_basis": {name: {"kind": "stopwatch", "reference": f"synthetic:{name}"} for name in TIME_FIELDS}}
    values.update(extra)
    return values


async def _add(env, study, *, actor="tech", **extra):
    result = await Service.add_measurement(env.db, env.users[actor], env.p, study["id"], _timed(study["version"], **extra))
    study["version"] = result["study_version"]
    return result


async def _review(env, study, measurement, *, actor="manager", result="accepted", **extra):
    payload = {"expected_version": study["version"], "expected_measurement_sha256": measurement["measurement_sha256"],
               "quality_result": result, "criteria_results": {criterion: True for criterion in study["quality_criteria"]},
               "evidence_reference": "synthetic-review-only"}
    payload.update(extra)
    reviewed = await Service.review_measurement(env.db, env.users[actor], env.p, study["id"], measurement["id"], payload)
    study["version"] = reviewed["study_version"]
    return reviewed


def test_draft_freeze_record_and_review_are_real_callable_tables_and_do_not_write_actuals():
    async def scenario(env):
        study = await _study(env)
        manual = await _add(env, study)
        system = await _add(env, study, actor="other_tech", method="system", active="4", wait_minutes="30")
        review = await _review(env, study, manual)
        await _review(env, study, system)
        summary = await Service.summary(env.db, env.users["tech"], env.p, study["id"])
        pair = summary["pairs"][0]
        assert pair["manual_labor_minutes"] == "12" and pair["system_attempt_labor_minutes"] == "6"
        assert pair["recorded_difference_percent"] == "50"  # Wait 30 minutes is never human work.
        assert pair["comparison_level"] == "paired_recorded_unverified"
        assert pair["strict_savings_percent"] is None and summary["strict_savings_percent"] is None
        assert review["reviewed_by"] == str(env.users["manager"].id)
        assert len((await env.db.execute(select(EffectStudy))).scalars().all()) == 1
        assert len((await env.db.execute(select(EffectMeasurement))).scalars().all()) == 2
        assert len((await env.db.execute(select(EffectReview))).scalars().all()) == 2
        assert not (await env.db.execute(select(ActualEntry))).scalars().all()
    _scenario(scenario)


@pytest.mark.parametrize("entry", ["get_study", "list_studies", "list_measurements", "summary", "export_json", "export_csv"])
def test_every_read_requires_explicit_project_and_membership_even_for_manager(entry):
    async def scenario(env):
        study = await _study(env)
        method = getattr(Service, entry)
        args = () if entry == "list_studies" else (study["id"],)
        with pytest.raises(ForbiddenException):
            await method(env.db, env.users["outsider"], env.p, *args)
        with pytest.raises(HTTPException) as failure:
            await method(env.db, env.users["admin"], None, *args)
        assert failure.value.status_code == 422
        if entry != "list_studies":
            with pytest.raises(HTTPException) as failure:
                await method(env.db, env.users["admin"], env.q, *args)
            assert failure.value.status_code == 404
    _scenario(scenario)


def test_task_and_declared_participant_cannot_cross_project_and_role_cannot_replace_membership():
    async def scenario(env):
        payload = {"title": "bad", "purpose": "review", "source_kind": "demo", "protocol": {"procedure": "test"},
                   "quality_criteria": ["quality"], "work_task_id": env.tasks[1].id}
        with pytest.raises(HTTPException) as failure:
            await Service.create_study(env.db, env.users["tech"], env.p, payload)
        assert failure.value.status_code == 422
        payload["work_task_id"] = None
        payload["participant_ids"] = [env.users["outsider"].id]
        with pytest.raises(ForbiddenException):
            await Service.create_study(env.db, env.users["tech"], env.p, payload)
        assert not (await env.db.execute(select(EffectStudy))).scalars().all()
    _scenario(scenario)


def test_membership_removal_inactive_login_and_forged_in_memory_role_are_rechecked():
    async def scenario(env):
        study = await _study(env)
        await Service.get_study(env.db, env.users["tech"], env.p, study["id"])
        await env.db.execute(delete(UserProjectLink).where(UserProjectLink.user_id == env.users["tech"].id))
        await env.db.commit()
        fake_admin = SimpleNamespace(id=env.users["tech"].id, role=UserRole.admin, is_active=True)
        with pytest.raises(ForbiddenException):
            await Service.get_study(env.db, fake_admin, env.p, study["id"])
        await env.db.execute(update(User).where(User.id == env.users["admin"].id).values(is_active=False))
        await env.db.commit()
        with pytest.raises(HTTPException) as failure:
            await Service.summary(env.db, env.users["admin"], env.p, study["id"])
        assert failure.value.status_code == 403
    _scenario(scenario)


def test_freeze_requires_manager_and_declared_participants_and_draft_update_has_cas():
    async def scenario(env):
        study = await _study(env, freeze=False)
        with pytest.raises(HTTPException) as failure:
            await Service.freeze_study(env.db, env.users["tech"], env.p, study["id"], expected_version=study["version"])
        assert failure.value.status_code == 403
        revised = await Service.update_study(env.db, env.users["tech"], env.p, study["id"], {"expected_version": 1, "title": "updated"})
        assert revised["title"] == "updated" and revised["version"] == 2 and revised["protocol_sha256"] != study["protocol_sha256"]
        with pytest.raises(HTTPException) as failure:
            await Service.update_study(env.db, env.users["tech"], env.p, study["id"], {"expected_version": 1, "title": "stale"})
        assert failure.value.status_code == 409
        latest = await Service.get_study(env.db, env.users["tech"], env.p, study["id"])
        assert latest["title"] == "updated" and latest["version"] == 2
    _scenario(scenario)


def test_source_cannot_be_relabelled_and_frozen_protocol_cannot_change():
    with pytest.raises(ValidationError):
        StudyUpdate.model_validate({"expected_version": 1, "source_kind": "real_capture"})
    async def scenario(env):
        study = await _study(env, source="demo")
        with pytest.raises(HTTPException) as failure:
            await Service.update_study(env.db, env.users["admin"], env.p, study["id"], {"expected_version": study["version"], "protocol": {"faked": True}})
        assert failure.value.status_code == 409
        row = await env.db.get(EffectStudy, study["id"])
        row.protocol = {"replaced": True}
        with pytest.raises(ValueError, match="frozen"):
            await env.db.flush()
        await env.db.rollback()
        latest = await Service.get_study(env.db, env.users["manager"], env.p, study["id"])
        assert latest["source_kind"] == "demo" and latest["protocol_sha256"] == study["protocol_sha256"]
    _scenario(scenario)


@pytest.mark.parametrize("field", ["operator_id", "source_kind", "logical_id", "measurement_sha256", "project_id"])
def test_request_cannot_impersonate_actor_or_source_authority(field):
    with pytest.raises(ValidationError):
        MeasurementInput.model_validate({**_timed(1), field: str(uuid.uuid4())})


@pytest.mark.parametrize("field", ["reviewed_by", "created_at", "project_id", "measurement_revision"])
def test_review_request_cannot_impersonate_reviewer_or_server_version(field):
    with pytest.raises(ValidationError):
        MeasurementReview.model_validate({"expected_version": 1, "expected_measurement_sha256": "a" * 64,
                                         "quality_result": "accepted", field: str(uuid.uuid4())})


@pytest.mark.parametrize("bad", ["-1", "NaN", "Infinity", "-Infinity", "0.0000001", "1000000000000"])
@pytest.mark.parametrize("field", [*TIME_FIELDS, "actual_cost"])
def test_negative_nonfinite_or_unpersistable_decimal_is_rejected(bad, field):
    with pytest.raises(ValidationError):
        MeasurementInput.model_validate(_timed(1, **{field: bad}))


def test_null_is_unknown_measured_zero_requires_basis_and_utc_wall_time_is_not_labor():
    with pytest.raises(ValidationError, match="measurement basis"):
        MeasurementInput.model_validate(_timed(1, time_basis={}))
    with pytest.raises(ValidationError):
        MeasurementInput.model_validate(_timed(1, wall_started_at="2026-10-02T08:00:00", wall_ended_at="2026-10-02T10:00:00"))
    async def scenario(env):
        study = await _study(env)
        unknown = await _add(env, study, active=None, review_minutes=None, rework_minutes=None, wait_minutes=None, time_basis={},
                             wall_started_at="2026-10-02T08:00:00+01:00", wall_ended_at="2026-10-02T10:00:00+01:00")
        zero = await _add(env, study, pair="ZERO", active="0", review_minutes="0")
        records = await Service.list_measurements(env.db, env.users["tech"], env.p, study["id"])
        assert records[0]["active_minutes"] is None and records[0]["human_labor_minutes"] is None
        assert records[0]["wall_started_at"] == "2026-10-02T07:00:00Z" and records[0]["wall_elapsed_minutes"] == "120"
        assert records[1]["active_minutes"] == "0" and records[1]["human_labor_minutes"] == "0"
    _scenario(scenario)


def test_cas_rejects_concurrent_measurement_without_inserting_or_overwriting():
    async def scenario(env):
        study = await _study(env)
        old_version = study["version"]
        measurement = await _add(env, study)
        with pytest.raises(HTTPException) as failure:
            await Service.add_measurement(env.db, env.users["other_tech"], env.p, study["id"], _timed(old_version, method="system"))
        assert failure.value.status_code == 409
        queue = await Service.list_measurements(env.db, env.users["manager"], env.p, study["id"])
        assert len(queue) == 1 and queue[0]["id"] == measurement["id"]
    _scenario(scenario)


def test_self_review_forbidden_even_manager_and_accepted_requires_all_frozen_quality_criteria():
    async def scenario(env):
        study = await _study(env)
        measurement = await _add(env, study, actor="manager")
        with pytest.raises(HTTPException) as failure:
            await _review(env, study, measurement)
        assert failure.value.status_code == 403
        for criteria in ({}, {"引用可核对": True}, {"引用可核对": True, "同一工作输出标准": None}, {"invented": True}):
            with pytest.raises(HTTPException) as failure:
                await _review(env, study, measurement, actor="other_manager", criteria_results=criteria)
            assert failure.value.status_code == 422
        reviewed = await _review(env, study, measurement, actor="other_manager")
        assert reviewed["measurement_revision"] == 1 and reviewed["measurement_sha256"] == measurement["measurement_sha256"]
    _scenario(scenario)


def test_cross_project_measurement_review_and_revision_never_resolve_foreign_ids():
    async def scenario(env):
        study = await _study(env)
        measurement = await _add(env, study)
        for operation in ("review", "revise"):
            if operation == "review":
                with pytest.raises(ForbiddenException):
                    await Service.review_measurement(env.db, env.users["outsider"], env.p, study["id"], measurement["id"],
                        {"expected_version": study["version"], "expected_measurement_sha256": measurement["measurement_sha256"], "quality_result": "insufficient"})
            else:
                with pytest.raises(HTTPException) as failure:
                    await Service.revise_measurement(env.db, env.users["admin"], env.q, study["id"], measurement["id"],
                        {**_timed(study["version"]), "expected_measurement_sha256": measurement["measurement_sha256"]})
                assert failure.value.status_code == 404
    _scenario(scenario)


def test_revisions_append_exact_hash_and_prior_accepted_review_never_moves_to_new_version():
    async def scenario(env):
        study = await _study(env)
        original = await _add(env, study)
        await _review(env, study, original)
        revised = await Service.revise_measurement(env.db, env.users["tech"], env.p, study["id"], original["id"],
            {**_timed(study["version"], active="15"), "expected_measurement_sha256": original["measurement_sha256"]})
        study["version"] = revised["study_version"]
        assert revised["logical_id"] == original["logical_id"] and revised["revision"] == 2
        assert revised["supersedes_id"] == original["id"] and revised["measurement_sha256"] != original["measurement_sha256"]
        with pytest.raises(HTTPException) as failure:
            await _review(env, study, original)
        assert failure.value.status_code == 409
        queue = await Service.list_measurements(env.db, env.users["manager"], env.p, study["id"])
        assert queue[0]["quality_review"]["quality_result"] == "accepted" and not queue[0]["current_revision"]
        assert queue[1]["quality_review"] is None and queue[1]["current_revision"]
        assert (await Service.summary(env.db, env.users["manager"], env.p, study["id"]))["queue_count"] == 1
    _scenario(scenario)


def test_only_original_operator_can_revise_and_input_identity_cannot_be_repurposed():
    async def scenario(env):
        study = await _study(env)
        measurement = await _add(env, study)
        payload = {**_timed(study["version"]), "expected_measurement_sha256": measurement["measurement_sha256"]}
        with pytest.raises(HTTPException) as failure:
            await Service.revise_measurement(env.db, env.users["manager"], env.p, study["id"], measurement["id"], payload)
        assert failure.value.status_code == 403
        for mutation in ({"input_sha256": "b" * 64}, {"pair_id": "OTHER"}, {"method": "system"}):
            with pytest.raises(HTTPException) as failure:
                await Service.revise_measurement(env.db, env.users["tech"], env.p, study["id"], measurement["id"], {**payload, **mutation})
            assert failure.value.status_code == 422
        with pytest.raises(HTTPException) as failure:
            await Service.revise_measurement(env.db, env.users["tech"], env.p, study["id"], measurement["id"], {**payload, "expected_measurement_sha256": "f" * 64})
        assert failure.value.status_code == 409
    _scenario(scenario)


@pytest.mark.parametrize("model", [EffectMeasurement, EffectReview])
@pytest.mark.parametrize("mutation", ["update", "delete"])
def test_record_orm_is_append_only(model, mutation):
    async def scenario(env):
        study = await _study(env)
        measurement = await _add(env, study)
        review = await _review(env, study, measurement)
        row = await env.db.get(model, measurement["id"] if model is EffectMeasurement else review["id"])
        if mutation == "update":
            row.note = "must not overwrite"
        else:
            await env.db.delete(row)
        with pytest.raises(ValueError, match="append-only"):
            await env.db.flush()
        await env.db.rollback()
        assert len(await Service.list_measurements(env.db, env.users["manager"], env.p, study["id"])) == 1
    _scenario(scenario)


@pytest.mark.parametrize("tamper", ["measurement", "review", "protocol"])
def test_direct_sql_tampering_is_detected_by_recomputed_hash_not_assumed_orm_guard(tamper):
    async def scenario(env):
        study = await _study(env)
        measurement = await _add(env, study)
        reviewed = await _review(env, study, measurement)
        if tamper == "measurement":
            await env.db.execute(update(EffectMeasurement).where(EffectMeasurement.id == uuid.UUID(measurement["id"])).values(active_minutes=99))
        elif tamper == "review":
            await env.db.execute(update(EffectReview).where(EffectReview.id == uuid.UUID(reviewed["id"])).values(quality_result="rejected"))
        else:
            await env.db.execute(update(EffectStudy).where(EffectStudy.id == uuid.UUID(study["id"])).values(protocol={"tampered": True}))
        await env.db.commit()
        with pytest.raises(HTTPException) as failure:
            await Service.summary(env.db, env.users["manager"], env.p, study["id"])
        assert failure.value.status_code == 409
    _scenario(scenario)


@pytest.mark.parametrize("source", ["real_capture", "demo", "synthetic", "legacy_unknown"])
def test_full_queue_preserves_failures_and_all_source_groups_in_json_csv(source):
    async def scenario(env):
        study = await _study(env, source=source)
        for status in ("completed", "failed", "refused", "not_run"):
            await _add(env, study, method="system", pair=f"={status}", status=status)
        exported = await Service.export_json(env.db, env.users["manager"], env.p, study["id"])
        assert set(exported["source_groups"]) == {"real_capture", "demo", "synthetic", "legacy_unknown"}
        assert exported["summary"]["source_groups"][source]["statuses"] == {status: 1 for status in ("completed", "refused", "failed", "not_run")}
        assert len(exported["measurements"]) == 4 and not exported["strict_effectiveness_claim"]
        rows = list(csv.DictReader(io.StringIO(await Service.export_csv(env.db, env.users["manager"], env.p, study["id"]))))
        assert {row["attempt_status"] for row in rows} == {"completed", "failed", "refused", "not_run"}
        assert all(row["pair_id"].startswith("'=") for row in rows)
        assert all("source_declared_unverified" in row["inclusion_exclusion_reasons"] for row in rows)
    _scenario(scenario)


def test_failed_attempt_manual_fallback_work_is_retained_and_cannot_be_cross_input_or_forged():
    async def scenario(env):
        study = await _study(env)
        await _add(env, study, active="20")
        failed = await _add(env, study, actor="other_tech", method="system", status="failed", active="2")
        fallback = await _add(env, study, actor="other_tech", active="9", fallback_for_id=failed["id"])
        summary = await Service.summary(env.db, env.users["manager"], env.p, study["id"])
        pair = summary["pairs"][0]
        assert pair["system_workflow_labor_minutes_including_fallback"] == "15"
        assert pair["comparison_level"] == "insufficient" and pair["recorded_difference_percent"] is None
        assert "unsuccessful_attempt_kept_in_denominator" in pair["exclusion_reasons"]
        with pytest.raises(HTTPException) as failure:
            await _add(env, study, fallback_for_id=failed["id"], input_sha256="b" * 64)
        assert failure.value.status_code == 422
        assert len(await Service.list_measurements(env.db, env.users["manager"], env.p, study["id"])) == 3
    _scenario(scenario)


@pytest.mark.parametrize("missing", ["input", "review", "time", "order", "pair"])
def test_missing_frozen_pair_quality_timing_or_protocol_yields_unknown_percentage(missing):
    async def scenario(env):
        study = await _study(env, protocol={"procedure": "timing only"} if missing == "order" else None)
        manual = await _add(env, study)
        system = await _add(env, study, actor="other_tech", method="system", active=None if missing == "time" else "5",
                            input_sha256="b" * 64 if missing == "input" else "a" * 64,
                            pair="OTHER" if missing == "pair" else "PAIR-1")
        await _review(env, study, manual)
        if missing != "review":
            await _review(env, study, system)
        summary = await Service.summary(env.db, env.users["manager"], env.p, study["id"])
        assert all(pair["recorded_difference_percent"] is None and pair["strict_savings_percent"] is None for pair in summary["pairs"])
    _scenario(scenario)


def test_same_operator_is_observational_and_never_exposes_strict_savings():
    async def scenario(env):
        study = await _study(env, source="real_capture")
        manual = await _add(env, study)
        system = await _add(env, study, method="system", active="3")
        await _review(env, study, manual)
        await _review(env, study, system)
        pair = (await Service.summary(env.db, env.users["manager"], env.p, study["id"]))["pairs"][0]
        assert pair["comparison_level"] == "observational" and pair["observed_difference_minutes"] == "7"
        assert pair["recorded_difference_percent"] is None and pair["strict_savings_percent"] is None
        assert "same_operator_learning_effect_observational" in pair["exclusion_reasons"]
    _scenario(scenario)


def test_zero_manual_baseline_has_unknown_percent_and_cost_currencies_never_sum_or_certify():
    async def scenario(env):
        study = await _study(env)
        manual = await _add(env, study, active="0", review_minutes="0", actual_cost="4.2", currency="USD", bill_reference="declared-usd")
        system = await _add(env, study, actor="other_tech", method="system", active="0", review_minutes="0",
                            actual_cost="9.1", currency="NGN", bill_reference="declared-ngn")
        await _add(env, study, pair="UNKNOWN-CURRENCY", actual_cost="7", currency=None)
        await _review(env, study, manual)
        await _review(env, study, system)
        summary = await Service.summary(env.db, env.users["manager"], env.p, study["id"])
        pair = next(row for row in summary["pairs"] if row["pair_id"] == "PAIR-1")
        assert pair["recorded_difference_percent"] is None and "zero_manual_baseline_percentage_unknown" in pair["exclusion_reasons"]
        assert summary["declared_amounts_by_currency"] == {"NGN": "9.1", "USD": "4.2"}
        assert summary["verified_actual_cost"] is None and summary["cost_records_with_unknown_currency"] == 1
        assert "CNY" not in summary["declared_amounts_by_currency"]
    _scenario(scenario)


def test_closed_study_preserves_read_export_but_rejects_further_measurements_and_reviews():
    async def scenario(env):
        study = await _study(env)
        measurement = await _add(env, study)
        closed = await Service.close_study(env.db, env.users["manager"], env.p, study["id"], expected_version=study["version"])
        study["version"] = closed["version"]
        with pytest.raises(HTTPException) as failure:
            await _add(env, study)
        assert failure.value.status_code == 409
        with pytest.raises(HTTPException) as failure:
            await _review(env, study, measurement)
        assert failure.value.status_code == 409
        assert len((await Service.export_json(env.db, env.users["tech"], env.p, study["id"]))["measurements"]) == 1
    _scenario(scenario)


def test_empty_declared_participants_cannot_freeze_and_nondeclared_operator_cannot_record():
    async def scenario(env):
        study = await Service.create_study(env.db, env.users["tech"], env.p, {
            "title": "empty-participants", "purpose": "configuration", "source_kind": "legacy_unknown",
            "quality_criteria": ["check"], "protocol": {"procedure": "configuration steps"}})
        with pytest.raises(HTTPException) as failure:
            await Service.freeze_study(env.db, env.users["manager"], env.p, study["id"], expected_version=1)
        assert failure.value.status_code == 422
        frozen = await _study(env, participants=["tech"])
        with pytest.raises(HTTPException) as failure:
            await _add(env, frozen, actor="other_tech")
        assert failure.value.status_code == 403
        assert not (await env.db.execute(select(EffectMeasurement))).scalars().all()
    _scenario(scenario)


@pytest.mark.parametrize("bad_version", [True, "1", 0, -1, None])
def test_version_condition_cannot_be_coerced_or_omitted(bad_version):
    with pytest.raises(ValidationError):
        MeasurementInput.model_validate(_timed(bad_version))
    with pytest.raises(ValidationError):
        MeasurementReview.model_validate({"expected_version": bad_version, "expected_measurement_sha256": "a" * 64,
                                         "quality_result": "insufficient"})


def test_bad_or_unbounded_protocol_and_duplicate_quality_criteria_are_rejected():
    base = {"title": "test", "purpose": "review", "source_kind": "demo", "quality_criteria": ["one"],
            "protocol": {"procedure": "test"}}
    for protocol in ({}, {"notfinite": float("nan")}, {"too_large": "x" * 65537}, {1: "nonstring-key"}):
        with pytest.raises(ValidationError):
            StudyCreate.model_validate({**base, "protocol": protocol})
    with pytest.raises(ValidationError):
        StudyCreate.model_validate({**base, "quality_criteria": ["same", " same "]})


def test_another_database_session_change_is_seen_despite_existing_orm_identity_cache():
    async def scenario(env):
        study = await _study(env)
        measurement = await _add(env, study)
        await Service.list_measurements(env.db, env.users["manager"], env.p, study["id"])
        await env.db.commit()  # End read transaction before the independent writer.
        async with env.factory() as other:
            await other.execute(update(EffectMeasurement).where(EffectMeasurement.id == uuid.UUID(measurement["id"])).values(wait_minutes=123))
            await other.commit()
        with pytest.raises(HTTPException) as failure:
            await Service.list_measurements(env.db, env.users["manager"], env.p, study["id"])
        assert failure.value.status_code == 409
    _scenario(scenario)


def test_exact_decimal_precision_is_preserved_in_snapshot_and_export():
    async def scenario(env):
        study = await _study(env)
        measurement = await _add(env, study, active="0.000001", actual_cost="1.123456", currency="NGN", bill_reference="declared-not-verified")
        assert measurement["active_minutes"] == "0.000001" and measurement["actual_cost"] == "1.123456"
        exported = await Service.export_json(env.db, env.users["manager"], env.p, study["id"])
        assert exported["measurements"][0]["active_minutes"] == "0.000001"
        assert exported["summary"]["declared_amounts_by_currency"] == {"NGN": "1.123456"}
        assert exported["summary"]["verified_actual_cost"] is None
    _scenario(scenario)


def test_review_downgrade_is_append_only_and_current_statistics_use_latest_review():
    async def scenario(env):
        study = await _study(env)
        manual = await _add(env, study)
        system = await _add(env, study, actor="other_tech", method="system", active="4")
        await _review(env, study, manual)
        await _review(env, study, system)
        await _review(env, study, system, result="needs_revision", criteria_results={"引用可核对": False})
        summary = await Service.summary(env.db, env.users["manager"], env.p, study["id"])
        assert summary["pairs"][0]["recorded_difference_percent"] is None
        queue = await Service.list_measurements(env.db, env.users["manager"], env.p, study["id"])
        current = next(row for row in queue if row["id"] == system["id"])
        assert current["quality_review"]["quality_result"] == "needs_revision"
        assert [review["quality_result"] for review in current["all_reviews"]] == ["accepted", "needs_revision"]
    _scenario(scenario)


def test_measurement_with_declared_wall_clock_outside_frozen_period_is_rejected():
    async def scenario(env):
        draft = await _study(env, freeze=False)
        draft = await Service.update_study(env.db, env.users["tech"], env.p, draft["id"], {
            "expected_version": draft["version"], "period_start": "2026-10-02", "period_end": "2026-10-02"})
        study = await Service.freeze_study(env.db, env.users["manager"], env.p, draft["id"], expected_version=draft["version"])
        with pytest.raises(HTTPException) as failure:
            await _add(env, study, wall_started_at="2026-10-01T12:00:00Z", wall_ended_at="2026-10-01T12:10:00Z")
        assert failure.value.status_code == 422
        assert not (await env.db.execute(select(EffectMeasurement))).scalars().all()
    _scenario(scenario)


def test_latest_review_uses_cas_sequence_when_server_clock_moves_backwards(monkeypatch):
    import app.services.effect_measurement_service as module
    async def scenario(env):
        study = await _study(env)
        manual = await _add(env, study)
        system = await _add(env, study, actor="other_tech", method="system", active="4")
        await _review(env, study, manual)
        first = await _review(env, study, system)
        monkeypatch.setattr(module, "utcnow_naive", lambda: datetime(2020, 1, 1))
        last = await _review(env, study, system, result="rejected", criteria_results={"引用可核对": False})
        assert last["study_version"] > first["study_version"] and last["created_at"] < first["created_at"]
        queue = await Service.list_measurements(env.db, env.users["manager"], env.p, study["id"])
        result = next(row for row in queue if row["id"] == system["id"])
        assert result["quality_review"]["quality_result"] == "rejected"
        assert (await Service.summary(env.db, env.users["manager"], env.p, study["id"]))["pairs"][0]["recorded_difference_percent"] is None
    _scenario(scenario)


def test_shared_bill_declaration_is_preserved_without_double_counting_an_invoice():
    async def scenario(env):
        study = await _study(env)
        await _add(env, study, actual_cost="30", currency="USD", bill_reference="same-declared-invoice")
        await _add(env, study, actor="other_tech", method="system", actual_cost="30", currency="USD", bill_reference="same-declared-invoice")
        exported = await Service.export_json(env.db, env.users["manager"], env.p, study["id"])
        assert exported["summary"]["declared_amounts_by_currency"] == {"USD": None}
        assert len(exported["summary"]["duplicate_cost_references"]) == 1
        assert len(exported["measurements"]) == 2 and all(row["actual_cost"] == "30" for row in exported["measurements"])
        assert exported["summary"]["verified_actual_cost"] is None
    _scenario(scenario)


def test_project_documenter_is_read_only_even_for_historical_self_owned_study_or_measurement():
    # Simulate records retained after an operator's role changed to documenter.
    # This tests role enforcement independently of creator/operator ownership.
    async def scenario(env):
        operator = env.users["tech"]
        draft = await _study(env, freeze=False)
        study = await _study(env)
        measurement = await _add(env, study)
        await env.db.execute(update(User).where(User.id == operator.id).values(role=UserRole.documenter))
        await env.db.commit()
        actor = await env.db.get(User, operator.id, populate_existing=True)
        assert actor.role == UserRole.documenter
        requests = [
            Service.create_study(env.db, actor, env.p, {
                "title": "not allowed", "purpose": "review", "source_kind": "synthetic",
                "quality_criteria": ["quality"], "protocol": {"procedure": "test"}}),
            Service.update_study(env.db, actor, env.p, draft["id"], {
                "expected_version": draft["version"], "title": "not allowed"}),
            Service.add_measurement(env.db, actor, env.p, study["id"], _timed(study["version"])),
            Service.revise_measurement(env.db, actor, env.p, study["id"], measurement["id"], {
                **_timed(study["version"]), "expected_measurement_sha256": measurement["measurement_sha256"]}),
        ]
        for request in requests:
            with pytest.raises(HTTPException) as failure:
                await request
            assert failure.value.status_code == 403
            assert "only inspect or export" in failure.value.detail
        # Existing project documenter and newly demoted owner both retain reads.
        for reader in (actor, env.users["documenter"]):
            assert (await Service.get_study(env.db, reader, env.p, study["id"]))["id"] == study["id"]
            assert len(await Service.list_studies(env.db, reader, env.p)) == 2
            assert len(await Service.list_measurements(env.db, reader, env.p, study["id"])) == 1
            assert (await Service.summary(env.db, reader, env.p, study["id"]))["queue_count"] == 1
            assert len((await Service.export_json(env.db, reader, env.p, study["id"]))["measurements"]) == 1
            assert len(list(csv.DictReader(io.StringIO(await Service.export_csv(env.db, reader, env.p, study["id"]))))) == 1
        assert (await Service.get_study(env.db, actor, env.p, draft["id"]))["title"] == draft["title"]
        assert len((await env.db.execute(select(EffectMeasurement))).scalars().all()) == 1
    _scenario(scenario)
