"""影像列表 N+1 守卫（阶段 5 批 3，白总 2026-09-21 §五）。

workpoint_name preload（uploader/workpoint selectinload）必须保持固定查询数，
不允许 1+N 逐行懒加载。断言策略：10→120 张（12 倍数据）查询总数增长 ≤ 2 倍
（不锁死脆弱绝对值，只证伪线性增长）。
运行：pytest tests/test_image_list_n1_guard.py（SQLite 隔离库，conftest 指向临时库）。
"""
import uuid

import pytest
from sqlalchemy import event


@pytest.fixture
def n1_env():
    """返回 (get_project_id, add_images)；自动建表。"""
    import asyncio
    from app.database import engine, Base, async_session_factory as SessionLocal
    from app.models.project import Project
    from app.models.user import User, UserRole
    from app.models.workpoint import Workpoint
    from app.models.image import SiteImage
    from app.core.time_utils import utcnow_naive

    async def _setup():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with SessionLocal() as db:
            proj = Project(name="N1守卫项目", code=f"N1-{uuid.uuid4().hex[:6]}")
            tech = User(username=f"n1-tech-{uuid.uuid4().hex[:6]}", password_hash="x",
                        full_name="N1", role=UserRole.technician)
            db.add_all([proj, tech])
            await db.flush()
            wp = Workpoint(project_id=proj.id, name="N1分项", node_type="subdivision",
                           hierarchy_level=2, quantity_unit="m³")
            db.add(wp)
            await db.commit()
            return str(proj.id), str(wp.id), str(tech.id)
    project_id, wp_id, tech_id = asyncio.run(_setup())

    def add_images(n: int):
        async def _add():
            async with SessionLocal() as db:
                for i in range(n):
                    db.add(SiteImage(project_id=uuid.UUID(project_id),
                                     workpoint_id=uuid.UUID(wp_id),
                                     file_path=f"n1/{uuid.uuid4().hex}.jpg",
                                     original_filename=f"n1_{i}.jpg", uploaded_by=uuid.UUID(tech_id),
                                     capture_time=utcnow_naive()))
                await db.commit()
        asyncio.run(_add())

    return {"get_project_id": lambda: project_id, "add_images": add_images}


def _list_query_count(project_id: str) -> int:
    """走应用 service.list_images 跑一次列表，返回 SQL 查询总数。"""
    import asyncio
    from app.database import engine, async_session_factory as SessionLocal
    from app.services.image_service import ImageService

    counter = {"n": 0}

    def _before(conn, cursor, statement, parameters, context, executemany):
        counter["n"] += 1

    event.listen(engine.sync_engine, "before_cursor_execute", _before)

    async def _run():
        async with SessionLocal() as db:
            await ImageService().list_images(db=db, page=1, page_size=100, project_id=project_id)

    try:
        asyncio.run(_run())
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", _before)
    return counter["n"]


def test_image_list_no_n1_growth(n1_env):
    """12 倍数据量：查询总数不得翻倍（preload 固定，无 1+N）。"""
    add_images = n1_env["add_images"]
    project_id = n1_env["get_project_id"]()

    add_images(10)
    n_small = _list_query_count(project_id)

    add_images(110)
    n_large = _list_query_count(project_id)

    assert n_large <= n_small * 2 + 2, (
        f"疑似 N+1：10 张时 {n_small} 次查询，120 张时 {n_large} 次查询"
    )
    print(f"\n[N1 守卫] 10 张={n_small} 查询，120 张={n_large} 查询")
