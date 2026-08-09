"""DailyLogService — 日报 CRUD + 状态流转 + 影像绑定"""
import json
import logging
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundException, ValidationException
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.image import SiteImage
from app.models.operation_log import OperationLog
from app.schemas.daily_log import DailyLogCreate, DailyLogUpdate
from app.services.recognition_service import RecognitionService

logger = logging.getLogger(__name__)


class DailyLogService:
    """日报服务"""

    @staticmethod
    async def list_daily_logs(
        db: AsyncSession,
        page: int = 1,
        page_size: int = 20,
        workpoint_id: Optional[str] = None,
        status: Optional[DailyLogStatus] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> dict:
        """日报列表（分页+筛选）"""
        query = select(DailyLog).order_by(DailyLog.date.desc())
        count_query = select(func.count()).select_from(DailyLog)

        if project_id:
            query = query.where(DailyLog.project_id == project_id)
            count_query = count_query.where(DailyLog.project_id == project_id)
        if workpoint_id:
            query = query.where(DailyLog.workpoint_id == workpoint_id)
            count_query = count_query.where(DailyLog.workpoint_id == workpoint_id)
        if status:
            query = query.where(DailyLog.status == status)
            count_query = count_query.where(DailyLog.status == status)

        total_result = await db.execute(count_query)
        total = total_result.scalar()

        result = await db.execute(query.offset((page - 1) * page_size).limit(page_size))
        logs = result.scalars().all()

        # 获取每个日报的影像数
        items = []
        for log in logs:
            img_count_result = await db.execute(
                select(func.count()).select_from(DailyLogImage).where(DailyLogImage.daily_log_id == log.id)
            )
            img_count = img_count_result.scalar()
            items.append(_log_to_dict(log, img_count))

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    @staticmethod
    async def create_daily_log(data: DailyLogCreate, user_id: str, db: AsyncSession) -> dict:
        """创建日报草稿"""
        # 查询工点获取 project_id
        from app.models.workpoint import Workpoint
        wp_result = await db.execute(select(Workpoint).where(Workpoint.id == data.workpoint_id))
        workpoint = wp_result.scalar_one_or_none()
        if not workpoint:
            raise NotFoundException("工点不存在")

        log = DailyLog(
            project_id=workpoint.project_id,
            date=data.date,
            workpoint_id=data.workpoint_id,
            weather=data.weather,
            construction_part=data.construction_part,
            process=data.process,
            personnel=data.personnel,
            machinery=data.machinery,
            materials=data.materials,
            completion=data.completion,
            issues=data.issues,
            next_day_plan=data.next_day_plan,
            status=DailyLogStatus.draft,
            created_by=user_id,
            version=1,
        )
        db.add(log)
        await db.flush()

        # 绑定影像
        if data.image_ids:
            for img_id in data.image_ids:
                assoc = DailyLogImage(daily_log_id=log.id, image_id=img_id)
                db.add(assoc)
            await db.flush()

        # 记录操作日志
        await DailyLogService._log_operation(db, str(log.id), "create", user_id, "创建日报草稿")

        logger.info("创建日报: %s (%s)", log.date, log.workpoint_id)
        return _log_to_dict(log, len(data.image_ids) if data.image_ids else 0)

    @staticmethod
    async def create_from_recognition(
        image_ids: List[str],
        workpoint_id: str,
        date: str,
        user_id: str,
        db: AsyncSession,
    ) -> dict:
        """根据识别结果生成日报草稿"""
        # 获取聚合识别结果
        draft_data = await RecognitionService.generate_daily_log_draft(image_ids, db)

        # 查询工点获取 project_id
        from app.models.workpoint import Workpoint
        wp_result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        workpoint = wp_result.scalar_one_or_none()
        project_id = workpoint.project_id if workpoint else None

        log = DailyLog(
            project_id=project_id,
            date=date,
            workpoint_id=workpoint_id,
            weather="晴",
            construction_part=draft_data.get("construction_part"),
            process=draft_data.get("process"),
            personnel=draft_data.get("personnel"),
            machinery=draft_data.get("machinery"),
            materials=draft_data.get("materials"),
            completion=draft_data.get("completion"),
            issues=draft_data.get("issues"),
            next_day_plan="待补充",
            status=DailyLogStatus.draft,
            created_by=user_id,
            version=1,
            # 试点量化埋点：标记 AI 生成 + 写入原始草稿快照（提交时对比算修改比）
            ai_generated=True,
            ai_draft_snapshot=json.dumps({
                "construction_part": draft_data.get("construction_part"),
                "process": draft_data.get("process"),
                "personnel": draft_data.get("personnel"),
                "machinery": draft_data.get("machinery"),
                "materials": draft_data.get("materials"),
                "completion": draft_data.get("completion"),
                "issues": draft_data.get("issues"),
            }, ensure_ascii=False),
        )
        db.add(log)
        await db.flush()

        # 绑定影像
        for img_id in image_ids:
            assoc = DailyLogImage(daily_log_id=log.id, image_id=img_id)
            db.add(assoc)
        await db.flush()

        await DailyLogService._log_operation(db, str(log.id), "create", user_id, "AI识别结果生成日报草稿")

        logger.info("AI生成日报草稿: %s, 影像数=%d", log.date, len(image_ids))
        return _log_to_dict(log, len(image_ids))

    @staticmethod
    async def get_daily_log(log_id: str, db: AsyncSession) -> dict:
        """日报详情"""
        result = await db.execute(
            select(DailyLog)
            .options(selectinload(DailyLog.images).selectinload(DailyLogImage.image))
            .where(DailyLog.id == log_id)
        )
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")

        data = _log_to_dict(log, len(log.images))
        data["images"] = [
            {
                "id": str(assoc.image.id),
                "original_filename": assoc.image.original_filename,
                "recognition_status": assoc.image.recognition_status.value if assoc.image.recognition_status else "pending",
            }
            for assoc in log.images
        ]
        return data

    @staticmethod
    async def update_daily_log(log_id: str, data: DailyLogUpdate, user_id: str, db: AsyncSession) -> dict:
        """更新日报"""
        result = await db.execute(select(DailyLog).where(DailyLog.id == log_id))
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")

        if log.status not in (DailyLogStatus.draft, DailyLogStatus.returned):
            raise ValidationException("当前状态不允许编辑")

        for field in ["date", "workpoint_id", "weather", "construction_part", "process",
                       "personnel", "machinery", "materials", "completion", "issues", "next_day_plan",
                       "personnel_count", "machinery_count", "quantity_done", "quantity_unit",
                       "completion_percent", "daily_output_value"]:
            value = getattr(data, field, None)
            if value is not None:
                setattr(log, field, value)

        log.version += 1
        await db.flush()

        await DailyLogService._log_operation(db, str(log.id), "update", user_id, "编辑日报")
        return _log_to_dict(log)

    @staticmethod
    async def delete_daily_log(log_id: str, db: AsyncSession) -> None:
        """删除日报"""
        result = await db.execute(select(DailyLog).where(DailyLog.id == log_id))
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
        await db.delete(log)
        await db.flush()

    @staticmethod
    async def submit_daily_log(log_id: str, user_id: str, db: AsyncSession) -> dict:
        """提交复核（draft → pending_review）"""
        result = await db.execute(select(DailyLog).where(DailyLog.id == log_id))
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
        if log.status not in (DailyLogStatus.draft, DailyLogStatus.returned):
            raise ValidationException("当前状态不允许提交")

        log.status = DailyLogStatus.pending_review
        log.submitted_at = datetime.now(timezone.utc)
        await db.flush()

        await DailyLogService._log_operation(db, str(log.id), "submit", user_id, "提交复核")
        return _log_to_dict(log)

    @staticmethod
    async def approve_daily_log(log_id: str, user_id: str, db: AsyncSession) -> dict:
        """审核通过（pending_review → submitted）"""
        result = await db.execute(select(DailyLog).where(DailyLog.id == log_id))
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
        if log.status != DailyLogStatus.pending_review:
            raise ValidationException("当前状态不允许审核")

        log.status = DailyLogStatus.submitted
        await db.flush()

        await DailyLogService._log_operation(db, str(log.id), "approve", user_id, "审核通过")
        return _log_to_dict(log)

    @staticmethod
    async def return_daily_log(log_id: str, reason: str, user_id: str, db: AsyncSession) -> dict:
        """退回修改（pending_review → returned）"""
        result = await db.execute(select(DailyLog).where(DailyLog.id == log_id))
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
        if log.status != DailyLogStatus.pending_review:
            raise ValidationException("当前状态不允许退回")

        log.status = DailyLogStatus.returned
        await db.flush()

        await DailyLogService._log_operation(db, str(log.id), "return", user_id, f"退回原因: {reason}")
        return _log_to_dict(log)

    @staticmethod
    async def bind_images(log_id: str, image_ids: List[str], db: AsyncSession) -> None:
        """绑定影像"""
        for img_id in image_ids:
            # 检查是否已绑定
            existing = await db.execute(
                select(DailyLogImage).where(
                    and_(DailyLogImage.daily_log_id == log_id, DailyLogImage.image_id == img_id)
                )
            )
            if not existing.scalar_one_or_none():
                assoc = DailyLogImage(daily_log_id=log_id, image_id=img_id)
                db.add(assoc)
        await db.flush()

    @staticmethod
    async def unbind_image(log_id: str, image_id: str, db: AsyncSession) -> None:
        """解绑影像"""
        result = await db.execute(
            select(DailyLogImage).where(
                and_(DailyLogImage.daily_log_id == log_id, DailyLogImage.image_id == image_id)
            )
        )
        assoc = result.scalar_one_or_none()
        if assoc:
            await db.delete(assoc)
            await db.flush()

    @staticmethod
    async def get_bound_images(log_id: str, db: AsyncSession) -> List[dict]:
        """获取日报绑定的影像"""
        result = await db.execute(
            select(SiteImage)
            .join(DailyLogImage, DailyLogImage.image_id == SiteImage.id)
            .where(DailyLogImage.daily_log_id == log_id)
        )
        images = result.scalars().all()
        return [
            {
                "id": str(img.id),
                "original_filename": img.original_filename,
                "recognition_status": img.recognition_status.value if img.recognition_status else "pending",
                "capture_time": img.capture_time.isoformat() if img.capture_time else None,
            }
            for img in images
        ]

    @staticmethod
    async def _log_operation(db: AsyncSession, entity_id: str, action: str, operator_id: str, remark: str) -> None:
        """记录操作日志"""
        log = OperationLog(
            entity_type="daily_log",
            entity_id=entity_id,
            action=action,
            operator_id=operator_id,
            remark=remark,
        )
        db.add(log)
        await db.flush()


def _log_to_dict(log: DailyLog, image_count: int = 0) -> dict:
    """DailyLog 转 dict"""
    return {
        "id": str(log.id),
        "project_id": str(log.project_id) if log.project_id else None,
        "date": log.date.isoformat() if log.date else None,
        "workpoint_id": str(log.workpoint_id),
        "weather": log.weather,
        "construction_part": log.construction_part,
        "process": log.process,
        "personnel": log.personnel,
        "machinery": log.machinery,
        "materials": log.materials,
        "completion": log.completion,
        "issues": log.issues,
        "next_day_plan": log.next_day_plan,
        # 结构化数据字段（产值汇集与周月报汇总用）
        "personnel_count": log.personnel_count,
        "machinery_count": log.machinery_count,
        "quantity_done": float(log.quantity_done) if log.quantity_done is not None else None,
        "quantity_unit": log.quantity_unit,
        "completion_percent": log.completion_percent,
        "daily_output_value": float(log.daily_output_value) if log.daily_output_value is not None else None,
        "status": log.status.value if log.status else "draft",
        "created_by": str(log.created_by),
        "version": log.version,
        "image_count": image_count,
        "ai_generated": bool(log.ai_generated) if hasattr(log, 'ai_generated') else False,
        "created_at": log.created_at.isoformat() if log.created_at else None,
        "updated_at": log.updated_at.isoformat() if log.updated_at else None,
        "submitted_at": log.submitted_at.isoformat() if log.submitted_at else None,
    }
