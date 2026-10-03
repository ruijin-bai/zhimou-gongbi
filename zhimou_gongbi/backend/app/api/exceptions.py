"""异常处置看板 API。"""
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permission_codes import Permissions
from app.core.permissions import effective_project_id, require_permission
from app.dependencies import get_current_user, get_db
from app.models.user import User
from app.schemas.common import ApiResponse
from app.services.exception_service import ExceptionService

router = APIRouter(dependencies=[Depends(require_permission(Permissions.EXCEPTIONS_VIEW))])


@router.get("")
async def get_exceptions(
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    effective = await effective_project_id(user, project_id, db)
    return ApiResponse.success(data=await ExceptionService.overview(db, str(effective) if effective else None))
