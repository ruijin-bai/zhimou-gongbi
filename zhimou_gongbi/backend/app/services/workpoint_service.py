"""WorkpointService — 工点/部位 CRUD"""
import logging
from typing import List, Optional

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundException, ValidationException
from app.models.workpoint import Workpoint, ConstructionPart, WorkpointStatus
from app.schemas.workpoint import WorkpointCreate, WorkpointUpdate, ConstructionPartCreate

logger = logging.getLogger(__name__)


class WorkpointService:
    """工点服务"""

    @staticmethod
    async def list_workpoints(db: AsyncSession, status: Optional[WorkpointStatus] = None, project_id: Optional[str] = None) -> List[dict]:
        """工点列表"""
        query = select(Workpoint).order_by(Workpoint.created_at.desc())
        if status:
            query = query.where(Workpoint.status == status)
        if project_id:
            query = query.where(Workpoint.project_id == project_id)
        result = await db.execute(query)
        workpoints = result.scalars().all()
        return [_workpoint_to_dict(w) for w in workpoints]

    @staticmethod
    async def create_workpoint(data: WorkpointCreate, db: AsyncSession) -> dict:
        """创建工点"""
        workpoint = Workpoint(
            project_id=data.project_id,
            name=data.name,
            location=data.location,
            manager=data.manager,
            status=data.status,
            description=data.description,
        )
        db.add(workpoint)
        await db.flush()
        logger.info("创建工点: %s", workpoint.name)
        return _workpoint_to_dict(workpoint)

    @staticmethod
    async def update_workpoint(workpoint_id: str, data: WorkpointUpdate, db: AsyncSession) -> dict:
        """更新工点"""
        result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        workpoint = result.scalar_one_or_none()
        if not workpoint:
            raise NotFoundException("工点不存在")

        for field in ["project_id", "name", "location", "manager", "status", "description"]:
            value = getattr(data, field, None)
            if value is not None:
                setattr(workpoint, field, value)

        await db.flush()
        return _workpoint_to_dict(workpoint)

    @staticmethod
    async def delete_workpoint(workpoint_id: str, db: AsyncSession) -> None:
        """删除工点"""
        result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        workpoint = result.scalar_one_or_none()
        if not workpoint:
            raise NotFoundException("工点不存在")
        await db.delete(workpoint)
        await db.flush()

    @staticmethod
    async def get_parts(workpoint_id: str, db: AsyncSession) -> List[dict]:
        """获取施工部位列表"""
        result = await db.execute(
            select(ConstructionPart)
            .where(ConstructionPart.workpoint_id == workpoint_id)
            .order_by(ConstructionPart.level, ConstructionPart.created_at)
        )
        parts = result.scalars().all()
        return [_part_to_dict(p) for p in parts]

    @staticmethod
    async def get_part_tree(workpoint_id: str, db: AsyncSession) -> List[dict]:
        """获取施工部位树"""
        parts = await WorkpointService.get_parts(workpoint_id, db)
        return _build_tree(parts)

    @staticmethod
    async def create_part(workpoint_id: str, data: ConstructionPartCreate, db: AsyncSession) -> dict:
        """添加施工部位"""
        # 检查工点是否存在
        wp_result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        if not wp_result.scalar_one_or_none():
            raise NotFoundException("工点不存在")

        part = ConstructionPart(
            workpoint_id=workpoint_id,
            name=data.name,
            parent_id=data.parent_id,
            level=data.level,
        )
        db.add(part)
        await db.flush()
        return _part_to_dict(part)


def _workpoint_to_dict(w: Workpoint) -> dict:
    return {
        "id": str(w.id),
        "project_id": str(w.project_id) if w.project_id else None,
        "name": w.name,
        "location": w.location,
        "manager": w.manager,
        "status": w.status.value if w.status else "active",
        "description": w.description,
        "created_at": w.created_at.isoformat() if w.created_at else None,
        "updated_at": w.updated_at.isoformat() if w.updated_at else None,
    }


def _part_to_dict(p: ConstructionPart) -> dict:
    return {
        "id": str(p.id),
        "workpoint_id": str(p.workpoint_id),
        "name": p.name,
        "parent_id": str(p.parent_id) if p.parent_id else None,
        "level": p.level,
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }


def _build_tree(parts: List[dict]) -> List[dict]:
    """构建部位树"""
    part_map = {p["id"]: {**p, "children": []} for p in parts}
    tree = []
    for p in parts:
        if p["parent_id"] and p["parent_id"] in part_map:
            part_map[p["parent_id"]]["children"].append(part_map[p["id"]])
        else:
            tree.append(part_map[p["id"]])
    return tree
