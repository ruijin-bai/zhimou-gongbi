from uuid import UUID
"""影像管理路由 — /images upload/list/detail/file/thumbnail（注入项目过滤 + 越权校验）"""
import mimetypes
import os
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, UploadFile, File, Form, Query
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.dependencies import get_db
from app.core.permissions import effective_project_id, assert_project_access, require_permission
from app.core.evidence_guard import assert_image_deletable
from app.models.user import User, UserRole
from app.models.image import SiteImage, CaptureMethod, RecognitionStatus
from app.models.workpoint import Workpoint
from app.core.exceptions import NotFoundException, ValidationException, ForbiddenException
from app.schemas.common import ApiResponse
from app.schemas.image import ImageMetadataUpdate
from app.services.image_service import ImageService

router = APIRouter()
image_service = ImageService()


def _guess_media_type(file_type: Optional[str]) -> Optional[str]:
    if not file_type:
        return None
    mt, _ = mimetypes.guess_type(f"x.{file_type}")
    return mt


async def _assert_workpoint_in_project(
    workpoint_id: Optional[str], project_id: object, db: AsyncSession, *, field_name: str
) -> None:
    if not workpoint_id:
        return
    node = (await db.execute(
        select(Workpoint).where(Workpoint.id == workpoint_id)
    )).scalar_one_or_none()
    if not node:
        raise NotFoundException(f"{field_name}不存在")
    if str(node.project_id) != str(project_id):
        raise ForbiddenException(f"{field_name}必须属于影像所在项目")


@router.get("")
async def list_images(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    project_id: Optional[UUID] = None,
    workpoint_id: Optional[str] = None,
    part_id: Optional[str] = None,
    recognition_status: Optional[RecognitionStatus] = None,
    capture_method: Optional[CaptureMethod] = None,
    uploader_id: Optional[str] = Query(None, description="按上传人ID筛选"),
    start_date: Optional[str] = Query(None, description="影像日期起始 YYYY-MM-DD（优先拍摄时间，否则上传时间）"),
    end_date: Optional[str] = Query(None, description="影像日期结束 YYYY-MM-DD（含当天）"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("images:view")),
):
    eff = await effective_project_id(user, project_id, db)
    result = await image_service.list_images(
        db, page, page_size, str(eff) if eff else None, workpoint_id, part_id,
        recognition_status, capture_method, uploader_id, start_date, end_date
    )
    return ApiResponse.success(data=result)


@router.post("/upload")
async def upload_images(
    workpoint_id: Optional[str] = Form(None),
    part_id: Optional[str] = Form(None),
    project_id: Optional[str] = Form(None),
    capture_method: CaptureMethod = Form(CaptureMethod.phone),
    capture_time: Optional[datetime] = Form(None),
    remark: Optional[str] = Form(None),
    latitude: Optional[float] = Form(None),
    longitude: Optional[float] = Form(None),
    location_accuracy: Optional[float] = Form(None),
    files: List[UploadFile] = File(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("images:upload")),
):
    if remark and len(remark) > 2000:
        raise ValidationException("现场备注不能超过 2000 字")
    if (latitude is None) != (longitude is None):
        raise ValidationException("定位经纬度必须同时提供")
    if latitude is not None and not -90 <= latitude <= 90:
        raise ValidationException("纬度超出有效范围")
    if longitude is not None and not -180 <= longitude <= 180:
        raise ValidationException("经度超出有效范围")
    if location_accuracy is not None and location_accuracy < 0:
        raise ValidationException("定位精度不能为负数")

    wp = None
    if workpoint_id:
        wp = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
        if not wp:
            raise NotFoundException("分部分项不存在")
        if user.role != UserRole.admin:
            await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
        eff_project_id = wp.project_id
        if project_id and str(project_id) != str(eff_project_id):
            raise ValidationException("project_id 与分部分项所属项目不一致")
    else:
        eff_project_id = await effective_project_id(user, project_id, db)
        if not eff_project_id:
            if user.role == UserRole.admin:
                raise ValidationException("请先选择项目或分部分项后再上传")
            raise ForbiddenException("用户未分配任何项目，请联系管理员")
        if user.role != UserRole.admin:
            await assert_project_access(user, eff_project_id, db)

    await _assert_workpoint_in_project(part_id, eff_project_id, db, field_name="施工部位")
    result = await image_service.upload_images(
        files, workpoint_id, part_id, capture_method, str(user.id), db,
        project_name=wp.name if wp else None,
        project_id=str(eff_project_id) if eff_project_id else None,
        capture_time_override=capture_time,
        remark=remark.strip() if remark else None,
        latitude=latitude,
        longitude=longitude,
        location_accuracy=location_accuracy,
    )
    return ApiResponse.success(data=result, message=f"成功上传 {len(result)} 张影像")


