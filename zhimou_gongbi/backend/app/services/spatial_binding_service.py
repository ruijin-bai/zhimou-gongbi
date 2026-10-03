"""Human-confirmed task reference points; no inferred construction extents."""
import json
from datetime import timezone
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.ids import normalize_uuid
from app.core.permission_codes import Permissions
from app.core.permissions import check_permission
from app.core.time_utils import utcnow_naive
from app.models.fact_ledger import WorkTask, WorkTaskStatus
from app.models.operation_log import OperationLog
from app.models.project import Project
from app.models.task_spatial_binding import TaskSpatialBinding
from app.models.workpoint import Workpoint
from app.services.fact_ledger_service import FactLedgerService
from app.services.notification_service import mutation_savepoint, project_user
from app.services.spatial_catalog_service import get_catalog_for_project


async def _project(db, project_id, actor_id, *, write=False):
    pid = normalize_uuid(project_id)
    actor = await project_user(db, pid, actor_id)
    permission = Permissions.COCKPIT_MANAGE if write else Permissions.COCKPIT_VIEW
    if not check_permission(actor.role, permission):
        raise ForbiddenException("无权管理空间定位" if write else "无权查看空间定位")
    project = await db.get(Project, pid)
    if project is None or not project.is_active:
        raise NotFoundException("项目不存在或已停用")
    return project, actor


async def _catalog(db, project_id, catalog_id, actor_id, *, write=False):
    project, actor = await _project(db, project_id, actor_id, write=write)
    catalog = await run_in_threadpool(get_catalog_for_project, project)
    if not catalog or catalog.get("catalog_id") != catalog_id:
        raise NotFoundException("当前项目没有这份线路资料")
    return project, actor, catalog


def _marker_snapshot(marker):
    return json.loads(json.dumps({key: marker[key] for key in ("id", "name", "point", "chainage_m", "kind")}, allow_nan=False))


def to_dict(row):
    return {key: str(getattr(row, key)) if getattr(row, key) is not None else None
            for key in ("id", "project_id", "work_task_id", "confirmed_by", "revoked_by")} | {
        key: getattr(row, key) for key in ("catalog_id", "asset_sha256", "source_sha256", "marker_id",
        "route_label", "confirmation_note", "marker_snapshot", "source_kind", "status", "active_slot",
        "version", "revocation_reason")
    } | {key: getattr(row, key).isoformat() if getattr(row, key) else None
         for key in ("confirmed_at", "revoked_at")}


def _audit(db, row, actor, action, reason):
    db.add(OperationLog(entity_type="task_spatial_binding", entity_id=row.id,
        action=action, operator_id=actor.id,
        remark=json.dumps({"project_id": str(row.project_id), "work_task_id": str(row.work_task_id),
            "version": row.version, "reason": reason}, ensure_ascii=False)))


