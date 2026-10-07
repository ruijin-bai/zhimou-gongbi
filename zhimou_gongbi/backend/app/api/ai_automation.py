from uuid import UUID
from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from pydantic import BaseModel, ConfigDict, Field
from app.dependencies import get_db
from app.core.permissions import assert_project_access, require_permission
from app.core.permission_codes import Permissions
from app.schemas.common import ApiResponse
from app.models.ai_automation_policy import AIAutomationPolicy
from app.services import ai_automation_policy as rules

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
async def read_rules(project_id: UUID, job_page: int = Query(1, ge=1), job_unresolved: bool = False, db=Depends(get_db), user=Depends(require_permission(Permissions.RECOGNITION_VIEW))):
    await assert_project_access(user, str(project_id), db)
    rows = (await db.scalars(select(AIAutomationPolicy).where(AIAutomationPolicy.project_id == str(project_id))
        .order_by(AIAutomationPolicy.created_at.desc()).limit(100))).all()
    from app.ai.factory import AIServiceFactory
    from app.services.recognition_job_service import RecognitionJobService
    from app.models.automation_job import AutomationJob
    from app.services.automation_scheduler import state
    scope = AutomationJob.project_id == str(project_id)
    unresolved = AutomationJob.status.in_(['failed', 'blocked'])
    unresolved_count = await db.scalar(select(func.count()).select_from(AutomationJob).where(scope, unresolved))
    query = select(AutomationJob).where(scope)
    if job_unresolved: query = query.where(unresolved)
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    automatic = (await db.scalars(query.order_by(AutomationJob.created_at.desc(), AutomationJob.id.desc())
        .offset((job_page - 1) * 100).limit(100))).all()
    return ApiResponse.success(data={'active': await rules.reference(db, str(project_id)),
        'scheduler': state(), 'automation_job_page': job_page, 'automation_job_total': total,
        'automation_unresolved_total': unresolved_count,
        'automation_jobs': [{'id': str(j.id), 'kind': j.kind, 'status': j.status,
            'attempts': j.attempts, 'failure_code': j.failure_code, 'result': j.result,
            'due_at': j.due_at, 'created_at': j.created_at} for j in automatic],
        'changes': [rules.output(row) for row in rows],
        'service': AIServiceFactory.get_status(), 'connection_tested': False,
        'jobs': (await RecognitionJobService.list(db, str(project_id), None, None, 1, 20))['items']})

@router.post('/{project_id}')
async def create_rules(project_id: UUID, data: SaveRule, db=Depends(get_db), user=Depends(require_permission(Permissions.TEMPLATES_MANAGE))):
    return ApiResponse.success(data=await rules.create(db, str(project_id), data.payload, user, data.note))

@router.post('/changes/{change_id}/transition')
async def transition_rules(change_id: UUID, data: RuleAction, db=Depends(get_db), user=Depends(require_permission(Permissions.TEMPLATES_MANAGE))):
    return ApiResponse.success(data=await rules.transition(db, str(change_id), data.expected_version, data.action, user, data.note, data.payload))
