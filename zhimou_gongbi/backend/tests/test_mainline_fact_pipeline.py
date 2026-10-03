"""正常日报→独立批准→账本→冲正，全部独立内存库与合成资料。"""
import asyncio
import json
from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.exceptions import ConflictException, ForbiddenException, ValidationException
from app.database import Base
from app.models.ai_observation import AIObservation
from app.models.archive_signature import ArchiveSignature
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.fact_ledger import ActualEntry, TaskPlanMapping
from app.models.image import SiteImage
from app.models.operation_log import OperationLog
from app.models.p6 import P6Import, P6Task
from app.models.project import Project
from app.models.recognition_job import RecognitionJob
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.schemas.daily_log import BatchReviewRequest, DailyLogCreate, DailyLogUpdate
from app.schemas.fact_ledger import WorkTaskCreate
from app.services.ai_observation_service import AIObservationService
from app.services.daily_fact_service import DailyFactService
from app.services.daily_log_service import DailyLogService
from app.services.fact_ledger_service import FactLedgerService
from app.services.task_configuration_service import TaskConfigurationService

DAY = date(2026, 10, 1)


async def _run(scenario):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as db:
            project = Project(name="合成主线", code="SYNTHETIC-MAINLINE")
            creator = User(username="creator", password_hash="x", full_name="合成编制", role=UserRole.technician)
            reviewer = User(username="reviewer", password_hash="x", full_name="合成批准", role=UserRole.admin)
            db.add_all([project, creator, reviewer])
            await db.flush()
            wp = Workpoint(project_id=project.id, name="合成部位", code="FRONT", quantity_unit="m³", unit_price=99)
            db.add(wp)
            await db.flush()
            task = await FactLedgerService.create_work_task(db, project_id=str(project.id), workpoint_id=str(wp.id),
                process_code="FILL", unit="m3", target_quantity=100, unit_price="2.50", currency="NGN", price_basis="合成清单v1")
            await db.commit()
            await scenario(db, project, wp, task, creator, reviewer)
    finally:
        await engine.dispose()


async def _log(db, project, wp, task, creator, quantity=10, process="填筑"):
    image = SiteImage(project_id=project.id, workpoint_id=wp.id, uploaded_by=creator.id,
        file_path="synthetic/not-a-real-image.jpg", capture_time=datetime(2026, 10, 1, 12), content_sha256="a" * 64)
    db.add(image)
    await db.flush()
    result = await DailyLogService.create_daily_log(DailyLogCreate(
        date=DAY, workpoint_id=str(wp.id), work_task_id=str(task.id) if task else None,
        process=process, completion="合成完成记录", personnel_count=2, machinery_count=1,
        quantity_done=quantity, quantity_unit="m3" if quantity is not None else None,
        completion_percent=30 if quantity is None else None, image_ids=[str(image.id)],
    ), str(creator.id), db)
    return await db.get(DailyLog, result["id"]), image


async def _approve(db, log, creator, reviewer):
    await DailyLogService.submit_daily_log(str(log.id), str(creator.id), db)
    return await DailyLogService.approve_daily_log(str(log.id), str(reviewer.id), db, expected_version=log.version)


def test_two_daily_sources_same_task_same_day_both_publish_and_freeze_price():
    async def scenario(db, project, wp, task, creator, reviewer):
        a, _ = await _log(db, project, wp, task, creator, 10)
        b, _ = await _log(db, project, wp, task, creator, 10)
        first = await _approve(db, a, creator, reviewer)
        second = await _approve(db, b, creator, reviewer)
        await db.commit()
        assert first["actual_entry_id"] != second["actual_entry_id"]
        entries = (await db.execute(select(ActualEntry))).scalars().all()
        assert len(entries) == 2 and sum(e.quantity for e in entries) == 20
        assert all(e.unit == "m³" and e.unit_price == Decimal("2.50") and e.currency == "NGN" for e in entries)
        assert a.daily_output_value == Decimal("25.00")  # 不套同部位的99元价格
        replay = await DailyFactService.publish(db, a, str(reviewer.id))
        assert str(replay.id) == first["actual_entry_id"]
        assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 2
    asyncio.run(_run(scenario))


async def _observation(db, project, image, creator, *, fields=None, attempt=1, failed=False):
    job = RecognitionJob(project_id=project.id, image_id=image.id, created_by=creator.id, attempt=attempt)
    db.add(job)
    await db.flush()
    return await AIObservationService.record_attempt(db, project_id=str(project.id), job_id=str(job.id),
        primary_image_id=str(image.id), input_images=[{"id": str(image.id), "sha256": image.content_sha256}],
        fields=fields or {"process": "AI建议工序", "completion_status": "AI建议完成情况", "materials": "材料200m3"},
        attempt=attempt, failure_code="synthetic_error" if failed else None)


