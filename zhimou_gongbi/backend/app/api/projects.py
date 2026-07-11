"""项目管理路由 — /projects CRUD"""
from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.models.user import User
from app.models.project import ProjectStatus
from app.schemas.common import ApiResponse
from app.schemas.project import ProjectCreate, ProjectUpdate
from app.services.project_service import ProjectService

router = APIRouter()


@router.get("")
async def list_projects(
    status: Optional[ProjectStatus] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """项目列表"""
    result = await ProjectService.list_projects(db, status)
    return ApiResponse.success(data=result)


@router.post("")
async def create_project(
    data: ProjectCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """创建项目"""
    result = await ProjectService.create_project(data, db)
    return ApiResponse.success(data=result, message="项目创建成功")


@router.get("/{project_id}")
async def get_project(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """项目详情"""
    result = await ProjectService.get_project(project_id, db)
    return ApiResponse.success(data=result)


@router.put("/{project_id}")
async def update_project(
    project_id: str,
    data: ProjectUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """更新项目"""
    result = await ProjectService.update_project(project_id, data, db)
    return ApiResponse.success(data=result, message="项目更新成功")


@router.delete("/{project_id}")
async def delete_project(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """删除项目"""
    await ProjectService.delete_project(project_id, db)
    return ApiResponse.success(message="项目删除成功")
