"""日报列表排序与卡点标记测试（同意清单第 11 项）

## 为什么锁这些行为

复核人打开列表时，真正需要处理的（证据不全、过不了门禁的）不该散落在几十条
已完备记录里。`sort=attention` 让卡点排到最前，并且**列表直接返回缺什么**
（`missing`），不必点进去才发现。

两条口径必须与门禁保持一致 —— 如果"卡点排序"用的判定和 `get_readiness`
不是同一份实现，就会出现"列表里显示完备、点进去说不能审核"的矛盾。
本测试同时验证两者同源。
"""
import asyncio
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.image import SiteImage
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.services.daily_log_service import DailyLogService
from app.core.time_utils import utcnow_naive


def _new_engine():
    return create_async_engine("sqlite+aiosqlite:///:memory:")


async def _seed(db):
    """造三条日报，分别代表：无影像 / 缺工程量 / 完全完备"""
    project = Project(name="排序", code="SORT-QA")
    user = User(username="sort-qa", password_hash="x", full_name="QA", role=UserRole.project_manager)
    db.add_all([project, user])
    await db.flush()
    wp = Workpoint(project_id=project.id, name="路基填筑", node_type="subdivision",
                   hierarchy_level=2, quantity_unit="m³")
    db.add(wp)
    await db.flush()

    today = date.today()

    # ① 无影像（门禁第一条就过不了）——日期最新，按日期排序会排最前
    no_image = DailyLog(
        project_id=project.id, workpoint_id=wp.id, date=today,
        created_by=user.id, process="填筑", completion="完成", personnel_count=5,
        machinery_count=1, quantity_done=100, quantity_unit="m³",
        status=DailyLogStatus.pending_review,
    )
    # ② 缺工程量（统计口径不可用）——日期居中
    missing_qty = DailyLog(
        project_id=project.id, workpoint_id=wp.id, date=today - timedelta(days=1),
        created_by=user.id, process="填筑", completion="完成", personnel_count=5,
        machinery_count=1, status=DailyLogStatus.pending_review,
    )
    # ③ 完全完备——日期最旧
    complete = DailyLog(
        project_id=project.id, workpoint_id=wp.id, date=today - timedelta(days=2),
        created_by=user.id, process="填筑", completion="完成", personnel_count=5,
        machinery_count=1, quantity_done=100, quantity_unit="m³",
        status=DailyLogStatus.pending_review,
    )
    db.add_all([no_image, missing_qty, complete])
    await db.flush()

    # 给 ②③ 各绑一张当天影像（① 故意不绑）
    for log in (missing_qty, complete):
        image = SiteImage(
            project_id=project.id, workpoint_id=wp.id, file_path=f"{log.id}.jpg",
            original_filename="a.jpg", uploaded_by=user.id,
            capture_time=utcnow_naive(),
        )
        db.add(image)
        await db.flush()
        db.add(DailyLogImage(daily_log_id=log.id, image_id=image.id))
    await db.flush()
    return project, user, no_image, missing_qty, complete


def test_attention_sort_puts_blockers_first():
    asyncio.run(_attention_sort_puts_blockers_first())


async def _attention_sort_puts_blockers_first():
    engine = _new_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project, _user, no_image, missing_qty, complete = await _seed(db)

        result = await DailyLogService.list_daily_logs(
            db, page=1, page_size=10, project_id=str(project.id),
            status=DailyLogStatus.pending_review, sort="attention",
        )
        items = result["items"]
        assert len(items) == 3
        ids = [item["id"] for item in items]

        # 无影像的必须排第一（缺影像直接过不了复核门禁）
        assert ids[0] == str(no_image.id), "缺影像的日报应排最前"
        # 完备的必须排最后
        assert ids[-1] == str(complete.id), "证据完备的日报应排最后"
        assert ids[1] == str(missing_qty.id)

    await engine.dispose()


def test_attention_sort_exposes_missing_reasons():
    asyncio.run(_attention_sort_exposes_missing_reasons())


async def _attention_sort_exposes_missing_reasons():
    engine = _new_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project, _user, no_image, missing_qty, complete = await _seed(db)
        result = await DailyLogService.list_daily_logs(
            db, page=1, page_size=10, project_id=str(project.id), sort="attention",
        )
        by_id = {item["id"]: item for item in result["items"]}

        assert by_id[str(no_image.id)]["ready"] is False
        assert "至少 1 张现场影像" in by_id[str(no_image.id)]["missing"]
        assert "完成工程量或完成度" in by_id[str(missing_qty.id)]["missing"]
        assert by_id[str(complete.id)]["ready"] is True
        assert by_id[str(complete.id)]["missing"] == []

    await engine.dispose()


def test_date_sort_still_orders_by_date_desc():
    asyncio.run(_date_sort_still_orders_by_date_desc())


async def _date_sort_still_orders_by_date_desc():
    """默认排序不能被改动：绝大多数场景仍是"看最新"。"""
    engine = _new_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        project, _user, no_image, _missing_qty, _complete = await _seed(db)
        result = await DailyLogService.list_daily_logs(
            db, page=1, page_size=10, project_id=str(project.id), sort="date",
        )
        dates = [item["date"] for item in result["items"]]
        assert dates == sorted(dates, reverse=True), "默认应按日期倒序"

    await engine.dispose()


def test_list_missing_matches_gate_readiness():
    """列表的卡点清单必须与门禁（能不能审核）同源 —— 否则会出现
    「列表显示完备、点进去却提示证据不完整」的矛盾。"""
    asyncio.run(_list_missing_matches_gate_readiness())


async def _list_missing_matches_gate_readiness():
    engine = _new_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project, _user, no_image, missing_qty, complete = await _seed(db)
        result = await DailyLogService.list_daily_logs(
            db, page=1, page_size=10, project_id=str(project.id), sort="attention",
        )
        for item in result["items"]:
            readiness = await DailyLogService.get_readiness(item["id"], db)
            assert sorted(item["missing"]) == sorted(readiness["missing"]), (
                f"列表与门禁的卡点清单不一致：{item['missing']} vs {readiness['missing']}"
            )
            assert item["ready"] == readiness["ready"]

    await engine.dispose()


def test_page_filter_does_not_affect_total():
    asyncio.run(_page_filter_does_not_affect_total())


async def _page_filter_does_not_affect_total():
    engine = _new_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project, _user, *_ = await _seed(db)
        result = await DailyLogService.list_daily_logs(
            db, page=1, page_size=2, project_id=str(project.id), sort="attention",
        )
        assert len(result["items"]) == 2, "分页应生效"
        assert result["total"] == 3, "total 应反映全集而不是当前页"

    await engine.dispose()
