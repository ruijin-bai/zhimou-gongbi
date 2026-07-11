"""报表导出路由 — /export PDF/Excel/ZIP"""
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
import io
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.models.user import User
from app.services.export_service import ExportService

router = APIRouter()


@router.get("/daily-log/{log_id}")
async def export_daily_log(
    log_id: str,
    format: str = Query("excel", pattern="^(excel|pdf)$"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """导出日报"""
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
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """导出周报"""
    content = await ExportService.export_weekly_report_excel(report_id, db)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=weekly_report_{report_id}.xlsx"},
    )


@router.get("/monthly/{report_id}")
async def export_monthly_report(
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """导出月报"""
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
    content = await ExportService.export_image_package(log_id, db)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename=images_{log_id}.zip"},
    )
