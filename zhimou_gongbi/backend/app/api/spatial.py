"""Authenticated spatial data for one explicitly selected project."""
from uuid import UUID
from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import NotFoundException
from app.core.ids import normalize_uuid
from app.core.permission_codes import Permissions
from app.core.permissions import assert_project_access, require_permission
from app.dependencies import get_db
from app.models.project import Project
from app.models.user import User
from app.schemas.spatial import SpatialBindingCreate, SpatialBindingRevoke
from app.schemas.common import ApiResponse
from app.services.spatial_catalog_service import (
    SpatialCatalogUnavailable, UNAVAILABLE_MESSAGE, get_catalog_for_project,
)


router = APIRouter()
_PRIVATE_HEADERS = {"Cache-Control": "private, no-store"}


@router.get("/route", response_model=ApiResponse[dict])
async def read_project_route(
    response: Response,
    project_id: UUID = Query(...),
    user: User = Depends(require_permission(Permissions.COCKPIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    canonical_id = normalize_uuid(project_id)
    await assert_project_access(user, canonical_id, db)
    project = (await db.execute(select(Project).where(
        Project.id == project_id, Project.is_active.is_(True),
    ))).scalar_one_or_none()
    if project is None:
        raise NotFoundException("项目不存在或已停用")
    try:
        catalog = await run_in_threadpool(get_catalog_for_project, project)
    except SpatialCatalogUnavailable:
        return JSONResponse(status_code=503, headers=_PRIVATE_HEADERS,
                            content=ApiResponse.error(UNAVAILABLE_MESSAGE, code=503).model_dump())
    response.headers.update(_PRIVATE_HEADERS)
    return ApiResponse.success(data={"project_id": canonical_id, "catalog": catalog})


@router.get("/overview")
async def read_task_overview(response: Response, project_id: UUID = Query(...),
                             catalog_id: str = Query(..., min_length=1, max_length=100),
                             as_of: date | None = None, fact_cutoff: str | None = None,
                             include_revoked: bool = False, db: AsyncSession = Depends(get_db),
                             user: User = Depends(require_permission(Permissions.COCKPIT_VIEW))):
    from app.services import spatial_binding_service
    from app.services.p6_risk_service import parse_fact_cutoff
    try:
        result = await spatial_binding_service.overview(db, project_id=str(project_id), catalog_id=catalog_id,
            actor_id=str(user.id), as_of=as_of, fact_cutoff=parse_fact_cutoff(fact_cutoff),
            include_revoked=include_revoked)
    except SpatialCatalogUnavailable:
        return JSONResponse(status_code=503, headers=_PRIVATE_HEADERS,
            content=ApiResponse.error(UNAVAILABLE_MESSAGE, code=503).model_dump())
    response.headers.update(_PRIVATE_HEADERS)
    return ApiResponse.success(data=result)


@router.get("/tasks")
async def list_position_tasks(response: Response, project_id: UUID = Query(...),
                              db: AsyncSession = Depends(get_db),
                              user: User = Depends(require_permission(Permissions.COCKPIT_MANAGE))):
    from app.services.spatial_binding_service import task_options
    result = await task_options(db, project_id=str(project_id), actor_id=str(user.id))
    response.headers.update(_PRIVATE_HEADERS)
    return ApiResponse.success(data=result)


@router.post("/bindings")
async def confirm_task_position(response: Response, data: SpatialBindingCreate,
                                db: AsyncSession = Depends(get_db),
                                user: User = Depends(require_permission(Permissions.COCKPIT_MANAGE))):
    from app.services.spatial_binding_service import create_binding
    try:
        result = await create_binding(db, actor_id=str(user.id), data=data)
    except SpatialCatalogUnavailable:
        return JSONResponse(status_code=503, headers=_PRIVATE_HEADERS,
            content=ApiResponse.error(UNAVAILABLE_MESSAGE, code=503).model_dump())
    await db.commit()
    response.headers.update(_PRIVATE_HEADERS)
    return ApiResponse.success(data=result, message="任务位置参考点已确认")


@router.post("/bindings/{binding_id}/revoke")
async def withdraw_task_position(binding_id: UUID, response: Response, data: SpatialBindingRevoke,
                                 db: AsyncSession = Depends(get_db),
                                 user: User = Depends(require_permission(Permissions.COCKPIT_MANAGE))):
    from app.services.spatial_binding_service import revoke_binding
    result = await revoke_binding(db, binding_id=str(binding_id), actor_id=str(user.id), data=data)
    await db.commit()
    response.headers.update(_PRIVATE_HEADERS)
    return ApiResponse.success(data=result, message="旧定位已撤销，历史依据保留")
