"""报表导出路由 — /export PDF/Excel/ZIP（越权校验，F-03 IDOR 防护）"""
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
import io
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.core.exceptions import NotFoundException
from app.core.permissions import assert_project_access
from app.models.user import User
from app.models.daily_log import DailyLog
from app.models.report import WeeklyReport, MonthlyReport
from app.services.export_service import ExportService

router = APIRouter()


async def _check_daily_log_access(log_id: str, user: User, db: AsyncSession) -> None:
    """加载日报并校验项目归属，越权返回 403（F-03）"""
    res = await db.execute(select(DailyLog).where(DailyLog.id == log_id))
    log = res.scalar_one_or_none()
    if not log:
        raise NotFoundException("日报不存在")
    await assert_project_access(user, str(log.project_id) if log.project_id else None, db)


async def _check_report_access(report_id: str, model, user: User, db: AsyncSession) -> None:
    """加载报表并校验项目归属，越权返回 403（F-03）"""
    res = await db.execute(select(model).where(model.id == report_id))
    report = res.scalar_one_or_none()
    if not report:
        raise NotFoundException("报表不存在")
    await assert_project_access(user, str(report.project_id) if report.project_id else None, db)


@router.get("/daily-log/{log_id}")
async def export_daily_log(
    log_id: str,
    format: str = Query("excel", pattern="^(excel|pdf)$"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """导出日报"""
    await _check_daily_log_access(log_id, user, db)
    if format == "pdf":
        content = await ExportService.export_daily_log_pdf(log_id, db)
        return StreamingResponse(
            io.BytesIO(content),
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=daily_log_{log_id}.pdf"},
        )
    else:
        content = await ExportService.export_daily_log_excel(log_id, db)
        return StreamingResponse(
            io.BytesIO(content),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename=daily_log_{log_id}.xlsx"},
        )


@router.get("/weekly/{report_id}")
async def export_weekly_report(
    report_id: str,
    format: str = Query("excel", pattern="^(excel|pdf)$"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """导出周报（Excel/PDF）"""
    await _check_report_access(report_id, WeeklyReport, user, db)
    if format == "pdf":
        content = await ExportService.export_weekly_report_pdf(report_id, db)
        return StreamingResponse(
            io.BytesIO(content),
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=weekly_report_{report_id}.pdf"},
        )
    content = await ExportService.export_weekly_report_excel(report_id, db)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=weekly_report_{report_id}.xlsx"},
    )


@router.get("/monthly/{report_id}")
async def export_monthly_report(
    report_id: str,
    format: str = Query("excel", pattern="^(excel|pdf)$"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """导出月报（Excel/PDF）"""
    await _check_report_access(report_id, MonthlyReport, user, db)
    if format == "pdf":
        content = await ExportService.export_monthly_report_pdf(report_id, db)
        return StreamingResponse(
            io.BytesIO(content),
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=monthly_report_{report_id}.pdf"},
        )
    content = await ExportService.export_monthly_report_excel(report_id, db)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=monthly_report_{report_id}.xlsx"},
    )


@router.get("/daily-log/{log_id}/images")
async def export_image_package(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """导出关联影像包 ZIP"""
    await _check_daily_log_access(log_id, user, db)
    content = await ExportService.export_image_package(log_id, db)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename=images_{log_id}.zip"},
    )


@router.get("/evidence-package")
async def export_evidence_package(
    project_id: str,
    workpoint_id: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """导出按项目/工点/时间筛选的日报、问题及影像证据包。"""
    from datetime import date
    await assert_project_access(user, project_id, db)
    try:
        start = date.fromisoformat(date_from) if date_from else None
        end = date.fromisoformat(date_to) if date_to else None
    except ValueError:
        raise NotFoundException("日期格式应为 YYYY-MM-DD")
    content = await ExportService.export_evidence_package(project_id, db, workpoint_id, start, end)
    return StreamingResponse(io.BytesIO(content), media_type="application/zip", headers={"Content-Disposition": "attachment; filename=evidence_package.zip"})
