"""实绩账本路由 —— /api/v1/ledger（T14 任务中心视图）

设计要点：
- 只读端点，权限沿用 reports:view（进度/实绩的查看范围与报表一致）；
- 查询口径 `as_of` / `fact_cutoff` 显式传入，不隐式用"今天"；
- 缺数据时返回 `data_gaps`，**不补零、不假装正常**。
"""
import logging
from datetime import date
from typing import Optional, List
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenException
from app.core.permission_codes import Permissions
from app.core.permissions import assert_project_access, effective_project_id, require_permission
from app.dependencies import get_db
from app.models.user import User
from app.schemas.common import ApiResponse
from app.services.fact_ledger_service import FactLedgerService
from app.schemas.fact_ledger import PlanMappingCreate, WorkTaskCreate, WorkTaskUpdate
from app.models.fact_ledger import TaskPlanMapping
from app.core.exceptions import NotFoundException
from pydantic import BaseModel, Field
from app.services.task_configuration_service import TaskConfigurationService
from app.services.p6_risk_service import parse_fact_cutoff
from app.services.ledger_statistics_service import LedgerStatisticsService
from app.core.ids import normalize_uuid

logger = logging.getLogger(__name__)
router = APIRouter()

from app.services import task_config_workflow as workflow
from app.models.task_config_change import TaskConfigChange
from sqlalchemy import select


class ConfigAction(BaseModel):
    expected_version: int = Field(ge=1)
    action: str = Field(pattern='^(edit|submit|approve|reject)$')
    payload: Optional[workflow.ChangePayload] = None
    note: str = Field(default='', max_length=500)


@router.get('/tasks/{task_id}/configuration-changes')
async def configuration_changes(task_id: UUID, db: AsyncSession = Depends(get_db),
        user: User = Depends(require_permission(Permissions.P6_VIEW))):
    await workflow.context(db, str(task_id), user)
    rows = (await db.scalars(select(TaskConfigChange).where(TaskConfigChange.task_id == str(task_id))
        .order_by(TaskConfigChange.created_at.desc()).limit(100))).all()
    return ApiResponse.success(data=[workflow.output(row) for row in rows])


@router.post('/tasks/{task_id}/configuration-changes')
async def create_configuration_change(task_id: UUID, data: workflow.ChangePayload,
        db: AsyncSession = Depends(get_db), user: User = Depends(require_permission(Permissions.P6_MANAGE))):
    return ApiResponse.success(data=await workflow.create(db, str(task_id), data, user))


@router.post('/configuration-changes/{change_id}/transition')
async def configuration_transition(change_id: UUID, data: ConfigAction,
        db: AsyncSession = Depends(get_db), user: User = Depends(require_permission(Permissions.P6_MANAGE))):
    return ApiResponse.success(data=await workflow.transition(db, str(change_id), data.expected_version,
        data.action, user, data.payload, data.note))


@router.get("/tasks/{task_id}/entries")
async def task_entries(
    task_id: UUID, project_id: UUID = Query(...), as_of: Optional[date] = None,
    fact_cutoff: Optional[str] = None, limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=100000), db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_VIEW)),
):
    """回读发布账本及冻结来源引用；不按当前日报绑定反推历史证据。"""
    project = await effective_project_id(user, project_id, db)
    if not project:
        raise ForbiddenException("无权访问该项目")
    task = await FactLedgerService.get_work_task(str(task_id), db)
    if normalize_uuid(task.project_id) != normalize_uuid(project):
        raise NotFoundException("当前项目不存在该施工任务")
    cutoff = parse_fact_cutoff(fact_cutoff) if fact_cutoff else None
    rows = await LedgerStatisticsService.read_entries(
        db, project_id=str(project), work_task_id=str(task_id), as_of=as_of,
        fact_cutoff=cutoff, limit=limit + 1, offset=offset,
    )
    return ApiResponse.success(data={
        "project_id": str(project), "work_task_id": str(task_id),
        "as_of": as_of.isoformat() if as_of else None,
        "fact_cutoff": cutoff.isoformat() if cutoff else None,
        "items": rows[:limit], "has_more": len(rows) > limit, "offset": offset,
    })


