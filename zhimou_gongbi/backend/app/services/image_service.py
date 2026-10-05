"""ImageService — 影像上传/列表/详情/删除/溯源"""
import hashlib
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import UploadFile
from sqlalchemy.exc import IntegrityError
from sqlalchemy import select, func, case
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.core.exceptions import ConflictException, NotFoundException, ForbiddenException, ValidationException
from app.core.source_kind import normalize_source_kind, source_kind_meta
from app.models.image import SiteImage, CaptureMethod, RecognitionStatus
from app.models.workpoint import Workpoint
from app.models.daily_log import DailyLogImage, DailyLog, DailyLogStatus
from app.schemas.image import ImageMetadataUpdate
from app.services.file_storage_service import LocalFileStorage
from app.utils.exif import extract_exif, get_capture_time
from app.utils.thumbnail import generate_thumbnail_from_bytes
from app.utils.video import VIDEO_EXTS, generate_video_thumbnail
from app.core.time_utils import utcnow_naive

logger = logging.getLogger(__name__)

# 允许的文件类型
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".mp4", ".mov"}

# 流式读取分块大小
_CHUNK_SIZE = 1024 * 1024


def _assert_same_content(existing: SiteImage, content_sha256: str) -> None:
    """同一幂等键必须对应同一份内容。

    R11：幂等键与用户、项目和载荷摘要绑定；相同键不同载荷返回冲突。
    历史记录（content_sha256 为空）不做内容比对 —— 当时没有留摘要，
    不能凭"不知道"就判用户传错了。
    """
    recorded = (existing.content_sha256 or "").strip()
    if not recorded:
        return
    if recorded != content_sha256:
        raise ConflictException(
            "该上传任务的幂等键已用于另一份影像内容（同键不同内容）。"
            "为避免覆盖或丢弃现场影像，本次上传被拒绝；请重新采集生成新的上传任务。"
        )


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
        idempotency_key: Optional[str] = None,
    ) -> List[dict]:
        """批量上传影像（分项可选）

        安全：流式分块读取并边读边限大小（不一次性 await f.read() 全量再校验），
        校验扩展名 + 文件魔数（防伪造扩展名），并做基础文件名扫描。

        Args:
            files: FastAPI UploadFile 列表（由路由直接传入，避免路由层全量读入内存）
            workpoint_id: 分项 ID（可选）
            part_id: 施工部位ID（可选）
            capture_method: 采集方式
            uploaded_by: 上传人ID
            db: 数据库会话
            project_name: 项目/分项名称，用于文件存储路径
            project_id: 项目ID（未选分项时必传）
        """
        # PG+asyncpg 严格模式：aware datetime 写 timestamp without time zone 列直接
        # TypeError（SQLite 无感）。客户端传 Z 后缀 UTC 字符串时 Pydantic 会解析成
        # aware——统一在此入口收敛为 naive-UTC（阶段 2B）。
        if capture_time_override is not None and capture_time_override.tzinfo is not None:
            capture_time_override = capture_time_override.astimezone(timezone.utc).replace(tzinfo=None)
        # 分项可选：传了则校验存在
        workpoint = None
        if workpoint_id:
            wp_result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
            workpoint = wp_result.scalar_one_or_none()
            if not workpoint:
                raise NotFoundException("分项不存在")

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

            content_sha256 = hashlib.sha256(file_bytes).hexdigest()

            # 幂等（阶段 5 影像专项）：同 idempotency_key 已入库 → 校验上下文与内容一致后返回已有记录。
            # 弱网"结果未知后重试"不产生重复 site_image 记录；并发竞态由 DB 唯一索引兜底
            # （唯一冲突 → rollback → 重查返回同一记录，两个请求都表现为幂等成功）。
            # 注意：**不能**在读取请求体之前早退，否则同键不同内容会被静默当成重放（R11 要求冲突）。
            if idempotency_key:
                dup = (await db.execute(
                    select(SiteImage).where(SiteImage.idempotency_key == idempotency_key)
                )).scalars().first()
                if dup:
                    if str(dup.project_id) != str(eff_project_id) or (
                        workpoint_id and str(dup.workpoint_id or "") != str(workpoint_id)
                    ):
                        raise ValidationException(
                            "该上传任务已归档到其它项目/分项，与本次请求不一致；请检查后重新选择分项上传"
                        )
                    _assert_same_content(dup, content_sha256)
                    await db.refresh(dup, attribute_names=["uploader", "workpoint"])
                    item = _image_to_dict(dup)
                    item["bound_daily_log_id"] = None
                    item["idempotent_replayed"] = True
                    uploaded_images.append(item)
                    continue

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
                idempotency_key=idempotency_key,
                content_sha256=content_sha256,
            )
            db.add(image)
            try:
                await db.flush()
            except IntegrityError:
                # 并发同 key：唯一索引兜底命中 → 回滚本请求并返回已创建的那条（幂等成功）
                await db.rollback()
                dup = (await db.execute(
                    select(SiteImage).where(SiteImage.idempotency_key == idempotency_key)
                )).scalars().first()
                if not dup:
                    raise
                _assert_same_content(dup, content_sha256)
                await db.refresh(dup, attribute_names=["uploader", "workpoint"])
                item = _image_to_dict(dup)
                item["bound_daily_log_id"] = None
                item["idempotent_replayed"] = True
                uploaded_images.append(item)
                logger.info("幂等键并发冲突已收敛（返回已创建记录）: %s", idempotency_key)
                continue
            # 上传即绑：现场拍完传上来就直接挂到当日该工点的日报上。
            # 以前要"上传→再回日报页勾选绑定"两步，第二次动作必然被忘（实测 161 篇日报 0 张绑定影像）。
            bound_log_id = await self._auto_bind_daily_log(
                db, image.id, workpoint_id, capture_time or utcnow_naive(),
            )
            # 预加载 uploader 关系，避免 _image_to_dict 触发懒加载在 async 上下文外报错（MissingGreenlet）
            await db.refresh(image, attribute_names=["uploader", "workpoint"])
            item = _image_to_dict(image)
            item["bound_daily_log_id"] = bound_log_id
            uploaded_images.append(item)

        logger.info("上传 %d 张影像到 %s", len(uploaded_images), f"分项 {workpoint.name}" if workpoint else "项目根级")
        return uploaded_images

    @staticmethod
    async def _auto_bind_daily_log(
        db: AsyncSession, image_id, workpoint_id: Optional[str], shot_at: datetime
    ) -> Optional[str]:
        """只自动绑定同部位、同日且归属唯一的可编辑日报。

        审核中和已批准记录的证据集合被冻结；多个工序草稿不能按位置猜归属。
        未绑定时影像仍正常归档，编制人可在正确草稿中显式选择。
        """
        if not workpoint_id:
            return None
        from app.models.daily_log import DailyLog, DailyLogImage

        shot_date = shot_at.date()
        candidates = (
            await db.execute(
                select(DailyLog).where(
                    DailyLog.workpoint_id == workpoint_id,
                    DailyLog.date == shot_date,
                    DailyLog.status.in_((DailyLogStatus.draft, DailyLogStatus.returned)),
                ).with_for_update().limit(2)
            )
        ).scalars().all()
        if len(candidates) != 1:
            return None
        log = candidates[0]
        exists = (
            await db.execute(
                select(DailyLogImage.id).where(
                    DailyLogImage.daily_log_id == log.id,
                    DailyLogImage.image_id == image_id,
                )
            )
        ).scalar_one_or_none()
        if exists:
            return str(log.id)
        db.add(DailyLogImage(daily_log_id=log.id, image_id=image_id))
        await db.flush()
        logger.info("影像 %s 自动绑定日报 %s（%s）", str(image_id)[:8], str(log.id)[:8], shot_date)
        return str(log.id)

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
        unassigned: bool = False,
        source_kind: Optional[str] = None,
    ) -> dict:
        """影像列表（分页+筛选）

        unassigned=True 时只返回**未指定分项**的影像。用途：现场先拍照后填日报，
        拍照时可能没选分项；日报页要把这类影像也列出来供绑定（绑定时补全分项）。

        source_kind：按来源性质筛选（R13）。把演示/合成影像从真实成效口径里显式摘出去。
        """
        query = (
            select(SiteImage)
            .options(selectinload(SiteImage.uploader), selectinload(SiteImage.workpoint))
            .order_by(SiteImage.created_at.desc())
        )
        count_query = select(func.count()).select_from(SiteImage)

        if project_id:
            query = query.where(SiteImage.project_id == project_id)
            count_query = count_query.where(SiteImage.project_id == project_id)
        if unassigned:
            query = query.where(SiteImage.workpoint_id.is_(None))
            count_query = count_query.where(SiteImage.workpoint_id.is_(None))
        elif workpoint_id:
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
        if source_kind:
            normalized_source = normalize_source_kind(source_kind)
            query = query.where(SiteImage.source_kind == normalized_source)
            count_query = count_query.where(SiteImage.source_kind == normalized_source)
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
                selectinload(SiteImage.workpoint),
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
                "source": image.recognition_result.source.value if image.recognition_result.source else "unknown",
                "ai_provider": image.recognition_result.ai_provider,
            }
        return data

    async def update_image(self, image_id: str, data: ImageMetadataUpdate, db: AsyncSession) -> dict:
        """更新影像元数据"""
        result = await db.execute(
            select(SiteImage)
            .where(SiteImage.id == image_id)
            .options(selectinload(SiteImage.workpoint), selectinload(SiteImage.uploader))  # dict 读两关系需预载
        )
        image = result.scalar_one_or_none()
        if not image:
            raise NotFoundException("影像不存在")

        for field in ["workpoint_id", "part_id", "capture_method", "capture_time", "remark"]:
            value = getattr(data, field, None)
            if value is not None:
                setattr(image, field, value)

        await db.flush()
        return _image_to_dict(image)

    @staticmethod
    async def get_reference_lock(image_id: str, db: AsyncSession) -> Optional[str]:
        """返回影像被日报引用的锁定级别（阶段 5 影像专项，证据链保护）。

        'approved'       被已批准日报引用（submitted 状态=已批准，正式证据，禁止删除/改分项）
        'pending_review' 被待复核日报引用（审核期间禁止变更，先退回）
        'returned'       被退回日报引用（可重新编辑，等同 draft 级）
        'draft'          被草稿日报引用（可删/可改，自动解除关联）
        None             未被任何日报引用
        """
        row = (await db.execute(
            select(DailyLog.status)
            .join(DailyLogImage, DailyLogImage.daily_log_id == DailyLog.id)
            .where(DailyLogImage.image_id == image_id)
            .order_by(
                # 锁定级别：submitted > pending_review > draft
                case(
                    (DailyLog.status == DailyLogStatus.submitted, 0),   # submitted=已批准（批准动作置位）
                    (DailyLog.status == DailyLogStatus.pending_review, 1),
                    else_=2,  # draft/returned：可编辑级
                )
            )
            .limit(1)
        )).first()
        return row[0].value if row else None

    async def delete_image(self, image_id: str, db: AsyncSession) -> None:
        """删除影像（证据链保护：已提交/待复核日报引用的影像禁止物理删除）"""
        result = await db.execute(select(SiteImage).where(SiteImage.id == image_id).with_for_update())
        image = result.scalar_one_or_none()
        if not image:
            raise NotFoundException("影像不存在")

        # Explicit shared image checks retain immutable input/observation provenance, including failures.
        # Creation holds this same image row lock, so delete cannot race a new accepted request.
        from app.models.ai_run import AIRun
        selected = await db.scalar(select(AIRun.id).where(AIRun.project_id==image.project_id,
            AIRun.capability=='image_clues',AIRun.input_snapshot['image']['id'].as_string()==str(image.id)).limit(1))
        if selected:
            raise ForbiddenException('该原件已被图像检查运行引用，须保留原观察出处；可继续人工办理')

        # 证据链保护（阶段 5 批 3）：pending_review/submitted 引用 → 禁止物理删除
        lock = await self.get_reference_lock(image_id, db)
        # ⚠️ DailyLogStatus.submitted 的真实业务语义 = 已批准（approve 置位 + output_value_published_at）。
        # 事故教训（2026-09-21）：判断必须用 DailyLogStatus 枚举对象，禁止裸字符串被误改导致守卫失效。
        if lock in (DailyLogStatus.submitted.value, DailyLogStatus.submitted):
            raise ForbiddenException(
                "该影像已被已批准日报引用，属正式现场证据，禁止删除；如需纠错请走更正流程"
            )
        if lock in (DailyLogStatus.pending_review.value, DailyLogStatus.pending_review):
            raise ForbiddenException(
                "该影像正被待复核日报引用，请先退回该日报或等待复核完成后再删除"
            )
        # draft/returned = 可编辑级：允许删除（关联行由下方显式清除）

        # 草稿引用：显式删除关联行（SQLAlchemy 关系默认置 NULL 会违反 daily_log_images.image_id NOT NULL）
        from app.models.daily_log import DailyLogImage as _DLI
        await db.execute(_DLI.__table__.delete().where(_DLI.__table__.c.image_id == image_id))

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
        "workpoint_id": str(img.workpoint_id) if img.workpoint_id else None,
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
        "workpoint_name": img.workpoint.name if img.workpoint else None,
        "exif_data": img.exif_data,
        "remark": img.remark,
        "source_kind": getattr(img, "source_kind", None) or "legacy_unknown",
        "source_kind_label": source_kind_meta(getattr(img, "source_kind", None))["label"],
        "counts_as_real": source_kind_meta(getattr(img, "source_kind", None))["counts_as_real"],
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
