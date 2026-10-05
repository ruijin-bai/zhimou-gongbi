"""Read-only historical upload preview; final business import is a separate review step."""
from pathlib import PurePath
from datetime import date
from uuid import UUID
from fastapi import APIRouter, Depends, File, Form, UploadFile, Query
from sqlalchemy import select
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.exceptions import ValidationException, NotFoundException
from app.core.permission_codes import Permissions
from app.core.permissions import assert_project_access, require_permission
from app.dependencies import get_db
from app.models.user import User
from app.schemas.common import ApiResponse
from app.services.value_workbook_parser import ValueWorkbookParser, MAX_BYTES
from app.schemas.historical_value import HistoryStageInput, HistoryActivateInput
from app.models.historical_value import HistoricalImportBatch
from app.services.historical_value_service import HistoricalValueService, batch_dict
from app.services.opening_statistics_service import OpeningStatisticsService
from app.services.p6_risk_service import parse_fact_cutoff
from app.config import settings

router = APIRouter()


async def parse_upload(file):
    name = PurePath((file.filename or "").replace("\\", "/")).name
    if not name.lower().endswith(".xlsx"):
        await file.close()
        raise ValidationException("历史预览请上传xlsx工作簿")
    try:
        content = await file.read(MAX_BYTES + 1)
        return await run_in_threadpool(ValueWorkbookParser.preview, content, file_name=name)
    finally:
        await file.close()


@router.post("/preview")
async def preview_history(project_id: UUID = Form(...), file: UploadFile = File(...),
                           db: AsyncSession = Depends(get_db), user: User = Depends(require_permission(Permissions.P6_MANAGE))):
    await assert_project_access(user, str(project_id), db)
    result = await parse_upload(file)
    return ApiResponse.success(data={**result, "project_id": str(project_id), "mode": "preview_only", "database_rows_created": 0})


@router.post('/batches')
async def stage_history(project_id: UUID = Form(...), mapping: str = Form(..., max_length=2000000), file: UploadFile = File(...),
                        db: AsyncSession = Depends(get_db), user: User = Depends(require_permission(Permissions.P6_MANAGE))):
    await assert_project_access(user, str(project_id), db)
    try:
        data = HistoryStageInput.model_validate_json(mapping)
    except ValidationError as exc:
        await file.close()
        raise ValidationException('历史映射格式无效：' + '; '.join(e['msg'] for e in exc.errors())) from exc
    preview = await parse_upload(file)  # Reparse trusted source; never accept client-authored cached facts.
    result = await HistoricalValueService.stage(db, project_id=str(project_id), data=data, preview=preview, actor_id=str(user.id))
    return ApiResponse.success(data={**result, 'activation_enabled': settings.HISTORICAL_IMPORT_APPLY_ENABLED})


@router.get('/batches')
async def history_batches(project_id: UUID, db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_permission(Permissions.P6_MANAGE))):
    await assert_project_access(user, str(project_id), db)
    rows = (await db.execute(select(HistoricalImportBatch).where(HistoricalImportBatch.project_id == project_id)
        .order_by(HistoricalImportBatch.staged_at.desc()).limit(100))).scalars().all()
    return ApiResponse.success(data={'items': [batch_dict(r) for r in rows], 'activation_enabled': settings.HISTORICAL_IMPORT_APPLY_ENABLED})


@router.get('/batches/{batch_id}')
async def history_batch(batch_id: UUID, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_permission(Permissions.P6_MANAGE))):
    row = await db.get(HistoricalImportBatch, str(batch_id))
    if row is None:
        raise NotFoundException('历史批次不存在')
    await assert_project_access(user, str(row.project_id), db)
    return ApiResponse.success(data={**batch_dict(row), 'preview': row.preview, 'activation_enabled': settings.HISTORICAL_IMPORT_APPLY_ENABLED})


@router.post('/batches/{batch_id}/activate')
async def activate_history(batch_id: UUID, data: HistoryActivateInput, db: AsyncSession = Depends(get_db),
                           user: User = Depends(require_permission(Permissions.P6_MANAGE))):
    row = await db.get(HistoricalImportBatch, str(batch_id))
    if row is None:
        raise NotFoundException('历史批次不存在')
    await assert_project_access(user, str(row.project_id), db)
    return ApiResponse.success(data=await HistoricalValueService.activate(db, batch_id=str(batch_id), data=data, actor_id=str(user.id)))


@router.get('/opening')
async def opening_snapshot(project_id: UUID, as_of: date, year: int | None = Query(None, ge=1, le=9999), fact_cutoff: str | None = None,
                           db: AsyncSession = Depends(get_db), user: User = Depends(require_permission(Permissions.REPORTS_VIEW))):
    await assert_project_access(user, str(project_id), db)
    cutoff = parse_fact_cutoff(fact_cutoff) if fact_cutoff else None
    return ApiResponse.success(data=await OpeningStatisticsService.snapshot(db, project_id=str(project_id), as_of=as_of, year=year, fact_cutoff=cutoff))


@router.get('/opening/versions')
async def opening_versions(project_id: UUID, fact_cutoff: str | None = None, db: AsyncSession = Depends(get_db),
                           user: User = Depends(require_permission(Permissions.REPORTS_VIEW))):
    await assert_project_access(user, str(project_id), db)
    cutoff = parse_fact_cutoff(fact_cutoff) if fact_cutoff else None
    rows = await HistoricalValueService.active_openings(db, str(project_id), fact_cutoff=cutoff)
    return ApiResponse.success(data={'items': [{'id': str(r.id), 'batch_id': str(r.batch_id), 'scope_key': r.scope_key,
        'version_number': r.version_number, 'cutoff_date': r.cutoff_date.isoformat(), 'currency': r.currency,
        'amount': str(r.amount) if r.amount is not None else None, 'year_allocations': r.year_allocations,
        'allocation_complete': r.allocation_complete, 'source': r.source} for r in rows]})
