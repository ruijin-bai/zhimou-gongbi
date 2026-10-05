from datetime import date
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.dependencies import get_db
from app.core.permissions import assert_project_access, require_permission
from app.core.permission_codes import Permissions
from app.core.exceptions import NotFoundException
from app.models.user import User
from app.models.progress_basis import ProgressBasisVersion
from app.schemas.progress_basis import ProgressBasisInput
from app.schemas.common import ApiResponse
from app.services.progress_basis_service import ProgressBasisService, basis_dict
from app.services.progress_metrics_service import ProgressMetricsService
from app.services.p6_risk_service import parse_fact_cutoff

router = APIRouter()


@router.post('/bases')
async def create_progress_basis(project_id: UUID, data: ProgressBasisInput, db: AsyncSession = Depends(get_db),
                                user: User = Depends(require_permission(Permissions.P6_MANAGE))):
    await assert_project_access(user, str(project_id), db)
    return ApiResponse.success(data=await ProgressBasisService.create(db, project_id=str(project_id), data=data, actor_id=str(user.id)))


@router.get('/bases')
async def list_progress_bases(project_id: UUID, db: AsyncSession = Depends(get_db),
                              user: User = Depends(require_permission(Permissions.REPORTS_VIEW))):
    await assert_project_access(user, str(project_id), db)
    rows = (await db.execute(select(ProgressBasisVersion).where(ProgressBasisVersion.project_id == project_id)
        .order_by(ProgressBasisVersion.version_number.desc()).limit(100))).scalars().all()
    return ApiResponse.success(data={'items': [basis_dict(r) for r in rows]})


@router.get('/bases/{basis_id}')
async def progress_basis_detail(basis_id: UUID, db: AsyncSession = Depends(get_db),
                                user: User = Depends(require_permission(Permissions.REPORTS_VIEW))):
    row = await db.get(ProgressBasisVersion, str(basis_id))
    if row is None:
        raise NotFoundException('进度基准不存在')
    await assert_project_access(user, str(row.project_id), db)
    return ApiResponse.success(data=await ProgressBasisService.detail(db, row))


@router.get('/metrics')
async def progress_metrics(project_id: UUID, as_of: date, scope_key: str = Query('project', min_length=1, max_length=100),
                           fact_cutoff: str | None = None, db: AsyncSession = Depends(get_db),
                           user: User = Depends(require_permission(Permissions.REPORTS_VIEW))):
    await assert_project_access(user, str(project_id), db)
    cutoff = parse_fact_cutoff(fact_cutoff) if fact_cutoff else None
    return ApiResponse.success(data=await ProgressMetricsService.compute(db, project_id=str(project_id), as_of=as_of, scope_key=scope_key, fact_cutoff=cutoff))
