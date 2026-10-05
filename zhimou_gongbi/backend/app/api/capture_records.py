"""Capture creation and receipts reuse existing diary permissions and project scope."""
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from app.dependencies import get_db
from app.core.exceptions import NotFoundException
from app.core.permissions import require_permission, assert_project_access, check_permission
from app.core.permission_codes import Permissions
from app.models.user import UserRole
from app.models.capture_record import CaptureRecord, CaptureItem, CaptureRevision
from app.models.fact_ledger import WorkTask, WorkTaskStatus
from app.models.daily_log import DailyLog
from app.models.workpoint import Workpoint
from app.core.exceptions import ForbiddenException
from sqlalchemy import case
from app.schemas.common import ApiResponse
from app.schemas.capture_record import CaptureCreate, CapturePatch, CaptureAction, CaptureMap, CaptureClueConfirm, CaptureClueReject
from app.services.capture_service import CaptureService

router = APIRouter()
items_router = APIRouter()


@router.post("")
async def create(data: CaptureCreate, db=Depends(get_db),
                 user=Depends(require_permission(Permissions.DAILY_LOGS_CREATE))):
    return ApiResponse.success(data=await CaptureService.create(db, data, user))


@router.get("")
async def list_records(project_id: UUID, state: str | None = Query(None, pattern="^(draft|pending_mapping|pending_clue|submitted_note|pending_review|linked|confirmed)$"),
                       page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), mine: bool = False, db=Depends(get_db),
                       user=Depends(require_permission(Permissions.DAILY_LOGS_VIEW))):
    await assert_project_access(user, str(project_id), db)
    query = select(CaptureRecord).where(CaptureRecord.project_id == str(project_id))
    if mine or (not check_permission(user.role, Permissions.DAILY_LOGS_APPROVE) and user.role != UserRole.viewer):
        query = query.where(CaptureRecord.created_by == user.id)
    if state:
        query = query.where(select(CaptureItem.id).where(CaptureItem.record_id == CaptureRecord.id,
            CaptureItem.state == state).exists())
    if user.role == UserRole.viewer:
        # Draft source data is private. Viewer uses published summaries via workbench/report.
        query = query.where(CaptureRecord.status == "committed")
    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar()
    rows = (await db.execute(query.order_by(CaptureRecord.created_at.desc())
        .limit(page_size).offset((page - 1) * page_size))).scalars()
    values = [await CaptureService.view(db, row, summary=user.role == UserRole.viewer) for row in rows]
    return ApiResponse.success(data={"items": values, "total": total, "page": page, "page_size": page_size})


@router.get("/by-client-id")
async def by_client_id(project_id: UUID, client_record_id: str = Query(min_length=1, max_length=100),
                       db=Depends(get_db), user=Depends(require_permission(Permissions.DAILY_LOGS_CREATE))):
    await assert_project_access(user, str(project_id), db)
    record = (await db.execute(select(CaptureRecord).where(CaptureRecord.project_id == str(project_id),
        CaptureRecord.created_by == user.id, CaptureRecord.client_record_id == client_record_id))).scalar_one_or_none()
    if not record:
        raise NotFoundException("尚无服务端回执")
    return ApiResponse.success(data=await CaptureService.view(db, record))