async def create_binding(db, *, actor_id, data):
    project, actor, catalog = await _catalog(db, data.project_id, data.catalog_id, actor_id, write=True)
    if data.location_confirmed is not True:
        raise ValidationException("请明确核对位置参考点")
    if (data.asset_sha256 != catalog["asset_sha256"] or data.source_sha256 != catalog["source"]["sha256"]):
        raise ConflictException("线路资料已变化，请重新加载并核对位置")
    marker = next((item for item in catalog["markers"] if item["id"] == data.marker_id), None)
    if marker is None:
        raise ValidationException("所选点位不在当前线路资料中")
    try:
        async with mutation_savepoint(db):
            task = await db.scalar(select(WorkTask).where(WorkTask.id == data.work_task_id)
                .with_for_update().execution_options(populate_existing=True))
            if task is None:
                raise NotFoundException("施工任务不存在")
            if normalize_uuid(task.project_id) != normalize_uuid(project.id):
                raise ForbiddenException("施工任务不属于当前项目")
            workpoint = await db.get(Workpoint, normalize_uuid(task.workpoint_id))
            if workpoint is None or normalize_uuid(workpoint.project_id) != normalize_uuid(project.id):
                raise ForbiddenException("任务工点不属于当前项目")
            if task.status != WorkTaskStatus.open:
                raise ConflictException("已关闭施工任务不能新增位置确认")
            exists = await db.scalar(select(TaskSpatialBinding.id).where(
                TaskSpatialBinding.work_task_id == task.id, TaskSpatialBinding.active_slot == 1))
            if exists:
                raise ConflictException("该任务已有确认位置；换位置前请先撤销旧定位")
            row = TaskSpatialBinding(project_id=project.id, work_task_id=task.id,
                catalog_id=catalog["catalog_id"], asset_sha256=catalog["asset_sha256"],
                source_sha256=catalog["source"]["sha256"], marker_id=marker["id"],
                marker_snapshot=_marker_snapshot(marker), route_label=data.route_label,
                confirmation_note=data.confirmation_note,
                source_kind=task.source_kind.value if task.source_kind else "legacy_unknown",
                status="confirmed", active_slot=1, version=1,
                confirmed_by=actor.id, confirmed_at=utcnow_naive())
            db.add(row)
            await db.flush()
            _audit(db, row, actor, "confirm", data.confirmation_note)
            await db.flush()
            return to_dict(row)
    except IntegrityError as exc:
        raise ConflictException("任务位置被其他操作确认，请刷新后核对") from exc


async def revoke_binding(db, *, binding_id, actor_id, data):
    if type(data.expected_version) is not int or data.expected_version < 1:
        raise ValidationException("定位版本必须为正整数")
    if not isinstance(data.reason, str) or not data.reason.strip() or len(data.reason.strip()) > 500:
        raise ValidationException("请填写1–500字的撤销原因")
    _project_row, actor = await _project(db, data.project_id, actor_id, write=True)
    initial = await db.get(TaskSpatialBinding, normalize_uuid(binding_id))
    if initial is None:
        raise NotFoundException("定位记录不存在")
    if normalize_uuid(initial.project_id) != normalize_uuid(data.project_id):
        raise ForbiddenException("定位记录不属于当前项目")
    # A stale/removed asset must not prevent withdrawing the project's own
    # immutable historical association. Never read client coordinates here.
    async with mutation_savepoint(db):
        await db.scalar(select(WorkTask).where(WorkTask.id == initial.work_task_id).with_for_update())
        row = await db.scalar(select(TaskSpatialBinding).where(TaskSpatialBinding.id == initial.id)
            .with_for_update().execution_options(populate_existing=True))
        if row.status != "confirmed" or row.version != data.expected_version:
            raise ConflictException("定位记录已变化，请刷新后重新核对")
        stamp = utcnow_naive()
        changed = await db.execute(update(TaskSpatialBinding).where(TaskSpatialBinding.id == row.id,
            TaskSpatialBinding.project_id == data.project_id, TaskSpatialBinding.status == "confirmed",
            TaskSpatialBinding.version == data.expected_version).values(status="revoked", active_slot=None,
            version=data.expected_version + 1, revoked_by=actor.id, revoked_at=stamp,
            revocation_reason=data.reason).execution_options(synchronize_session=False))
        if changed.rowcount != 1:
            raise ConflictException("定位已被其他人处理，请刷新后核对")
        await db.refresh(row)
        _audit(db, row, actor, "revoke", data.reason)
        await db.flush()
        return to_dict(row)


def _pin_state(context):
    if context is None:
        return "unavailable"
    todos = context.get("todos", [])
    if any(item.get("evidence_sufficient") is True for item in todos):
        return "attention"
    if todos or context.get("data_gaps"):
        return "evidence_gap"
    return "no_open_alert"  # Means no associated open alerts were found, never safe/normal.


