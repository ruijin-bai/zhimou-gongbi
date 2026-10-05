"""低负担日报允许无照片、无资源数字和缺量情况；可选照片仍校验归属。"""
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


def test_daily_log_accepts_optional_images_and_resources():
    asyncio.run(_daily_log_requires_statistics_and_image_evidence())


async def _daily_log_requires_statistics_and_image_evidence():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project = Project(name="日报闭环测试", code="LOG-QA")
        user = User(username="log-qa", password_hash="x", full_name="QA", role=UserRole.admin)
        reviewer = User(username="log-reviewer", password_hash="x", full_name="复核人", role=UserRole.admin)
        db.add_all([project, user, reviewer])
        await db.flush()
        workpoint = Workpoint(project_id=project.id, name="路基填筑")
        db.add(workpoint)
        await db.flush()
        log = DailyLog(
            project_id=project.id, workpoint_id=workpoint.id, date=date.today(), created_by=user.id,
            process="分层填筑", completion="完成当日作业面",
            quantity_done=120, quantity_unit="m³", status=DailyLogStatus.draft,
        )
        db.add(log)
        await db.flush()

        readiness = await DailyLogService.get_readiness(str(log.id), db)
        assert readiness["ready"] is True
        assert readiness["missing"] == []

        image = SiteImage(
            project_id=project.id, workpoint_id=workpoint.id, file_path="qa.jpg",
            original_filename="qa.jpg", uploaded_by=user.id, capture_time=datetime.now(),
        )
        db.add(image)
        await db.flush()
        submitted = await DailyLogService.submit_daily_log(str(log.id), str(user.id), db)
        assert submitted["status"] == "pending_review"
        approved = await DailyLogService.approve_daily_log(str(log.id), str(reviewer.id), db)
        assert approved["status"] == "submitted"
        asset = await DataAssetService.overview(db, project_id=str(project.id))
        assert asset["quality"]["evidence_coverage_rate"] == 0.0  # optional coverage only
        assert log.personnel_count is None and log.machinery_count is None

        legacy = DailyLog(
            project_id=project.id, workpoint_id=workpoint.id, date=date.today(), created_by=user.id,
            process="摊铺", completion="已完成", status=DailyLogStatus.pending_review,
        )
        db.add(legacy)
        await db.flush()
        approved_note = await DailyLogService.approve_daily_log(str(legacy.id), str(reviewer.id), db)
        assert approved_note["actual_state"] == "not_applicable"
        assert approved_note["actual_entry_id"] is None
        from app.services.ledger_statistics_service import LedgerStatisticsService
        snapshot = await LedgerStatisticsService.snapshot(db, project_id=str(project.id))
        assert all(item["id"] != str(legacy.id) for item in snapshot["approved_logs_without_ledger"])
        from app.services.exception_service import ExceptionService
        # Absence of photos never creates a follow-up or warning.
        exceptions = await ExceptionService.overview(db, project_id=str(project.id))
        assert not any("缺少影像" in item["title"] for item in exceptions["items"])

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
        # 归属/日期校验须在可编辑态（draft）验证——pending_review 已被证据锁拒绝变更
        # （阶段 5 日报专项 2026-09-22：审核中影像证据不得静默变化）
        editable = DailyLog(
            project_id=project.id, workpoint_id=workpoint.id, date=date.today(), created_by=user.id,
            process="校验用草稿", completion="用于归属/日期校验", status=DailyLogStatus.draft,
        )
        db.add(editable)
        await db.flush()
        with pytest.raises(ValidationException, match="当前分项"):
            await DailyLogService.bind_images(str(editable.id), [str(wrong_workpoint_image.id)], db)
        with pytest.raises(ValidationException, match="施工日期当天"):
            await DailyLogService.bind_images(str(editable.id), [str(wrong_date_image.id)], db)
        # 并锁定：pending_review 日报的影像证据不可变更（新守卫回归）
        editable.status = DailyLogStatus.pending_review
        await db.flush()
        from app.core.exceptions import ForbiddenException
        with pytest.raises(ForbiddenException, match="复核中"):
            await DailyLogService.bind_images(str(editable.id), [str(wrong_workpoint_image.id)], db)

    await engine.dispose()
