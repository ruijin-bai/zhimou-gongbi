"""E03-R actual PostgreSQL transactions in an explicitly owned synthetic target.

Missing opt-in means skip, never an SQLite substitute. Lock tests pause only the
service's existing commit boundary and observe PostgreSQL pg_blocking_pids;
neither SQL compilation nor task scheduling alone proves a database lock.
"""
import asyncio
from datetime import date
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
import uuid

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool


PG_DSN = os.environ.get("ZHIMOU_TEST_PG_DSN")
pytestmark = pytest.mark.skipif(
    not PG_DSN or os.environ.get("ZHIMOU_TEST_SYNTHETIC_FIXTURES") != "1",
    reason="requires owned PostgreSQL target and explicit synthetic fixtures; not executed is not passed",
)


def _owned_target(tmp_path):
    target = make_url(PG_DSN)
    assert target.get_backend_name() == "postgresql", "requires PostgreSQL"
    assert target.host == "127.0.0.1", "requires owned loopback target"
    assert target.database and target.database.startswith(("m11_", "effect_")), "requires owned database prefix"
    assert target.username and target.username.startswith(("m11_", "effect_")), "requires owned user prefix"
    runtime_value = os.environ.get("ZHIMOU_TEST_RUNTIME_ROOT")
    assert runtime_value, "requires owned runtime directory"
    runtime = Path(runtime_value).resolve()
    repository = Path(__file__).resolve().parents[3]
    assert runtime.is_relative_to(repository / ".runtime"), "runtime escaped repository"
    assert runtime.name.startswith(("mainline-pg-", "effect-pg-")), "requires owned run directory"
    assert tmp_path.resolve().is_relative_to(runtime), "synthetic files escaped run directory"
    return target, runtime


