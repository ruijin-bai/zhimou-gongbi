"""Project-scoped measure decisions; existing issue authorities govern actions."""
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import AwareDatetime, BeforeValidator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permission_codes import Permissions
from app.core.permissions import require_permission
from app.dependencies import get_db
from app.models.user import User
from app.schemas.common import ApiResponse
from app.schemas.measure_decision import DecisionCreate, DecisionReviewCreate
from app.services import measure_decision_service as service


router = APIRouter()
ExplicitCutoff = Annotated[AwareDatetime, BeforeValidator(DecisionCreate.explicit_datetime)]


def _response(response, data):
    response.headers["Cache-Control"] = "private, no-store"
    return ApiResponse.success(data=data)


@router.get("/context")
async def decision_context(response: Response, project_id: UUID, import_id: UUID, p6_task_id: UUID,
                           as_of: date, fact_cutoff: ExplicitCutoff,
                           db: AsyncSession = Depends(get_db),
                           user: User = Depends(require_permission(Permissions.P6_VIEW))):
    return _response(response, await service.context(db, project_id=project_id, import_id=import_id,
        p6_task_id=p6_task_id, as_of=as_of, fact_cutoff=fact_cutoff, actor_id=user.id))


@router.get("")
async def decision_list(response: Response, project_id: UUID, import_id: UUID | None = None,
                        p6_task_id: UUID | None = None, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_permission(Permissions.ISSUES_VIEW))):
    return _response(response, await service.list_decisions(db, project_id=project_id,
        import_id=import_id, p6_task_id=p6_task_id, actor_id=user.id))


@router.post("")
async def decision_create(response: Response, data: DecisionCreate, db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_permission(Permissions.ISSUES_DISPATCH))):
    result = await service.create_decision(db, data=data, actor_id=user.id)
    await db.commit()
    return _response(response, result)


@router.get("/by-issue/{issue_id}")
async def decision_by_issue(issue_id: UUID, response: Response, db: AsyncSession = Depends(get_db),
                            user: User = Depends(require_permission(Permissions.ISSUES_VIEW))):
    return _response(response, await service.by_issue(db, issue_id=issue_id, actor_id=user.id))


@router.get("/{decision_id}")
async def decision_detail(decision_id: UUID, response: Response, db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_permission(Permissions.ISSUES_VIEW))):
    return _response(response, await service.get_decision(db, decision_id=decision_id, actor_id=user.id))


@router.post("/{decision_id}/reviews")
async def decision_review(decision_id: UUID, response: Response, data: DecisionReviewCreate,
                          db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_permission(Permissions.ISSUES_REVIEW))):
    # The service also checks the exact close/return authority and independence.
    result = await service.create_review(db, decision_id=decision_id, data=data, actor_id=user.id)
    await db.commit()
    return _response(response, result)
