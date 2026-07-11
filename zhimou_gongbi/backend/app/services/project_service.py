"""ProjectService — 项目 CRUD"""
import logging
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundException, ValidationException
from app.models.project import Project, ProjectStatus
from app.schemas.project import ProjectCreate, ProjectUpdate

logger = logging.getLogger(__name__)


class ProjectService:
    """项目服务"""

    @staticmethod
    async def list_projects(db: AsyncSession, status: Optional[ProjectStatus] = None) -> List[dict]:
        """项目列表"""
        query = select(Project).order_by(Project.created_at.desc())
        if status:
            query = query.where(Project.status == status)
        result = await db.execute(query)
        projects = result.scalars().all()
        return [_project_to_dict(p) for p in projects]

    @staticmethod
    async def create_project(data: ProjectCreate, db: AsyncSession) -> dict:
        """创建项目"""
        # 检查编号唯一性
        existing = await db.execute(select(Project).where(Project.code == data.code))
        if existing.scalar_one_or_none():
            raise ValidationException(f"项目编号 {data.code} 已存在")

        project = Project(
            name=data.name,
            code=data.code,
            country=data.country,
            location=data.location,
            manager=data.manager,
            status=data.status,
            description=data.description,
            start_date=data.start_date,
        )
        db.add(project)
        await db.flush()
        logger.info("创建项目: %s (%s)", project.name, project.code)
        return _project_to_dict(project)

    @staticmethod
    async def get_project(project_id: str, db: AsyncSession) -> dict:
        """项目详情"""
        result = await db.execute(select(Project).where(Project.id == project_id))
        project = result.scalar_one_or_none()
        if not project:
            raise NotFoundException("项目不存在")
        return _project_to_dict(project)

    @staticmethod
    async def update_project(project_id: str, data: ProjectUpdate, db: AsyncSession) -> dict:
        """更新项目"""
        result = await db.execute(select(Project).where(Project.id == project_id))
        project = result.scalar_one_or_none()
        if not project:
            raise NotFoundException("项目不存在")

        # 如果修改了编号，检查唯一性
        if data.code and data.code != project.code:
            existing = await db.execute(select(Project).where(Project.code == data.code))
            if existing.scalar_one_or_none():
                raise ValidationException(f"项目编号 {data.code} 已存在")

        for field in ["name", "code", "country", "location", "manager", "status", "description", "start_date"]:
            value = getattr(data, field, None)
            if value is not None:
                setattr(project, field, value)

        await db.flush()
        return _project_to_dict(project)

    @staticmethod
    async def delete_project(project_id: str, db: AsyncSession) -> None:
        """删除项目"""
        result = await db.execute(select(Project).where(Project.id == project_id))
        project = result.scalar_one_or_none()
        if not project:
            raise NotFoundException("项目不存在")
        await db.delete(project)
        await db.flush()


def _project_to_dict(p: Project) -> dict:
    """Project 转 dict"""
    return {
        "id": str(p.id),
        "name": p.name,
        "code": p.code,
        "country": p.country,
        "location": p.location,
        "manager": p.manager,
        "status": p.status.value if p.status else "active",
        "description": p.description,
        "start_date": p.start_date.isoformat() if p.start_date else None,
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }
