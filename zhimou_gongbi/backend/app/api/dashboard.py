from uuid import UUID
"""管理看板路由 — /dashboard kpi/heatmap/trend/input/issues/workpoint-summary（注入项目过滤）"""
from typing import Optional
from datetime import date, datetime, time

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.core.permission_codes import Permissions
from app.core.permissions import effective_project_id, require_permission
from app.models.user import User
from app.schemas.common import ApiResponse
from app.services.dashboard_service import DashboardService

router = APIRouter(dependencies=[Depends(require_permission(Permissions.DASHBOARD_VIEW))])


@router.get("/kpi")
async def get_kpi(
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """KPI 汇总（注入后端强制 project 过滤）"""
    eff = await effective_project_id(user, project_id, db)
    result = await DashboardService.get_kpi(db, project_id=str(eff) if eff else None)
    return ApiResponse.success(data=result)


@router.get("/submission-heatmap")
async def get_submission_heatmap(
    days: int = Query(7, ge=1, le=30),
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """提交状态热力图"""
    eff = await effective_project_id(user, project_id, db)
    result = await DashboardService.get_submission_heatmap(db, days, project_id=str(eff) if eff else None)
    return ApiResponse.success(data=result)


@router.get("/progress-trend")
async def get_progress_trend(
    days: int = Query(14, ge=1, le=90),
    project_id: Optional[UUID] = None,
    as_of: Optional[date] = None,
    fact_cutoff: Optional[date] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """施工进度趋势"""
    eff = await effective_project_id(user, project_id, db)
    result = await DashboardService.get_progress_trend(db, days, project_id=str(eff) if eff else None,
        as_of=as_of, fact_cutoff=datetime.combine(fact_cutoff, time.max) if fact_cutoff else None)
    return ApiResponse.success(data=result)


@router.get("/input-summary")
async def get_input_summary(
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """人员机械投入汇总"""
    eff = await effective_project_id(user, project_id, db)
    result = await DashboardService.get_input_summary(db, project_id=str(eff) if eff else None)
    return ApiResponse.success(data=result)


@router.get("/issues-distribution")
async def get_issues_distribution(
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """现场问题分布"""
    eff = await effective_project_id(user, project_id, db)
    result = await DashboardService.get_issues_distribution(db, project_id=str(eff) if eff else None)
    return ApiResponse.success(data=result)


@router.get("/workpoint-summary")
async def get_workpoint_summary(
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """分项日报汇总"""
    eff = await effective_project_id(user, project_id, db)
    result = await DashboardService.get_workpoint_summary(db, project_id=str(eff) if eff else None)
    return ApiResponse.success(data=result)


@router.get("/multi-project-summary")
async def get_multi_project_summary(
    as_of: Optional[date] = None,
    fact_cutoff: Optional[date] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """跨项目对比（admin 全项目 / 非 admin 仅授权项目）"""
    result = await DashboardService.get_multi_project_summary(db, user, as_of=as_of,
        fact_cutoff=datetime.combine(fact_cutoff, time.max) if fact_cutoff else None)
    return ApiResponse.success(data=result)


@router.get("/pilot-metrics")
async def get_pilot_metrics(
    days: int = Query(30, ge=1, le=365),
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """试点量化指标（编制耗时 + AI 草稿修改比，兑现初选表预期效果指标）"""
    eff = await effective_project_id(user, project_id, db)
    result = await DashboardService.get_pilot_metrics(db, project_id=str(eff) if eff else None, days=days)
    return ApiResponse.success(data=result)
