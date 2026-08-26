"""Trusted AI Gate 回归：AI 建议只有明确人工确认后才能进入正式日报链路。"""
import asyncio
from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.daily_logs import _combined_readiness
from app.core.exceptions import ValidationException
from app.database import Base
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.image import SiteImage
from app.models.operation_log import OperationLog
from app.models.project import Project
from app.models.recognition import RecognitionResult, RecognitionReviewStatus, RecognitionSource
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.services.recognition_review_service import RecognitionReviewService


def test_trusted_ai_gate_requires_explicit_human_confirmation():
    asyncio.run(_trusted_ai_gate_requires_explicit_human_confirmation())


async def _trusted_ai_gate_requires_explicit_human_confirmation():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project = Project(name="可信AI测试", code="AI-GATE-QA")
        reviewer = User(
            username="ai-reviewer", password_hash="x", full_name="AI复核人", role=UserRole.technician,
        )
        db.add_all([project, reviewer])
        await db.flush()

        workpoint = Workpoint(project_id=project.id, name="路基填筑")
        db.add(workpoint)
        await db.flush()

        image = SiteImage(
            project_id=project.id,
            workpoint_id=workpoint.id,
            file_path="/tmp/ai-gate.jpg",
            original_filename="ai-gate.jpg",
            uploaded_by=reviewer.id,
        )
        db.add(image)
        await db.flush()

        recognition = RecognitionResult(
            image_id=image.id,
            construction_part="路基 K1+000",
            process="填筑碾压",
            personnel="施工组8人",
            machinery="压路机1台",
            materials="土方500m³",
            completion_status="完成500m³",
            issues="无",
            confidence=0.93,
            source=RecognitionSource.ai,
            review_status=RecognitionReviewStatus.pending_review.value,
        )
        db.add(recognition)
        await db.flush()

        ai_log = DailyLog(
            project_id=project.id,
            date=date.today(),
            workpoint_id=workpoint.id,
            status=DailyLogStatus.draft,
            created_by=reviewer.id,
            ai_generated=True,
            process="填筑碾压",
            completion="完成500m³",
            personnel_count=8,
            machinery_count=1,
            quantity_done=500,
            quantity_unit="m³",
        )
        db.add(ai_log)
        await db.flush()
        db.add(DailyLogImage(daily_log_id=ai_log.id, image_id=image.id))
        await db.flush()

        # 1) AI 草稿本身完整也不够：未人工确认时，统一 readiness 必须失败。
        gate = await RecognitionReviewService.daily_log_gate(str(ai_log.id), db)
        assert gate["ready"] is False
        assert gate["recognition_count"] == 1
        assert gate["confirmed_count"] == 0
        assert str(recognition.id) in gate["pending_result_ids"]
        with pytest.raises(ValidationException):
            await RecognitionReviewService.assert_daily_log_ready(str(ai_log.id), db)

        combined = await _combined_readiness(str(ai_log.id), db)
        assert combined["ready"] is False
        assert any("尚未人工确认" in item for item in combined["missing"])

        # 2) 明确确认后记录人/时间，正式门禁放行。
        confirmed = await RecognitionReviewService.confirm(
            db, recognition, str(reviewer.id), "现场核对无误"
        )
        assert confirmed["review_status"] == RecognitionReviewStatus.confirmed.value
        assert confirmed["reviewed_by"] == str(reviewer.id)
        assert confirmed["reviewed_at"] is not None
        assert confirmed["review_note"] == "现场核对无误"

        gate = await RecognitionReviewService.assert_daily_log_ready(str(ai_log.id), db)
        assert gate["ready"] is True
        assert gate["confirmed_count"] == 1
        combined = await _combined_readiness(str(ai_log.id), db)
        assert combined["ready"] is True

        # 3) 任何重新识别/人工编辑都必须撤销旧确认，不能沿用历史签名；撤销本身也留痕。
        pending = await RecognitionReviewService.mark_pending(
            db, recognition, str(reviewer.id), "测试：识别结果发生变化"
        )
        assert pending["review_status"] == RecognitionReviewStatus.pending_review.value
        assert pending["reviewed_by"] is None
        assert pending["reviewed_at"] is None
        with pytest.raises(ValidationException):
            await RecognitionReviewService.assert_daily_log_ready(str(ai_log.id), db)

        # 4) 驳回有明确原因并继续阻断。
        rejected = await RecognitionReviewService.reject(
            db, recognition, str(reviewer.id), "机械数量识别错误"
        )
        assert rejected["review_status"] == RecognitionReviewStatus.rejected.value
        assert rejected["review_note"] == "机械数量识别错误"
        gate = await RecognitionReviewService.daily_log_gate(str(ai_log.id), db)
        assert gate["ready"] is False
        assert str(recognition.id) in gate["rejected_result_ids"]

        # 当前结果只保存最近状态，但确认→撤销→驳回的历史动作必须全部可还原。
        audit_rows = list((await db.execute(
            select(OperationLog)
            .where(
                OperationLog.entity_type == "recognition_result",
                OperationLog.entity_id == recognition.id,
            )
            .order_by(OperationLog.created_at.asc())
        )).scalars().all())
        assert [row.action for row in audit_rows] == ["confirm", "review_reset", "reject"]
        assert all(str(row.operator_id) == str(reviewer.id) for row in audit_rows)

        # 5) 纯手工日报不因为绑定一张待确认/已驳回识别影像而被误伤。
        manual_log = DailyLog(
            project_id=project.id,
            date=date.today(),
            workpoint_id=workpoint.id,
            status=DailyLogStatus.draft,
            created_by=reviewer.id,
            ai_generated=False,
            process="人工填报工序",
            completion="人工填报完成情况",
            personnel_count=2,
            machinery_count=0,
            completion_percent=50,
        )
        db.add(manual_log)
        await db.flush()
        db.add(DailyLogImage(daily_log_id=manual_log.id, image_id=image.id))
        await db.flush()

        manual_gate = await RecognitionReviewService.daily_log_gate(str(manual_log.id), db)
        assert manual_gate["ready"] is True
        assert manual_gate["ai_generated"] is False

    await engine.dispose()
