"""Approved, project-scoped configuration; no historical fact rewriting."""
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from app.models.project_configuration import ProjectConfiguration as Rule
from app.models.user import User
from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.permissions import assert_project_access, check_permission
from app.core.time_utils import utcnow_naive
from app.services.ai_automation_policy import lock_project, output, event

Kind = Literal['progress', 'approval', 'template']

class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')

class ProgressPayload(Strict):
    percent_gap_pp: float = Field(default=10, gt=0, le=100)
    approved_actuals_only: Literal[True] = True
    evidence_required_for_closure: Literal[True] = True

class ApprovalPayload(Strict):
    daily_approver_ids: list[UUID] = Field(default_factory=list, max_length=50)
    independent_approval: Literal[True] = True
    platform_permissions_ceiling: Literal[True] = True

class TemplateField(Strict):
    key: str = Field(pattern=r'^[a-z][a-z0-9_]{0,99}$')
    label: str = Field(min_length=1, max_length=100)
    field_type: Literal['text', 'textarea', 'number'] = 'textarea'
    required: bool = False
    unit: str | None = Field(default=None, max_length=30)
    aggregation: Literal['none', 'sum', 'count'] = 'none'

class TemplatePayload(Strict):
    name: str = Field(min_length=1, max_length=180)
    sections: list[TemplateField] = Field(min_length=1, max_length=50)
    preserve_history: Literal[True] = True

MODELS = {'progress': ProgressPayload, 'approval': ApprovalPayload, 'template': TemplatePayload}

def validate(kind, payload):
    try:
        return MODELS[kind].model_validate(payload).model_dump(mode='json')
    except ValueError:
        raise ValidationException('配置字段或强制约束不符合要求')

async def active(db, project_id, kind, cutoff=None):
    query = select(Rule).where(Rule.project_id == project_id, Rule.kind == kind, Rule.status == 'applied')
    if cutoff is not None: query = query.where(Rule.applied_at <= cutoff)
    return await db.scalar(query.order_by(Rule.applied_at.desc(), Rule.id.desc()).limit(1))

async def reference(db, project_id, kind, cutoff=None):
    row = await active(db, project_id, kind, cutoff)
    return {'id': str(row.id) if row else None, 'version': row.version if row else None,
            'payload': row.payload if row else None, 'applied_at': row.applied_at if row else None}

async def checked(db, project, kind, payload):
    data = validate(kind, payload)
    if kind == 'approval':
        if len(set(data['daily_approver_ids'])) != len(data['daily_approver_ids']):
            raise ValidationException('审批人员不能重复')
        for user_id in data['daily_approver_ids']:
            user = await db.get(User, user_id)
            if not user or not user.is_active or not check_permission(user.role, 'daily_logs:approve'):
                raise ValidationException('指定人员必须有效且已有日报审批权限')
            await assert_project_access(user, project, db)
    if kind == 'template':
        for field in data['sections']:
            if field['aggregation'] == 'sum' and (field['field_type'] != 'number' or not field['unit']):
                raise ValidationException('汇总数量字段必须为数值且提供单位')
    if kind == 'template' and len({v['key'] for v in data['sections']}) != len(data['sections']):
        raise ValidationException('字段编码不能重复')
    return data

async def create(db, project, kind, payload, user, note):
    await lock_project(db, project, user)
    if not note.strip(): raise ValidationException('请填写变更原因')
    data = await checked(db, project, kind, payload)
    current = await active(db, project, kind)
    row = Rule(project_id=project, kind=kind, author_id=user.id, base_id=current.id if current else None,
               payload=data, events=[], version=1)
    row.events = [event('create', user, row, note)]
    db.add(row)
    await db.flush()
    return {**output(row), 'kind': kind}

async def transition(db, row_id, version, action, user, note='', payload=None):
    row = await db.get(Rule, row_id)
    if row is None: raise NotFoundException('配置版本不存在')
    await lock_project(db, str(row.project_id), user)
    await db.refresh(row)
    if row.version != version: raise ConflictException('配置版本已变化，请刷新')
    author = str(row.author_id) == str(user.id)
    if action in ('edit', 'submit') and not author: raise ForbiddenException('仅编制人可修订和提交')
    if action in ('approve', 'reject') and author: raise ForbiddenException('必须由独立人员审批')
    allowed = {'edit': ['draft', 'rejected'], 'submit': ['draft'], 'approve': ['submitted'], 'reject': ['submitted']}
    if action not in allowed or row.status not in allowed[action]: raise ConflictException('配置状态不允许此操作')
    current = await active(db, str(row.project_id), row.kind)
    if action in ('submit', 'approve'):
        if row.base_id != (current.id if current else None): raise ConflictException('生效基线变化，须修订后重新提交')
        await checked(db, str(row.project_id), row.kind, row.payload)
    if action in ('edit', 'reject') and not note.strip(): raise ValidationException('修订或驳回必须填写原因')
    changed = await db.execute(update(Rule).where(Rule.id == row.id, Rule.version == version)
        .values(version=version + 1).execution_options(synchronize_session=False))
    if changed.rowcount != 1: raise ConflictException('配置已被其他人处理')
    await db.refresh(row)
    if action == 'edit':
        row.payload = await checked(db, str(row.project_id), row.kind, payload)
        row.base_id = current.id if current else None
        row.status = 'draft'
    else:
        row.status = {'submit': 'submitted', 'approve': 'applied', 'reject': 'rejected'}[action]
    if action == 'approve':
        row.applied_at = utcnow_naive()
        if row.kind == 'template':
            from app.models.daily_log_template import DailyLogTemplate
            db.add(DailyLogTemplate(id=row.id, project_id=row.project_id, name=row.payload['name'],
                sections=row.payload['sections'], version=row.version, is_active=True))
    row.events = [*row.events, event(action, user, row, note)]
    await db.flush()
    return {**output(row), 'kind': row.kind}

async def copy_template(db, source_id, target, user, note):
    source = await db.get(Rule, source_id)
    if not source: raise NotFoundException('来源模板不存在')
    await assert_project_access(user, source.project_id, db)
    if source.kind != 'template' or source.status != 'applied': raise ConflictException('只能推广已批准模板')
    if str(source.project_id) == target: raise ValidationException('请选择不同的目标项目')
    result = await create(db, target, 'template', source.payload, user, note)
    row = await db.get(Rule, result['id'])
    row.events = [*row.events, {'action': 'copy', 'source_id': str(source.id), 'source_version': source.version,
                              'at': utcnow_naive().isoformat(), 'actor_id': str(user.id)}]
    await db.flush()
    return {**output(row), 'kind': row.kind}