def _ref(observation):
    frozen = AIObservationService.to_dict(observation)
    return {key: frozen[key] for key in ("id", "job_id", "attempt", "input_image_ids", "input_image_sha256", "fields")}


def test_fixed_observation_survives_rerun_and_manual_facts_are_separate():
    async def scenario(db, project, wp, task, creator, reviewer):
        log, image = await _log(db, project, wp, task, creator, 12)
        original = await _observation(db, project, image, creator)
        log.ai_observation_refs = [_ref(original)]
        log.process = "人工确认工序"
        log.completion = "人工确认完成情况"
        await db.flush()
        await _observation(db, project, image, creator, fields={"process": "重识别的新建议"}, attempt=2)
        approved = await _approve(db, log, creator, reviewer)
        assert approved["actual_state"] == "published"
        await db.refresh(original)
        assert str(original.daily_log_id) == str(log.id) and original.referenced_at is not None
        assert log.ai_observation_refs[0]["fields"]["process"] == "AI建议工序"
        assert log.confirmed_facts["fields"]["process"] == "人工确认工序"
        assert (await FactLedgerService.net_quantity(db, work_task_id=str(task.id)))[0]["net_quantity"] == 12
    asyncio.run(_run(scenario))


@pytest.mark.parametrize("mutation", ["fields", "hash", "rejected", "inputs"])
def test_invalid_fixed_observation_blocks_without_partial_state(mutation):
    async def scenario(db, project, wp, task, creator, reviewer):
        from app.models.ai_observation import ObservationStatus
        log, image = await _log(db, project, wp, task, creator)
        observation = await _observation(db, project, image, creator)
        log.ai_observation_refs = [_ref(observation)]
        await DailyLogService.submit_daily_log(str(log.id), str(creator.id), db)
        if mutation == "fields":
            observation.fields = json.dumps({"process": "被篡改"})
        elif mutation == "hash":
            image.content_sha256 = "b" * 64
        elif mutation == "rejected":
            observation.status = ObservationStatus.rejected
        else:
            refs = json.loads(json.dumps(log.ai_observation_refs))
            refs[0]["input_image_ids"] = []
            log.ai_observation_refs = refs
        await db.commit()
        readiness = await DailyLogService.get_readiness(str(log.id), db)
        assert readiness["ready"] is False
        with pytest.raises(ValidationException):
            await DailyLogService.approve_daily_log(str(log.id), str(reviewer.id), db)
        await db.refresh(log)
        await db.refresh(observation)
        assert log.status == DailyLogStatus.pending_review and observation.referenced_at is None
        assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 0
        assert await db.scalar(select(func.count()).select_from(ArchiveSignature)) == 0
    asyncio.run(_run(scenario))


def test_latest_failed_recognition_never_silently_uses_older_success():
    async def scenario(db, project, wp, task, creator, reviewer):
        from app.services.recognition_service import RecognitionService
        _, image = await _log(db, project, wp, task, creator)
        await _observation(db, project, image, creator)
        await _observation(db, project, image, creator, attempt=2, failed=True)
        with pytest.raises(ValidationException, match="最近一次识别失败"):
            await RecognitionService.generate_daily_log_draft([str(image.id)], db)
    asyncio.run(_run(scenario))


def test_ai_material_amount_never_becomes_completed_quantity():
    async def scenario(db, project, wp, task, creator, reviewer):
        _, image = await _log(db, project, wp, task, creator)
        await _observation(db, project, image, creator)
        draft = await DailyLogService.create_from_recognition([str(image.id)], str(wp.id), DAY.isoformat(),
            str(creator.id), db, work_task_id=str(task.id))
        assert draft["quantity_done"] is None and draft["quantity_unit"] is None
        assert draft["ai_observation_refs"][0]["fields"]["materials"] == "材料200m3"
    asyncio.run(_run(scenario))


def test_cross_project_edit_rejects_and_keeps_original_snapshot():
    async def scenario(db, project, wp, task, creator, reviewer):
        log, _ = await _log(db, project, wp, None, creator)
        other = Project(name="其他合成项目", code="SYNTHETIC-FOREIGN")
        db.add(other)
        await db.flush()
        foreign = Workpoint(project_id=other.id, name="越权部位", code="OTHER")
        db.add(foreign)
        await db.commit()
        original_id = str(wp.id)
        with pytest.raises(ForbiddenException, match="不属于日报项目"):
            await DailyLogService.update_daily_log(str(log.id), DailyLogUpdate(workpoint_id=str(foreign.id)), str(creator.id), db)
        await db.commit()
        await db.refresh(log)
        assert str(log.workpoint_id) == original_id and log.version == 1
    asyncio.run(_run(scenario))


