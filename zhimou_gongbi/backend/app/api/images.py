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
from app.models.user import User, UserRole
from app.models.image import SiteImage, CaptureMethod, RecognitionStatus
from app.models.workpoint import Workpoint
from app.models.daily_log import DailyLogStatus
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


async def _assert_workpoint_in_project(
    workpoint_id: Optional[str], project_id: object, db: AsyncSession, *, field_name: str
) -> None:
    """校验影像关联的树节点存在且属于影像项目。

    ``part_id`` 是旧接口保留字段；分项树合并后仍要求它引用同项目的
    Workpoint，避免留下跨项目或悬空的 legacy ID。
    """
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
    unassigned: bool = Query(
        False,
        description="只返回未指定分项的影像（现场先拍照后填单，日报页据此把它们列入待绑候选）",
    ),
    source_kind: Optional[str] = Query(
        None, description="按来源性质筛选：real_capture/demo/synthetic/legacy_unknown",
    ),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("images:view")),
):
    """影像列表（注入后端强制 project 过滤）"""
    eff = await effective_project_id(user, project_id, db)
    result = await image_service.list_images(
        db, page, page_size, str(eff) if eff else None, workpoint_id, part_id,
        recognition_status, capture_method, uploader_id, start_date, end_date,
        unassigned=unassigned, source_kind=source_kind,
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
    idempotency_key: Optional[str] = Form(None),
    files: List[UploadFile] = File(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("images:upload")),
):
    """批量上传影像（支持手机端补充拍摄时间、备注和定位元数据）。"""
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
    # 分项可选：传了则校验归属；不传则需要指定项目
    wp = None
    if workpoint_id:
        wp = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
        if not wp:
            raise NotFoundException("分项不存在")
        if user.role != UserRole.admin:
            await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
        eff_project_id = wp.project_id
        if project_id and str(project_id) != str(eff_project_id):
            raise ValidationException("project_id 与分项所属项目不一致")
    else:
        # 未选分项：基于 user_project_links 授权项目归属（废弃的 user.project_id 单值不再使用）
        # effective_project_id 内部从 user_project_links 取授权项目：admin 用前端传入值，
        # 非 admin 校验前端传入值是否在授权列表内，否则取第一个授权项目。
        eff_project_id = await effective_project_id(user, project_id, db)
        if not eff_project_id:
            if user.role == UserRole.admin:
                raise ValidationException("请先选择项目或分项后再上传")
            raise ForbiddenException("用户未分配任何项目，请联系管理员")
        if user.role != UserRole.admin:
            await assert_project_access(user, eff_project_id, db)

    await _assert_workpoint_in_project(part_id, eff_project_id, db, field_name="施工部位")
    from app.services.collection_report_rules import reference
    rule = await reference(db, str(eff_project_id))
    if rule['payload']['require_capture_time'] and capture_time is None:
        raise ValidationException("项目采集规则要求填写拍摄时间")

    # 直接将 UploadFile 列表交给 service 流式处理（避免路由层全量读入内存）
    result = await image_service.upload_images(
        files, workpoint_id, part_id, capture_method, str(user.id), db,
        project_name=wp.name if wp else None,
        project_id=str(eff_project_id) if eff_project_id else None,
        capture_time_override=capture_time,
        remark=remark.strip() if remark else None,
        latitude=latitude,
        longitude=longitude,
        location_accuracy=location_accuracy,
        idempotency_key=idempotency_key,
    )
    from app.services.automation_dispatch import arrival
    for uploaded in result:
        await arrival(db, uploaded["id"])
    return ApiResponse.success(data=result, message=f"成功上传 {len(result)} 张影像")


@router.get("/uploaders")
async def list_uploaders(
    project_id: Optional[str] = Query(None, description="归属项目ID"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("images:view")),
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
    user: User = Depends(require_permission("images:view")),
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
    user: User = Depends(require_permission("images:upload")),
):
    """更新影像元数据（越权 403；证据链保护：已批准/待复核日报引用的影像禁止改分项）"""
    image = await image_service.get_image(image_id, db)
    await assert_project_access(user, image.get("project_id"), db)
    # 证据链保护（阶段 5 批 3）：锁定级引用 + 分项变更 → 拒绝
    if data.workpoint_id and data.workpoint_id != image.get("workpoint_id"):
        lock = await image_service.get_reference_lock(image_id, db)
        # submitted=已批准（枚举值不改；语义见 service 注释）
        # submitted=已批准（事故教训：判断用 DailyLogStatus 枚举，不用裸字符串）
        if lock in (DailyLogStatus.submitted.value, "approved"):
            raise ForbiddenException("该影像已被已批准日报引用，属正式现场证据，禁止更换分项")
        if lock == DailyLogStatus.pending_review.value:
            raise ForbiddenException("该影像正被待复核日报引用，请先退回日报后再更换分项")
    await _assert_workpoint_in_project(
        data.workpoint_id, image.get("project_id"), db, field_name="分项"
    )
    await _assert_workpoint_in_project(
        data.part_id, image.get("project_id"), db, field_name="施工部位"
    )
    result = await image_service.update_image(image_id, data, db)
    return ApiResponse.success(data=result, message="影像元数据更新成功")


@router.delete("/{image_id}")
async def delete_image(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("images:upload")),
):
    """删除影像（管理员可删所有；普通用户仅可删除自己上传的影像）"""
    image = await image_service.get_image(image_id, db)
    await assert_project_access(user, image.get("project_id"), db)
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
    user: User = Depends(require_permission("images:view")),
):
    """获取原图（需 images:view，前端以 Authorization Header + Blob 加载）"""
    image = await image_service.get_image(image_id, db, include_internal_paths=True)
    await assert_project_access(user, image.get("project_id"), db)
    from app.core.upload_paths import upload_reference_path
    file_path = upload_reference_path(image.get("file_path", ""))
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
    """获取缩略图（需 images:view，前端以 Authorization Header + Blob 加载）"""
    image = await image_service.get_image(image_id, db, include_internal_paths=True)
    await assert_project_access(user, image.get("project_id"), db)
    from app.core.upload_paths import upload_reference_path
    thumb_path = upload_reference_path(image.get("thumbnail_path") or image.get("file_path", ""))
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
    """影像关联的日报列表（溯源，越权 403）"""
    image = await image_service.get_image(image_id, db)
    await assert_project_access(user, image.get("project_id"), db)
    result = await image_service.get_related_logs(image_id, db)
    return ApiResponse.success(data=result)
