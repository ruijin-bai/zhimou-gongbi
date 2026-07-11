from uuid import UUID
"""工点管理路由 — /workpoints CRUD + /parts（注入项目过滤 + 越权校验）"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.dependencies import get_db, get_current_user
from app.core.permissions import effective_project_id, assert_project_access
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint, WorkpointStatus
from app.core.exceptions import NotFoundException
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
    """工点列表（注入后端强制 project 过滤）"""
    eff = effective_project_id(user, project_id)
    result = await WorkpointService.list_workpoints(db, status, str(eff) if eff else None)
    return ApiResponse.success(data=result)


@router.post("")
async def create_workpoint(
    data: WorkpointCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """创建工点（非 admin 强制归属到自身项目）"""
    if user.role != UserRole.admin and user.project_id is not None:
        data.project_id = str(user.project_id)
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
    wp = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
    if not wp:
        raise NotFoundException("工点不存在")
    assert_project_access(user, str(wp.project_id) if wp.project_id else None)
    result = await WorkpointService.update_workpoint(workpoint_id, data, db)
    return ApiResponse.success(data=result, message="工点更新成功")


@router.delete("/{workpoint_id}")
async def delete_workpoint(
    workpoint_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """删除工点"""
    wp = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
    if not wp:
        raise NotFoundException("工点不存在")
    assert_project_access(user, str(wp.project_id) if wp.project_id else None)
    await WorkpointService.delete_workpoint(workpoint_id, db)
    return ApiResponse.success(message="工点删除成功")


@router.get("/{workpoint_id}/parts")
async def get_parts(
    workpoint_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """施工部位树（校验工点归属）"""
    wp = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
    if not wp:
        raise NotFoundException("工点不存在")
    assert_project_access(user, str(wp.project_id) if wp.project_id else None)
    result = await WorkpointService.get_part_tree(workpoint_id, db)
    return ApiResponse.success(data=result)


@router.post("/{workpoint_id}/parts")
async def create_part(
    workpoint_id: str,
    data: ConstructionPartCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """添加施工部位（校验工点归属）"""
    wp = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
    if not wp:
        raise NotFoundException("工点不存在")
    assert_project_access(user, str(wp.project_id) if wp.project_id else None)
    result = await WorkpointService.create_part(workpoint_id, data, db)
    return ApiResponse.success(data=result, message="施工部位添加成功")
