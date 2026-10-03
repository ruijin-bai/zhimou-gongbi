"""正常人工修正与配置历史、计划分配、账本统计；独立合成资料。"""
import asyncio
from datetime import datetime, timedelta
from decimal import Decimal
import pytest
from sqlalchemy import select

from tests.test_mainline_fact_pipeline import _run, _log, _observation, _approve, DAY
from app.core.exceptions import ConflictException, ValidationException
from app.models.fact_ledger import ActualEntry, TaskPlanMapping, SourceKind
from app.models.operation_log import OperationLog
from app.models.p6 import P6Import, P6Task
from app.models.recognition import RecognitionResult, RecognitionSource
from app.schemas.recognition import RecognitionResultUpdate
from app.schemas.fact_ledger import WorkTaskUpdate
from app.services.ai_observation_service import AIObservationService
from app.services.daily_log_service import DailyLogService
from app.services.recognition_service import RecognitionService
from app.services.task_configuration_service import TaskConfigurationService
from app.services.ledger_statistics_service import LedgerStatisticsService
from app.services.fact_ledger_service import FactLedgerService
from app.services import p6_service


def test_normal_manual_recognition_patch_survives_draft_without_overwriting_ai():
    async def scenario(db, project, wp, task, creator, reviewer):
        _, image = await _log(db, project, wp, task, creator)
        observation = await _observation(db, project, image, creator)
        result = RecognitionResult(image_id=image.id, process="AI建议工序", source=RecognitionSource.ai)
        db.add(result)
        await db.flush()
        await RecognitionService.update_result(str(result.id), RecognitionResultUpdate(process="现场人工修正"), db, str(creator.id))
        draft = await DailyLogService.create_from_recognition([str(image.id)], str(wp.id), DAY.isoformat(), str(creator.id), db, work_task_id=str(task.id))
        assert draft["process"] == "现场人工修正"
        assert draft["ai_observation_refs"][0]["fields"]["process"] == "AI建议工序"
        confirmation = draft["ai_observation_refs"][0]["confirmations"][0]
        assert confirmation["confirmed_by"] == str(creator.id)
        assert confirmation["confirmed_value"] == "现场人工修正"
        await AIObservationService.confirm_fields(db, observation_id=str(observation.id), decisions=[{"field_key": "process", "confirmed_value": "稍后改值"}], actor_id=str(creator.id))
        ready = await DailyLogService.get_readiness(draft["id"], db)
        assert not ready["ready"] and any("人工修正依据" in m for m in ready["missing"])
    asyncio.run(_run(scenario))


def test_unknown_human_recognition_confirmation_does_not_fall_back_to_ai():
    async def scenario(db, project, wp, task, creator, reviewer):
        _, image = await _log(db, project, wp, task, creator)
        observation = await _observation(db, project, image, creator)
        await AIObservationService.confirm_fields(db, observation_id=str(observation.id), decisions=[{"field_key": "process", "unknown": True}], actor_id=str(creator.id))
        draft = await RecognitionService.generate_daily_log_draft([str(image.id)], db)
        assert draft["process"] is None
        assert draft["observation_refs"][0]["fields"]["process"] == "AI建议工序"
    asyncio.run(_run(scenario))


def test_task_price_update_freezes_existing_entries_and_rejects_unit_change():
    async def scenario(db, project, wp, task, creator, reviewer):
        first, _ = await _log(db, project, wp, task, creator, 10)
        await _approve(db, first, creator, reviewer)
        await TaskConfigurationService.update_task(db, task_id=str(task.id), data=WorkTaskUpdate(unit_price=3, currency="NGN", price_basis="合成清单v2", reason="合成调价"), actor_id=str(reviewer.id))
        second, _ = await _log(db, project, wp, task, creator, 10)
        await _approve(db, second, creator, reviewer)
        entries = (await db.execute(select(ActualEntry).order_by(ActualEntry.released_at))).scalars().all()
        assert [e.unit_price for e in entries] == [Decimal("2.50"), Decimal("3.00")]
        assert [e.pricing_basis["basis"] for e in entries] == ["合成清单v1", "合成清单v2"]
        with pytest.raises(ConflictException, match="计量单位"):
            await TaskConfigurationService.update_task(db, task_id=str(task.id), data=WorkTaskUpdate(unit="t", reason="不能改旧单位"), actor_id=str(reviewer.id))
        with pytest.raises(ValidationException, match="配置不完整"):
            await TaskConfigurationService.update_task(db, task_id=str(task.id), data=WorkTaskUpdate(currency=None, reason="缺币种"), actor_id=str(reviewer.id))
        assert task.currency == "NGN"
        stats = await LedgerStatisticsService.snapshot(db, project_id=str(project.id), as_of=DAY)
        assert stats["total_amount"] == Decimal("55.00")
    asyncio.run(_run(scenario))