@router.get("/uploaders")
async def list_uploaders(
    project_id: Optional[str] = Query(None, description="归属项目ID"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("images:view")),
):
    eff = await effective_project_id(user, project_id, db)
    if not eff:
        raise ValidationException("请先选择项目")
    result = await image_service.list_uploaders(db, str(eff))
    return ApiResponse.success(data=result)


@router.get("/{image_id}")
async def get_image(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("images:view")),
):
    image = await image_service.get_image(image_id, db)
    await assert_project_access(user, image.get("project_id"), db)
    return ApiResponse.success(data=image)


@router.patch("/{image_id}")
async def update_image(
    image_id: str,
    data: ImageMetadataUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("images:upload")),
):
    image = await image_service.get_image(image_id, db)
    await assert_project_access(user, image.get("project_id"), db)
    await _assert_workpoint_in_project(data.workpoint_id, image.get("project_id"), db, field_name="分部分项")
    await _assert_workpoint_in_project(data.part_id, image.get("project_id"), db, field_name="施工部位")
    result = await image_service.update_image(image_id, data, db)
    return ApiResponse.success(data=result, message="影像元数据更新成功")


@router.delete("/{image_id}")
async def delete_image(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("images:upload")),
):
    """仅允许删除尚未进入日报/问题证据链的影像。"""
    image = await image_service.get_image(image_id, db)
    await assert_project_access(user, image.get("project_id"), db)
    if user.role != UserRole.admin and str(getattr(user, "id", "")) != str(image.get("uploaded_by", "")):
        raise ForbiddenException("仅可删除自己上传的影像，或联系管理员")
    await assert_image_deletable(image_id, db)
    await image_service.delete_image(image_id, db)
    return ApiResponse.success(message="未引用影像删除成功")


@router.get("/{image_id}/file")
async def get_image_file(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("images:view")),
):
    image = await image_service.get_image(image_id, db, include_internal_paths=True)
    await assert_project_access(user, image.get("project_id"), db)
    file_path = image.get("file_path", "")
    if file_path and os.path.exists(file_path):
        return FileResponse(
            file_path,
            media_type=_guess_media_type(image.get("file_type")),
            content_disposition_type="inline",
            filename=image.get("original_filename") or None,
        )
    raise NotFoundException("文件不存在")


@router.get("/{image_id}/thumbnail")
async def get_thumbnail(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("images:view")),
):
    image = await image_service.get_image(image_id, db, include_internal_paths=True)
    await assert_project_access(user, image.get("project_id"), db)
    thumb_path = image.get("thumbnail_path") or image.get("file_path", "")
    if thumb_path and os.path.exists(thumb_path):
        return FileResponse(
            thumb_path,
            media_type=_guess_media_type(image.get("file_type")) or "image/jpeg",
            content_disposition_type="inline",
            filename=image.get("original_filename") or None,
        )
    raise NotFoundException("缩略图不存在")


@router.get("/{image_id}/related-logs")
async def get_related_logs(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("images:view")),
):
    image = await image_service.get_image(image_id, db)
    await assert_project_access(user, image.get("project_id"), db)
    result = await image_service.get_related_logs(image_id, db)
    return ApiResponse.success(data=result)
