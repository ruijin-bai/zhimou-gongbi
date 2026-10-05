"""Read-only historical upload preview; final business import is a separate review step."""
from pathlib import PurePath
from uuid import UUID
from fastapi import APIRouter, Depends, File, Form, UploadFile
from starlette.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.exceptions import ValidationException
from app.core.permission_codes import Permissions
from app.core.permissions import assert_project_access, require_permission
from app.dependencies import get_db
from app.models.user import User
from app.schemas.common import ApiResponse
from app.services.value_workbook_parser import ValueWorkbookParser, MAX_BYTES

router = APIRouter()


@router.post("/preview")
async def preview_history(project_id: UUID = Form(...), file: UploadFile = File(...),
                           db: AsyncSession = Depends(get_db), user: User = Depends(require_permission(Permissions.P6_MANAGE))):
    await assert_project_access(user, str(project_id), db)
    name = PurePath((file.filename or "").replace("\\", "/")).name
    if not name.lower().endswith(".xlsx"):
        raise ValidationException("历史预览请上传xlsx工作簿")
    try:
        data = await file.read(MAX_BYTES + 1)
        result = await run_in_threadpool(ValueWorkbookParser.preview, data, file_name=name)
    finally:
        await file.close()
    return ApiResponse.success(data={**result, "project_id": str(project_id), "mode": "preview_only", "database_rows_created": 0})
