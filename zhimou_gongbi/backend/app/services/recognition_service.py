"""RecognitionService — AI 识别调度 + 结果管理 + 日报草稿生成"""
import asyncio
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.factory import AIServiceFactory
from app.ai.base_provider import RecognitionElements
from app.core.exceptions import NotFoundException
from app.core.permissions import assert_project_access
from app.models.image import SiteImage, RecognitionStatus
from app.models.recognition import RecognitionResult, RecognitionSource
from app.models.workpoint import Workpoint, ConstructionPart
from app.schemas.recognition import RecognitionResultUpdate

logger = logging.getLogger(__name__)

# 批量识别并发控制
MAX_CONCURRENT_RECOGNITIONS = 3


class RecognitionService:
    """AI 识别服务"""

    @staticmethod
    async def recognize_single(image_id: str, db: AsyncSession, user: Optional[object] = None) -> dict:
        """识别单张影像（user 非空时校验影像归属项目）"""
        # 获取影像
        result = await db.execute(
            select(SiteImage)
            .options(selectinload(SiteImage.workpoint), selectinload(SiteImage.part))
            .where(SiteImage.id == image_id)
        )
        image = result.scalar_one_or_none()
        if not image:
            raise NotFoundException("影像不存在")
        if user is not None:
            await assert_project_access(user, str(image.project_id) if image.project_id else None, db)

        # 获取 AI 供应商
        provider = AIServiceFactory.get_active_provider()

        # 构建元数据
        metadata: Dict[str, Any] = {
            "workpoint_name": image.workpoint.name if image.workpoint else "",
            "part_name": image.part.name if image.part else "",
            "capture_method": image.capture_method.value if image.capture_method else "phone",
            "capture_time": image.capture_time.isoformat() if image.capture_time else None,
        }

        # 调用识别
        try:
            elements = await provider.recognize(image.file_path, metadata)
        except Exception as e:
            logger.warning("AI 识别失败，降级到规则引擎: %s", e)
            # 降级到规则引擎
            from app.ai.rule_engine import RuleEngineProvider
            fallback = RuleEngineProvider()
            elements = await fallback.recognize(image.file_path, metadata)

        # 保存/更新识别结果
        await RecognitionService._save_result(image_id, elements, db)

        # 更新影像状态
        image.recognition_status = RecognitionStatus.recognized
        await db.flush()

        logger.info("识别完成: image=%s, source=%s, confidence=%s", image_id, elements.source, elements.confidence)
        return elements.to_dict()

    @staticmethod
    async def recognize_batch(image_ids: List[str], db: AsyncSession, user: Optional[object] = None) -> List[dict]:
        """批量识别（并发控制；user 非空时逐张校验归属）"""
        semaphore = asyncio.Semaphore(MAX_CONCURRENT_RECOGNITIONS)

        async def _recognize_with_semaphore(image_id: str) -> dict:
            async with semaphore:
                try:
                    return await RecognitionService.recognize_single(image_id, db, user)
                except Exception as e:
                    logger.error("识别失败 image=%s: %s", image_id, e)
                    return {"image_id": image_id, "error": str(e)}

        tasks = [_recognize_with_semaphore(img_id) for img_id in image_ids]
        results = await asyncio.gather(*tasks)
        return results

    @staticmethod
    async def _save_result(image_id: str, elements: RecognitionElements, db: AsyncSession) -> None:
        """保存识别结果到数据库"""
        # 检查是否已有结果
        existing = await db.execute(
            select(RecognitionResult).where(RecognitionResult.image_id == image_id)
        )
        result = existing.scalar_one_or_none()

        if result:
            # 更新现有结果
            result.construction_part = elements.construction_part
            result.process = elements.process
            result.personnel = elements.personnel
            result.machinery = elements.machinery
            result.materials = elements.materials
            result.completion_status = elements.completion_status
            result.issues = elements.issues
            result.confidence = elements.confidence
            result.source = RecognitionSource(elements.source)
            result.ai_provider = elements.ai_provider
            result.original_elements = elements.original_elements
        else:
            # 创建新结果
            result = RecognitionResult(
                image_id=image_id,
                construction_part=elements.construction_part,
                process=elements.process,
                personnel=elements.personnel,
                machinery=elements.machinery,
                materials=elements.materials,
                completion_status=elements.completion_status,
                issues=elements.issues,
                confidence=elements.confidence,
                source=RecognitionSource(elements.source),
                ai_provider=elements.ai_provider,
                original_elements=elements.original_elements,
            )
            db.add(result)

        await db.flush()

    @staticmethod
    async def get_result(image_id: str, db: AsyncSession, user: Optional[object] = None) -> dict:
        """获取识别结果（user 非空时校验影像归属项目）"""
        img_result = await db.execute(select(SiteImage).where(SiteImage.id == image_id))
        image = img_result.scalar_one_or_none()
        if user is not None:
            if image is None:
                raise NotFoundException("影像不存在")
            await assert_project_access(user, str(image.project_id) if image.project_id else None, db)

        result = await db.execute(
            select(RecognitionResult).where(RecognitionResult.image_id == image_id)
        )
        rec = result.scalar_one_or_none()
        if not rec:
            raise NotFoundException("识别结果不存在")
        return _result_to_dict(rec)

    @staticmethod
    async def update_result(result_id: str, data: RecognitionResultUpdate, db: AsyncSession) -> dict:
        """更新识别结果（人工校核）"""
        result = await db.execute(
            select(RecognitionResult).where(RecognitionResult.id == result_id)
        )
        rec = result.scalar_one_or_none()
        if not rec:
            raise NotFoundException("识别结果不存在")

        for field in ["construction_part", "process", "personnel", "machinery", "materials", "completion_status", "issues"]:
            value = getattr(data, field, None)
            if value is not None:
                setattr(rec, field, value)

        await db.flush()
        return _result_to_dict(rec)

    @staticmethod
    def get_status() -> dict:
        """获取 AI 服务状态"""
        return AIServiceFactory.get_status()

    @staticmethod
    async def generate_daily_log_draft(image_ids: List[str], db: AsyncSession) -> dict:
        """根据识别结果生成日报草稿数据"""
        # 获取所有识别结果
        results = []
        for image_id in image_ids:
            r = await db.execute(
                select(RecognitionResult).where(RecognitionResult.image_id == image_id)
            )
            rec = r.scalar_one_or_none()
            if rec:
                results.append(rec)

        if not results:
            return {}

        # 聚合识别结果
        construction_parts = list(set(r.construction_part for r in results if r.construction_part))
        processes = list(set(r.process for r in results if r.process))
        personnel = list(set(r.personnel for r in results if r.personnel))
        machinery = list(set(r.machinery for r in results if r.machinery))
        materials = list(set(r.materials for r in results if r.materials))
        completions = list(set(r.completion_status for r in results if r.completion_status))
        issues = list(set(r.issues for r in results if r.issues and r.issues != "无"))

        return {
            "construction_part": "；".join(construction_parts) if construction_parts else None,
            "process": "；".join(processes) if processes else None,
            "personnel": "；".join(personnel) if personnel else None,
            "machinery": "；".join(machinery) if machinery else None,
            "materials": "；".join(materials) if materials else None,
            "completion": "；".join(completions) if completions else None,
            "issues": "；".join(issues) if issues else "无",
        }


def _result_to_dict(rec: RecognitionResult) -> dict:
    """RecognitionResult 转 dict"""
    return {
        "id": str(rec.id),
        "image_id": str(rec.image_id),
        "construction_part": rec.construction_part,
        "process": rec.process,
        "personnel": rec.personnel,
        "machinery": rec.machinery,
        "materials": rec.materials,
        "completion_status": rec.completion_status,
        "issues": rec.issues,
        "confidence": rec.confidence,
        "source": rec.source.value if rec.source else "rule_engine",
        "ai_provider": rec.ai_provider,
        "original_elements": rec.original_elements,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
        "updated_at": rec.updated_at.isoformat() if rec.updated_at else None,
    }