async def _run(tmp_path, monkeypatch, scenario):
    target, runtime = _owned_target(tmp_path)
    # App imports occur only after the target guard. The root executor disables
    # dotenv before collection; this module never reads it or provisions PG.
    from fastapi import UploadFile
    from PIL import Image
    from app import database
    from app.config import settings
    from app.models.effect_attachment import EffectAttachment, EffectCostReview
    from app.models.effect_measurement import EffectMeasurement, EffectReview, EffectStudy
    from app.models.fact_ledger import WorkTask
    from app.models.project import Project
    from app.models.user import User, UserRole
    from app.models.user_project_link import UserProjectLink
    from app.models.workpoint import Workpoint
    from app.schemas.effect_reuse import PortableTemplate
    from app.services.effect_attachment_service import EffectAttachmentService as Attachments
    from app.services.effect_measurement_service import EffectMeasurementService as Measurements
    from app.services.effect_reuse_service import EffectReuseService as Reuse

    assert database.engine.url == target, "global engine escaped owned PG target"
    assert isinstance(database.engine.pool, NullPool), "global PG engine requires NullPool"
    assert Path(settings.UPLOAD_DIR).resolve().is_relative_to(runtime), "uploads escaped owned run"
    assert not settings.SEED_DEMO_DATA, "product demo seeding must remain disabled"
    engine = create_async_engine(target, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            identity = (await db.execute(text("SELECT current_database(), current_user"))).one()
            assert identity == (target.database, target.username), "actual PostgreSQL target identity differs"
            assert await db.scalar(text("SELECT version_num FROM alembic_version")) == "044_effect_measurement"
            token = uuid.uuid4().hex
            projects = [Project(id=uuid.uuid4(), name="Synthetic reuse PG " + side,
                code="SYN-REUSE-" + side + "-" + token) for side in ("SOURCE", "TARGET")]
            roles = {"tech": UserRole.technician, "manager": UserRole.manager,
                "second_manager": UserRole.project_manager, "documenter": UserRole.documenter,
                "source_only": UserRole.technician, "target_only": UserRole.technician}
            users = {key: User(id=uuid.uuid4(), username="syn-reuse-" + key + "-" + token[:20],
                full_name="Synthetic " + key, password_hash="synthetic-unusable-password",
                role=role, is_active=True) for key, role in roles.items()}
            assert all(len(user.username) <= 50 for user in users.values()), "synthetic username exceeds the product column limit"
            db.add_all([*projects, *users.values()]); await db.flush()
            for key, user in users.items():
                members = projects[:1] if key == "source_only" else projects[1:] if key == "target_only" else projects
                db.add_all([UserProjectLink(user_id=user.id, project_id=project.id) for project in members])
            points = [Workpoint(id=uuid.uuid4(), project_id=project.id, name="Synthetic reuse workpoint") for project in projects]
            db.add_all(points); await db.flush()
            tasks = [WorkTask(id=uuid.uuid4(), project_id=project.id, workpoint_id=point.id,
                process_code="SYN-REUSE", metric_code="quantity", unit="m3") for project, point in zip(projects, points)]
            db.add_all(tasks); await db.commit()
            template = PortableTemplate.model_validate({"schema_version": 1, "comparison_control": "parallel_roles",
                "configuration": {"p6_source": "xer", "ai": "joint_image_p6_review", "report_template": "weekly",
                    "backup": "manual_private_backup", "restore": "isolated_validation", "trial": "paired_observation"}})
            study = await Measurements.create_study(db, users["tech"], projects[0].id, {
                "title": "合成来源配置，非真实推广", "purpose": "configuration", "source_kind": "demo",
                "work_task_id": str(tasks[0].id), "period_start": date(2026, 10, 1), "period_end": date(2026, 10, 2),
                "participant_ids": [str(users[key].id) for key in ("tech", "manager")],
                "git_version": "synthetic-source-git", "migration_version": "synthetic-source-migration",
                "model_version": "synthetic-source-model", "prompt_version": "synthetic-source-prompt",
                "quality_criteria": ["source-specific criterion"], "protocol": {
                    "procedure": "synthetic source only", "portable_template": template.model_dump(mode="json"),
                    "private_source_path": "C:/synthetic/source-private.xer", "private_source_id": str(tasks[0].id)}})
            study = await Measurements.freeze_study(db, users["manager"], projects[0].id, study["id"], expected_version=study["version"])
            measurement = await Measurements.add_measurement(db, users["tech"], projects[0].id, study["id"], {
                "expected_version": study["version"], "pair_id": "configuration:dictionary", "input_sha256": "a" * 64,
                "method": "manual", "attempt_status": "completed", "active_minutes": "1", "wait_minutes": "0",
                "review_minutes": "0", "rework_minutes": "0", "actual_cost": "5", "currency": "USD",
                "bill_reference": "SYNTHETIC-SOURCE-INVOICE", "time_basis": {name: {
                    "kind": "stopwatch", "reference": "synthetic timer"} for name in (
                        "active_minutes", "wait_minutes", "review_minutes", "rework_minutes")}})
            quality = await Measurements.review_measurement(db, users["manager"], projects[0].id, study["id"], measurement["id"], {
                "expected_version": measurement["study_version"], "expected_measurement_sha256": measurement["measurement_sha256"],
                "quality_result": "accepted", "criteria_results": {"source-specific criterion": True},
                "evidence_reference": "synthetic source quality evidence"})
            monkeypatch.setattr(settings, "EFFECT_ATTACHMENT_DIR", str(tmp_path / "private-originals"))
            stream = io.BytesIO(); Image.new("RGB", (8, 8), (20, 50, 90)).save(stream, format="PNG")
            attachment = await Attachments.upload(db, users["tech"], projects[0].id, study["id"], measurement["id"], {
                "expected_version": quality["study_version"], "expected_measurement_sha256": measurement["measurement_sha256"]},
                UploadFile(io.BytesIO(stream.getvalue()), filename="synthetic-source-invoice.png"))
            cost_review = await Attachments.review(db, users["manager"], projects[0].id, attachment["id"], {
                "expected_version": attachment["study_version"], "expected_measurement_sha256": measurement["measurement_sha256"],
                "expected_byte_sha256": attachment["byte_sha256"], "result": "consistent", "observed_amount": "5",
                "observed_currency": "USD", "page_numbers": [1], "verification_basis": "synthetic source evidence check"})
            study = await Measurements.get_study(db, users["tech"], projects[0].id, study["id"])
            assert study["version"] == cost_review["study_version"]
            await db.commit()
            env = SimpleNamespace(db=db, factory=factory, p=projects[0].id, q=projects[1].id,
                users=users, tasks=tasks, source=study, template=template.model_dump(mode="json"),
                Measurements=Measurements, Reuse=Reuse, models=(EffectMeasurement, EffectReview, EffectAttachment, EffectCostReview),
                Study=EffectStudy, User=User, Membership=UserProjectLink)
            await scenario(env)
    finally:
        await engine.dispose()


def _scenario(tmp_path, monkeypatch, callback):
    asyncio.run(_run(tmp_path, monkeypatch, callback))


def _copy_data(preview, title="合成目标新草稿"):
    return {"expected_source_version": preview["source_version"],
        "expected_source_protocol_sha256": preview["source_protocol_sha256"],
        "expected_template_sha256": preview["template_sha256"], "title": title, "source_kind": "synthetic"}


async def _in_session(env, operation, *, pid_ready=None):
    async with env.factory() as db:
        try:
            await db.execute(text("SET LOCAL statement_timeout = '12s'"))
            pid = await db.scalar(text("SELECT pg_backend_pid()"))
            if pid_ready is not None:
                pid_ready.set_result(pid)
            return await operation(db)
        finally:
            # A successful service commit refreshes on a new transaction. No
            # transaction from a successful or rejected request leaks into tests.
            await db.rollback()


async def _observe_blocker(env, waiter_pid, holder_pid):
    deadline = asyncio.get_running_loop().time() + 6
    async with env.factory() as observer:
        while asyncio.get_running_loop().time() < deadline:
            blockers = await observer.scalar(text("SELECT pg_blocking_pids(:pid)"), {"pid": waiter_pid})
            if holder_pid in blockers:
                return
            await asyncio.sleep(0.015)
    pytest.fail("PostgreSQL did not report the expected source-row blocking session")


async def _preview(env):
    result = await env.Reuse.preview(env.db, env.users["tech"], env.p, env.q, env.source["id"])
    await env.db.commit()
    return result


async def _target_count(env):
    async with env.factory() as db:
        return await db.scalar(select(func.count()).select_from(env.Study).where(env.Study.project_id == env.q))


async def _assert_empty_target(env, copied, preview):
    assert copied["id"] != env.source["id"] and copied["project_id"] == str(env.q)
    assert copied["purpose"] == "configuration" and copied["status"] == "draft" and copied["version"] == 1
    assert copied["source_kind"] == "synthetic" and copied["source_evidence_status"] == "declared_unverified"
    assert copied["participant_ids"] == []
    for field in ("work_task_id", "period_start", "period_end", "git_version", "migration_version",
                  "model_version", "prompt_version", "frozen_by", "frozen_at"):
        assert copied[field] is None
    assert copied["measurements_copied"] == copied["reviews_copied"] == copied["attachments_copied"] == 0
    assert copied["configuration_applied"] is False
    assert copied["protocol"]["portable_template"] == env.template
    assert copied["protocol"]["independent_order_control"] is False
    assert copied["protocol"]["reuse_origin"] == {"source_protocol_sha256": preview["source_protocol_sha256"],
        "template_sha256": preview["template_sha256"]}
    steps = copied["protocol"]["implementation_steps"]
    assert len(steps) == 9 and all(step["initial_state"] == "unrecorded" for step in steps)
    rendered = json.dumps(copied, ensure_ascii=False)
    for forbidden in (env.source["id"], str(env.p), str(env.tasks[0].id), "C:/synthetic/source-private.xer",
                      "SYNTHETIC-SOURCE-INVOICE", "synthetic-source-model", "synthetic-source-git", "source-specific criterion"):
        assert forbidden not in rendered
    async with env.factory() as db:
        for model in env.models:
            assert await db.scalar(select(func.count()).select_from(model).where(model.project_id == env.q)) == 0
            assert await db.scalar(select(func.count()).select_from(model).where(model.study_id == uuid.UUID(env.source["id"]))) == 1


def test_copy_holds_source_pg_lock_until_target_commit_then_old_preview_is_rejected(tmp_path, monkeypatch):
    async def callback(env):
        from fastapi import HTTPException
        preview = await _preview(env)
        entered, release = asyncio.Event(), asyncio.Event()
        holder_pid = []
        original_create = env.Measurements.create_study

        async def pause_target_create(cls, db, actor, project_id, data):
            if str(project_id) == str(env.q):
                holder_pid.append(await db.scalar(text("SELECT pg_backend_pid()")))
                entered.set()
                await asyncio.wait_for(release.wait(), timeout=10)
            return await original_create(db, actor, project_id, data)

        monkeypatch.setattr(env.Measurements, "create_study", classmethod(pause_target_create))
        async def copy(db):
            actor = await db.get(env.User, env.users["tech"].id)
            return await env.Reuse.create_copy(db, actor, env.p, env.q, env.source["id"], _copy_data(preview))
        async def close(db):
            actor = await db.get(env.User, env.users["manager"].id)
            return await env.Measurements.close_study(db, actor, env.p, env.source["id"], expected_version=preview["source_version"])

        copy_task = asyncio.create_task(_in_session(env, copy))
        close_task = None
        try:
            await asyncio.wait_for(entered.wait(), timeout=6)
            waiter = asyncio.get_running_loop().create_future()
            close_task = asyncio.create_task(_in_session(env, close, pid_ready=waiter))
            await _observe_blocker(env, await asyncio.wait_for(waiter, timeout=6), holder_pid[0])
            assert not close_task.done(), "source close must wait while copy owns the PG row lock"
            release.set()
            copied, closed = await asyncio.wait_for(asyncio.gather(copy_task, close_task), timeout=10)
            await _assert_empty_target(env, copied, preview)
            assert closed["status"] == "closed" and closed["version"] == preview["source_version"] + 1
            assert await _target_count(env) == 1
            with pytest.raises(HTTPException) as stale:
                await _in_session(env, copy)
            assert stale.value.status_code == 409
            assert await _target_count(env) == 1, "stale preview must not append a second target study"
            fresh = await _preview(env)
            assert fresh["source_version"] == closed["version"] and fresh["source_protocol_sha256"] == preview["source_protocol_sha256"]
        finally:
            release.set()
            for task in (copy_task, close_task):
                if task is not None and not task.done():
                    task.cancel()
            await asyncio.gather(*(task for task in (copy_task, close_task) if task is not None), return_exceptions=True)
    _scenario(tmp_path, monkeypatch, callback)


def test_copy_waits_for_source_close_then_rechecks_pg_version_and_creates_nothing(tmp_path, monkeypatch):
    async def callback(env):
        from fastapi import HTTPException
        preview = await _preview(env)
        entered, release = asyncio.Event(), asyncio.Event()
        holder_pid = []
        original_commit = env.Measurements._commit

        async def pause_source_close(db, study):
            if str(study.id) == env.source["id"] and study.status == "closed":
                holder_pid.append(await db.scalar(text("SELECT pg_backend_pid()")))
                entered.set()
                await asyncio.wait_for(release.wait(), timeout=10)
            return await original_commit(db, study)

        monkeypatch.setattr(env.Measurements, "_commit", staticmethod(pause_source_close))
        async def close(db):
            actor = await db.get(env.User, env.users["manager"].id)
            return await env.Measurements.close_study(db, actor, env.p, env.source["id"], expected_version=preview["source_version"])
        async def copy(db):
            actor = await db.get(env.User, env.users["tech"].id)
            return await env.Reuse.create_copy(db, actor, env.p, env.q, env.source["id"], _copy_data(preview))

        close_task = asyncio.create_task(_in_session(env, close))
        copy_task = None
        try:
            await asyncio.wait_for(entered.wait(), timeout=6)
            waiter = asyncio.get_running_loop().create_future()
            copy_task = asyncio.create_task(_in_session(env, copy, pid_ready=waiter))
            await _observe_blocker(env, await asyncio.wait_for(waiter, timeout=6), holder_pid[0])
            assert not copy_task.done(), "source SELECT FOR UPDATE must wait for the close transaction"
            release.set()
            closed = await asyncio.wait_for(close_task, timeout=10)
            with pytest.raises(HTTPException) as stale:
                await asyncio.wait_for(copy_task, timeout=10)
            assert stale.value.status_code == 409 and closed["version"] == preview["source_version"] + 1
            assert await _target_count(env) == 0, "waiting copy must reject the stale source after the PG lock is released"
            fresh = await _preview(env)
            async def fresh_copy(db):
                actor = await db.get(env.User, env.users["tech"].id)
                return await env.Reuse.create_copy(db, actor, env.p, env.q, env.source["id"], _copy_data(fresh))
            copied = await _in_session(env, fresh_copy)
            await _assert_empty_target(env, copied, fresh)
        finally:
            release.set()
            for task in (close_task, copy_task):
                if task is not None and not task.done():
                    task.cancel()
            await asyncio.gather(*(task for task in (close_task, copy_task) if task is not None), return_exceptions=True)
    _scenario(tmp_path, monkeypatch, callback)


def test_two_pg_copies_serialize_source_lock_and_create_distinct_clean_target_drafts(tmp_path, monkeypatch):
    async def callback(env):
        preview = await _preview(env)
        entered, release = asyncio.Event(), asyncio.Event()
        holder_pid = []
        original_create = env.Measurements.create_study

        async def pause_first_create(cls, db, actor, project_id, data):
            if str(project_id) == str(env.q) and not entered.is_set():
                holder_pid.append(await db.scalar(text("SELECT pg_backend_pid()")))
                entered.set()
                await asyncio.wait_for(release.wait(), timeout=10)
            return await original_create(db, actor, project_id, data)

        monkeypatch.setattr(env.Measurements, "create_study", classmethod(pause_first_create))
        async def copy(db, actor_key, title):
            actor = await db.get(env.User, env.users[actor_key].id)
            return await env.Reuse.create_copy(db, actor, env.p, env.q, env.source["id"], _copy_data(preview, title))

        first = asyncio.create_task(_in_session(env, lambda db: copy(db, "tech", "合成目标副本一")))
        second = None
        try:
            await asyncio.wait_for(entered.wait(), timeout=6)
            waiter = asyncio.get_running_loop().create_future()
            second = asyncio.create_task(_in_session(env, lambda db: copy(db, "second_manager", "合成目标副本二"), pid_ready=waiter))
            await _observe_blocker(env, await asyncio.wait_for(waiter, timeout=6), holder_pid[0])
            assert not second.done(), "second copy must wait for the source-row lock held by the first"
            release.set()
            copies = await asyncio.wait_for(asyncio.gather(first, second), timeout=10)
            assert copies[0]["id"] != copies[1]["id"] and copies[0]["protocol_sha256"] != copies[1]["protocol_sha256"]
            assert copies[0]["created_by"] == str(env.users["tech"].id)
            assert copies[1]["created_by"] == str(env.users["second_manager"].id)
            for copied in copies:
                await _assert_empty_target(env, copied, preview)
            assert await _target_count(env) == 2
            current = await env.Measurements.get_study(env.db, env.users["tech"], env.p, env.source["id"])
            assert current == env.source, "copying must not alter the rich source study"
        finally:
            release.set()
            for task in (first, second):
                if task is not None and not task.done():
                    task.cancel()
            await asyncio.gather(*(task for task in (first, second) if task is not None), return_exceptions=True)
    _scenario(tmp_path, monkeypatch, callback)


@pytest.mark.parametrize("actor_key", ["source_only", "target_only"])
def test_pg_reuse_requires_persisted_access_to_both_projects(tmp_path, monkeypatch, actor_key):
    async def callback(env):
        from app.core.exceptions import ForbiddenException
        preview = await _preview(env)
        for method in ("preview", "copy"):
            async def denied(db):
                actor = await db.get(env.User, env.users[actor_key].id)
                if method == "preview":
                    return await env.Reuse.preview(db, actor, env.p, env.q, env.source["id"])
                return await env.Reuse.create_copy(db, actor, env.p, env.q, env.source["id"], _copy_data(preview))
            with pytest.raises(ForbiddenException):
                await _in_session(env, denied)
        assert await _target_count(env) == 0
    _scenario(tmp_path, monkeypatch, callback)


def test_pg_documenter_can_preview_but_cannot_create_target(tmp_path, monkeypatch):
    async def callback(env):
        from fastapi import HTTPException
        preview = await env.Reuse.preview(env.db, env.users["documenter"], env.p, env.q, env.source["id"])
        assert preview["available"] is True and preview["configuration_applied"] is False
        await env.db.commit()
        async def copy(db):
            actor = await db.get(env.User, env.users["documenter"].id)
            return await env.Reuse.create_copy(db, actor, env.p, env.q, env.source["id"], _copy_data(preview))
        with pytest.raises(HTTPException) as denied:
            await _in_session(env, copy)
        assert denied.value.status_code == 403 and await _target_count(env) == 0
    _scenario(tmp_path, monkeypatch, callback)
