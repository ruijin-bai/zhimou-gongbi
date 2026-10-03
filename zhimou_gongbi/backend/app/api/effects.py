"""使用研究、计时、独立质量复核及完整队列下载；所有请求显式选择项目。"""
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permission_codes import Permissions
from app.core.permissions import require_permission
from app.dependencies import get_db
from app.models.user import User
from app.models.user_project_link import UserProjectLink
from app.schemas.common import ApiResponse
from app.schemas.effect_measurement import (
    MeasurementInput, MeasurementReview, MeasurementRevision,
    StudyCreate, StudyUpdate, StudyVersion,
)
from app.services.effect_measurement_service import EffectMeasurementService as Service


def _private(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(dependencies=[Depends(_private)])


@router.get("/participants", response_model=ApiResponse[list[dict]])
async def participants(
    project_id: UUID = Query(...),
    user: User = Depends(require_permission(Permissions.EFFECTS_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    """只列本项目实际有效成员，管理员也须有成员关系才进入候选人列表。"""
    _, project_id = await Service._gate(db, user, project_id)
    members = (await db.execute(select(User.id, User.full_name, User.username, User.role)
        .join(UserProjectLink, UserProjectLink.user_id == User.id)
        .where(UserProjectLink.project_id == project_id, User.is_active.is_(True))
        .order_by(User.full_name, User.username, User.id))).all()
    return ApiResponse.success(data=[{"id": str(row.id), "full_name": row.full_name,
        "username": row.username, "role": row.role.value} for row in members])


@router.get("/studies", response_model=ApiResponse[list[dict]])
async def list_studies(
    project_id: UUID = Query(...),
    user: User = Depends(require_permission(Permissions.EFFECTS_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return ApiResponse.success(data=await Service.list_studies(db, user, project_id))


@router.post("/studies", response_model=ApiResponse[dict])
async def create_study(
    data: StudyCreate,
    project_id: UUID = Query(...),
    user: User = Depends(require_permission(Permissions.EFFECTS_RECORD)),
    db: AsyncSession = Depends(get_db),
):
    return ApiResponse.success(data=await Service.create_study(db, user, project_id, data))


@router.get("/studies/{study_id}", response_model=ApiResponse[dict])
async def read_study(
    study_id: UUID,
    project_id: UUID = Query(...),
    user: User = Depends(require_permission(Permissions.EFFECTS_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return ApiResponse.success(data=await Service.get_study(db, user, project_id, study_id))


@router.patch("/studies/{study_id}", response_model=ApiResponse[dict])
async def update_study(
    study_id: UUID,
    data: StudyUpdate,
    project_id: UUID = Query(...),
    user: User = Depends(require_permission(Permissions.EFFECTS_RECORD)),
    db: AsyncSession = Depends(get_db),
):
    return ApiResponse.success(data=await Service.update_study(db, user, project_id, study_id, data))


@router.post("/studies/{study_id}/freeze", response_model=ApiResponse[dict])
async def freeze_study(
    study_id: UUID,
    data: StudyVersion,
    project_id: UUID = Query(...),
    user: User = Depends(require_permission(Permissions.EFFECTS_REVIEW)),
    db: AsyncSession = Depends(get_db),
):
    return ApiResponse.success(data=await Service.freeze_study(db, user, project_id, study_id,
        expected_version=data.expected_version))


@router.post("/studies/{study_id}/close", response_model=ApiResponse[dict])
async def close_study(
    study_id: UUID,
    data: StudyVersion,
    project_id: UUID = Query(...),
    user: User = Depends(require_permission(Permissions.EFFECTS_REVIEW)),
    db: AsyncSession = Depends(get_db),
):
    return ApiResponse.success(data=await Service.close_study(db, user, project_id, study_id,
        expected_version=data.expected_version))


@router.get("/studies/{study_id}/measurements", response_model=ApiResponse[list[dict]])
async def list_measurements(
    study_id: UUID,
    project_id: UUID = Query(...),
    user: User = Depends(require_permission(Permissions.EFFECTS_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return ApiResponse.success(data=await Service.list_measurements(db, user, project_id, study_id))


@router.post("/studies/{study_id}/measurements", response_model=ApiResponse[dict])
async def add_measurement(
    study_id: UUID,
    data: MeasurementInput,
    project_id: UUID = Query(...),
    user: User = Depends(require_permission(Permissions.EFFECTS_RECORD)),
    db: AsyncSession = Depends(get_db),
):
    return ApiResponse.success(data=await Service.add_measurement(db, user, project_id, study_id, data))


@router.post("/studies/{study_id}/measurements/{measurement_id}/revisions", response_model=ApiResponse[dict])
async def revise_measurement(
    study_id: UUID,
    measurement_id: UUID,
    data: MeasurementRevision,
    project_id: UUID = Query(...),
    user: User = Depends(require_permission(Permissions.EFFECTS_RECORD)),
    db: AsyncSession = Depends(get_db),
):
    return ApiResponse.success(data=await Service.revise_measurement(db, user, project_id, study_id, measurement_id, data))


@router.post("/studies/{study_id}/measurements/{measurement_id}/reviews", response_model=ApiResponse[dict])
async def review_measurement(
    study_id: UUID,
    measurement_id: UUID,
    data: MeasurementReview,
    project_id: UUID = Query(...),
    user: User = Depends(require_permission(Permissions.EFFECTS_REVIEW)),
    db: AsyncSession = Depends(get_db),
):
    return ApiResponse.success(data=await Service.review_measurement(db, user, project_id, study_id, measurement_id, data))


@router.get("/studies/{study_id}/summary", response_model=ApiResponse[dict])
async def summary(
    study_id: UUID,
    project_id: UUID = Query(...),
    user: User = Depends(require_permission(Permissions.EFFECTS_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return ApiResponse.success(data=await Service.summary(db, user, project_id, study_id))


@router.get("/studies/{study_id}/export")
async def export_study(
    study_id: UUID,
    project_id: UUID = Query(...),
    format: Literal["json", "csv"] = Query("json"),
    user: User = Depends(require_permission(Permissions.EFFECTS_EXPORT)),
    db: AsyncSession = Depends(get_db),
):
    """下载完整队列，不包ApiResponse，不去掉失败/未运行或历史修订。"""
    if format == "csv":
        content = ("\ufeff" + await Service.export_csv(db, user, project_id, study_id)).encode("utf-8")
        media_type = "text/csv"
    else:
        exported = await Service.export_json(db, user, project_id, study_id)
        content = json.dumps(exported, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        media_type = "application/json"
    return Response(content=content, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="effects-study-{study_id}.{format}"',
        "Cache-Control": "private, no-store",
    })
