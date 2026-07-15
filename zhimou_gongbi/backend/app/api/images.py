from uuid import UUID
"""影像管理路由 — /images upload/list/detail/file/thumbnail（注入项目过滤 + 越权校验）"""
import os
from typing import List, Optional

from fastapi import APIRouter, Depends, UploadFile, File, Form, Query
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.dependencies import get_db, get_current_user, get_current_user_flexible
from app.core.permissions import effective_project_id, assert_project_access, require_admin
from app.models.user import User, UserRole
from app.models.image import SiteImage, CaptureMethod, RecognitionStatus
from app.models.workpoint import Workpoint
from app.core.exceptions import NotFoundException, ValidationException, ForbiddenException
from app.schemas.common import ApiResponse
from app.schemas.image import ImageMetadataUpdate
from app.services.image_service import ImageService

router = APIRouter()
image_service = ImageService()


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
    start_date: Optional[str] = Query(None, description="上传起始日期 YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="上传结束日期 YYYY-MM-DD（含当天）"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """影像列表（注入后端强制 project 过滤）"""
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
    files: List[UploadFile] = File(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """批量上传影像（工点可选；未选工点时归入指定项目根级）"""
    # 工点可选：传了则校验归属；不传则需要指定项目
    wp = None
    if workpoint_id:
        wp = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
        if not wp:
            raise NotFoundException("工点不存在")
        if user.role != UserRole.admin:
            await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
        eff_project_id = wp.project_id
    else:
        # 未选工点：admin 用前端传的 project_id；非 admin 用自身归属
        eff_project_id = project_id if user.role == UserRole.admin else user.project_id
        if user.role != UserRole.admin:
            await assert_project_access(user, str(eff_project_id) if eff_project_id else None, db)
        if not eff_project_id:
            raise ValidationException("请先选择项目或工点后再上传")

    file_data = []
    for f in files:
        content = await f.read()
        file_data.append((f.filename, content))
    result = await image_service.upload_images(
        file_data, workpoint_id, part_id, capture_method, str(user.id), db,
        project_name=wp.name if wp else None,
        project_id=str(eff_project_id) if eff_project_id else None,
    )
    return ApiResponse.success(data=result, message=f"成功上传 {len(result)} 张影像")


@router.get("/{image_id}")
async def get_image(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """影像详情（越权 403）"""
    image = await image_service.get_image(image_id, db)
    await assert_project_access(user, image.get("project_id"), db)
    return ApiResponse.success(data=image)


@router.patch("/{image_id}")
async def update_image(
    image_id: str,
    data: ImageMetadataUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """更新影像元数据（越权 403）"""
    image = await image_service.get_image(image_id, db)
    await assert_project_access(user, image.get("project_id"), db)
    result = await image_service.update_image(image_id, data, db)
    return ApiResponse.success(data=result, message="影像元数据更新成功")


@router.delete("/{image_id}")
async def delete_image(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """删除影像（管理员可删所有；普通用户仅可删除自己上传的影像）"""
    image = await image_service.get_image(image_id, db)
    # admin 全局可删
    if user.role != UserRole.admin:
        # 非 admin：上传者本人可删
        if str(getattr(user, 'id', '')) != str(image.get('uploaded_by', '')):
            raise ForbiddenException("仅可删除自己上传的影像，或联系管理员")
    await image_service.delete_image(image_id, db)
    return ApiResponse.success(message="影像删除成功")


@router.get("/{image_id}/file")
async def get_image_file(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user_flexible),
):
    """获取原图（支持 Header Bearer 或 query ?t=token，用于 <img> 标签）"""
    image = await image_service.get_image(image_id, db)
    await assert_project_access(user, image.get("project_id"), db)
    file_path = image.get("file_path", "")
    if file_path and os.path.exists(file_path):
        return FileResponse(file_path)
    return ApiResponse.error(message="文件不存在", code=404)


@router.get("/{image_id}/thumbnail")
async def get_thumbnail(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user_flexible),
):
    """获取缩略图（支持 Header Bearer 或 query ?t=token，用于 <img> 标签）"""
    image = await image_service.get_image(image_id, db)
    await assert_project_access(user, image.get("project_id"), db)
    thumb_path = image.get("thumbnail_path") or image.get("file_path", "")
    if thumb_path and os.path.exists(thumb_path):
        return FileResponse(thumb_path)
    return ApiResponse.error(message="缩略图不存在", code=404)


@router.get("/{image_id}/related-logs")
async def get_related_logs(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """影像关联的日报列表（溯源，越权 403）"""
    image = await image_service.get_image(image_id, db)
    await assert_project_access(user, image.get("project_id"), db)
    result = await image_service.get_related_logs(image_id, db)
    return ApiResponse.success(data=result)
