"""生产驾驶舱后端回归：不混单位、只认已批准日报、证据可回溯。"""
import asyncio
from datetime import date, timedelta

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.image import SiteImage
from app.models.production_plan import WeeklyPlanTask
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.services.production_cockpit_service import ProductionCockpitService


def test_summary_uses_confirmed_logs_and_returns_evidence():
    asyncio.run(_summary_uses_confirmed_logs_and_returns_evidence())


async def _summary_uses_confirmed_logs_and_returns_evidence():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    monday = date(2026, 8, 17)
    async with Session() as db:
        project = Project(name="驾驶舱测试项目", code="COCKPIT-QA")
        user = User(username="cockpit-qa", password_hash="x", full_name="QA", role=UserRole.admin)
        db.add_all([project, user])
        await db.flush()
        workpoint = Workpoint(
            project_id=project.id, name="路基填筑", code="WBS-01",
            quantity_unit="m³", unit_price=10, output_value=1000,
        )
        db.add(workpoint)
        await db.flush()
        image = SiteImage(project_id=project.id, workpoint_id=workpoint.id, file_path="/qa/evidence.jpg", uploaded_by=user.id)
        db.add(image)
        await db.flush()
        # 已批准日报应纳入实际量、产值和证据。
        approved = DailyLog(
            project_id=project.id, workpoint_id=workpoint.id, date=monday,
            quantity_done=40, quantity_unit="m³", daily_output_value=400,
            status=DailyLogStatus.submitted, created_by=user.id,
        )
        # 草稿即使有工程量也绝不进入驾驶舱口径。
        draft = DailyLog(
            project_id=project.id, workpoint_id=workpoint.id, date=monday + timedelta(days=1),
            quantity_done=60, quantity_unit="m³", daily_output_value=600,
            status=DailyLogStatus.draft, created_by=user.id,
        )
        db.add_all([approved, draft])
        await db.flush()
        db.add(DailyLogImage(daily_log_id=approved.id, image_id=image.id))
        db.add(WeeklyPlanTask(
            project_id=project.id, workpoint_id=workpoint.id, week_start=monday,
            name="路基填筑周计划", target_quantity=100, quantity_unit="m³", unit_price=10,
            created_by=user.id,
        ))
        await db.commit()

        # 周已结束仍未达标 → behind（与周内 at_risk 区分，锁死基准日注入语义）
        closed = await ProductionCockpitService.summary(
            db, str(project.id), monday, monday + timedelta(days=6),
            today=monday + timedelta(days=30),
        )
        assert closed["variance_tasks"][0]["status"] == "behind"

        # 显式注入基准日：周内未达标 → at_risk。不注入则随真实时间漂移（周结束后变 behind）。
        today = monday + timedelta(days=1)
        result = await ProductionCockpitService.summary(db, str(project.id), monday, monday + timedelta(days=6), today=today)
        # 技术员可选的分项口径：必须使用同一套日报/证据，且不改变项目口径的算法。
        workpoint_result = await ProductionCockpitService.summary(
            db, str(project.id), monday, monday + timedelta(days=6), workpoint_id=str(workpoint.id), today=today,
        )

    await engine.dispose()
    assert result["unit_label"] == "m³"
    assert result["planned_quantity"] == 100.0
    assert result["actual_quantity"] == 40.0
    assert result["planned_value"] == 1000.0
    assert result["actual_value"] == 400.0
    assert result["completion_rate"] == 40.0
    assert result["variance_tasks"][0]["status"] == "at_risk"
    evidence = result["variance_tasks"][0]["evidence"]
    assert evidence["daily_log_id"] == str(approved.id)
    assert evidence["image_count"] == 1
    assert evidence["latest_image_id"] == str(image.id)
    assert workpoint_result["total_task_count"] == 1
    assert workpoint_result["actual_quantity"] == 40.0


def test_task_does_not_mix_quantity_units():
    """m³ 计划遇到 t 日报时，数量兑现必须为空而非错误相加。"""
    task = type("Task", (), {
        "id": "task-1", "project_id": "project-1", "workpoint_id": "wp-1",
        "name": "填筑周计划",
        "week_start": date(2026, 8, 17), "target_quantity": 100, "quantity_unit": "m³",
        "unit_price": 10, "target_output_value": None, "owner_name": None,
        "workpoint": type("WP", (), {"name": "填筑", "code": "WBS-01"})(),
    })()
    log = type("Log", (), {
        "id": "log-1", "date": date(2026, 8, 17), "quantity_done": 5,
        "quantity_unit": "t", "daily_output_value": 50, "completion": None, "images": [],
    })()
    rendered = ProductionCockpitService._render_task(task, [log], date(2026, 8, 17))
    assert rendered["actual_quantity"] is None
    assert rendered["unmatched_quantity_log_count"] == 1
    assert rendered["actual_output_value"] == 50.0
