"""挂在 /effects 下的私有费用附件；没有公开静态路径或跨项目回退。"""
import re
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permission_codes import Permissions
from app.core.permissions import require_permission
from app.dependencies import get_db
from app.models.user import User
from app.schemas.common import ApiResponse
from app.schemas.effect_attachment import CostAttachmentReview
from app.services.effect_attachment_service import EffectAttachmentService

def _private(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(dependencies=[Depends(_private)])


@router.post("/studies/{study_id}/measurements/{measurement_id}/attachments")
async def upload_effect_attachment(
    study_id: UUID, measurement_id: UUID, request: Request,
    project_id: UUID = Query(...), file: UploadFile = File(...),
    expected_version: str = Form(...), expected_measurement_sha256: str = Form(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.EFFECTS_RECORD)),
):
    form = await request.form()
    allowed = {"file", "expected_version", "expected_measurement_sha256"}
    if set(form) - allowed or any(len(form.getlist(key)) != 1 for key in allowed):
        raise HTTPException(422, "附件表单只接受文件、研究版本和精确测量摘要，不能指定身份或路径")
    if not re.fullmatch(r"[1-9][0-9]{0,8}", expected_version):
        raise HTTPException(422, "研究版本须为明确的正整数")
    if not re.fullmatch(r"[0-9a-f]{64}", expected_measurement_sha256):
        raise HTTPException(422, "测量摘要须为完整SHA256")
    result = await EffectAttachmentService.upload(db, user, project_id, study_id, measurement_id,
        {"expected_version": int(expected_version), "expected_measurement_sha256": expected_measurement_sha256}, file)
    return ApiResponse.success(data=result)


@router.get("/studies/{study_id}/measurements/{measurement_id}/attachments")
async def list_effect_attachments(
    study_id: UUID, measurement_id: UUID, project_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db), user: User = Depends(require_permission(Permissions.EFFECTS_VIEW)),
):
    return ApiResponse.success(data=await EffectAttachmentService.list_attachments(db, user, project_id, study_id, measurement_id))


@router.get("/attachments/{attachment_id}/file")
async def download_effect_attachment(
    attachment_id: UUID, project_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db), user: User = Depends(require_permission(Permissions.EFFECTS_VIEW)),
):
    attachment = await EffectAttachmentService.download(db, user, project_id, attachment_id)
    return Response(content=attachment["bytes"], media_type=attachment["mime_type"], headers={
        "Content-Disposition": 'attachment; filename="' + attachment["filename"] + '"',
        "Cache-Control": "private, no-store", "Pragma": "no-cache", "X-Content-Type-Options": "nosniff",
    })


@router.post("/attachments/{attachment_id}/reviews")
async def review_effect_cost(
    attachment_id: UUID, data: CostAttachmentReview, project_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db), user: User = Depends(require_permission(Permissions.EFFECTS_REVIEW)),
):
    return ApiResponse.success(data=await EffectAttachmentService.review(db, user, project_id, attachment_id, data))
