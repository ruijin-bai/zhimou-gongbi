from uuid import UUID
from typing import Literal
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func
from app.dependencies import get_db
from app.core.permissions import require_permission, assert_project_access
from app.core.permission_codes import Permissions
from app.schemas.common import ApiResponse
from app.models.project_configuration import ProjectConfiguration as Rule
from app.services import project_configuration as service

router = APIRouter()


def differences(before, after):
    return {key: {'before': before.get(key), 'after': after.get(key)}
            for key in sorted(before.keys() | after.keys()) if before.get(key) != after.get(key)}

@router.get('/eligible-approvers/{project_id}')
async def eligible(project_id: UUID, db=Depends(get_db),
                   user=Depends(require_permission(Permissions.TEMPLATES_VIEW))):
    from app.models.user import User, UserRole
    from app.models.user_project_link import UserProjectLink
    from app.core.permissions import check_permission
    await assert_project_access(user, project_id, db)
    rows = (await db.scalars(select(User).join(UserProjectLink, UserProjectLink.user_id == User.id)
        .where(UserProjectLink.project_id == project_id, User.is_active.is_(True)).distinct())).all()
    return ApiResponse.success(data=[{'id': str(row.id), 'name': row.full_name or row.username}
        for row in rows if check_permission(row.role, Permissions.DAILY_LOGS_APPROVE)])

class Save(BaseModel):
    model_config = ConfigDict(extra='forbid')
    payload: dict
    note: str = Field(min_length=1, max_length=500)

class Action(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_version: int = Field(ge=1)
    action: Literal['edit', 'submit', 'approve', 'reject']
    payload: dict | None = None
    note: str = Field(default='', max_length=500)

class Copy(BaseModel):
    model_config = ConfigDict(extra='forbid')
    target_project_id: UUID
    note: str = Field(min_length=1, max_length=500)

@router.get('/{project_id}/{kind}')
async def read(project_id: UUID, kind: service.Kind, page: int = Query(1, ge=1),
               db=Depends(get_db), user=Depends(require_permission(Permissions.TEMPLATES_VIEW))):
    await assert_project_access(user, project_id, db)
    query = select(Rule).where(Rule.project_id == project_id, Rule.kind == kind)
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    rows = (await db.scalars(query.order_by(Rule.created_at.desc(), Rule.id.desc()).offset((page-1)*20).limit(20))).all()
    current = await service.reference(db, str(project_id), kind)
    base_ids = {row.base_id for row in rows if row.base_id}
    bases = {row.id: row for row in (await db.scalars(select(Rule).where(
        Rule.id.in_(base_ids), Rule.project_id == project_id, Rule.kind == kind,
        Rule.status == 'applied'))).all()} if base_ids else {}
    changes = []
    for row in rows:
        base = bases.get(row.base_id)
        known = row.base_id is None or base is not None
        changes.append({**service.output(row), 'kind': row.kind,
            'baseline': {'id': str(row.base_id) if row.base_id else None,
                         'version': base.version if base else None,
                         'status': 'initial' if row.base_id is None else 'available' if base else 'unavailable'},
            'diff': differences(base.payload if base else {}, row.payload) if known else None,
            'current_diff': differences(current['payload'] or {}, row.payload)})
    return ApiResponse.success(data={'active': current, 'total': total, 'page': page,
        'changes': changes})

@router.post('/{project_id}/{kind}')
async def create(project_id: UUID, kind: service.Kind, data: Save, db=Depends(get_db),
                 user=Depends(require_permission(Permissions.TEMPLATES_MANAGE))):
    return ApiResponse.success(data=await service.create(db, str(project_id), kind, data.payload, user, data.note))

@router.post('/changes/{change_id}/transition')
async def transition(change_id: UUID, data: Action, db=Depends(get_db),
                     user=Depends(require_permission(Permissions.TEMPLATES_MANAGE))):
    return ApiResponse.success(data=await service.transition(db, str(change_id), data.expected_version,
        data.action, user, data.note, data.payload))

@router.post('/templates/{change_id}/copy')
async def copy(change_id: UUID, data: Copy, db=Depends(get_db),
               user=Depends(require_permission(Permissions.TEMPLATES_MANAGE))):
    return ApiResponse.success(data=await service.copy_template(db, str(change_id), str(data.target_project_id), user, data.note))
