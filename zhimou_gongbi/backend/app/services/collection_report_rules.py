"""明确规则执行边界，不产生AI结果，不改历史实绩。"""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from app.models.collection_report_rule import CollectionReportRule as Rule
from app.models.project import Project
from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.time_utils import utcnow_naive
from app.core.permissions import assert_project_access

class RulePayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    require_capture_time: bool = False
    required_daily_fields: list[Literal['work_task_id', 'quantity_done', 'personnel_count', 'machinery_count', 'images']] = Field(default_factory=list, max_length=5)
    timezone: Literal['Asia/Shanghai', 'Africa/Lagos'] = 'Asia/Shanghai'
    cutoff: str = Field(default='18:00', pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    weekly_period: Literal['monday_sunday'] = 'monday_sunday'
    monthly_period: Literal['calendar_month'] = 'calendar_month'
    approved_only: Literal[True] = True
    deduplicate: Literal[True] = True
    preserve_manual_edits: Literal[True] = True
    freeze_versions: Literal[True] = True

async def active(db, project_id, cutoff=None):
    query = select(Rule).where(Rule.project_id == project_id, Rule.status == 'applied')
    if cutoff is not None:
        query = query.where(Rule.applied_at <= cutoff)
    return await db.scalar(query.order_by(Rule.applied_at.desc(), Rule.id.desc()).limit(1))

async def reference(db, project_id, cutoff=None):
    row = await active(db, project_id, cutoff)
    return {'id': str(row.id) if row else None, 'version': row.version if row else None,
            'basis': 'approved_project_rules' if row else 'existing_system_contract',
            'payload': row.payload if row else RulePayload().model_dump()}

def output(row):
    return {'id': str(row.id), 'project_id': str(row.project_id), 'author_id': str(row.author_id),
        'base_id': str(row.base_id) if row.base_id else None, 'status': row.status, 'version': row.version,
        'payload': row.payload, 'events': row.events, 'applied_at': row.applied_at}

async def lock_project(db, project_id, user):
    await assert_project_access(user, project_id, db)
    project = await db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if project is None:
        raise NotFoundException('项目不存在')

def event(action, user, row, note):
    return {'action': action, 'actor_id': str(user.id), 'at': utcnow_naive().isoformat(),
        'version': row.version, 'payload': row.payload, 'base_id': str(row.base_id) if row.base_id else None, 'note': note}

async def create(db, project_id, payload, user, note):
    await lock_project(db, project_id, user)
    if not note.strip():
        raise ValidationException('请填写变更原因')
    current = await active(db, project_id)
    row = Rule(project_id=project_id, author_id=user.id, base_id=current.id if current else None,
        payload=payload.model_dump(), events=[], version=1)
    row.events = [event('create', user, row, note)]
    db.add(row); await db.flush()
    return output(row)

async def transition(db, row_id, version, action, user, note='', payload=None):
    row = await db.get(Rule, row_id)
    if row is None:
        raise NotFoundException('规则草稿不存在')
    await lock_project(db, str(row.project_id), user)
    await db.refresh(row)
    if row.version != version:
        raise ConflictException('规则版本已变化，请刷新重试')
    is_author = str(row.author_id) == str(user.id)
    if action in ('edit', 'submit') and not is_author:
        raise ForbiddenException('仅编制人可以修订或提交')
    if action in ('approve', 'reject') and is_author:
        raise ForbiddenException('审批人员必须与编制人不同')
    allowed = {'edit': ('draft', 'rejected'), 'submit': ('draft',), 'approve': ('submitted',), 'reject': ('submitted',)}
    if action not in allowed or row.status not in allowed[action]:
        raise ConflictException('当前规则状态不允许此操作')
    cas = await db.execute(update(Rule).where(Rule.id == row.id, Rule.version == version)
        .values(version=version + 1).execution_options(synchronize_session=False))
    if cas.rowcount != 1:
        raise ConflictException('规则已被其他人处理')
    await db.refresh(row)
    current = await active(db, str(row.project_id))
    current_id = str(current.id) if current else None
    if action == 'edit':
        if payload is None or not note.strip():
            raise ValidationException('修订须填写规则及原因')
        row.payload = payload.model_dump(); row.base_id = current.id if current else None; row.status = 'draft'
    elif action == 'reject':
        if not note.strip():
            raise ValidationException('驳回须填写原因')
        row.status = 'rejected'
    else:
        if (str(row.base_id) if row.base_id else None) != current_id:
            raise ConflictException('生效规则已变化，请修订后重新提交审批')
        RulePayload(**row.payload)
        row.status = 'submitted' if action == 'submit' else 'applied'
        if action == 'approve': row.applied_at = utcnow_naive()
    row.events = [*row.events, event(action, user, row, note)]
    await db.flush()
    return output(row)

async def daily_requirements(db, log, image_count, ref=None):
    # 以日报创建时已生效规则为准；后来启用的规则不追溯改变旧记录。
    ref = ref or (await reference(db, str(log.project_id), log.created_at) if log.created_at else {
        'id': None, 'version': None, 'basis': 'unknown_creation_time_existing_contract',
        'payload': RulePayload().model_dump()})
    labels = {'work_task_id': '施工任务', 'quantity_done': '工程量', 'personnel_count': '人员投入', 'machinery_count': '机械投入'}
    missing = []
    for field in set(ref['payload']['required_daily_fields']):
        if field == 'images':
            if image_count == 0: missing.append('项目规则要求附现场影像')
        elif getattr(log, field) is None:
            missing.append('项目规则要求填写' + labels[field])
    return ref, missing
