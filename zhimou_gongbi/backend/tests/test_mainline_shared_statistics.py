"""账本/产值/台账/看板共享日期与来源，任务配置真实HTTP权限；独立合成库。"""
import asyncio
from datetime import datetime, timedelta
from decimal import Decimal
import httpx
from sqlalchemy import select, func
from tests.test_mainline_fact_pipeline import _run, _log, _approve, DAY
from app.models.fact_ledger import ActualEntry, SourceKind, WorkTask
from app.models.project import Project
from app.models.user import UserRole
from app.models.user_project_link import UserProjectLink
from app.models.daily_log import DailyLogStatus
from app.models.p6 import P6Import, P6Task
from app.services.daily_log_service import DailyLogService
from app.services.fact_ledger_service import FactLedgerService
from app.services.ledger_statistics_service import LedgerStatisticsService
from app.services.data_asset_service import DataAssetService
from app.services.dashboard_service import DashboardService
from app.services.workpoint_service import WorkpointService
from app.services.task_configuration_service import TaskConfigurationService
from app.services import p6_service
from app.core.time_utils import utcnow_naive


async def _mapped(db, project, task, reviewer):
    imp = P6Import(project_id=project.id, file_name="shared-synthetic.xer", sha256="c"*64,
                   imported_at=datetime(2026, 9, 1), task_count=1)
    db.add(imp)
    await db.flush()
    activity = P6Task(project_id=project.id, import_id=imp.id, task_id="P-1", task_code="P-1", planned_start=DAY-timedelta(days=10), planned_end=DAY+timedelta(days=10))
    db.add(activity)
    await db.flush()
    await TaskConfigurationService.map_plan(db, work_task_id=str(task.id), p6_task_id=str(activity.id), allocation_ratio=1, actor_id=str(reviewer.id))
    return imp


def test_all_readers_agree_on_net_amount_and_unknown_old_published_log():
    async def scenario(db, project, wp, task, creator, reviewer):
        log, _ = await _log(db, project, wp, task, creator, 10)
        result = await _approve(db, log, creator, reviewer)
        old, _ = await _log(db, project, wp, None, creator, 999)
        # 明确是旧格式已批准资料；不通过重放把它补为新正式实绩。
        old.status = DailyLogStatus.submitted
        old.output_value_published_at = datetime(2026, 9, 1)
        old.daily_output_value = 9999
        await db.flush()
        imp = await _mapped(db, project, task, reviewer)
        before = utcnow_naive()
        # 旧时间截点记录了原10单位；之后追加更正，不UPDATE原行。
        correction = await FactLedgerService.correct_actual_entry(db, entry_id=result["actual_entry_id"], reason="合成修正为8", corrected_by=str(reviewer.id), new_quantity=8)
        await db.flush()
        ledger = await LedgerStatisticsService.snapshot(db, project_id=str(project.id), as_of=DAY)
        assert ledger["total_amount"] == 20 and ledger["actuals"][0]["net_quantity"] == 8
        assert ledger["approved_logs_without_ledger"][0]["id"] == str(old.id)
        output = await WorkpointService.get_output_value_summary(db, str(project.id), as_of=DAY)
        assets = await DataAssetService.overview(db, str(project.id), date_to=DAY)
        dashboard = await DashboardService.get_multi_project_summary(db, reviewer, as_of=DAY)
        variance = await p6_service.compute_variance(db, str(project.id), str(imp.id), DAY)
        assert output["total_completed_value"] == 20
        assert assets["ledger"]["total_amount"] == 20
        assert dashboard[0]["total_output_value"] == 20
        assert variance["items"][0]["actual_quantity"] == 8
        assert variance["items"][0]["actual_value"] == 20
        assert next(r for r in assets["records"] if r["id"] == str(old.id))["daily_output_value"] is None
        historical = await WorkpointService.get_output_value_summary(db, str(project.id), as_of=DAY, fact_cutoff=before)
        assert historical["total_completed_value"] == 25
        trend = await DashboardService.get_progress_trend(db, 2, str(project.id), as_of=DAY, fact_cutoff=before)
        assert trend["items"][-1]["progress"] == 25
        assert all(r["currency"] == "NGN" for r in trend["items"])
        original = await db.get(ActualEntry, result["actual_entry_id"])
        assert original.quantity == 10 and original.pricing_basis["basis"] == "合成清单v1"
        assert correction["replacement_id"] is not None
    asyncio.run(_run(scenario))


