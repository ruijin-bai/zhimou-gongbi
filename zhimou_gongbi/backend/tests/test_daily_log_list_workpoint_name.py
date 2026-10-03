"""日报列表必须带「分项名」——防止再次静默退化成 None。

## 为什么单独立一条测试

日报列表此前只返回 `construction_part` / `process` 两段自由文本。草稿阶段这两项还是空的，
于是工作台与列表页会显示一串「未填写内容」，用户认不出这是哪条日报（哪个分项）。

补上 `workpoint_name` 时踩了两个坑，两者都**不会抛异常、只会让字段变成 None**：
1. 忘记把分项名传进 `_log_to_dict`（改漏一处调用）；
2. UUID 写法不一致 —— SQLite 落库是 32 位无连字符，ORM 取出带连字符，
   直接 `str()` 比较永远不匹配（本项目已踩过两次）。

静默失败最难发现：接口 200、字段存在、值却是 None。所以必须断言**值本身**。
"""
import asyncio
from datetime import date

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.services.daily_log_service import DailyLogService


async def _list_carries_workpoint_name():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project = Project(name="分项名", code="WPNAME-QA")
        user = User(username="wpname-qa", password_hash="x", full_name="QA", role=UserRole.technician)
        db.add_all([project, user])
        await db.flush()
        wp = Workpoint(project_id=project.id, name="6a Bridge at CH8+760 (6x20=120m)",
                       node_type="subdivision", hierarchy_level=2, quantity_unit="片")
        db.add(wp)
        await db.flush()

        # 草稿：construction_part / process 全空 —— 正是"认不出是哪条"的场景
        db.add(DailyLog(
            project_id=project.id, workpoint_id=wp.id, date=date.today(),
            created_by=user.id, status=DailyLogStatus.draft,
        ))
        await db.commit()

        result = await DailyLogService.list_daily_logs(
            db, page=1, page_size=10, project_id=str(project.id),
        )
        assert result["items"], "应至少返回一条日报"
        item = result["items"][0]
        assert "workpoint_name" in item, "列表项必须带 workpoint_name 字段"
        assert item["workpoint_name"] == "6a Bridge at CH8+760 (6x20=120m)", (
            "分项名必须真实取到，不能是 None —— "
            "None 意味着 UUID 写法没归一化或漏传了参数（接口仍返回 200，属静默失败）"
        )

    await engine.dispose()


def test_daily_log_list_carries_workpoint_name():
    asyncio.run(_list_carries_workpoint_name())
