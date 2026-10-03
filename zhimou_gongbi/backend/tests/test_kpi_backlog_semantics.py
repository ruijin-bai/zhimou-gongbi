"""看板 KPI 口径测试 —— 锁住「待复核 = 全量积压」这条口径。

## 为什么要锁

原实现里 `pending_review_count` 统计的是 `date == today` 的待复核日报。
线上实测：莱基项目积压 35 条待复核（日期 09-07 ~ 09-12），
而首页与悬浮待办都显示 **0 条** —— 项目经理打开系统以为没有活要干，
积压的日报永远不会进入数据资产，直到周报汇总时才发现数据是空的。

这类缺陷的共同特征是：**代码本身"没写错"**（确实在数当天的待复核），
错的是它与字段名的语义不符。字段名承诺的是"待复核日报数"，
使用方（首页、悬浮待办）据此判断工作量。所以必须用测试把语义钉死。

同时锁住 `today_log_count`：提交率为 0 时，前端需要区分
「今天还没人报」（不该显示 0%）与「报了但都没提交」（0% 才有意义）。
"""
import asyncio
from datetime import date, timedelta

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.services.dashboard_service import DashboardService


def _new_engine():
    return create_async_engine("sqlite+aiosqlite:///:memory:")


async def _seed(db):
    project = Project(name="KPI口径", code="KPI-QA")
    user = User(username="kpi-qa", password_hash="x", full_name="QA", role=UserRole.project_manager)
    db.add_all([project, user])
    await db.flush()
    wp = Workpoint(project_id=project.id, name="路基填筑", node_type="subdivision",
                   hierarchy_level=2, quantity_unit="m³")
    db.add(wp)
    await db.flush()

    today = date.today()

    def _log(day, status, owner=None):
        return DailyLog(
            project_id=project.id, workpoint_id=wp.id, date=day,
            created_by=owner or user.id, process="填筑", completion="完成",
            personnel_count=5, machinery_count=1, quantity_done=100, quantity_unit="m³",
            status=status,
        )

    # ① 积压：10 天前、3 天前各一条待复核（旧实现完全看不到这两条）
    db.add(_log(today - timedelta(days=10), DailyLogStatus.pending_review))
    db.add(_log(today - timedelta(days=3), DailyLogStatus.pending_review))
    # ② 今天的待复核（旧实现唯一能数到的）
    db.add(_log(today, DailyLogStatus.pending_review))
    # ③ 今天已提交一条（让今日提交率有分母）
    db.add(_log(today, DailyLogStatus.submitted))
    await db.commit()
    return project


async def _pending_review_counts_whole_backlog():
    engine = _new_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project = await _seed(db)
        kpi = await DashboardService.get_kpi(db, project_id=str(project.id))

        assert kpi["pending_review_count"] == 3, (
            "待复核数必须包含历史积压（3 条），"
            f"实际 {kpi['pending_review_count']} —— 只数今天会让积压永久无人处理"
        )
        assert kpi["today_log_count"] == 2, "今日日报条数应为 2 条"
        # 今天 2 条里 1 条已提交 → 50%
        assert kpi["today_submission_rate"] == 50.0

    await engine.dispose()


async def _submission_rate_is_zero_when_nothing_reported_today():
    """今天一条都没有时，提交率为 0 且 today_log_count 为 0（前端据此不显示 0%）。"""
    engine = _new_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project = Project(name="空项目", code="KPI-EMPTY")
        user = User(username="kpi-empty", password_hash="x", full_name="QA", role=UserRole.project_manager)
        db.add_all([project, user])
        await db.flush()
        wp = Workpoint(project_id=project.id, name="清表", node_type="subdivision",
                       hierarchy_level=2, quantity_unit="m²")
        db.add(wp)
        await db.flush()
        # 只有一条历史待复核，今天没有任何日报
        db.add(DailyLog(
            project_id=project.id, workpoint_id=wp.id, date=date.today() - timedelta(days=5),
            created_by=user.id, process="清表", completion="完成",
            personnel_count=3, machinery_count=1, status=DailyLogStatus.pending_review,
        ))
        await db.commit()

        kpi = await DashboardService.get_kpi(db, project_id=str(project.id))
        assert kpi["today_log_count"] == 0
        assert kpi["today_submission_rate"] == 0.0
        assert kpi["pending_review_count"] == 1, "今天没报，但历史积压仍须计入待复核"

    await engine.dispose()


def test_pending_review_counts_whole_backlog():
    asyncio.run(_pending_review_counts_whole_backlog())


def test_submission_rate_zero_when_nothing_reported_today():
    asyncio.run(_submission_rate_is_zero_when_nothing_reported_today())