@router.get("/task-candidates")
async def task_candidates(project_id: UUID, workpoint_id: UUID | None = None, db=Depends(get_db),
                          user=Depends(require_permission(Permissions.DAILY_LOGS_CREATE))):
    await assert_project_access(user, str(project_id), db)
    if workpoint_id:
        point = await db.get(Workpoint, str(workpoint_id))
        if not point or str(point.project_id) != str(project_id):
            raise ForbiddenException("施工部位不属于当前项目")
    # Candidate search is scoped and bounded; no field BOQ traversal is required.
    recent = select(DailyLog.work_task_id).where(DailyLog.project_id == str(project_id),
        DailyLog.created_by == user.id, DailyLog.work_task_id.isnot(None)).order_by(DailyLog.date.desc()).limit(20)
    query = select(WorkTask).where(WorkTask.project_id == str(project_id), WorkTask.status == WorkTaskStatus.open)
    if workpoint_id:
        query = query.where(WorkTask.workpoint_id == str(workpoint_id))
    rows = (await db.execute(query.order_by(
        case((WorkTask.owner_id == user.id, 0), (WorkTask.id.in_(recent), 1), else_=2),
        WorkTask.updated_at.desc(), WorkTask.id).limit(3))).scalars()
    result = []
    for task in rows:
        result.append({"id": str(task.id), "workpoint_id": str(task.workpoint_id),
            "name": task.process_name or task.process_code, "unit": task.unit,
            "reason": "已派给本人" if str(task.owner_id) == str(user.id) else "本项目施工任务",
            "assigned": str(task.owner_id) == str(user.id)})
    return ApiResponse.success(data=result)


@router.get("/{record_id}")
async def get_record(record_id: UUID, db=Depends(get_db), user=Depends(require_permission(Permissions.DAILY_LOGS_VIEW))):
    record = await CaptureService.load(db, record_id, user)
    return ApiResponse.success(data=await CaptureService.view(db, record, summary=user.role == UserRole.viewer))


@router.get("/{record_id}/revisions")
async def revisions(record_id: UUID, db=Depends(get_db), user=Depends(require_permission(Permissions.DAILY_LOGS_EDIT))):
    record = await CaptureService.load(db, record_id, user, write=True)
    rows = (await db.execute(select(CaptureRevision).where(CaptureRevision.record_id == record.id)
        .order_by(CaptureRevision.version))).scalars()
    return ApiResponse.success(data=[{"version": row.version, "actor_id": str(row.actor_id), "action": row.action,
        "created_at": row.created_at.isoformat(), "snapshot": row.snapshot} for row in rows])


@router.patch("/{record_id}")
async def patch(record_id: UUID, data: CapturePatch, db=Depends(get_db),
                user=Depends(require_permission(Permissions.DAILY_LOGS_EDIT))):
    return ApiResponse.success(data=await CaptureService.patch(db, record_id, data, user))


@router.post("/{record_id}/commit")
async def commit(record_id: UUID, data: CaptureAction, db=Depends(get_db),
                 user=Depends(require_permission(Permissions.DAILY_LOGS_CREATE))):
    return ApiResponse.success(data=await CaptureService.act(db, record_id, data, user, submit=False))


@router.post("/{record_id}/submit")
async def submit(record_id: UUID, data: CaptureAction, db=Depends(get_db),
                 user=Depends(require_permission(Permissions.DAILY_LOGS_SUBMIT))):
    return ApiResponse.success(data=await CaptureService.act(db, record_id, data, user))


@items_router.post("/{item_id}/associate")
async def associate(item_id: UUID, data: CaptureMap, db=Depends(get_db),
                    user=Depends(require_permission(Permissions.DAILY_LOGS_APPROVE))):
    return ApiResponse.success(data=await CaptureService.map_item(db, item_id, data, user))


@items_router.post("/{item_id}/confirm-clue")
async def confirm_clue(item_id: UUID, data: CaptureClueConfirm, db=Depends(get_db),
                       user=Depends(require_permission(Permissions.ISSUES_DISCOVER))):
    from app.services.capture_clue_service import CaptureClueService
    return ApiResponse.success(data=await CaptureClueService.confirm(db, item_id, data, user))


@items_router.post("/{item_id}/reject-clue")
async def reject_clue(item_id: UUID, data: CaptureClueReject, db=Depends(get_db),
                      user=Depends(require_permission(Permissions.ISSUES_DISCOVER))):
    from app.services.capture_clue_service import CaptureClueService
    return ApiResponse.success(data=await CaptureClueService.reject(db, item_id, data, user))
