"""外部来源版本的人工关联：追加治理修订，不改任务、价格、计划分配或事实。"""
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import ConflictException, NotFoundException, ValidationException
from app.core.ids import normalize_uuid
from app.core.time_utils import utcnow_naive
from app.models.fact_ledger import ProjectSourceMapping, WorkTask
from app.models.p6 import P6Task, P6Import
from app.models.project import Project
from app.models.workpoint import Workpoint

TARGETS = {"work_task": WorkTask, "workpoint": Workpoint, "p6_task": P6Task}
NOTES = ["仅管理外部来源身份和人工关联，不更改既有工程量、价格或已批准资料。",
         "P6 来源关联不等同于计量任务的 TaskPlanMapping，不自动分配实绩。",
         "外部记录未核验为真实采集时，不因完成关联就计入真实成效。",
         "BOQ 使用清单编号及出处版本识别；本页不推断合同价格权威。"]


def mapping_dict(row):
    return {"id": str(row.id), "project_id": str(row.project_id), "source_system": row.source_system,
        "external_id": row.external_id, "source_version": row.source_version,
        "target_type": row.target_type, "target_id": str(row.target_id), "is_active": row.is_active,
        "note": row.note, "governance_revision": row.governance_revision,
        "supersedes_id": str(row.supersedes_id) if row.supersedes_id else None,
        "confirmed_by": str(row.confirmed_by) if row.confirmed_by else None,
        "confirmed_at": row.confirmed_at.isoformat() if row.confirmed_at else None,
        "created_by": str(row.created_by) if row.created_by else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "confirmation_status": "confirmed" if row.confirmed_by and row.confirmed_at else "legacy_unknown"}


async def _project(db, project_id, *, lock=False):
    query = select(Project).where(Project.id == project_id)
    if lock:
        query = query.with_for_update()
    row = (await db.execute(query)).scalar_one_or_none()
    if row is None:
        raise NotFoundException("项目不存在")
    return row


def _target_query(project_id, target_type, *, ids_only=False):
    """同时核对冗余项目字段与父对象归属，拒绝历史异常跨项目关联。"""
    model = TARGETS[target_type]
    query = select(model.id if ids_only else model).where(model.project_id == project_id)
    if target_type == "work_task":
        query = query.join(Workpoint, WorkTask.workpoint_id == Workpoint.id).where(Workpoint.project_id == project_id)
    elif target_type == "p6_task":
        query = query.join(P6Import, P6Task.import_id == P6Import.id).where(P6Import.project_id == project_id)
    return query


async def list_mappings(db, project_id, *, include_history=True):
    with db.no_autoflush:
        await _project(db, project_id)
        query = select(ProjectSourceMapping.__table__).where(ProjectSourceMapping.project_id == project_id)
        if not include_history:
            query = query.where(ProjectSourceMapping.is_active.is_(True))
        rows = (await db.execute(query.order_by(ProjectSourceMapping.source_system,
            ProjectSourceMapping.external_id, ProjectSourceMapping.source_version,
            ProjectSourceMapping.governance_revision.desc()))).all()
        return {"project_id": str(project_id), "items": [mapping_dict(row) for row in rows],
            "scope": "source_identity_only", "notes": NOTES}


async def list_targets(db, project_id, target_type, q=None):
    model = TARGETS.get(target_type)
    if model is None:
        raise ValidationException("不支持的内部对象类型")
    with db.no_autoflush:
        await _project(db, project_id)
        query = _target_query(project_id, target_type)
        name = model.task_name if target_type == "p6_task" else model.process_name if target_type == "work_task" else model.name
        code = model.task_code if target_type == "p6_task" else model.process_code if target_type == "work_task" else model.code
        if q and q.strip():
            pattern = "%" + q.strip().replace("%", "\\%").replace("_", "\\_") + "%"
            query = query.where(name.ilike(pattern, escape="\\") | code.ilike(pattern, escape="\\"))
        rows = (await db.execute(query.order_by(name, model.id).limit(201))).scalars().all()
        return {"project_id": str(project_id), "target_type": target_type,
            "items": [{"id": str(row.id), "name": row.task_name if target_type == "p6_task" else row.process_name or row.process_code if target_type == "work_task" else row.name,
                "code": row.task_code if target_type == "p6_task" else row.process_code if target_type == "work_task" else row.code,
                "workpoint_id": str(row.workpoint_id) if target_type == "work_task" else None,
                "unit": row.unit if target_type == "work_task" else None,
                "metric_code": row.metric_code if target_type == "work_task" else None,
                "import_id": str(row.import_id) if target_type == "p6_task" else None}
                for row in rows[:200]], "truncated": len(rows) > 200,
            "notes": ["候选仅用于人工选择，未按名称自动匹配或写入。"]}


async def append_revision(db, project_id, request, actor_id):
    """同项目写入串行化；expected ID+revision同时匹配，输家只回滚本次savepoint。"""
    if request.confirmed is not True or not request.note.strip():
        raise ValidationException("必须填写依据说明并明确人工确认")
    with db.no_autoflush:
        await _project(db, project_id, lock=True)
        model = TARGETS[request.target_type]
        target = (await db.execute(_target_query(project_id, request.target_type, ids_only=True)
            .where(model.id == request.target_id))).scalar_one_or_none()
        if target is None:
            raise ValidationException("所选内部对象不存在或不属于当前项目")
        query = select(ProjectSourceMapping).where(ProjectSourceMapping.project_id == project_id,
            ProjectSourceMapping.source_system == request.source_system,
            ProjectSourceMapping.external_id == request.external_id,
            ProjectSourceMapping.source_version == request.source_version).order_by(
            ProjectSourceMapping.governance_revision.desc()).limit(1).execution_options(populate_existing=True)
        current = (await db.execute(query)).scalar_one_or_none()
    current_dict = mapping_dict(current) if current else None
    revision = current.governance_revision if current else 0
    current_id = normalize_uuid(current.id) if current else ""
    if request.expected_revision != revision or normalize_uuid(request.expected_mapping_id) != current_id:
        raise ConflictException("来源关联已被更新，请刷新后核对；本次输入未写入", data={"current": current_dict})
    now = utcnow_naive()
    try:
        async with db.begin_nested():
            if current:
                changed = await db.execute(update(ProjectSourceMapping).where(ProjectSourceMapping.id == current.id,
                    ProjectSourceMapping.governance_revision == request.expected_revision,
                    ProjectSourceMapping.is_active == current.is_active).values(is_active=False)
                    .execution_options(synchronize_session="fetch"))
                if changed.rowcount != 1:
                    raise ConflictException("来源关联已变化，请重新核对", data={"current": current_dict})
            row = ProjectSourceMapping(project_id=project_id, source_system=request.source_system,
                external_id=request.external_id, source_version=request.source_version,
                target_type=request.target_type, target_id=request.target_id,
                governance_revision=revision + 1, supersedes_id=current.id if current else None,
                is_active=True, note=request.note, created_by=actor_id, confirmed_by=actor_id,
                confirmed_at=now, synced_at=None, created_at=now)
            db.add(row); await db.flush()
            result = mapping_dict(row)
    except IntegrityError as exc:
        raise ConflictException("来源关联版本发生冲突，请刷新后核对；旧版本保留", data={"current": current_dict}) from exc
    return {"mapping": result, "scope": "source_identity_only", "notes": NOTES}