@router.get("/tasks")
async def list_work_tasks(project_id: UUID = Query(...), workpoint_id: Optional[UUID] = None,
                          include_closed: bool = False, db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_permission(Permissions.DAILY_LOGS_VIEW))):
    project = await effective_project_id(user, project_id, db)
    if not project:
        raise ForbiddenException("无权访问该项目")
    return ApiResponse.success(data=await TaskConfigurationService.list_tasks(
        db, project_id=str(project), workpoint_id=str(workpoint_id) if workpoint_id else None,
        include_closed=include_closed,
    ))


@router.post("/tasks")
async def create_work_task(data: WorkTaskCreate, db: AsyncSession = Depends(get_db),
                           user: User = Depends(require_permission(Permissions.P6_MANAGE))):
    await assert_project_access(user, str(data.project_id), db)
    return ApiResponse.success(data=await TaskConfigurationService.create_task(db, data=data, actor_id=str(user.id)))


@router.post("/plan-mappings")
async def map_work_task(data: PlanMappingCreate, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_permission(Permissions.P6_MANAGE))):
    task = await FactLedgerService.get_work_task(str(data.work_task_id), db)
    await assert_project_access(user, str(task.project_id), db)
    return ApiResponse.success(data=await TaskConfigurationService.map_plan(
        db, work_task_id=str(data.work_task_id), p6_task_id=str(data.p6_task_id),
        allocation_ratio=data.allocation_ratio, actor_id=str(user.id), note=data.note,
    ))


@router.patch("/tasks/{task_id}")
async def update_work_task(task_id: UUID, data: WorkTaskUpdate, db: AsyncSession = Depends(get_db),
                           user: User = Depends(require_permission(Permissions.P6_MANAGE))):
    task = await FactLedgerService.get_work_task(str(task_id), db)
    await assert_project_access(user, str(task.project_id), db)
    return ApiResponse.success(data=await TaskConfigurationService.update_task(
        db, task_id=str(task_id), data=data, actor_id=str(user.id),
    ))


class RemoveMappingRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@router.post("/plan-mappings/{mapping_id}/remove")
async def remove_work_mapping(mapping_id: UUID, data: RemoveMappingRequest, db: AsyncSession = Depends(get_db),
                              user: User = Depends(require_permission(Permissions.P6_MANAGE))):
    mapping = await db.get(TaskPlanMapping, str(mapping_id))
    if mapping is None:
        raise NotFoundException("计划关联不存在")
    await assert_project_access(user, str(mapping.project_id), db)
    return ApiResponse.success(data=await TaskConfigurationService.remove_plan(
        db, mapping_id=str(mapping_id), actor_id=str(user.id), reason=data.reason,
    ))


@router.get("/task-center")
async def task_center(
    project_id: UUID = Query(...),
    as_of: Optional[str] = Query(None, description="发生日期截点 YYYY-MM-DD；不传表示不按发生日期截断"),
    fact_cutoff: Optional[str] = Query(None, description="UTC日期日末或精确ISO时刻：只统计此前已入账的行"),
    work_task_id: Optional[List[UUID]] = Query(None, max_length=200),
    include_closed: bool = Query(False, description="是否包含已关闭任务"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.REPORTS_VIEW)),
):
    """以任务为中心：计划依据 + 确认实绩 + 证据 + 待办 + 数据缺口，一次给全。"""
    eff = await effective_project_id(user, project_id, db)
    if not eff:
        raise ForbiddenException("无权访问该项目")

    as_of_date = None
    if as_of:
        try:
            as_of_date = date.fromisoformat(as_of)
        except ValueError:
            return ApiResponse.error(message="as_of 格式应为 YYYY-MM-DD", code=422)
    cutoff_value = parse_fact_cutoff(fact_cutoff) if fact_cutoff else None

    data = await FactLedgerService.task_center(
        db, project_id=str(eff), as_of=as_of_date, fact_cutoff=cutoff_value,
        include_closed=include_closed,
        task_ids=[str(value) for value in work_task_id] if work_task_id is not None else None,
    )
    return ApiResponse.success(data=data)
