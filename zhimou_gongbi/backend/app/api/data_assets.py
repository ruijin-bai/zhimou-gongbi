"""数据资产台账与分析接口。"""
from datetime import date, datetime, time
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permission_codes import Permissions
from app.core.permissions import effective_project_id, require_permission
from app.dependencies import get_current_user, get_db
from app.models.user import User
from app.schemas.common import ApiResponse
from app.services.data_asset_service import DataAssetService

router = APIRouter(dependencies=[Depends(require_permission(Permissions.DATA_ASSETS_VIEW))])


@router.get("/overview")
async def get_data_asset_overview(
    project_id: Optional[UUID] = None,
    workpoint_id: Optional[str] = None,
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    fact_cutoff: Optional[date] = Query(None),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """已审核日报的字段化台账、指标汇总和可追溯记录。"""
    effective_id = await effective_project_id(user, project_id, db)
    data = await DataAssetService.overview(
        db, project_id=str(effective_id) if effective_id else None, workpoint_id=workpoint_id,
        date_from=date_from, date_to=date_to,
        fact_cutoff=datetime.combine(fact_cutoff, time.max) if fact_cutoff else None,
    )
    return ApiResponse.success(data=data)
