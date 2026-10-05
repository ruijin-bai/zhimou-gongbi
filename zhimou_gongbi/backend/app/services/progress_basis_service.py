"""Immutable approved scope; targets and physical weights never derive from price."""
import hashlib
import json
from decimal import Decimal
from sqlalchemy import select, func
from app.core.ids import normalize_uuid
from app.core.time_utils import utcnow_naive
from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.models.project import Project
from app.models.fact_ledger import WorkTask
from app.models.p6 import P6Import
from app.models.progress_basis import ProgressBasisVersion, TaskProgressWeight, PlanQuantityPoint
from app.services.standard_vocabulary_service import normalize_unit


def basis_dict(row):
    return {k: getattr(row, k) for k in ('scope_key', 'scope_name', 'scope_kind', 'version_number', 'baseline_ref', 'weight_method', 'source_ref')} | {
        'id': str(row.id), 'project_id': str(row.project_id), 'plan_import_id': str(row.plan_import_id) if row.plan_import_id else None,
        'effective_from': row.effective_from.isoformat(), 'data_date': row.data_date.isoformat(),
        'confirmed_at': row.confirmed_at.isoformat() + 'Z', 'confirmed_by': str(row.confirmed_by),
        'supersedes_id': str(row.supersedes_id) if row.supersedes_id else None,
        'superseded_at': row.superseded_at.isoformat() + 'Z' if row.superseded_at else None}


