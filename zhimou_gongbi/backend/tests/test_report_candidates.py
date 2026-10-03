"""今日待填分项候选的推导逻辑测试

`GET /daily-logs/report-candidates` 的意图是把「选分项」从**检索题**变成**确认题**：
现场技术员不该每天在 548 个末级分项里做分类学定位。

候选 = 昨日填过 ∪ 最近计划周涉及 ∪ 本人近期高频，
并标注今日是否已填、给出建议日量（计划剩余 ÷ 剩余天数）。

本测试锁定这些口径，避免以后"优化排序"时把业务含义改掉：
  1. 三个来源都能进候选且标对来源；
  2. 今日已填的排在后面且标 filled_today（不能让人误以为要重填）；
  3. 建议日量 = 计划剩余 ÷ 剩余天数；**单位不一致时不给**（绝不硬凑）；
  4. 计划缺周时如实回退到"最近一个不晚于目标日期的计划周"，并给出说明；
  5. 只出本项目的数据。
"""
import asyncio
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.production_plan import WeeklyPlanTask
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.services.report_candidate_service import ReportCandidateService

TARGET = date(2026, 9, 17)          # 周四 → 本周剩余天数 = 7 - (4-1) = 4
THIS_WEEK = date(2026, 9, 14)       # 该周周一
LAST_WEEK = date(2026, 9, 7)


def _mk_workpoint(project, name, unit="m²", price=10.0, code=None):
    return Workpoint(
        project_id=project.id, name=name, node_type="subdivision", hierarchy_level=2,
        quantity_unit=unit, unit_price=Decimal(str(price)), code=code,
    )


async def _setup(engine):
    Session = async_sessionmaker(engine, expire_on_commit=False)
    db = await Session().__aenter__()
    project = Project(name="候选推导测试", code="CAND-QA")
    other = Project(name="别的项目", code="CAND-QA-OTHER")
    user = User(username="cand-qa", password_hash="x", full_name="QA", role=UserRole.technician)
    stranger = User(username="cand-qa-2", password_hash="x", full_name="QA2", role=UserRole.technician)
    db.add_all([project, other, user, stranger])
    await db.flush()

    # A：本周有计划（可算建议日量）
    a = _mk_workpoint(project, "A 清表", unit="m²", price=12.5)
    # B：昨天填过（施工连续性）
    b = _mk_workpoint(project, "B 架梁", unit="片", price=18500.0)
    # C：今天已填
    c = _mk_workpoint(project, "C 今天已填", unit="m³", price=38.0)
    # D：有计划但单位与工点合同单位不一致 → 不给建议日量
    d = _mk_workpoint(project, "D 单位不一致", unit="m²", price=45.0)
    # E：本人近期填报过 3 次
    e = _mk_workpoint(project, "E 近期常做", unit="m³", price=62.0)
    # F：别的项目（必须不出现）
    f = _mk_workpoint(other, "F 别的项目分项", unit="m³", price=1.0)
    db.add_all([a, b, c, d, e, f])
    await db.flush()

    db.add_all([
        WeeklyPlanTask(project_id=project.id, workpoint_id=a.id, week_start=THIS_WEEK,
                       name="A 周计划", target_quantity=Decimal("700"), quantity_unit="m²",
                       owner_name="土方一队"),
        WeeklyPlanTask(project_id=project.id, workpoint_id=d.id, week_start=THIS_WEEK,
                       name="D 周计划", target_quantity=Decimal("900"), quantity_unit="m³",
                       owner_name="土方二队"),
        # A 本周（09-15，非昨日）已报 100 → 剩余 600，除以剩余 4 天 = 150
        # 放在周五之外的日子，避免同时命中「昨天在做」而改变来源判定
        DailyLog(project_id=project.id, workpoint_id=a.id, date=TARGET - timedelta(days=2),
                 created_by=user.id, quantity_done=Decimal("100"), status=DailyLogStatus.draft),
        # B 昨天填过
        DailyLog(project_id=project.id, workpoint_id=b.id, date=TARGET - timedelta(days=1),
                 created_by=stranger.id, status=DailyLogStatus.submitted),
        # C 今天已填
        DailyLog(project_id=project.id, workpoint_id=c.id, date=TARGET,
                 created_by=user.id, status=DailyLogStatus.pending_review),
        # E 本人近期 3 次
        *[DailyLog(project_id=project.id, workpoint_id=e.id, date=TARGET - timedelta(days=i),
                   created_by=user.id, status=DailyLogStatus.submitted) for i in (2, 3, 4)],
        # 别的项目的日报（隔离验证）
        DailyLog(project_id=other.id, workpoint_id=f.id, date=TARGET - timedelta(days=1),
                 created_by=user.id, status=DailyLogStatus.draft),
    ])
    await db.flush()
    return db, project, other, user


