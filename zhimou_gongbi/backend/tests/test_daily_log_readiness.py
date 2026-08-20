"""日报只有形成结构化数据 + 现场影像闭环后才能提交和审批。"""
import asyncio
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.exceptions import ValidationException
from app.database import Base
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.image import SiteImage
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.services.daily_log_service import DailyLogService
from app.services.data_asset_service import DataAssetService


def test_daily_log_requires_statistics_and_image_evidence():
    asyncio.run(_daily_log_requires_statistics_and_image_evidence())


async def _daily_log_requires_statistics_and_image_evidence():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project = Project(name="日报闭环测试", code="LOG-QA")
        user = User(username="log-qa", password_hash="x", full_name="QA", role=UserRole.admin)
        db.add_all([project, user])
        await db.flush()
        workpoint = Workpoint(project_id=project.id, name="路基填筑")
        db.add(workpoint)
        await db.flush()
        log = DailyLog(
            project_id=project.id, workpoint_id=workpoint.id, date=date.today(), created_by=user.id,
            process="分层填筑", completion="完成当日作业面", personnel_count=8, machinery_count=2,
            quantity_done=120, quantity_unit="m³", status=DailyLogStatus.draft,
        )
        db.add(log)
        await db.flush()

        readiness = await DailyLogService.get_readiness(str(log.id), db)
        assert readiness["ready"] is False
        assert "至少 1 张现场影像" in readiness["missing"]
        with pytest.raises(ValidationException, match="现场影像"):
            await DailyLogService.submit_daily_log(str(log.id), str(user.id), db)

        image = SiteImage(
            project_id=project.id, workpoint_id=workpoint.id, file_path="qa.jpg",
            original_filename="qa.jpg", uploaded_by=user.id, capture_time=datetime.now(),
        )
        db.add(image)
        await db.flush()
        db.add(DailyLogImage(daily_log_id=log.id, image_id=image.id))
        await db.flush()

        submitted = await DailyLogService.submit_daily_log(str(log.id), str(user.id), db)
        assert submitted["status"] == "pending_review"
        approved = await DailyLogService.approve_daily_log(str(log.id), str(user.id), db)
        assert approved["status"] == "submitted"
        asset = await DataAssetService.overview(db, project_id=str(project.id))
        assert asset["quality"]["evidence_coverage_rate"] == 100.0
        assert asset["quality"]["structured_coverage_rate"] == 100.0

        legacy = DailyLog(
            project_id=project.id, workpoint_id=workpoint.id, date=date.today(), created_by=user.id,
            process="摊铺", completion="已完成", status=DailyLogStatus.pending_review,
        )
        db.add(legacy)
        await db.flush()
        with pytest.raises(ValidationException, match="证据不完整"):
            await DailyLogService.approve_daily_log(str(legacy.id), str(user.id), db)

        other_workpoint = Workpoint(project_id=project.id, name="桥涵工程")
        db.add(other_workpoint)
        await db.flush()
        wrong_workpoint_image = SiteImage(
            project_id=project.id, workpoint_id=other_workpoint.id, file_path="other.jpg",
            original_filename="other.jpg", uploaded_by=user.id, capture_time=datetime.now(),
        )
        wrong_date_image = SiteImage(
            project_id=project.id, workpoint_id=workpoint.id, file_path="yesterday.jpg",
            original_filename="yesterday.jpg", uploaded_by=user.id,
            capture_time=datetime.now() - timedelta(days=1),
        )
        db.add_all([wrong_workpoint_image, wrong_date_image])
        await db.flush()
        with pytest.raises(ValidationException, match="当前分部分项"):
            await DailyLogService.bind_images(str(legacy.id), [str(wrong_workpoint_image.id)], db)
        with pytest.raises(ValidationException, match="施工日期当天"):
            await DailyLogService.bind_images(str(legacy.id), [str(wrong_date_image.id)], db)

    await engine.dispose()
