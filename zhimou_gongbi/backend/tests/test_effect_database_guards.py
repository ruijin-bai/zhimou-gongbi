"""044 的真实隔离PG数据库守卫；无显式自有PG目标时skip，不冒充执行。"""
import asyncio
import io
import os
from pathlib import Path
from types import SimpleNamespace
import uuid

import pytest
from sqlalchemy import select, text, update, delete
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

PG_DSN = os.environ.get("ZHIMOU_TEST_PG_DSN")
pytestmark = pytest.mark.skipif(
    not PG_DSN or os.environ.get("ZHIMOU_TEST_SYNTHETIC_FIXTURES") != "1",
    reason="需要自有隔离PG DSN及显式合成夹具授权；未执行不等于通过",
)


def _owned_target(tmp_path):
    target = make_url(PG_DSN)
    assert target.get_backend_name() == "postgresql", "requires PostgreSQL"
    assert target.host == "127.0.0.1", "requires loopback isolated target"
    assert target.database and target.database.startswith(("m11_", "effect_")), "requires executor-owned database prefix"
    assert target.username and target.username.startswith(("m11_", "effect_")), "requires executor-owned user prefix"
    runtime_value = os.environ.get("ZHIMOU_TEST_RUNTIME_ROOT")
    assert runtime_value, "requires executor-owned runtime root"
    runtime = Path(runtime_value).resolve()
    repository = Path(__file__).resolve().parents[3]
    assert runtime.is_relative_to(repository / ".runtime"), "runtime escaped repository"
    assert runtime.name.startswith(("mainline-pg-", "effect-pg-")), "requires executor-owned run directory"
    assert tmp_path.resolve().is_relative_to(runtime), "synthetic files escaped isolated run"
    return target


