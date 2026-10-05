"""P6计划版本与稳定施工任务的显式配置。"""
from decimal import Decimal, InvalidOperation
import json
import math

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.ids import normalize_uuid
from app.core.time_utils import utcnow_naive
from app.models.fact_ledger import ActualEntry, TaskPlanMapping, WorkTask, WorkTaskStatus
from app.models.operation_log import OperationLog
from app.models.p6 import P6Import, P6Task
from app.services.fact_ledger_service import FactLedgerService
from pydantic import ValidationError


def _decimal_text(value):
    text = format(Decimal(str(value)), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def task_dict(task, plans=None, *, exact_numbers=False):
    def number(value):
        return (_decimal_text(value) if exact_numbers else float(value)) if value is not None else None
    return {
        "id": str(task.id), "project_id": str(task.project_id), "workpoint_id": str(task.workpoint_id),
        "process_code": task.process_code, "process_name": task.process_name,
        "metric_code": task.metric_code, "unit": task.unit,
        "target_quantity": number(task.target_quantity),
        "unit_price": number(task.unit_price),
        "currency": task.currency, "price_basis": task.price_basis,
        "status": task.status.value, "plans": plans or [],
    }


def _history_numbers(snapshot, *, exact_numbers):
    result = dict(snapshot)
    gaps = list(result.get("precision_gaps", []))
    for field, scale in (("target_quantity", 3), ("unit_price", 2)):
        value = result.get(field)
        if value is None:
            continue
        if not exact_numbers:
            # New exact audit strings must not alter legacy response types.
            result[field] = float(value)
            continue
        if (isinstance(value, bool) or isinstance(value, float) and
            (not math.isfinite(value) or math.ulp(value) >= 10 ** -scale)):
            result[field] = None
            gaps.append(f"{field}: legacy_float_precision_unknown；旧浮点审计无法唯一恢复原十进制数，未使用当前值回填")
            continue
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError):
            number = Decimal("NaN")
        if not number.is_finite():
            result[field] = None
            gaps.append(f"{field}: historical_number_invalid")
        else:
            result[field] = _decimal_text(number)
    if gaps:
        result["precision_gaps"] = gaps
    return result


async def task_config_at(db, task, cutoff, *, exact_numbers=False):
    """按已知事实截点恢复当时的任务配置，不用后来修改的目标量解释旧实绩。"""
    current = task_dict(task, exact_numbers=exact_numbers)
    if cutoff is None:
        return current
    if task.created_at and task.created_at > cutoff:
        return None
    later = (await db.execute(select(OperationLog).where(
        OperationLog.entity_type == "work_task", OperationLog.entity_id == task.id,
        OperationLog.action == "configure", OperationLog.created_at > cutoff,
    ).order_by(OperationLog.created_at, OperationLog.id).limit(1))).scalar_one_or_none()
    if later:
        try:
            return _history_numbers(json.loads(later.remark)["before"], exact_numbers=exact_numbers)
        except (ValueError, KeyError, TypeError):
            return None
    return current


