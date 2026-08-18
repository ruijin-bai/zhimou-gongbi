"""分部分项删除必须显式删除整棵子树，不依赖 SQLite 外键级联。"""
import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base
from app.models.project import Project
from app.models.workpoint import Workpoint
from app.services.workpoint_service import WorkpointService


def test_delete_node_removes_descendants():
    asyncio.run(_delete_node_removes_descendants())


async def _delete_node_removes_descendants():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as db:
        project = Project(name="删除测试", code="DELETE-QA")
        db.add(project)
        await db.flush()
        root = Workpoint(project_id=project.id, name="单位工程")
        db.add(root)
        await db.flush()
        child = Workpoint(project_id=project.id, parent_id=root.id, name="分部工程")
        db.add(child)
        await db.flush()
        leaf = Workpoint(project_id=project.id, parent_id=child.id, name="分项工程")
        db.add(leaf)
        await db.flush()
        assert await WorkpointService.delete_node(str(root.id), db) == 3
        assert (await db.execute(select(Workpoint))).scalars().all() == []
    await engine.dispose()