def test_candidate_derivation_and_quantity_hint():
    asyncio.run(_candidate_derivation_and_quantity_hint())


async def _candidate_derivation_and_quantity_hint():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    db, project, other, user = await _setup(engine)

    result = await ReportCandidateService.candidates(
        db, str(project.id), str(user.id), TARGET
    )
    by_name = {c["name"]: c for c in result["candidates"]}

    # 1) 三个来源都能进候选
    assert "A 清表" in by_name, "计划周的分项应进候选"
    assert by_name["A 清表"]["source"] == "week_plan"
    assert "B 架梁" in by_name and by_name["B 架梁"]["source"] == "yesterday"
    assert by_name["B 架梁"]["reported_yesterday"] is True
    assert "E 近期常做" in by_name and by_name["E 近期常做"]["source"] == "recent"
    assert by_name["E 近期常做"]["recent_report_count"] == 3

    # 2) 今日已填的标记正确，且排在未填之后
    assert by_name["C 今天已填"]["filled_today"] is True
    names = [c["name"] for c in result["candidates"]]
    assert names[-1] == "C 今天已填", f"已填的应排在最后，实际顺序 {names}"
    assert result["filled_today"] == 1

    # 3) 建议日量 = 剩余量 ÷ 剩余天数（700 - 100）/ 4 = 150
    a = by_name["A 清表"]
    assert float(a["week_done_quantity"]) == 100.0
    assert float(a["week_remaining_quantity"]) == 600.0
    assert float(a["suggested_daily_quantity"]) == 150.0

    # 4) 单位不一致（计划 m³ vs 工点 m²）→ 不给建议日量，也不给剩余量
    d = by_name["D 单位不一致"]
    assert d.get("suggested_daily_quantity") is None
    assert d.get("week_remaining_quantity") is None
    assert float(d["planned_quantity"]) == 900.0, "计划量本身仍应展示"

    # 5) 隔离：别的项目的分项不得出现
    assert "F 别的项目分项" not in by_name

    # 6) 本周有计划 → 不应有回退提示
    assert result["plan_week"] == THIS_WEEK.isoformat()
    assert result["plan_week_note"] == ""

    await db.close()
    await engine.dispose()


def test_plan_week_falls_back_with_note():
    asyncio.run(_plan_week_falls_back_with_note())


async def _plan_week_falls_back_with_note():
    """目标周没排计划时，回退到最近计划周并如实说明 —— 不让功能整体失效。"""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project = Project(name="回退测试", code="CAND-QA-FB")
        user = User(username="fb", password_hash="x", full_name="FB", role=UserRole.technician)
        db.add_all([project, user])
        await db.flush()
        wp = _mk_workpoint(project, "老计划分项", unit="m³", price=30.0)
        db.add(wp)
        await db.flush()
        db.add(WeeklyPlanTask(
            project_id=project.id, workpoint_id=wp.id, week_start=LAST_WEEK,
            name="上周计划", target_quantity=Decimal("1400"), quantity_unit="m³",
            owner_name="土方一队",
        ))
        await db.flush()

        result = await ReportCandidateService.candidates(db, str(project.id), str(user.id), TARGET)

        assert result["plan_week"] == LAST_WEEK.isoformat()
        assert result["plan_week_note"], "回退到非本周计划时应给出说明"
        assert LAST_WEEK.isoformat() in result["plan_week_note"]
        item = result["candidates"][0]
        assert item["source"] == "week_plan"
        # 上周计划 1400，本周未报 → 剩余 1400 / 剩余 4 天 = 350
        assert float(item["suggested_daily_quantity"]) == 350.0

    await engine.dispose()
