"""生产驾驶舱 API：计划—日报实际—产值—影像证据。"""
from datetime import date, timedelta
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenException
from app.core.permissions import assert_project_access, effective_project_id, require_permission
from app.dependencies import get_db
from app.models.user import User, UserRole
from app.schemas.common import ApiResponse
from app.core.permission_codes import Permissions
from app.schemas.production_cockpit import (
    WeeklyPlanTaskCreate, WeeklyPlanTaskUpdate, WeeklyPlanCopyRequest,
)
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


@router.get("/weekly-value")
async def get_weekly_value(
    project_id: Optional[UUID] = None,
    week_start: Optional[date] = Query(None, description="周一日期，默认本周"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("production_cockpit:view")),
):
    """周产值对账单：本周量×单价、累计 vs 合同、按章节（BILL）汇总。

    把系统从「记录工具」推向「每周替项目经理核算产值」的关键端点。
    口径与驾驶舱/数据资产一致（只认已审核日报）；本周产值直接汇总日报里
    已按 工程量×单价 算好的 daily_output_value，不再重乘一遍 —— 避免两套账。
    """
    project = await _requested_project(user, project_id, db)
    if user.role != UserRole.admin and project is None:
        return ApiResponse.success(data={"week_start": None, "items": [], "chapters": [], "totals": {}})
    from app.services.weekly_value_service import weekly_value_summary
    ws = week_start or (date.today() - timedelta(days=date.today().weekday()))
    result = await weekly_value_summary(db, project, ws)
    return ApiResponse.success(data=result)


@router.post("/plans/copy-from-week")
async def copy_plans_from_week(
    data: WeeklyPlanCopyRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.COCKPIT_MANAGE)),
):
    """复制某周计划到目标周（可整体调量系数），替代每周重录。"""
    await assert_project_access(user, data.project_id, db)
    result = await ProductionCockpitService.copy_week_plans(data, str(user.id), db)
    msg = f"已复制 {result['created']} 条" + (f"，覆盖 {result['updated']} 条" if result["updated"] else "")
    if result["skipped"]:
        msg += f"，跳过 {result['skipped']} 条（目标周已有计划）"
    return ApiResponse.success(data=result, message=msg)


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