async def overview(db, *, project_id, catalog_id, actor_id, as_of=None, fact_cutoff=None, include_revoked=False):
    project, _actor, catalog = await _catalog(db, project_id, catalog_id, actor_id)
    stamp = fact_cutoff or utcnow_naive()
    if stamp.tzinfo:
        stamp = stamp.astimezone(timezone.utc).replace(tzinfo=None)
    day = as_of or utcnow_naive().date()
    conditions = [TaskSpatialBinding.project_id == project.id, TaskSpatialBinding.catalog_id == catalog_id]
    if not include_revoked:
        conditions.append(TaskSpatialBinding.status == "confirmed")
    rows = (await db.execute(select(TaskSpatialBinding).where(*conditions)
        .order_by(TaskSpatialBinding.confirmed_at, TaskSpatialBinding.id))).scalars().all()
    markers = {item["id"]: _marker_snapshot(item) for item in catalog["markers"]}
    ids = list({str(row.work_task_id) for row in rows})
    contexts = {}
    # Batches constrain parameter count, not the returned binding queue. No task
    # falls out merely because it is beyond the public task-center's first 200.
    for start in range(0, len(ids), 200):
        selected = ids[start:start + 200]
        result = await FactLedgerService.task_center(db, project_id=str(project.id), as_of=day,
            fact_cutoff=stamp, include_closed=True, task_ids=selected, limit=len(selected))
        contexts.update({item["work_task_id"]: item for item in result["items"]})
    items = []
    for row in rows:
        source_current = (row.status == "confirmed" and row.asset_sha256 == catalog["asset_sha256"]
            and row.source_sha256 == catalog["source"]["sha256"]
            and markers.get(row.marker_id) == row.marker_snapshot)
        stale_reason = ("定位已撤销" if row.status == "revoked" else
            "线路来源或点位已变化，旧定位不得叠加到当前资料" if not source_current else None)
        context = contexts.get(str(row.work_task_id)) if source_current else None
        if context is not None and (normalize_uuid(context.get("project_id")) != normalize_uuid(project.id)
                or normalize_uuid(context.get("work_task_id")) != normalize_uuid(row.work_task_id)):
            context = None
        if source_current and context is None:
            stale_reason = "该事实截点的任务配置不可取得，请核对任务与日期"
        items.append({"binding": to_dict(row), "source_current": source_current,
            "stale_reason": stale_reason, "task_context": context, "pin_state": _pin_state(context)})
    return {"project_id": str(project.id), "catalog_id": catalog_id,
        "asset_sha256": catalog["asset_sha256"], "source_sha256": catalog["source"]["sha256"],
        "as_of": day.isoformat(), "fact_cutoff": stamp.isoformat(), "lifecycle_mode": "current",
        "items": items, "limited": False, "notes": [
            "定位是人工核对的位置参考点，不认证施工范围或桩号几何换算。",
            "待办显示当前处置状态；实绩和计划关联按响应的日期及事实截点读取。",
            "未查到已关联未结预警不等于正常或安全；缺数据不得补零。",
            "不同来源、计量项与单位沿既有任务中心分别展示，不另算工程量。",
        ]}


async def task_options(db, *, project_id, actor_id):
    project, _actor = await _project(db, project_id, actor_id, write=True)
    rows = (await db.execute(select(WorkTask, Workpoint.name).join(Workpoint, Workpoint.id == WorkTask.workpoint_id)
        .where(WorkTask.project_id == project.id, Workpoint.project_id == project.id,
            WorkTask.status == WorkTaskStatus.open).order_by(Workpoint.name, WorkTask.process_code, WorkTask.id))).all()
    return {"project_id": str(project.id), "items": [{"id": str(task.id),
        "workpoint_id": str(task.workpoint_id), "workpoint_name": name,
        "process_code": task.process_code, "process_name": task.process_name,
        "source_kind": task.source_kind.value if task.source_kind else "legacy_unknown",
        "status": "open"} for task, name in rows]}
