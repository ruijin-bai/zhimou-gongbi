"""产值发布口径测试 —— 「提交 ≠ 批准」

## 为什么要锁死这条口径

产值 = 合同产值 + SUM(日报 daily_output_value)。此前口径是「日报 status = submitted」，
但 **提交只表示技术员写完了，不表示有人核对过**；未核对的数据直接落到产值/成本口径上，
退回时又无法回收。

OpenConstructionERP 的 `v3286_diary_labour_published` 迁移写明同类教训：
工时原在"提交"时进入成本流，改为"批准"时发布，且**必须加幂等标记**，
否则历史数据会在新逻辑生效瞬间被重复计入。

本产品对应实现：`output_value_published_at` / `output_value_published_by`
—— 批准时置位、退回时清空、重复批准不覆盖（保留首次发布时间）。

本测试锁死这三条行为，避免以后被无意改回 status 判定。
"""
import asyncio
import uuid
from datetime import date, datetime, timezone

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.image import SiteImage
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.services.daily_log_service import DailyLogService
from app.core.time_utils import utcnow_naive


async def _seed(db):
    project = Project(name="产值口径测试", code="PUB-QA")
    user = User(
        username="pub-qa", password_hash="x", full_name="QA",
        role=UserRole.project_manager,
    )
    creator = User(username="pub-creator", password_hash="x", full_name="编制人", role=UserRole.technician)
    db.add_all([project, user, creator])
    await db.flush()
    workpoint = Workpoint(
        project_id=project.id, name="路基填筑", node_type="subdivision",
        hierarchy_level=2, quantity_unit="m³",
    )
    db.add(workpoint)
    await db.flush()
    # 门禁要求：完成情况 + 至少 1 张当天影像
    log = DailyLog(
        project_id=project.id, workpoint_id=workpoint.id, date=date.today(),
        created_by=creator.id, process="分层填筑", completion="完成当日作业面",
        personnel_count=8, machinery_count=2, quantity_done=120, quantity_unit="m³",
        daily_output_value=1000, status=DailyLogStatus.draft,
    )
    image = SiteImage(
        project_id=project.id, workpoint_id=workpoint.id, file_path="qa.jpg",
        original_filename="qa.jpg", uploaded_by=user.id, capture_time=utcnow_naive(),
    )
    db.add_all([log, image])
    await db.flush()
    db.add(DailyLogImage(daily_log_id=log.id, image_id=image.id))
    await db.flush()
    return project, user, log


def test_publish_mark_set_on_approve_and_cleared_on_return():
    asyncio.run(_publish_mark_set_on_approve_and_cleared_on_return())


async def _publish_mark_set_on_approve_and_cleared_on_return():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project, user, log = await _seed(db)
        assert log.output_value_published_at is None, "新建草稿不应带发布标记"

        # 提交只表示写完，不进入产值统计
        await DailyLogService.submit_daily_log(str(log.id), str(user.id), db)
        await db.refresh(log)
        assert log.status == DailyLogStatus.pending_review
        assert log.output_value_published_at is None, "提交不应置发布标记（提交≠批准）"

        # 批准 → 产值进入统计，标记置位
        await DailyLogService.approve_daily_log(str(log.id), str(user.id), db)
        await db.refresh(log)
        assert log.status == DailyLogStatus.submitted
        assert log.output_value_published_at is not None, "批准必须置发布标记"
        assert log.output_value_published_by is not None
        first_published_at = log.output_value_published_at

        # 幂等：即便再次走到批准分支（例如将来支持"重新批准"），
        # 也不覆盖首次发布时间 —— 否则同一篇日报会被当作新发布而"二次计入"。
        log.status = DailyLogStatus.pending_review
        await db.flush()
        await DailyLogService.approve_daily_log(str(log.id), str(user.id), db)
        await db.refresh(log)
        assert log.output_value_published_at == first_published_at, (
            "再次批准不应改写首次发布时间（幂等）"
        )

    await engine.dispose()


def test_return_clears_publish_mark_when_still_pending():
    """待复核阶段退回时，发布标记必须为空且被显式清空（防御性）。

    ⚠️ 现状：退回只允许 pending_review → returned，此时尚未发布（标记本来为空），
    因此"退回清空产值"在当前状态机下等于空操作。
    **已批准的日报目前没有撤回路径** —— 产值一旦发布就收不回，
    这是状态机缺口（已登记到未完成任务清单），不是本测试要掩盖的事。
    """
    asyncio.run(_return_clears_publish_mark_when_still_pending())


async def _return_clears_publish_mark_when_still_pending():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        _project, user, log = await _seed(db)
        await DailyLogService.submit_daily_log(str(log.id), str(user.id), db)
        await DailyLogService.return_daily_log(str(log.id), "缺现场影像", str(user.id), db)
        await db.refresh(log)
        assert log.status == DailyLogStatus.returned
        assert log.output_value_published_at is None

    await engine.dispose()
