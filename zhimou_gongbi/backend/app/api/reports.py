from uuid import UUID
"""周报月报路由 — /reports weekly/monthly（注入项目过滤 + 越权校验）"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.dependencies import get_db, get_current_user
from app.core.permissions import effective_project_id, assert_project_access
from app.models.user import User
from app.models.report import WeeklyReport, MonthlyReport
from app.models.workpoint import Workpoint
from app.core.exceptions import NotFoundException
from app.schemas.common import ApiResponse
from app.schemas.report import WeeklyReportGenerate, WeeklyReportUpdate, MonthlyReportGenerate, MonthlyReportUpdate
from app.services.report_service import ReportService

router = APIRouter()


# ===== 周报 =====

@router.get("/weekly")
async def list_weekly_reports(
    project_id: Optional[UUID] = None,
    workpoint_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """周报列表（注入后端强制 project 过滤）"""
    eff = await effective_project_id(user, project_id, db)
    result = await ReportService.list_weekly_reports(db, workpoint_id, project_id=str(eff) if eff else None)
    return ApiResponse.success(data=result)


@router.post("/weekly/generate")
async def generate_weekly_report(
    data: WeeklyReportGenerate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """生成周报草稿（按分部分项；项目级请用 generate-all 批量生成）"""
    # F-06：校验目标分部分项归属项目，越权返回 403
    if not data.workpoint_id:
        raise NotFoundException("请选择分部分项")
    wp = (await db.execute(select(Workpoint).where(Workpoint.id == data.workpoint_id))).scalar_one_or_none()
    if not wp:
        raise NotFoundException("分部分项不存在")
    await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
    result = await ReportService.generate_weekly_report(data.week_start.isoformat(), data.workpoint_id, db, regenerate=data.regenerate)
    return ApiResponse.success(data=result, message="周报草稿生成成功")


@router.post("/weekly/generate-all")
async def generate_all_weekly_reports(
    week_start: str,
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """一键为项目下全部分部分项生成周报草稿（资料员批量操作）"""
    eff = await effective_project_id(user, project_id, db)
    if not eff:
        return ApiResponse.success(data=[])
    result = await ReportService.generate_all_weekly(week_start, str(eff), db)
    return ApiResponse.success(data=result, message=f"已生成/刷新 {len(result)} 份周报")


@router.get("/weekly/{report_id}")
async def get_weekly_report(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """周报详情（越权 403）"""
    report = await ReportService.get_weekly_report(report_id, db)
    await assert_project_access(user, report.get("project_id"), db)
    return ApiResponse.success(data=report)


@router.patch("/weekly/{report_id}")
async def update_weekly_report(
    report_id: str,
    data: WeeklyReportUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """更新周报"""
    report = await ReportService.get_weekly_report(report_id, db)
    await assert_project_access(user, report.get("project_id"), db)
    result = await ReportService.update_weekly_report(report_id, data, db)
    return ApiResponse.success(data=result, message="周报已保存")


@router.post("/weekly/{report_id}/submit")
async def submit_weekly_report(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """提交周报"""
    # F-06：校验报表归属项目，越权返回 403
    report = await ReportService.get_weekly_report(report_id, db)
    await assert_project_access(user, report.get("project_id"), db)
    result = await ReportService.submit_weekly_report(report_id, db)
    return ApiResponse.success(data=result, message="周报已提交")


# ===== 月报 =====

@router.get("/monthly")
async def list_monthly_reports(
    project_id: Optional[UUID] = None,
    workpoint_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """月报列表（注入后端强制 project 过滤）"""
    eff = await effective_project_id(user, project_id, db)
    result = await ReportService.list_monthly_reports(db, workpoint_id, project_id=str(eff) if eff else None)
    return ApiResponse.success(data=result)


@router.post("/monthly/generate")
async def generate_monthly_report(
    data: MonthlyReportGenerate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """生成月报草稿（按分部分项；项目级请用 generate-all 批量生成）"""
    # F-06：校验目标分部分项归属项目，越权返回 403
    if not data.workpoint_id:
        raise NotFoundException("请选择分部分项")
    wp = (await db.execute(select(Workpoint).where(Workpoint.id == data.workpoint_id))).scalar_one_or_none()
    if not wp:
        raise NotFoundException("分部分项不存在")
    await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
    result = await ReportService.generate_monthly_report(data.month, data.workpoint_id, db, regenerate=data.regenerate)
    return ApiResponse.success(data=result, message="月报草稿生成成功")


@router.post("/monthly/generate-all")
async def generate_all_monthly_reports(
    month: str,
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """一键为项目下全部分部分项生成月报草稿（资料员批量操作）"""
    eff = await effective_project_id(user, project_id, db)
    if not eff:
        return ApiResponse.success(data=[])
    result = await ReportService.generate_all_monthly(month, str(eff), db)
    return ApiResponse.success(data=result, message=f"已生成/刷新 {len(result)} 份月报")


@router.get("/monthly/{report_id}")
async def get_monthly_report(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """月报详情（越权 403）"""
    report = await ReportService.get_monthly_report(report_id, db)
    await assert_project_access(user, report.get("project_id"), db)
    return ApiResponse.success(data=report)


@router.patch("/monthly/{report_id}")
async def update_monthly_report(
    report_id: str,
    data: MonthlyReportUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """更新月报"""
    report = await ReportService.get_monthly_report(report_id, db)
    await assert_project_access(user, report.get("project_id"), db)
    result = await ReportService.update_monthly_report(report_id, data, db)
    return ApiResponse.success(data=result, message="月报已保存")


@router.post("/monthly/{report_id}/submit")
async def submit_monthly_report(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """提交月报"""
    # F-06：校验报表归属项目，越权返回 403
    report = await ReportService.get_monthly_report(report_id, db)
    await assert_project_access(user, report.get("project_id"), db)
    result = await ReportService.submit_monthly_report(report_id, db)
    return ApiResponse.success(data=result, message="月报已提交")
