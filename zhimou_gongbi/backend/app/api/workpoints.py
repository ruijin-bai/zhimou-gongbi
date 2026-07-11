from uuid import UUID
"""工点管理路由 — /workpoints CRUD + /parts"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.models.user import User
from app.models.workpoint import WorkpointStatus
from app.schemas.common import ApiResponse
from app.schemas.workpoint import WorkpointCreate, WorkpointUpdate, ConstructionPartCreate
from app.services.workpoint_service import WorkpointService

router = APIRouter()


@router.get("")
async def list_workpoints(
    status: Optional[WorkpointStatus] = None,
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """工点列表"""
    result = await WorkpointService.list_workpoints(db, status, project_id)
    return ApiResponse.success(data=result)


@router.post("")
async def create_workpoint(
    data: WorkpointCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """创建工点"""
    result = await WorkpointService.create_workpoint(data, db)
    return ApiResponse.success(data=result, message="工点创建成功")


@router.patch("/{workpoint_id}")
async def update_workpoint(
    workpoint_id: str,
    data: WorkpointUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """更新工点"""
    result = await WorkpointService.update_workpoint(workpoint_id, data, db)
    return ApiResponse.success(data=result, message="工点更新成功")


@router.delete("/{workpoint_id}")
async def delete_workpoint(
    workpoint_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """删除工点"""
    await WorkpointService.delete_workpoint(workpoint_id, db)
    return ApiResponse.success(message="工点删除成功")


@router.get("/{workpoint_id}/parts")
async def get_parts(
    workpoint_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """施工部位树"""
    result = await WorkpointService.get_part_tree(workpoint_id, db)
    return ApiResponse.success(data=result)


@router.post("/{workpoint_id}/parts")
async def create_part(
    workpoint_id: str,
    data: ConstructionPartCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """添加施工部位"""
    result = await WorkpointService.create_part(workpoint_id, data, db)
    return ApiResponse.success(data=result, message="施工部位添加成功")