def test_batch_failure_between_two_successes_keeps_both_successes(monkeypatch):
    async def scenario(db, project, wp, task, creator, reviewer):
        from app.api.daily_logs import batch_review_daily_logs
        logs = [(await _log(db, project, wp, task, creator))[0] for _ in range(3)]
        ids = [str(log.id) for log in logs]
        for log in logs:
            await DailyLogService.submit_daily_log(str(log.id), str(creator.id), db)
        await db.commit()
        original = DailyFactService.publish
        async def fail_middle(session, log, actor):
            if str(log.id) == ids[1]:
                raise ValidationException("合成中间条发布失败")
            return await original(session, log, actor)
        monkeypatch.setattr(DailyFactService, "publish", fail_middle)
        result = await batch_review_daily_logs(BatchReviewRequest(log_ids=ids, action="approve",
            expected_versions={i: 1 for i in ids}), db, reviewer)
        await db.commit()
        assert result.data["succeeded"] == [ids[0], ids[2]]
        assert [f["id"] for f in result.data["failed"]] == [ids[1]]
        assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 2
        assert await db.scalar(select(func.count()).select_from(ArchiveSignature)) == 2
        for log in logs:
            await db.refresh(log)
        assert [l.status for l in logs] == [DailyLogStatus.submitted, DailyLogStatus.pending_review, DailyLogStatus.submitted]
    asyncio.run(_run(scenario))


def test_self_approval_is_rejected_without_any_publication():
    async def scenario(db, project, wp, task, creator, reviewer):
        log, _ = await _log(db, project, wp, task, creator)
        await DailyLogService.submit_daily_log(str(log.id), str(creator.id), db)
        await db.commit()
        with pytest.raises(ForbiddenException, match="编制人"):
            await DailyLogService.approve_daily_log(str(log.id), str(creator.id), db)
        await db.refresh(log)
        assert log.status == DailyLogStatus.pending_review
        assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 0
        assert await db.scalar(select(func.count()).select_from(ArchiveSignature)) == 0
    asyncio.run(_run(scenario))


def test_failure_after_status_cas_leaves_no_half_approval(monkeypatch):
    async def scenario(db, project, wp, task, creator, reviewer):
        log, _ = await _log(db, project, wp, task, creator)
        await DailyLogService.submit_daily_log(str(log.id), str(creator.id), db)
        await db.commit()
        async def fail(*args):
            raise ValidationException("模拟账本发布失败")
        monkeypatch.setattr(DailyFactService, "publish", fail)
        with pytest.raises(ValidationException, match="发布失败"):
            await DailyLogService.approve_daily_log(str(log.id), str(reviewer.id), db)
        await db.commit()
        await db.refresh(log)
        assert log.status == DailyLogStatus.pending_review and log.approved_at is None
        assert log.output_value_published_at is None
        assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 0
        assert await db.scalar(select(func.count()).select_from(ArchiveSignature)) == 0
    asyncio.run(_run(scenario))


def test_cas_matches_version_not_only_precheck(monkeypatch):
    original = DailyLogService.get_readiness
    async def scenario(db, project, wp, task, creator, reviewer):
        log, _ = await _log(db, project, wp, task, creator)
        await DailyLogService.submit_daily_log(str(log.id), str(creator.id), db)
        await db.commit()
        async def race(log_id, session):
            ready = await original(log_id, session)
            await session.execute(update(DailyLog).where(DailyLog.id == log_id).values(version=2).execution_options(synchronize_session=False))
            return ready
        monkeypatch.setattr(DailyLogService, "get_readiness", race)
        with pytest.raises(ValidationException, match="其他复核人"):
            await DailyLogService.approve_daily_log(str(log.id), str(reviewer.id), db, expected_version=1)
        await db.refresh(log)
        assert log.status == DailyLogStatus.pending_review
        assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 0
    asyncio.run(_run(scenario))