def test_mixed_currency_and_source_scalar_is_unknown_and_trends_do_not_merge():
    async def scenario(db, project, wp, task, creator, reviewer):
        for offset, currency, source in ((0, "NGN", SourceKind.synthetic), (1, "USD", SourceKind.synthetic), (2, "NGN", SourceKind.demo)):
            await FactLedgerService.release_actual_entry(db, work_task_id=str(task.id), quantity=2,
                occurrence_date=DAY-timedelta(days=offset), released_by=str(reviewer.id), unit_price=3,
                currency=currency, source_kind=source)
        dashboard = await DashboardService.get_multi_project_summary(db, reviewer, as_of=DAY)
        assert dashboard[0]["total_output_value"] is None
        assert len(dashboard[0]["amounts"]) == 3
        trend = await DashboardService.get_progress_trend(db, 3, str(project.id), as_of=DAY)
        totals = { (r["currency"], r["source_kind"]): r["progress"] for r in trend["items"] if r["date"] == DAY.isoformat() and r["workpoint_name"].startswith("项目合计") }
        assert totals == {("NGN", "synthetic"): 6, ("USD", "synthetic"): 6, ("NGN", "demo"): 6}
        assets = await DataAssetService.overview(db, str(project.id), date_to=DAY)
        assert len(assets["ledger"]["amounts"]) == 3
    asyncio.run(_run(scenario))


def test_task_configuration_http_permission_scope_and_no_silent_cross_project_map():
    async def scenario(db, project, wp, task, creator, reviewer):
        from app.main import app
        from app.dependencies import get_db, get_current_user
        other = Project(name="HTTP越权项目", code="HTTP-FOREIGN")
        db.add(other)
        db.add(UserProjectLink(user_id=creator.id, project_id=project.id))
        await db.flush()
        foreign_import = P6Import(project_id=other.id, file_name="foreign.xer")
        db.add(foreign_import)
        await db.flush()
        foreign_task = P6Task(project_id=other.id, import_id=foreign_import.id, task_id="FOREIGN")
        db.add(foreign_task)
        await db.commit()
        async def session():
            yield db
        async def identity():
            return creator
        saved = dict(app.dependency_overrides)
        app.dependency_overrides[get_db] = session
        app.dependency_overrides[get_current_user] = identity
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://synthetic.test") as client:
                data = {"project_id": str(project.id), "workpoint_id": str(wp.id), "process_code": "HTTP", "process_name": "HTTP合成任务", "unit": None}
                creator.role = UserRole.project_manager
                denied = await client.post("/api/v1/ledger/tasks", json=data)
                assert denied.status_code == 403
                creator.role = UserRole.manager
                response = await client.post("/api/v1/ledger/tasks", json=data)
                assert response.status_code == 200, response.text
                task_id = response.json()["data"]["id"]
                cross = await client.post("/api/v1/ledger/plan-mappings", json={"work_task_id": task_id, "p6_task_id": str(foreign_task.id), "allocation_ratio": 1})
                assert cross.status_code == 403
                bad_price = await client.patch(f"/api/v1/ledger/tasks/{task_id}", json={"unit_price": 2, "reason": "缺单位币种依据"})
                assert bad_price.status_code == 422
                foreign_list = await client.get(f"/api/v1/ledger/tasks?project_id={other.id}")
                assert foreign_list.status_code == 403
                rows = await db.scalar(select(func.count()).select_from(WorkTask))
                assert rows == 2
        finally:
            app.dependency_overrides.clear()
            app.dependency_overrides.update(saved)
    asyncio.run(_run(scenario))