def test_confirmed_plan_mapping_is_required_and_cancellation_preserves_cutoff():
    async def scenario(db, project, wp, task, creator, reviewer):
        log, _ = await _log(db, project, wp, task, creator, 20)
        await _approve(db, log, creator, reviewer)
        imp = P6Import(project_id=project.id, file_name="synthetic.xer", sha256="b" * 64, task_count=2)
        db.add(imp)
        await db.flush()
        activities = [P6Task(project_id=project.id, import_id=imp.id, task_id=str(i), task_code=str(i), workpoint_id=wp.id, quantity_unit="m3", planned_quantity=999, planned_start=DAY-timedelta(days=10), planned_end=DAY+timedelta(days=10)) for i in (1, 2)]
        db.add_all(activities)
        await db.flush()
        before = await p6_service.compute_variance(db, str(project.id), str(imp.id), DAY)
        assert all(i["actual_quantity"] is None for i in before["items"])
        first = await TaskConfigurationService.map_plan(db, work_task_id=str(task.id), p6_task_id=str(activities[0].id), allocation_ratio=Decimal("0.6"), actor_id=str(reviewer.id))
        second = await TaskConfigurationService.map_plan(db, work_task_id=str(task.id), p6_task_id=str(activities[1].id), allocation_ratio=Decimal("0.4"), actor_id=str(reviewer.id))
        ready = await p6_service.compute_variance(db, str(project.id), str(imp.id), DAY)
        assert [i["actual_quantity"] for i in ready["items"]] == [12, 8]
        assert ready["summary"]["actual_quantity_total"] == 20
        assert ready["summary"]["planned_quantity_total"] == 100  # 不用P6资源999*2替物理目标
        assert all(i["percent_gap"] is None and i["forecast_finish"] is None for i in ready["items"])
        known_at = datetime.utcnow()
        await TaskConfigurationService.remove_plan(db, mapping_id=first["id"], actor_id=str(reviewer.id), reason="合成取消")
        now = await p6_service.compute_variance(db, str(project.id), str(imp.id), DAY)
        assert now["items"][0]["actual_quantity"] is None
        historical = await p6_service.compute_variance(db, str(project.id), str(imp.id), DAY, fact_cutoff=known_at)
        assert [i["actual_quantity"] for i in historical["items"]] == [12, 8]
        assert await db.get(TaskPlanMapping, first["id"]) is not None
        assert second["id"] != first["id"]
    asyncio.run(_run(scenario))


def test_mixed_source_kinds_never_produce_one_progress_or_value_scalar():
    async def scenario(db, project, wp, task, creator, reviewer):
        for index, source in enumerate((SourceKind.synthetic, SourceKind.legacy_unknown)):
            await FactLedgerService.release_actual_entry(db, work_task_id=str(task.id), quantity=10, occurrence_date=DAY+timedelta(days=index), released_by=str(reviewer.id), unit_price=2, currency="NGN", source_kind=source)
        stats = await LedgerStatisticsService.snapshot(db, project_id=str(project.id), as_of=DAY+timedelta(days=1))
        assert len(stats["actuals"]) == 2 and len(stats["amounts"]) == 2
        assert stats["total_amount"] is None
        older = await LedgerStatisticsService.snapshot(db, project_id=str(project.id), as_of=DAY)
        assert older["total_amount"] == 20
    asyncio.run(_run(scenario))
