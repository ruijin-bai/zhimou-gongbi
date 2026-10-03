"""Dual-project controlled template reuse under /effects; no external action."""
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permission_codes import Permissions
from app.core.permissions import require_permission
from app.dependencies import get_db
from app.models.user import User
from app.schemas.common import ApiResponse
from app.schemas.effect_reuse import ReuseStudyInput
from app.services.effect_reuse_service import EffectReuseService


def _private(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(dependencies=[Depends(_private)])


@router.get("/studies/{source_study_id}/reuse-preview", response_model=ApiResponse[dict])
async def preview_reuse(
    source_study_id: UUID, project_id: UUID = Query(...), source_project_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db), user: User = Depends(require_permission(Permissions.EFFECTS_VIEW)),
):
    return ApiResponse.success(data=await EffectReuseService.preview(
        db, user, source_project_id, project_id, source_study_id,
    ))


@router.post("/studies/{source_study_id}/reuse", response_model=ApiResponse[dict])
async def copy_reuse(
    source_study_id: UUID, data: ReuseStudyInput, project_id: UUID = Query(...), source_project_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db), user: User = Depends(require_permission(Permissions.EFFECTS_RECORD)),
):
    return ApiResponse.success(data=await EffectReuseService.create_copy(
        db, user, source_project_id, project_id, source_study_id, data,
    ))