class TaskConfigurationService:
    @staticmethod
    async def remove_plan(db: AsyncSession, *, mapping_id, actor_id, reason):
        mapping = await db.get(TaskPlanMapping, mapping_id)
        if mapping is None:
            raise NotFoundException("计划关联不存在")
        await db.execute(select(P6Import.id).where(P6Import.id == mapping.import_id).with_for_update())
        await db.refresh(mapping)
        if not reason.strip():
            raise ValidationException("取消关联必须填写原因")
        if not mapping.is_active:
            return {"id": str(mapping.id), "is_active": False}
        mapping.is_active = False
        mapping.superseded_at = utcnow_naive()
        db.add(OperationLog(entity_type="p6_mapping", entity_id=mapping.p6_task_id, action="remove_mapping",
                            operator_id=actor_id, remark=f"保留历史关联={mapping.id}；原因={reason}"))
        await db.flush()
        return {"id": str(mapping.id), "is_active": False}

    @staticmethod
    async def update_task(db: AsyncSession, *, task_id, data, actor_id):
        from app.schemas.fact_ledger import WorkTaskCreate
        from app.services.standard_vocabulary_service import normalize_unit
        task = (await db.execute(select(WorkTask).where(WorkTask.id == task_id).with_for_update())).scalar_one_or_none()
        if task is None:
            raise NotFoundException("施工任务不存在")
        if not data.reason.strip():
            raise ValidationException("修改配置必须填写原因")
        patch = data.model_dump(exclude_unset=True, exclude={"reason"})
        from app.models.task_pricing import TaskPricingVersion
        has_price_versions = await db.scalar(select(TaskPricingVersion.id).where(TaskPricingVersion.work_task_id == task.id).limit(1))
        if has_price_versions and {"unit", "unit_price", "currency", "price_basis"}.intersection(patch):
            raise ConflictException("任务已有价格构成版本，请在量价版本中修订价格；计量单位需保留")
        current = task_dict(task)
        audit_before = task_dict(task, exact_numbers=True)
        merged = {**current, **patch}
        try:
            validation = {key: merged[key] for key in WorkTaskCreate.model_fields}
            if has_price_versions:
                # Kept legacy price may have unknown provenance. New version is authoritative;
                # an unrelated name/target update must not demand retroactive legacy confirmation.
                validation.update(unit_price=None, currency=None, price_basis=None)
            WorkTaskCreate(**validation)
        except ValidationError as exc:
            raise ValidationException("任务量价配置不完整：" + "; ".join(e["msg"] for e in exc.errors())) from exc
        if "status" in patch and patch["status"] is None:
            raise ValidationException("任务状态不能为空")
        if "unit" in patch:
            patch["unit"] = normalize_unit(patch["unit"])
            if patch["unit"] != normalize_unit(task.unit):
                has_entry = await db.scalar(select(ActualEntry.id).where(ActualEntry.work_task_id == task.id).limit(1))
                from app.models.historical_value import OpeningTaskQuantity
                has_opening = await db.scalar(select(OpeningTaskQuantity.id).where(OpeningTaskQuantity.work_task_id == task.id).limit(1))
                from app.models.progress_basis import TaskProgressWeight
                has_progress = await db.scalar(select(TaskProgressWeight.id).where(TaskProgressWeight.work_task_id == task.id).limit(1))
                if has_entry or has_opening or has_progress:
                    raise ConflictException("已有实绩的任务不能改计量单位；请新建任务，原账本保留")
        async with db.begin_nested():
            for field, value in patch.items():
                setattr(task, field, WorkTaskStatus(value) if field == "status" else value)
            response = task_dict(task)  # Keep the established public response shape.
            await db.flush()
            await db.refresh(task)  # Audit the persisted Numeric scale, not an unflushed input.
            db.add(OperationLog(entity_type="work_task", entity_id=task.id, action="configure", operator_id=actor_id,
                remark=json.dumps({"reason": data.reason.strip(), "before": audit_before,
                    "after": task_dict(task, exact_numbers=True)}, ensure_ascii=False, default=str)))
            await db.flush()
        return response

    @staticmethod
    async def list_tasks(db: AsyncSession, *, project_id, workpoint_id=None, include_closed=False):
        conditions = [WorkTask.project_id == project_id]
        if workpoint_id:
            conditions.append(WorkTask.workpoint_id == workpoint_id)
        if not include_closed:
            conditions.append(WorkTask.status == WorkTaskStatus.open)
        tasks = (await db.execute(select(WorkTask).where(*conditions).order_by(WorkTask.process_code).limit(1000))).scalars().all()
        plans = {}
        if tasks:
            rows = (await db.execute(
                select(TaskPlanMapping, P6Task).join(P6Task, P6Task.id == TaskPlanMapping.p6_task_id)
                .where(TaskPlanMapping.work_task_id.in_([t.id for t in tasks]), TaskPlanMapping.is_active.is_(True))
                .order_by(TaskPlanMapping.confirmed_at.desc())
            )).all()
            for mapping, activity in rows:
                plans.setdefault(str(mapping.work_task_id), []).append({
                    "mapping_id": str(mapping.id), "p6_task_id": str(activity.id),
                    "import_id": str(mapping.import_id), "task_code": activity.task_code,
                    "task_name": activity.task_name, "allocation_ratio": float(mapping.allocation_ratio),
                })
        return {"items": [task_dict(t, plans.get(str(t.id))) for t in tasks]}

    @staticmethod
    async def create_task(db: AsyncSession, *, data, actor_id):
        values = data.model_dump()
        values["project_id"] = str(data.project_id)
        values["workpoint_id"] = str(data.workpoint_id)
        task = await FactLedgerService.create_work_task(db, **values, created_by=actor_id)
        db.add(OperationLog(entity_type="work_task", entity_id=task.id, action="create", operator_id=actor_id,
                            remark="创建施工任务；量价依据由管理配置，未配置保持未知"))
        await db.flush()
        return task_dict(task)

    @staticmethod
    async def map_plan(db: AsyncSession, *, work_task_id, p6_task_id, allocation_ratio, actor_id, note=None):
        activity = await db.get(P6Task, p6_task_id)
        if activity is None:
            raise NotFoundException("P6作业不存在")
        # 同计划版本的关联操作串行，防止并发分配超过100%。
        await db.execute(select(P6Import).where(P6Import.id == activity.import_id).with_for_update())
        task = (await db.execute(select(WorkTask).where(WorkTask.id == work_task_id).with_for_update())).scalar_one_or_none()
        if task is None:
            raise NotFoundException("施工任务不存在")
        if normalize_uuid(task.project_id) != normalize_uuid(activity.project_id):
            raise ForbiddenException("施工任务与P6作业不属于同一项目")
        if task.status != WorkTaskStatus.open:
            raise ConflictException("已关闭施工任务不能新增计划关联")
        ratio = Decimal(str(allocation_ratio))
        if not ratio.is_finite() or ratio <= 0 or ratio > 1:
            raise ValidationException("分配比例必须大于0且不超过1")
        old = (await db.execute(select(TaskPlanMapping).where(
            TaskPlanMapping.work_task_id == task.id, TaskPlanMapping.p6_task_id == activity.id,
            TaskPlanMapping.is_active.is_(True),
        ))).scalar_one_or_none()
        if old is not None and old.allocation_ratio == ratio and (old.note or "") == (note or ""):
            return {"id": str(old.id), "version_number": old.version_number, "allocation_ratio": float(old.allocation_ratio)}
        other = await db.scalar(select(func.sum(TaskPlanMapping.allocation_ratio)).where(
            TaskPlanMapping.work_task_id == task.id, TaskPlanMapping.import_id == activity.import_id,
            TaskPlanMapping.is_active.is_(True), TaskPlanMapping.p6_task_id != activity.id,
        ))
        # 兼容原任务级映射，不能经新表再把已分配实绩复制一份。
        legacy = (await db.execute(select(P6Task).where(
            P6Task.import_id == activity.import_id, P6Task.work_task_id == task.id,
            P6Task.mapping_status == "confirmed",
        ))).scalars().all()
        covered = set((await db.execute(select(TaskPlanMapping.p6_task_id).where(
            TaskPlanMapping.import_id == activity.import_id, TaskPlanMapping.work_task_id == task.id,
        ))).scalars().all())
        legacy_ratio = sum((Decimal(str(p.allocation_ratio if p.allocation_ratio is not None else 1))
                            for p in legacy if p.id not in covered and p.id != activity.id), Decimal(0))
        if Decimal(str(other or 0)) + legacy_ratio + ratio > 1:
            raise ConflictException("同一施工任务在该计划版本的分配合计超过100%，会重复统计实绩")
        latest = await db.scalar(select(func.max(TaskPlanMapping.version_number)).where(
            TaskPlanMapping.work_task_id == task.id, TaskPlanMapping.p6_task_id == activity.id,
        ))
        async with db.begin_nested():
            if old is not None:
                old.is_active = False
                old.superseded_at = utcnow_naive()
            mapping = TaskPlanMapping(
                project_id=task.project_id, import_id=activity.import_id, p6_task_id=activity.id,
                work_task_id=task.id, allocation_ratio=ratio, version_number=(latest or 0) + 1,
                confirmed_by=actor_id, note=note,
            )
            db.add(mapping)
            db.add(OperationLog(entity_type="p6_mapping", entity_id=activity.id, action="confirm",
                                operator_id=actor_id, remark=f"施工任务={task.id}；分配={ratio}；{note or ''}"))
            await db.flush()
        from app.services.scan_run_service import ScanRunService
        await ScanRunService.event(db, mapping.project_id, 'mapping:' + str(mapping.id), 'plan_confirmed')
        return {"id": str(mapping.id), "version_number": mapping.version_number, "allocation_ratio": float(ratio)}