def test_correct_replacement_then_reapprove_new_version_preserves_history():
    async def scenario(db, project, wp, task, creator, reviewer):
        log, _ = await _log(db, project, wp, task, creator, 100)
        approved = await _approve(db, log, creator, reviewer)
        await FactLedgerService.correct_actual_entry(db, entry_id=approved["actual_entry_id"], reason="合成量更正",
            corrected_by=str(reviewer.id), new_quantity=80)
        await db.commit()
        assert (await FactLedgerService.net_quantity(db, work_task_id=str(task.id)))[0]["net_quantity"] == 80
        await DailyLogService.correct_approval(str(log.id), "撤回复核", str(reviewer.id), db)
        assert (await FactLedgerService.net_quantity(db, work_task_id=str(task.id)))[0]["net_quantity"] == 0
        await DailyLogService.update_daily_log(str(log.id), DailyLogUpdate(quantity_done=60), str(creator.id), db)
        new = await _approve(db, log, creator, reviewer)
        await db.commit()
        assert new["actual_entry_id"] != approved["actual_entry_id"]
        assert (await FactLedgerService.net_quantity(db, work_task_id=str(task.id)))[0]["net_quantity"] == 60
        original = await db.get(ActualEntry, approved["actual_entry_id"])
        assert original.quantity == 100 and original.source_revision == 1
        assert await db.scalar(select(func.count()).select_from(ArchiveSignature)) >= 2
    asyncio.run(_run(scenario))


def test_invalid_replacement_never_leaves_pending_reversal():
    async def scenario(db, project, wp, task, creator, reviewer):
        log, _ = await _log(db, project, wp, task, creator)
        approved = await _approve(db, log, creator, reviewer)
        await db.commit()
        with pytest.raises(ValidationException):
            await FactLedgerService.correct_actual_entry(db, entry_id=approved["actual_entry_id"], reason="错误参数",
                corrected_by=str(reviewer.id), new_quantity=Decimal("NaN"))
        await db.commit()
        assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 1
    asyncio.run(_run(scenario))


@pytest.mark.parametrize("change", ["price", "currency", "evidence"])
def test_same_key_changed_payload_conflicts(change):
    async def scenario(db, project, wp, task, creator, reviewer):
        log, image = await _log(db, project, wp, task, creator)
        await _approve(db, log, creator, reviewer)
        params = dict(work_task_id=str(task.id), quantity=10, unit="m3", occurrence_date=DAY,
            released_by=str(reviewer.id), source_log_id=str(log.id), unit_price="2.50", currency="NGN",
            evidence_image_ids=[str(image.id)])
        params[{"price": "unit_price", "currency": "currency", "evidence": "evidence_image_ids"}[change]] = {
            "price": "3", "currency": "USD", "evidence": []}[change]
        with pytest.raises(ConflictException, match="载荷不同"):
            await FactLedgerService.release_actual_entry(db, **params)
        assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 1
    asyncio.run(_run(scenario))


def test_unknown_quantity_is_not_zero_entry():
    async def scenario(db, project, wp, task, creator, reviewer):
        log, _ = await _log(db, project, wp, task, creator, None)
        approved = await _approve(db, log, creator, reviewer)
        assert approved["actual_state"] == "quantity_unknown" and approved["actual_entry_id"] is None
        assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 0
    asyncio.run(_run(scenario))


def test_mapping_ratios_versioned_and_never_duplicate_quantity():
    async def scenario(db, project, wp, task, creator, reviewer):
        imp = P6Import(project_id=project.id, file_name="synthetic.xer")
        db.add(imp)
        await db.flush()
        a = P6Task(project_id=project.id, import_id=imp.id, task_id="A")
        b = P6Task(project_id=project.id, import_id=imp.id, task_id="B")
        db.add_all([a, b])
        await db.flush()
        for activity in (a, b):
            await TaskConfigurationService.map_plan(db, work_task_id=str(task.id), p6_task_id=str(activity.id),
                allocation_ratio=Decimal("0.5"), actor_id=str(reviewer.id))
        with pytest.raises(ConflictException, match="超过100%"):
            await TaskConfigurationService.map_plan(db, work_task_id=str(task.id), p6_task_id=str(a.id),
                allocation_ratio=Decimal("0.6"), actor_id=str(reviewer.id))
        await TaskConfigurationService.map_plan(db, work_task_id=str(task.id), p6_task_id=str(a.id),
            allocation_ratio=Decimal("0.4"), actor_id=str(reviewer.id))
        assert await db.scalar(select(func.count()).select_from(TaskPlanMapping)) == 3
        listed = await TaskConfigurationService.list_tasks(db, project_id=str(project.id))
        assert sorted(p["allocation_ratio"] for p in listed["items"][0]["plans"]) == [0.4, 0.5]
        from app.services.p6_service import delete_import
        with pytest.raises(ConflictException):
            await delete_import(db, str(imp.id))
    asyncio.run(_run(scenario))
