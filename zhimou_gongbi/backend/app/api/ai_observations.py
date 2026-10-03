"""AI 观察与字段确认路由 —— /api/v1/ai-observations

设计边界（T11）：AI 只能产出**建议**；确认是人工动作；AI 无法通过任何端点改变正式记录状态。
"""
import logging
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ForbiddenException
from app.core.permission_codes import Permissions
from app.core.permissions import assert_project_access, effective_project_id, require_permission
from app.dependencies import get_db
from app.models.ai_observation import AIObservation
from app.models.user import User
from app.schemas.common import ApiResponse
from app.services.ai_observation_service import AIObservationService

logger = logging.getLogger(__name__)
router = APIRouter()


class FieldDecision(BaseModel):
    field_key: str = Field(..., max_length=100)
    confirmed_value: Optional[str] = Field(default=None, max_length=2000)
    unknown: bool = Field(default=False, description="确认为'看不清/无法判断'：与填 0 不同")
    note: Optional[str] = Field(default=None, max_length=1000)


class ConfirmRequest(BaseModel):
    decisions: List[FieldDecision] = Field(..., min_length=1)


class RejectRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=1000)


async def _load_observation(db: AsyncSession, user: User, observation_id: str) -> AIObservation:
    observation = (
        await db.execute(
            select(AIObservation)
            .options(selectinload(AIObservation.confirmations))
            .where(AIObservation.id == observation_id)
        )
    ).scalars().first()
    if observation is None:
        from app.core.exceptions import NotFoundException
        raise NotFoundException("AI 观察不存在")
    await assert_project_access(user, str(observation.project_id) if observation.project_id else None, db)
    return observation


@router.get("/by-image/{image_id}")
async def list_observations_for_image(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.RECOGNITION_VIEW)),
):
    """某影像的**全部**识别尝试（含历史与失败）：证据链不能被"最新一条"糊掉。"""
    rows = (
        await db.execute(
            select(AIObservation)
            .options(selectinload(AIObservation.confirmations))
            .where(AIObservation.primary_image_id == image_id)
            .order_by(AIObservation.created_at.desc())
            .limit(50)
        )
    ).scalars().all()
    if rows:
        await assert_project_access(user, str(rows[0].project_id) if rows[0].project_id else None, db)
    return ApiResponse.success(data=[AIObservationService.to_dict(row) for row in rows])


@router.get("/{observation_id}")
async def get_observation(
    observation_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.RECOGNITION_VIEW)),
):
    observation = await _load_observation(db, user, observation_id)
    return ApiResponse.success(data=AIObservationService.to_dict(observation))


@router.get("/{observation_id}/confirmed-values")
async def get_confirmed_values(
    observation_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.RECOGNITION_VIEW)),
):
    """已确认字段（**未确认的字段不会出现在这里**：确认前不得进入实绩）。"""
    await _load_observation(db, user, observation_id)
    values = await AIObservationService.confirmed_values(db, observation_id)
    return ApiResponse.success(data=values)


@router.post("/{observation_id}/confirm")
async def confirm_fields(
    observation_id: str,
    data: ConfirmRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.DAILY_LOGS_EDIT)),
):
    """字段级人工确认（人工动作，AI 无权调用此端点）。"""
    observation = await _load_observation(db, user, observation_id)
    result = await AIObservationService.confirm_fields(
        db, observation_id=str(observation.id),
        decisions=[decision.model_dump() for decision in data.decisions],
        actor_id=str(user.id), actor_name=user.full_name or user.username,
    )
    await db.commit()
    return ApiResponse.success(data=result, message="字段确认已记录")


@router.post("/{observation_id}/reject")
async def reject_observation(
    observation_id: str,
    data: RejectRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.DAILY_LOGS_EDIT)),
):
    """判定 AI 观察不可用（必须写原因）。人工通路不受影响。"""
    observation = await _load_observation(db, user, observation_id)
    updated = await AIObservationService.reject(
        db, observation_id=str(observation.id), reason=data.reason, actor_id=str(user.id),
    )
    await db.commit()
    return ApiResponse.success(
        data=AIObservationService.to_dict(updated), message="已标记该识别结果不可用，可手工填写",
    )


@router.get("/{observation_id}/release-check")
async def release_check(
    observation_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.RECOGNITION_VIEW)),
):
    """发布前门禁自检：AI 工程量是否已人工确认、单位是否成对。不满足时明确说明原因。"""
    from app.core.exceptions import ValidationException

    await _load_observation(db, user, observation_id)
    try:
        values = await AIObservationService.assert_quantity_releasable(db, observation_id)
    except ValidationException as exc:
        return ApiResponse.success(data={"releasable": False, "reason": str(exc)})
    return ApiResponse.success(data={"releasable": True, "values": values})