class ProgressBasisService:
    @staticmethod
    async def create(db, *, project_id, data, actor_id):
        project = (await db.execute(select(Project).where(Project.id == project_id).with_for_update())).scalar_one_or_none()
        if project is None:
            raise NotFoundException('项目不存在')
        digest = hashlib.sha256(json.dumps(data.model_dump(mode='json'), ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        replay = (await db.execute(select(ProgressBasisVersion).where(ProgressBasisVersion.project_id == project.id,
            ProgressBasisVersion.request_id == data.request_id))).scalar_one_or_none()
        if replay:
            if replay.input_sha256 != digest:
                raise ConflictException('同一进度基准请求内容已改变；请保存新版本')
            return await ProgressBasisService.detail(db, replay)
        for value in (data.scope_key, data.scope_name, data.source_ref, data.baseline_ref):
            if not value.strip():
                raise ValidationException('范围名称、基线编号和来源不能为空')
        if data.plan_import_id:
            imported = await db.get(P6Import, str(data.plan_import_id))
            if imported is None or normalize_uuid(imported.project_id) != normalize_uuid(project.id):
                raise ForbiddenException('计划导入批次不属于当前项目')
            if imported.data_date is None or imported.data_date != data.data_date:
                raise ValidationException('进度基准数据日期必须与所引用的P6批次一致')
            if imported.imported_at and imported.imported_at > utcnow_naive():
                raise ValidationException('计划来源知悉时间无效')
        current = (await db.execute(select(ProgressBasisVersion).where(ProgressBasisVersion.project_id == project.id,
            ProgressBasisVersion.scope_key == data.scope_key, ProgressBasisVersion.superseded_at.is_(None))
            .execution_options(populate_existing=True))).scalar_one_or_none()
        if (normalize_uuid(current.id) if current else None) != (normalize_uuid(data.supersedes_id) if data.supersedes_id else None):
            raise ConflictException('进度基准已有版本或已变化，须明确引用被替代版本')
        if current and data.effective_from < current.effective_from:
            raise ValidationException('新基准不能提前到原版本有效日之前')
        ids = [normalize_uuid(t.work_task_id) for t in data.tasks]
        if len(set(ids)) != len(ids):
            raise ValidationException('同范围任务不能重复配置权重')
        tasks = (await db.execute(select(WorkTask).where(WorkTask.id.in_(ids)).order_by(WorkTask.id).with_for_update())).scalars().all()
        lookup = {normalize_uuid(t.id): t for t in tasks}
        for item in data.tasks:
            task = lookup.get(normalize_uuid(item.work_task_id))
            if task is None or normalize_uuid(task.project_id) != normalize_uuid(project.id):
                raise ForbiddenException('物理进度任务不属于当前项目')
            if not normalize_unit(item.unit) or normalize_unit(item.unit) != normalize_unit(task.unit):
                raise ValidationException('目标与任务单位不一致，不得把异单位量相加或静默换算')
            if not item.source_ref.strip():
                raise ValidationException('任务目标和权重须有来源')
            points = sorted(item.plan_points, key=lambda p: p.point_date)
            if len({p.point_date for p in points}) != len(points):
                raise ValidationException('同任务同日计划点不能重复')
            last = Decimal(0)
            for point in points:
                if point.point_date < data.effective_from or not point.source_ref.strip():
                    raise ValidationException('计划点须在基准有效期内并保留来源')
                if item.target_quantity is None or point.cumulative_planned_quantity > item.target_quantity:
                    raise ValidationException('分期累计量须有目标，且不能超过目标；目标变更须新版本')
                if point.cumulative_planned_quantity < last:
                    raise ValidationException('同一基线累计计划量不能递减')
                last = point.cumulative_planned_quantity
        now = utcnow_naive()
        number = (await db.scalar(select(func.max(ProgressBasisVersion.version_number)).where(
            ProgressBasisVersion.project_id == project.id, ProgressBasisVersion.scope_key == data.scope_key)) or 0) + 1
        row = ProgressBasisVersion(project_id=project.id, request_id=data.request_id, input_sha256=digest,
            scope_key=data.scope_key, scope_name=data.scope_name, scope_kind=data.scope_kind, version_number=number,
            effective_from=data.effective_from, data_date=data.data_date, baseline_ref=data.baseline_ref,
            plan_import_id=data.plan_import_id, weight_method=data.weight_method, source_ref=data.source_ref,
            confirmed_by=actor_id, confirmed_at=now, supersedes_id=current.id if current else None)
        async with db.begin_nested():
            if current:
                current.superseded_at = now
            db.add(row); await db.flush()
            for item in data.tasks:
                db.add(TaskProgressWeight(basis_id=row.id, work_task_id=item.work_task_id, unit=normalize_unit(item.unit),
                    target_quantity=str(item.target_quantity) if item.target_quantity is not None else None,
                    weight=str(item.weight), source_ref=item.source_ref))
                for point in item.plan_points:
                    db.add(PlanQuantityPoint(basis_id=row.id, work_task_id=item.work_task_id, point_date=point.point_date,
                        cumulative_planned_quantity=str(point.cumulative_planned_quantity), source_ref=point.source_ref))
            await db.flush()
        from app.services.scan_run_service import ScanRunService
        await ScanRunService.event(db, row.project_id, 'basis:' + str(row.id), 'plan_confirmed')
        return await ProgressBasisService.detail(db, row)

    @staticmethod
    async def active(db, *, project_id, scope_key, as_of, fact_cutoff=None):
        cutoff = fact_cutoff or utcnow_naive()
        return (await db.execute(select(ProgressBasisVersion).where(ProgressBasisVersion.project_id == project_id,
            ProgressBasisVersion.scope_key == scope_key, ProgressBasisVersion.effective_from <= as_of,
            ProgressBasisVersion.confirmed_at <= cutoff).order_by(ProgressBasisVersion.version_number.desc()).limit(1))).scalar_one_or_none()

    @staticmethod
    async def detail(db, row):
        weights = (await db.execute(select(TaskProgressWeight).where(TaskProgressWeight.basis_id == row.id).order_by(TaskProgressWeight.work_task_id))).scalars().all()
        points = (await db.execute(select(PlanQuantityPoint).where(PlanQuantityPoint.basis_id == row.id).order_by(PlanQuantityPoint.point_date))).scalars().all()
        return {**basis_dict(row), 'tasks': [{'work_task_id': str(w.work_task_id), 'unit': w.unit,
            'weight': w.weight, 'target_quantity': w.target_quantity, 'source_ref': w.source_ref,
            'plan_points': [{'point_date': p.point_date.isoformat(), 'cumulative_planned_quantity': p.cumulative_planned_quantity,
                'source_ref': p.source_ref} for p in points if p.work_task_id == w.work_task_id]} for w in weights]}