async def _run(tmp_path, monkeypatch, scenario):
    target = _owned_target(tmp_path)
    # 导入仅发生于显式隔离目标已通过范围检查后；根执行器须预先禁用dotenv/seed。
    from fastapi import UploadFile
    from PIL import Image
    from app import database
    from app.config import settings
    from app.models.project import Project
    from app.models.user import User, UserRole
    from app.models.user_project_link import UserProjectLink
    from app.models.effect_measurement import EffectMeasurement, EffectReview, EffectStudy
    from app.models.effect_attachment import EffectAttachment, EffectCostReview
    from app.services.effect_measurement_service import EffectMeasurementService as Measurements
    from app.services.effect_attachment_service import EffectAttachmentService as Attachments
    assert database.engine.url == target, "global test engine must also be bound to the isolated target"
    runtime = Path(os.environ["ZHIMOU_TEST_RUNTIME_ROOT"]).resolve()
    assert Path(settings.UPLOAD_DIR).resolve().is_relative_to(runtime), "configured test uploads escaped isolated run"
    engine = create_async_engine(target, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            actual = (await db.execute(text("SELECT current_database(), current_user"))).one()
            assert actual[0] == target.database and actual[1] == target.username, "isolated target identity differs"
            head = await db.scalar(text("SELECT version_num FROM alembic_version"))
            assert head == "044_effect_measurement", "isolated database must apply migration044 before guards run"
            token = uuid.uuid4().hex
            project = Project(id=uuid.uuid4(), name="Synthetic effect PG guard", code="SYN-EFFECT-" + token)
            operator = User(id=uuid.uuid4(), username="effect-author-" + token, full_name="Synthetic operator",
                password_hash="synthetic-unusable-password", role=UserRole.technician, is_active=True)
            reviewer = User(id=uuid.uuid4(), username="effect-reviewer-" + token, full_name="Synthetic reviewer",
                password_hash="synthetic-unusable-password", role=UserRole.manager, is_active=True)
            db.add_all([project, operator, reviewer]); await db.flush()
            db.add_all([UserProjectLink(project_id=project.id, user_id=user.id) for user in (operator, reviewer)])
            await db.commit()
            study = await Measurements.create_study(db, operator, project.id, {
                "title": "合成PG守卫研究", "purpose": "review", "source_kind": "synthetic",
                "participant_ids": [str(operator.id), str(reviewer.id)], "quality_criteria": ["同标准人工核查"],
                "protocol": {"procedure": "合成输入/人工计时/独立复核"}})
            study = await Measurements.freeze_study(db, reviewer, project.id, study["id"], expected_version=study["version"])
            measurement = await Measurements.add_measurement(db, operator, project.id, study["id"], {
                "expected_version": study["version"], "pair_id": "SYNTHETIC-PAIR", "input_sha256": "a" * 64,
                "method": "manual", "attempt_status": "completed", "active_minutes": "1", "wait_minutes": "0",
                "review_minutes": "0", "rework_minutes": "0", "actual_cost": "0", "currency": "NGN",
                "time_basis": {name: {"kind": "stopwatch", "reference": "synthetic timer"} for name in (
                    "active_minutes", "wait_minutes", "review_minutes", "rework_minutes")}})
            study["version"] = measurement["study_version"]
            quality = await Measurements.review_measurement(db, reviewer, project.id, study["id"], measurement["id"], {
                "expected_version": study["version"], "expected_measurement_sha256": measurement["measurement_sha256"],
                "quality_result": "accepted", "criteria_results": {"同标准人工核查": True}, "evidence_reference": "synthetic independent review"})
            study["version"] = quality["study_version"]
            private_root = tmp_path / ("private-effect-" + token)
            monkeypatch.setattr(settings, "EFFECT_ATTACHMENT_DIR", str(private_root))
            stream = io.BytesIO(); Image.new("RGB", (10, 10), "blue").save(stream, format="PNG")
            attachment = await Attachments.upload(db, operator, project.id, study["id"], measurement["id"], {
                "expected_version": study["version"], "expected_measurement_sha256": measurement["measurement_sha256"]},
                UploadFile(io.BytesIO(stream.getvalue()), filename="synthetic-zero-invoice.png"))
            study["version"] = attachment["study_version"]
            cost_review = await Attachments.review(db, reviewer, project.id, attachment["id"], {
                "expected_version": study["version"], "expected_measurement_sha256": measurement["measurement_sha256"],
                "expected_byte_sha256": attachment["byte_sha256"], "result": "consistent", "observed_amount": "0",
                "observed_currency": "NGN", "page_numbers": [1], "verification_basis": "合成第1页零金额人工核对"})
            study["version"] = cost_review["study_version"]
            env = SimpleNamespace(db=db, project=project.id, actor=operator, reviewer=reviewer, study=study,
                measurement=measurement, quality=quality, attachment=attachment, cost_review=cost_review,
                models={"study": EffectStudy, "measurement": EffectMeasurement, "quality": EffectReview,
                    "attachment": EffectAttachment, "cost_review": EffectCostReview},
                Measurements=Measurements, Attachments=Attachments, private_root=private_root)
            await scenario(env)
    finally:
        await engine.dispose()


def _scenario(tmp_path, monkeypatch, callback):
    asyncio.run(_run(tmp_path, monkeypatch, callback))


@pytest.mark.parametrize("record", ["measurement", "quality", "attachment", "cost_review"])
@pytest.mark.parametrize("operation", ["update", "delete"])
def test_raw_sql_cannot_rewrite_or_remove_append_only_rows(tmp_path, monkeypatch, record, operation):
    async def callback(env):
        model = env.models[record]
        record_id = uuid.UUID(getattr(env, record)["id"])
        command = update(model).where(model.id == record_id).values(snapshot={"forged": True}) if operation == "update" else delete(model).where(model.id == record_id)
        with pytest.raises(DBAPIError) as failure:
            await env.db.execute(command); await env.db.commit()
        assert getattr(failure.value.orig, "sqlstate", None) == "23514"
        await env.db.rollback()
        assert await env.db.scalar(select(model.id).where(model.id == record_id)) == record_id
    _scenario(tmp_path, monkeypatch, callback)


@pytest.mark.parametrize("field", ["id", "project_id", "work_task_id", "created_by", "title", "purpose", "period_start", "period_end",
    "participant_ids", "git_version", "migration_version", "model_version", "prompt_version", "quality_criteria", "quality_sha256",
    "protocol", "protocol_sha256", "frozen_by", "frozen_at", "created_at"])
def test_frozen_study_fields_reject_direct_sql_mutation(tmp_path, monkeypatch, field):
    async def callback(env):
        from datetime import date, datetime
        identifiers = {"id", "project_id", "work_task_id", "created_by", "frozen_by"}
        value = uuid.uuid4() if field in identifiers else date(2000, 1, 1) if field in {"period_start", "period_end"} else datetime(2000, 1, 1) if field in {"frozen_at", "created_at"} else ["forged"] if field in {"participant_ids", "quality_criteria"} else {"forged": True} if field == "protocol" else "configuration" if field == "purpose" else "f" * 64 if field.endswith("sha256") else "forged"
        model = env.models["study"]
        with pytest.raises(DBAPIError) as failure:
            await env.db.execute(update(model).where(model.id == uuid.UUID(env.study["id"])).values({field: value})); await env.db.commit()
        assert getattr(failure.value.orig, "sqlstate", None) == "23514"
        await env.db.rollback()
        current = await env.Measurements.get_study(env.db, env.actor, env.project, env.study["id"])
        assert current["protocol_sha256"] == env.study["protocol_sha256"]
    _scenario(tmp_path, monkeypatch, callback)


@pytest.mark.parametrize("status", ["draft", "frozen", "closed"])
def test_source_kind_cannot_be_relabelled_at_any_study_state(tmp_path, monkeypatch, status):
    async def callback(env):
        if status == "draft":
            subject = await env.Measurements.create_study(env.db, env.actor, env.project, {
                "title": "合成草稿", "purpose": "review", "source_kind": "demo", "quality_criteria": ["合成"], "protocol": {"procedure": "synthetic"}})
        elif status == "closed":
            subject = await env.Measurements.close_study(env.db, env.reviewer, env.project, env.study["id"], expected_version=env.study["version"])
        else: subject = env.study
        model = env.models["study"]
        with pytest.raises(DBAPIError) as failure:
            await env.db.execute(update(model).where(model.id == uuid.UUID(subject["id"])).values(source_kind="real_capture")); await env.db.commit()
        assert getattr(failure.value.orig, "sqlstate", None) == "23514"
        await env.db.rollback()
    _scenario(tmp_path, monkeypatch, callback)


@pytest.mark.parametrize("transition", ["frozen_to_draft", "closed_to_draft", "closed_to_frozen"])
def test_frozen_or_closed_study_cannot_be_reopened(tmp_path, monkeypatch, transition):
    async def callback(env):
        if transition.startswith("closed"):
            closed = await env.Measurements.close_study(env.db, env.reviewer, env.project, env.study["id"], expected_version=env.study["version"])
            env.study["version"] = closed["version"]
        model = env.models["study"]
        with pytest.raises(DBAPIError) as failure:
            await env.db.execute(update(model).where(model.id == uuid.UUID(env.study["id"])).values(status=transition.split("_to_")[1])); await env.db.commit()
        assert getattr(failure.value.orig, "sqlstate", None) == "23514"
        await env.db.rollback()
    _scenario(tmp_path, monkeypatch, callback)


@pytest.mark.parametrize("version_delta", [-1, 2])
def test_study_version_cannot_decrease_or_skip(tmp_path, monkeypatch, version_delta):
    async def callback(env):
        model = env.models["study"]
        with pytest.raises(DBAPIError) as failure:
            await env.db.execute(update(model).where(model.id == uuid.UUID(env.study["id"])).values(version=env.study["version"] + version_delta)); await env.db.commit()
        assert getattr(failure.value.orig, "sqlstate", None) == "23514"
        await env.db.rollback()
    _scenario(tmp_path, monkeypatch, callback)


def test_legal_cas_then_same_version_orm_flush_and_service_close_remain_usable(tmp_path, monkeypatch):
    async def callback(env):
        # 本例准备流程已真实经过create/freeze/add/quality/upload/cost review。
        listed = await env.Attachments.list_attachments(env.db, env.reviewer, env.project, env.study["id"], env.measurement["id"])
        assert listed[0]["cost_evidence_status"] == "human_checked_consistent"
        closed = await env.Measurements.close_study(env.db, env.reviewer, env.project, env.study["id"], expected_version=env.study["version"])
        assert closed["status"] == "closed" and closed["version"] == env.study["version"] + 1
        assert closed["protocol_sha256"] == env.study["protocol_sha256"]
    _scenario(tmp_path, monkeypatch, callback)


def test_database_installs_exact_five_owned_guard_triggers(tmp_path, monkeypatch):
    async def callback(env):
        rows = (await env.db.execute(text("SELECT tgname FROM pg_trigger WHERE NOT tgisinternal AND tgrelid IN "
            "('effect_studies'::regclass,'effect_measurements'::regclass,'effect_reviews'::regclass,"
            "'effect_attachments'::regclass,'effect_cost_reviews'::regclass)"))).scalars().all()
        assert set(rows) == {"trg_effect_studies_guard", "trg_effect_measurements_append_only", "trg_effect_reviews_append_only",
            "trg_effect_attachments_append_only", "trg_effect_cost_reviews_append_only"}
    _scenario(tmp_path, monkeypatch, callback)


def test_frozen_study_direct_delete_is_rejected_before_fk_constraints(tmp_path, monkeypatch):
    async def callback(env):
        model = env.models["study"]
        with pytest.raises(DBAPIError) as failure:
            await env.db.execute(delete(model).where(model.id == uuid.UUID(env.study["id"]))); await env.db.commit()
        assert getattr(failure.value.orig, "sqlstate", None) == "23514"
        await env.db.rollback()
    _scenario(tmp_path, monkeypatch, callback)
