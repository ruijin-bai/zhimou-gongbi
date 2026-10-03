"""任务上下文：已知截点、显式计划关联及预警，不通过相似编号猜归属。"""
import asyncio
from datetime import timedelta
from decimal import Decimal

from tests.test_mainline_fact_pipeline import _run, DAY
from tests.test_mainline_shared_statistics import _mapped
from app.core.time_utils import utcnow_naive
from app.models.fact_ledger import SourceKind
from app.models.p6 import P6Import, P6Task
from app.models.warning import Warning, WarningSeverity, WarningStatus
from app.services.fact_ledger_service import FactLedgerService
from app.services.task_configuration_service import TaskConfigurationService
from app.schemas.fact_ledger import WorkTaskUpdate


def test_missing_price_keeps_subtotal_but_blocks_total_in_every_task_reader():
    async def scenario(db, project, wp, task, creator, reviewer):
        await FactLedgerService.release_actual_entry(db, work_task_id=str(task.id), quantity=2,
            occurrence_date=DAY, released_by=str(reviewer.id), unit_price=3, currency="NGN", source_kind=SourceKind.synthetic)
        await FactLedgerService.release_actual_entry(db, work_task_id=str(task.id), quantity=1,
            occurrence_date=DAY-timedelta(days=1), released_by=str(reviewer.id), source_kind=SourceKind.synthetic)
        summary = await FactLedgerService.task_output_value(db, work_task_id=str(task.id))
        assert summary["total_amount"] is None
        assert summary["entries_without_price"] == 1
        assert summary["amounts"] == [{"currency": "NGN", "source_kind": "synthetic", "amount": Decimal("6.00")}]
    asyncio.run(_run(scenario))


def test_task_center_uses_internal_plan_id_and_historical_configuration():
    async def scenario(db, project, wp, task, creator, reviewer):
        task.target_quantity = 100
        await db.flush()
        batch = await _mapped(db, project, task, reviewer)
        from sqlalchemy import select
        activity = await db.scalar(select(P6Task).where(P6Task.import_id == batch.id))
        other = P6Import(project_id=project.id, file_name="other-version.xer", sha256="d"*64)
        db.add(other)
        await db.flush()
        same_code = P6Task(project_id=project.id, import_id=other.id, task_id=activity.task_id)
        db.add(same_code)
        await db.flush()
        for identifier, title in ((str(activity.id), "本版本预警"), (str(same_code.id), "其他版本预警"),
                                  (activity.task_id, "无版本旧预警")):
            db.add(Warning(project_id=project.id, rule_code="P6_TASK_OVERDUE", rule_version="test-v1",
                subject_type="p6_task", subject_id=identifier, title=title, severity=WarningSeverity.critical,
                status=WarningStatus.open, dedup_key=title, round=1))
        await db.flush()
        known_at = utcnow_naive()
        await TaskConfigurationService.update_task(db, task_id=str(task.id), actor_id=str(reviewer.id),
            data=WorkTaskUpdate(target_quantity=200, status="closed", reason="合成目标修订并关闭"))
        historical = await FactLedgerService.task_center(db, project_id=str(project.id), as_of=DAY, fact_cutoff=known_at)
        assert len(historical["items"]) == 1
        item = historical["items"][0]
        assert item["target_quantity"] == 100 and item["status"] == "open"
        assert [todo["title"] for todo in item["todos"]] == ["本版本预警"]
        assert item["plans"][0]["import_id"] == str(batch.id)
        assert item["plans"][0]["source_sha256"] == batch.sha256
        assert (await FactLedgerService.task_center(db, project_id=str(project.id)))["items"] == []
        current = await FactLedgerService.task_center(db, project_id=str(project.id), include_closed=True)
        assert current["items"][0]["target_quantity"] == 200
    asyncio.run(_run(scenario))
