from uuid import UUID
from typing import Optional
from fastapi import APIRouter, Depends
from sqlalchemy import select
from pydantic import BaseModel, ConfigDict, Field
from app.dependencies import get_db
from app.core.permissions import assert_project_access, require_permission
from app.core.permission_codes import Permissions
from app.schemas.common import ApiResponse
from app.models.collection_report_rule import CollectionReportRule
from app.services import collection_report_rules as rules

router = APIRouter()
class SaveRule(BaseModel):
    model_config = ConfigDict(extra='forbid')
    payload: rules.RulePayload
    note: str = Field(min_length=1, max_length=500)

class RuleAction(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_version: int = Field(ge=1)
    action: str = Field(pattern='^(edit|submit|approve|reject)$')
    note: str = Field(default='', max_length=500)
    payload: Optional[rules.RulePayload] = None

@router.get('/{project_id}')
async def read_rules(project_id: UUID, db=Depends(get_db), user=Depends(require_permission(Permissions.DAILY_LOGS_VIEW))):
    await assert_project_access(user, str(project_id), db)
    rows = (await db.scalars(select(CollectionReportRule).where(CollectionReportRule.project_id == str(project_id))
        .order_by(CollectionReportRule.created_at.desc()).limit(100))).all()
    return ApiResponse.success(data={'active': await rules.reference(db, str(project_id)), 'changes': [rules.output(row) for row in rows]})

@router.post('/{project_id}')
async def create_rules(project_id: UUID, data: SaveRule, db=Depends(get_db), user=Depends(require_permission(Permissions.TEMPLATES_MANAGE))):
    return ApiResponse.success(data=await rules.create(db, str(project_id), data.payload, user, data.note))

@router.post('/changes/{change_id}/transition')
async def transition_rules(change_id: UUID, data: RuleAction, db=Depends(get_db), user=Depends(require_permission(Permissions.TEMPLATES_MANAGE))):
    return ApiResponse.success(data=await rules.transition(db, str(change_id), data.expected_version, data.action, user, data.note, data.payload))
