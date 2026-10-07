"""任务配置审批：保存不生效，批准与应用同事务，来源快照不回写。"""
from decimal import Decimal
from uuid import UUID
from sqlalchemy import select, update
from pydantic import BaseModel, ConfigDict, Field
from app.models.task_config_change import TaskConfigChange
from app.models.fact_ledger import WorkTask, TaskPlanMapping
from app.models.operation_log import OperationLog
from app.models.p6 import P6Import
from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.time_utils import utcnow_naive
from app.core.permissions import assert_project_access
from app.schemas.fact_ledger import WorkTaskUpdate
from app.services.task_configuration_service import TaskConfigurationService as Config, task_dict


class MappingChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    p6_task_id: UUID
    allocation_ratio: Decimal = Field(gt=0, le=1, decimal_places=6)


class ChangePayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    task: WorkTaskUpdate | None = None
    mapping: MappingChange | None = None
    remove_mapping_id: UUID | None = None
    reason: str = Field(min_length=1, max_length=500)


async def context(db, task_id, user):
    task = await db.get(WorkTask, task_id)
    if task is None:
        raise NotFoundException('施工任务不存在')
    await assert_project_access(user, str(task.project_id), db)
    # 与既有映射一致：先锁计划，再锁任务；同项目各计划按ID稳定排序。
    await db.execute(select(P6Import.id).where(P6Import.project_id == task.project_id)
        .order_by(P6Import.id).with_for_update())
    await db.execute(select(WorkTask.id).where(WorkTask.id == task.id).with_for_update())
    return task


async def snapshot(db, task):
    await db.refresh(task)
    plans = (await db.scalars(select(P6Import).where(P6Import.project_id == task.project_id)
        .order_by(P6Import.id))).all()
    mappings = (await db.scalars(select(TaskPlanMapping).where(TaskPlanMapping.work_task_id == task.id)
        .order_by(TaskPlanMapping.id))).all()
    audit = (await db.scalars(select(OperationLog.id).where(OperationLog.entity_type == 'work_task',
        OperationLog.entity_id == task.id).order_by(OperationLog.id))).all()
    return {'task': task_dict(task, exact_numbers=True), 'audit': [str(x) for x in audit],
        'plan_versions': [{'id': str(p.id), 'sha256': p.sha256, 'file_name': p.file_name} for p in plans],
        'mappings': [{'id': str(m.id), 'active': m.is_active, 'ratio': str(m.allocation_ratio),
                      'plan': str(m.p6_task_id), 'version': m.version_number} for m in mappings]}


def output(row):
    return {key: str(getattr(row, key)) for key in ('id', 'task_id', 'author_id')} | {
        'status': row.status, 'version': row.version, 'baseline': row.baseline,
        'payload': row.payload, 'events': row.events}


def event(action, user, payload=None):
    return {'action': action, 'actor_id': str(user.id), 'at': utcnow_naive().isoformat(), 'detail': payload}


async def _apply(db, task, payload, user):
    if not payload.reason.strip() or not any((payload.task, payload.mapping, payload.remove_mapping_id)):
        raise ValidationException('请填写原因及至少一项配置变更')
    if payload.task:
        await Config.update_task(db, task_id=str(task.id), data=payload.task, actor_id=str(user.id))
    if payload.remove_mapping_id:
        m = await db.get(TaskPlanMapping, str(payload.remove_mapping_id))
        if m is None or str(m.work_task_id) != str(task.id):
            raise ValidationException('取消的计划关联不属于当前任务')
        await Config.remove_plan(db, mapping_id=str(m.id), actor_id=str(user.id), reason=payload.reason)
    if payload.mapping:
        await Config.map_plan(db, work_task_id=str(task.id), p6_task_id=str(payload.mapping.p6_task_id),
            allocation_ratio=payload.mapping.allocation_ratio, actor_id=str(user.id), note=payload.reason)


async def apply(db, task, payload, user):
    previous = db.info.get('approved_config_workflow', False)
    db.info['approved_config_workflow'] = True
    try:
        await _apply(db, task, payload, user)
    finally:
        db.info['approved_config_workflow'] = previous


async def preview(db, task, payload, user):
    # 复用正式校验并回滚保存点，包含单位、价格依据、项目范围和100%分配限制。
    nested = await db.begin_nested()
    try:
        await apply(db, task, payload, user)
        await db.flush()
        result = await snapshot(db, task)
    finally:
        await nested.rollback()
    return result


async def create(db, task_id, payload, user):
    task = await context(db, task_id, user)
    baseline = await snapshot(db, task)
    await preview(db, task, payload, user)
    row = TaskConfigChange(task_id=task_id, author_id=user.id, baseline=baseline,
        payload=payload.model_dump(mode='json', exclude_unset=True), events=[event('create', user,
            {'version': 1, 'baseline': baseline, 'payload': payload.model_dump(mode='json', exclude_unset=True)})])
    db.add(row)
    await db.flush()
    return output(row)


async def transition(db, change_id, version, action, user, payload=None, note=''):
    row = await db.get(TaskConfigChange, change_id)
    if row is None:
        raise NotFoundException('配置草稿不存在')
    task = await context(db, row.task_id, user)
    if row.version != version:
        raise ConflictException('草稿版本已变化，请刷新后重试')
    author = str(row.author_id) == str(user.id)
    if action in ('edit', 'submit') and not author:
        raise ForbiddenException('仅编制人可以修改或提交草稿')
    if action in ('approve', 'reject') and author:
        raise ForbiddenException('审批人员不能是编制人')
    allowed = {'edit': {'draft', 'rejected'}, 'submit': {'draft'}, 'approve': {'submitted'}, 'reject': {'submitted'}}
    if action not in allowed or row.status not in allowed[action]:
        raise ConflictException('当前状态不允许此操作')
    # CAS先取得版本，后续任何失败由请求事务回滚，不能出现批准但未应用。
    cas = await db.execute(update(TaskConfigChange).where(TaskConfigChange.id == row.id,
        TaskConfigChange.version == version).values(version=version + 1).execution_options(synchronize_session=False))
    if cas.rowcount != 1:
        raise ConflictException('草稿已被其他人处理')
    await db.refresh(row)
    if action == 'reject':
        if not note.strip():
            raise ValidationException('驳回必须填写原因')
        row.status = 'rejected'
    else:
        if action == 'edit':
            if payload is None:
                raise ValidationException('缺少修订内容')
            row.baseline = await snapshot(db, task)
            row.payload = payload.model_dump(mode='json', exclude_unset=True)
        elif await snapshot(db, task) != row.baseline:
            raise ConflictException('生效配置已变化，请修改草稿并重新核对差异')
        proposed = ChangePayload(**row.payload)
        if action == 'approve':
            await apply(db, task, proposed, user)
            row.status = 'applied'
        else:
            await preview(db, task, proposed, user)
            row.status = 'draft' if action == 'edit' else 'submitted'
    row.events = [*row.events, event(action, user, {'version': row.version, 'note': note,
        'payload': row.payload, 'baseline': row.baseline,
        'applied_snapshot': await snapshot(db, task) if action == 'approve' else None})]
    await db.flush()
    return output(row)
