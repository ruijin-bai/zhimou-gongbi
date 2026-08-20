"""ImageService — 影像上传/列表/详情/删除/溯源"""
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import UploadFile
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.core.exceptions import NotFoundException, ValidationException
from app.models.image import SiteImage, CaptureMethod, RecognitionStatus
from app.models.workpoint import Workpoint
from app.models.daily_log import DailyLogImage, DailyLog
from app.schemas.image import ImageMetadataUpdate
from app.services.file_storage_service import LocalFileStorage
from app.utils.exif import extract_exif, get_capture_time
from app.utils.thumbnail import generate_thumbnail_from_bytes
from app.utils.video import VIDEO_EXTS, generate_video_thumbnail

logger = logging.getLogger(__name__)

# 允许的文件类型
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".mp4", ".mov"}

# 流式读取分块大小
_CHUNK_SIZE = 1024 * 1024


class ImageService:
    """影像服务"""

    def __init__(self):
        self.storage = LocalFileStorage()

    async def upload_images(
        self,
        files: List[UploadFile],
        workpoint_id: Optional[str],
        part_id: Optional[str],
        capture_method: CaptureMethod,
        uploaded_by: str,
        db: AsyncSession,
        project_name: Optional[str] = None,
        project_id: Optional[str] = None,
        capture_time_override: Optional[datetime] = None,
        remark: Optional[str] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        location_accuracy: Optional[float] = None,
    ) -> List[dict]:
        """批量上传影像（分部分项可选）

        安全：流式分块读取并边读边限大小（不一次性 await f.read() 全量再校验），
        校验扩展名 + 文件魔数（防伪造扩展名），并做基础文件名扫描。

        Args:
            files: FastAPI UploadFile 列表（由路由直接传入，避免路由层全量读入内存）
            workpoint_id: 分部分项 ID（可选）
            part_id: 施工部位ID（可选）
            capture_method: 采集方式
            uploaded_by: 上传人ID
            db: 数据库会话
            project_name: 项目/分部分项名称，用于文件存储路径
            project_id: 项目ID（未选分部分项时必传）
        """
        # 分部分项可选：传了则校验存在
        workpoint = None
        if workpoint_id:
            wp_result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
            workpoint = wp_result.scalar_one_or_none()
            if not workpoint:
                raise NotFoundException("分部分项不存在")

        # 确定目录名和归属项目
        dir_name = workpoint.name if workpoint else (project_name or "未分类")
        eff_project_id = workpoint.project_id if workpoint else project_id

        uploaded_images = []
        for upload in files:
            filename = upload.filename or "unknown"

            # 基础安全扫描：拒绝非法文件名（路径穿越 / 空字节）
            _basic_security_scan(filename)

            # 流式读取 + 边读边限大小（不一次性 await f.read() 全量）
            file_bytes = await _read_upload_stream(upload, settings.max_upload_size_bytes, filename)

            # 校验扩展名 + 文件魔数（防伪造扩展名）
            _validate_file_signature(filename, file_bytes)

            ext = os.path.splitext(filename)[1].lower()

            # 提取 EXIF
            exif_data = {}
            capture_time = None
            if ext in (".jpg", ".jpeg", ".png"):
                exif_data = extract_exif(file_bytes)
                capture_time = get_capture_time(exif_data)
            if latitude is not None and longitude is not None:
                exif_data = {
                    **exif_data,
                    "mobile_location": {
                        "latitude": latitude,
                        "longitude": longitude,
                        "accuracy": location_accuracy,
                        "source": "browser_geolocation",
                    },
                }
            # 手机浏览器现场拍摄的文件常会丢失 EXIF 时间；显式采集时间优先。
            if capture_time_override is not None:
                capture_time = capture_time_override

            # 保存文件
            capture_date = (capture_time or datetime.now(timezone.utc)).strftime("%Y-%m-%d")
            file_path = await self.storage.save_file(file_bytes, filename, dir_name, capture_date)

            # 生成缩略图（图片直读；视频用 ffmpeg 取首帧）
            thumbnail_path = None
            if ext in (".jpg", ".jpeg", ".png"):
                thumb_dir = os.path.dirname(file_path)
                thumb_name = f"thumb_{os.path.splitext(os.path.basename(file_path))[0]}.jpg"
                thumb_full = os.path.join(thumb_dir, thumb_name)
                thumbnail_path = generate_thumbnail_from_bytes(file_bytes, thumb_full)
            elif ext in VIDEO_EXTS:
                thumb_dir = os.path.dirname(file_path)
                thumb_name = f"thumb_{os.path.splitext(os.path.basename(file_path))[0]}.jpg"
                thumb_full = os.path.join(thumb_dir, thumb_name)
                thumbnail_path = generate_video_thumbnail(file_bytes, thumb_full)

            # 创建数据库记录
            image = SiteImage(
                project_id=eff_project_id,
                workpoint_id=workpoint_id,
                part_id=part_id,
                file_path=file_path,
                thumbnail_path=thumbnail_path,
                original_filename=filename,
                file_size=f"{len(file_bytes) / 1024 / 1024:.2f}MB",
                file_size_bytes=len(file_bytes),
                file_type=ext.lstrip("."),
                capture_time=capture_time,
                capture_method=capture_method,
                recognition_status=RecognitionStatus.pending,
                uploaded_by=uploaded_by,
                exif_data=exif_data,
                remark=remark,
            )
            db.add(image)
            await db.flush()
            # 预加载 uploader 关系，避免 _image_to_dict 触发懒加载在 async 上下文外报错（MissingGreenlet）
            await db.refresh(image, attribute_names=["uploader"])
            uploaded_images.append(_image_to_dict(image))

        logger.info("上传 %d 张影像到 %s", len(uploaded_images), f"分部分项 {workpoint.name}" if workpoint else "项目根级")
        return uploaded_images

    async def list_images(
        self,
        db: AsyncSession,
        page: int = 1,
        page_size: int = 20,
        project_id: Optional[str] = None,
        workpoint_id: Optional[str] = None,
        part_id: Optional[str] = None,
        recognition_status: Optional[RecognitionStatus] = None,
        capture_method: Optional[CaptureMethod] = None,
        uploader_id: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> dict:
        """影像列表（分页+筛选）"""
        query = (
            select(SiteImage)
            .options(selectinload(SiteImage.uploader))
            .order_by(SiteImage.created_at.desc())
        )
        count_query = select(func.count()).select_from(SiteImage)

        if project_id:
            query = query.where(SiteImage.project_id == project_id)
            count_query = count_query.where(SiteImage.project_id == project_id)
        if workpoint_id:
            query = query.where(SiteImage.workpoint_id == workpoint_id)
            count_query = count_query.where(SiteImage.workpoint_id == workpoint_id)
        if part_id:
            query = query.where(SiteImage.part_id == part_id)
            count_query = count_query.where(SiteImage.part_id == part_id)
        if recognition_status:
            query = query.where(SiteImage.recognition_status == recognition_status)
            count_query = count_query.where(SiteImage.recognition_status == recognition_status)
        if capture_method:
            query = query.where(SiteImage.capture_method == capture_method)
            count_query = count_query.where(SiteImage.capture_method == capture_method)
        if uploader_id:
            query = query.where(SiteImage.uploaded_by == uploader_id)
            count_query = count_query.where(SiteImage.uploaded_by == uploader_id)
        if start_date:
            try:
                start_dt = datetime.strptime(start_date, "%Y-%m-%d")
                evidence_time = func.coalesce(SiteImage.capture_time, SiteImage.created_at)
                query = query.where(evidence_time >= start_dt)
                count_query = count_query.where(evidence_time >= start_dt)
            except ValueError:
                pass
        if end_date:
            try:
                # 含 end_date 当天（次日 00:00 之前）
                end_dt = datetime.strptime(end_date, "%Y-%m-%d") + timedelta(days=1)
                evidence_time = func.coalesce(SiteImage.capture_time, SiteImage.created_at)
                query = query.where(evidence_time < end_dt)
                count_query = count_query.where(evidence_time < end_dt)
            except ValueError:
                pass

        total_result = await db.execute(count_query)
        total = total_result.scalar()

        result = await db.execute(query.offset((page - 1) * page_size).limit(page_size))
        images = result.scalars().all()

        return {
            "items": [_image_to_dict(img) for img in images],
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    async def list_uploaders(self, db: AsyncSession, project_id: str) -> List[dict]:
        """返回该项目下真正上传过影像的去重上传人（id+展示名）"""
        from app.models.user import User
        result = await db.execute(
            select(User.id, User.full_name, User.username)
            .join(SiteImage, SiteImage.uploaded_by == User.id)
            .where(SiteImage.project_id == project_id)
            .distinct()
        )
        rows = result.all()
        return [{"id": str(r.id), "name": r.full_name or r.username} for r in rows]

    async def get_image(self, image_id: str, db: AsyncSession, include_internal_paths: bool = False) -> dict:
        """影像详情

        Args:
            include_internal_paths: 是否回传 file_path/thumbnail_path（仅服务端内部取文件用，
                前端响应必须为 False，避免泄露服务器文件系统路径）
        """
        result = await db.execute(
            select(SiteImage)
            .options(
                selectinload(SiteImage.recognition_result),
                selectinload(SiteImage.uploader),
            )
            .where(SiteImage.id == image_id)
        )
        image = result.scalar_one_or_none()
        if not image:
            raise NotFoundException("影像不存在")
        data = _image_to_dict(image, include_internal_paths=include_internal_paths)
        if image.recognition_result:
            data["recognition_result"] = {
                "id": str(image.recognition_result.id),
                "construction_part": image.recognition_result.construction_part,
                "process": image.recognition_result.process,
                "personnel": image.recognition_result.personnel,
                "machinery": image.recognition_result.machinery,
                "materials": image.recognition_result.materials,
                "completion_status": image.recognition_result.completion_status,
                "issues": image.recognition_result.issues,
                "confidence": image.recognition_result.confidence,
                "source": image.recognition_result.source.value if image.recognition_result.source else "rule_engine",
                "ai_provider": image.recognition_result.ai_provider,
            }
        return data

    async def update_image(self, image_id: str, data: ImageMetadataUpdate, db: AsyncSession) -> dict:
        """更新影像元数据"""
        result = await db.execute(select(SiteImage).where(SiteImage.id == image_id))
        image = result.scalar_one_or_none()
        if not image:
            raise NotFoundException("影像不存在")

        for field in ["workpoint_id", "part_id", "capture_method", "capture_time", "remark"]:
            value = getattr(data, field, None)
            if value is not None:
                setattr(image, field, value)

        await db.flush()
        return _image_to_dict(image)

    async def delete_image(self, image_id: str, db: AsyncSession) -> None:
        """删除影像"""
        result = await db.execute(select(SiteImage).where(SiteImage.id == image_id))
        image = result.scalar_one_or_none()
        if not image:
            raise NotFoundException("影像不存在")

        # 删除文件
        if image.file_path:
            await self.storage.delete_file(image.file_path)
        if image.thumbnail_path:
            await self.storage.delete_file(image.thumbnail_path)

        await db.delete(image)
        await db.flush()

    async def get_related_logs(self, image_id: str, db: AsyncSession) -> List[dict]:
        """获取影像关联的日报列表"""
        result = await db.execute(
            select(DailyLog)
            .join(DailyLogImage, DailyLogImage.daily_log_id == DailyLog.id)
            .where(DailyLogImage.image_id == image_id)
            .order_by(DailyLog.date.desc())
        )
        logs = result.scalars().all()
        return [
            {
                "id": str(log.id),
                "date": log.date.isoformat() if log.date else None,
                "workpoint_id": str(log.workpoint_id),
                "status": log.status.value if log.status else "draft",
            }
            for log in logs
        ]


def _image_to_dict(img: SiteImage, include_internal_paths: bool = False) -> dict:
    """SiteImage 转 dict

    默认不回传 file_path/thumbnail_path（服务器文件系统路径，信息泄露风险）；
    仅当 include_internal_paths=True（服务端内部取文件接口）时返回。
    """
    data = {
        "id": str(img.id),
        "project_id": str(img.project_id) if img.project_id else None,
        "workpoint_id": str(img.workpoint_id),
        "part_id": str(img.part_id) if img.part_id else None,
        "original_filename": img.original_filename,
        "file_size": img.file_size,
        "file_size_bytes": img.file_size_bytes,
        "file_type": img.file_type,
        "capture_time": img.capture_time.isoformat() if img.capture_time else None,
        "capture_method": img.capture_method.value if img.capture_method else "phone",
        "recognition_status": img.recognition_status.value if img.recognition_status else "pending",
        "uploaded_by": str(img.uploaded_by),
        "uploader_name": (img.uploader.full_name or img.uploader.username) if img.uploader else None,
        "exif_data": img.exif_data,
        "remark": img.remark,
        "created_at": img.created_at.isoformat() if img.created_at else None,
    }
    if include_internal_paths:
        data["file_path"] = img.file_path
        data["thumbnail_path"] = img.thumbnail_path
    return data


async def _read_upload_stream(upload: UploadFile, max_bytes: int, filename: str) -> bytes:
    """流式分块读取上传文件，边读边限大小（超限制立即抛错，不先全量读入内存）"""
    data = bytearray()
    while True:
        chunk = await upload.read(_CHUNK_SIZE)
        if not chunk:
            break
        data.extend(chunk)
        if len(data) > max_bytes:
            raise ValidationException(f"文件 {filename} 超过大小限制 {settings.MAX_UPLOAD_SIZE_MB}MB")
    return bytes(data)


def _basic_security_scan(filename: str) -> None:
    """基础安全扫描：拒绝路径穿越 / 空字节文件名"""
    if not filename or "/" in filename or "\\" in filename or "\x00" in filename:
        raise ValidationException("非法的文件名")


def _validate_file_signature(filename: str, data: bytes) -> None:
    """校验扩展名 + 文件魔数（防伪造扩展名 / 内容注入）"""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationException(f"不支持的文件类型: {ext}")
    if len(data) < 4:
        raise ValidationException("文件内容为空或过小")

    header = data[:12]
    if ext in (".jpg", ".jpeg"):
        if not data[:3].startswith(b"\xff\xd8\xff"):
            raise ValidationException("JPEG 文件头校验失败（疑似伪造扩展名）")
    elif ext == ".png":
        if not data[:8].startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValidationException("PNG 文件头校验失败（疑似伪造扩展名）")
    elif ext in (".mp4", ".mov"):
        if header[4:8] != b"ftyp":
            raise ValidationException("MP4/MOV 文件头校验失败（疑似伪造扩展名）")
