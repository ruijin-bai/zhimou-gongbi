"""Scoped scan configuration and visible operations; no field reporting forms."""
from uuid import UUID
from datetime import datetime
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from app.dependencies import get_db
from app.core.permissions import require_permission, assert_project_access
from app.core.permission_codes import Permissions
from app.core.exceptions import NotFoundException
from app.models.scan_run import ScanPolicy, ScanRun
from app.models.warning import Warning
from app.models.project import Project
from app.models.user import User
from app.models.user_project_link import UserProjectLink
from app.schemas.common import ApiResponse
from app.schemas.scan_run import ScanPolicyUpdate
from app.services.scan_run_service import ScanRunService, policy_view
from app.services import scan_scheduler

router = APIRouter()


def view(row, detailed=False):
    value = {key: str(getattr(row, key)) if getattr(row, key) is not None else None
        for key in ('id', 'project_id', 'as_of', 'fact_cutoff', 'started_at', 'finished_at', 'created_at', 'next_attempt_at')}
    for key in ('fact_cutoff', 'started_at', 'finished_at', 'created_at', 'next_attempt_at'):
        stamp = getattr(row, key)
        if stamp is not None: value[key] = stamp.isoformat() + 'Z'
    value.update({key: getattr(row, key) for key in ('rule_version', 'plan_version', 'trigger_event_id', 'state', 'attempts', 'error_code', 'result', 'retry_audit')})
    if detailed: value.update(input_snapshot=row.input_snapshot, policy_snapshot=row.policy_snapshot)
    return value


@router.get('/policy/{project_id}')
async def policy(project_id: UUID, db=Depends(get_db), user=Depends(require_permission(Permissions.COCKPIT_MANAGE))):
    await assert_project_access(user, str(project_id), db)
    project = await db.get(Project, str(project_id))
    if not project: raise NotFoundException('项目不存在')
    result = policy_view(await db.get(ScanPolicy, str(project_id)))
    result.update(scan_scheduler.status())
    result['timezone'] = project.timezone
    result['owner_candidates'] = [{'id': str(member.id), 'name': member.full_name, 'role': member.role.value}
        for member in (await db.execute(select(User).join(UserProjectLink, UserProjectLink.user_id == User.id)
            .where(UserProjectLink.project_id == str(project_id), User.is_active.is_(True)).order_by(User.full_name, User.id))).scalars()]
    result['owner_configuration_queue'] = [str(v) for v in (await db.execute(select(Warning.id).where(
        Warning.project_id == str(project_id), Warning.dedup_key.like('auto:%'), Warning.owner_id.is_(None),
        Warning.status.notin_(['closed', 'dismissed'])).order_by(Warning.created_at).limit(100))).scalars()]
    return ApiResponse.success(data=result)


@router.put('/policy/{project_id}')
async def update_policy(project_id: UUID, data: ScanPolicyUpdate, db=Depends(get_db), user=Depends(require_permission(Permissions.COCKPIT_MANAGE))):
    return ApiResponse.success(data=await ScanRunService.update_policy(db, project_id, data, user))


@router.get('')
async def list_runs(project_id: UUID, page: int = Query(1, ge=1), db=Depends(get_db), user=Depends(require_permission(Permissions.COCKPIT_MANAGE))):
    await assert_project_access(user, str(project_id), db)
    total = await db.scalar(select(func.count()).select_from(ScanRun).where(ScanRun.project_id == str(project_id)))
    rows = (await db.execute(select(ScanRun).where(ScanRun.project_id == str(project_id))
        .order_by(ScanRun.created_at.desc(), ScanRun.id).offset((page-1)*20).limit(20))).scalars().all()
    return ApiResponse.success(data={'items': [view(row) for row in rows], 'total': total, 'page': page})


@router.post('/dispatch')
async def dispatch(user=Depends(require_permission(Permissions.OPS_VIEW))):
    return ApiResponse.success(data=await scan_scheduler.dispatch_once())


@router.get('/{run_id}')
async def get_run(run_id: UUID, db=Depends(get_db), user=Depends(require_permission(Permissions.COCKPIT_MANAGE))):
    row = await db.get(ScanRun, str(run_id))
    if not row: raise NotFoundException('扫描不存在')
    await assert_project_access(user, str(row.project_id), db)
    return ApiResponse.success(data=view(row, True))


@router.post('/{run_id}/retry')
async def retry(run_id: UUID, db=Depends(get_db), user=Depends(require_permission(Permissions.OPS_VIEW))):
    return ApiResponse.success(data=view(await ScanRunService.retry(db, run_id, user)))
