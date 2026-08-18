"""生产驾驶舱 API：计划—日报实际—产值—影像证据。"""
from datetime import date
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenException
from app.core.permissions import assert_project_access, effective_project_id, require_permission
from app.dependencies import get_db
from app.models.user import User, UserRole
from app.schemas.common import ApiResponse
from app.schemas.production_cockpit import WeeklyPlanTaskCreate, WeeklyPlanTaskUpdate
from app.services.production_cockpit_service import ProductionCockpitService

router = APIRouter()


async def _requested_project(user: User, requested: Optional[UUID], db: AsyncSession) -> Optional[str]:
    effective = await effective_project_id(user, requested, db)
    if user.role != UserRole.admin and effective is None:
        return None
    return str(effective) if effective else None


@router.get("/summary")
async def get_summary(
    project_id: Optional[UUID] = None,
    workpoint_id: Optional[UUID] = None,
    period_start: Optional[date] = Query(None),
    period_end: Optional[date] = Query(None),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("production_cockpit:view")),
):
    project = await _requested_project(user, project_id, db)
    if user.role != UserRole.admin and project is None:
        return ApiResponse.success(data=ProductionCockpitService._empty_summary(
            period_start or date.today(), period_end or date.today()
        ))
    result = await ProductionCockpitService.summary(
        db, project, period_start, period_end, workpoint_id=str(workpoint_id) if workpoint_id else None,
    )
    return ApiResponse.success(data=result)


@router.get("/plans")
async def list_plans(
    project_id: Optional[UUID] = None,
    week_start: Optional[date] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("production_cockpit:view")),
):
    project = await _requested_project(user, project_id, db)
    if user.role != UserRole.admin and project is None:
        return ApiResponse.success(data=[])
    return ApiResponse.success(data=await ProductionCockpitService.list_plans(db, project, week_start))


@router.post("/plans")
async def create_plan(
    data: WeeklyPlanTaskCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("production_cockpit:manage")),
):
    await assert_project_access(user, data.project_id, db)
    result = await ProductionCockpitService.create_plan(data, str(user.id), db)
    return ApiResponse.success(data=result, message="周计划任务创建成功")


@router.get("/plans/{plan_id}")
async def get_plan(
    plan_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("production_cockpit:view")),
):
    result = await ProductionCockpitService.get_plan(plan_id, db)
    await assert_project_access(user, result["project_id"], db)
    return ApiResponse.success(data=result)


@router.patch("/plans/{plan_id}")
async def update_plan(
    plan_id: str,
    data: WeeklyPlanTaskUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("production_cockpit:manage")),
):
    existing = await ProductionCockpitService.get_plan(plan_id, db)
    await assert_project_access(user, existing["project_id"], db)
    result = await ProductionCockpitService.update_plan(plan_id, data, db)
    return ApiResponse.success(data=result, message="周计划任务已更新")


@router.delete("/plans/{plan_id}")
async def delete_plan(
    plan_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("production_cockpit:manage")),
):
    existing = await ProductionCockpitService.get_plan(plan_id, db)
    await assert_project_access(user, existing["project_id"], db)
    await ProductionCockpitService.delete_plan(plan_id, db)
    return ApiResponse.success(message="周计划任务已删除")
