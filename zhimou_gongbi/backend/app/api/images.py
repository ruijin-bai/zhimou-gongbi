from uuid import UUID
"""影像管理路由 — /images upload/list/detail/file/thumbnail（注入项目过滤 + 越权校验）"""
import mimetypes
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


def _guess_media_type(file_type: Optional[str]) -> Optional[str]:
    """根据文件类型猜测 Content-Type，避免回传错误的媒体类型"""
    if not file_type:
        return None
    mt, _ = mimetypes.guess_type(f"x.{file_type}")
    return mt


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
        # 未选工点：基于 user_project_links 授权项目归属（废弃的 user.project_id 单值不再使用）
        # effective_project_id 内部从 user_project_links 取授权项目：admin 用前端传入值，
        # 非 admin 校验前端传入值是否在授权列表内，否则取第一个授权项目。
        eff_project_id = await effective_project_id(user, project_id, db)
        if not eff_project_id:
            if user.role == UserRole.admin:
                raise ValidationException("请先选择项目或工点后再上传")
            raise ForbiddenException("用户未分配任何项目，请联系管理员")
        if user.role != UserRole.admin:
            await assert_project_access(user, eff_project_id, db)

    # 直接将 UploadFile 列表交给 service 流式处理（避免路由层全量读入内存）
    result = await image_service.upload_images(
        files, workpoint_id, part_id, capture_method, str(user.id), db,
        project_name=wp.name if wp else None,
        project_id=str(eff_project_id) if eff_project_id else None,
    )
    return ApiResponse.success(data=result, message=f"成功上传 {len(result)} 张影像")


@router.get("/uploaders")
async def list_uploaders(
    project_id: Optional[str] = Query(None, description="归属项目ID"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """项目内去重上传人列表（权限与查看影像一致，不要求 users:view）"""
    eff = await effective_project_id(user, project_id, db)
    if not eff:
        raise ValidationException("请先选择项目")
    result = await image_service.list_uploaders(db, str(eff))
    return ApiResponse.success(data=result)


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
    return ApiResponse.error(message="文件不存在", code=404)


@router.get("/{image_id}/thumbnail")
async def get_thumbnail(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user_flexible),
):
    """获取缩略图（支持 Header Bearer 或 query ?t=token，用于 <img> 标签）"""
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
