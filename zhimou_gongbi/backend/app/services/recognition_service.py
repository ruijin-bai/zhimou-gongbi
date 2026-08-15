"""RecognitionService — AI 识别调度 + 结果管理 + 日报草稿生成"""
import asyncio
import logging
import os
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.factory import AIServiceFactory
from app.ai.factory import AIServiceUnavailable
from app.ai.base_provider import RecognitionElements
from app.core.exceptions import NotFoundException
from app.core.permissions import assert_project_access
from app.models.image import SiteImage, RecognitionStatus
from app.models.recognition import RecognitionResult, RecognitionSource
from app.models.workpoint import Workpoint
from app.schemas.recognition import RecognitionResultUpdate
from app.utils.video import VIDEO_EXTS, extract_video_frames

logger = logging.getLogger(__name__)

# 批量识别并发控制
MAX_CONCURRENT_RECOGNITIONS = 3

# 模型输出字段最大长度（防止异常长文本入库）
_FIELD_MAX_LEN = 2000
# 允许的来源取值（LLM 信任边界：来源必须白名单内）
_ALLOWED_SOURCES = {"ai", "rule_engine", "demo"}


def _ordered_dedup(values: List[str]) -> List[str]:
    """保序去重（替代 set() 丢序问题）"""
    return list(dict.fromkeys(values))


class RecognitionService:
    """AI 识别服务"""

    @staticmethod
    async def recognize_single(image_id: str, db: AsyncSession, user: Optional[object] = None) -> dict:
        """识别单张影像（user 非空时校验影像归属项目）"""
        # 获取影像
        result = await db.execute(
            select(SiteImage)
            .options(selectinload(SiteImage.workpoint))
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
            "capture_method": image.capture_method.value if image.capture_method else "phone",
            "capture_time": image.capture_time.isoformat() if image.capture_time else None,
        }

        # 调用识别（DEMO 模式走规则引擎；真实模式无 Key 会在此抛 AIServiceUnavailable）
        ext = os.path.splitext(image.file_path)[1].lower() if image.file_path else ""
        try:
            if ext in VIDEO_EXTS:
                # 短视频/无人机航拍：抽帧逐帧识别后聚合
                elements = await RecognitionService._recognize_video(provider, image.file_path, metadata)
            else:
                elements = await provider.recognize(image.file_path, metadata)
        except AIServiceUnavailable:
            # 明确错误，不静默降级、不伪造高置信度
            raise
        except Exception as e:
            logger.error("AI 识别调用失败，不降级: %s", e, exc_info=True)
            raise AIServiceUnavailable(f"AI 识别调用失败：{type(e).__name__}: {e}")

        # LLM 信任边界：落库前校验/清洗模型输出，过滤异常值，缺失关键字段标记待人工复核
        elements = _validate_and_sanitize(elements)

        # 保存/更新识别结果
        await RecognitionService._save_result(image_id, elements, db)

        # 更新影像状态
        image.recognition_status = RecognitionStatus.recognized
        await db.flush()

        logger.info("识别完成: image=%s, source=%s, confidence=%s, needs_review=%s",
                    image_id, elements.source, elements.confidence, elements.needs_review)
        return elements.to_dict()

    @staticmethod
    async def _recognize_video(provider, video_path: str, metadata: Dict[str, Any]) -> RecognitionElements:
        """短视频识别：ffmpeg 抽关键帧 → 逐帧调用多模态识别 → 聚合 7 要素。

        每帧结果各字段去重合并；置信度取各帧均值；任一帧成功即算成功。
        """
        frames = extract_video_frames(video_path)
        if not frames:
            raise AIServiceUnavailable("无法从视频中提取画面帧（ffmpeg 不可用或视频损坏）")

        results: List[RecognitionElements] = []
        for frame in frames:
            try:
                el = await provider.recognize(frame, metadata)
                results.append(el)
            except Exception as e:  # 单帧失败跳过，不整体失败
                logger.warning("视频帧识别失败（跳过该帧）: %s", e)
            finally:
                try:
                    os.remove(frame)
                except OSError:
                    pass

        if not results:
            raise AIServiceUnavailable("视频全部帧识别失败")

        # 聚合：各字段保序去重合并，置信度取均值
        merged = RecognitionElements(
            source=results[0].source,
            ai_provider=results[0].ai_provider,
            is_demo=results[0].is_demo,
            original_elements={**results[0].original_elements, "video_frames": len(results)},
        )
        for field in ["construction_part", "process", "personnel", "machinery",
                      "materials", "completion_status", "issues"]:
            values: List[str] = []
            for el in results:
                v = getattr(el, field)
                if v and isinstance(v, str) and v.strip():
                    values.append(v.strip())
            if values:
                setattr(merged, field, "；".join(_ordered_dedup(values)))
        merged.confidence = round(sum(r.confidence for r in results) / len(results), 3)
        return merged

    @staticmethod
    async def recognize_batch(image_ids: List[str], db: AsyncSession, user: Optional[object] = None) -> List[dict]:
        """批量识别（并发控制；user 非空时逐张校验归属）"""
        semaphore = asyncio.Semaphore(MAX_CONCURRENT_RECOGNITIONS)

        async def _recognize_with_semaphore(image_id: str) -> dict:
            async with semaphore:
                try:
                    return await RecognitionService.recognize_single(image_id, db, user)
                except Exception as e:
                    logger.error("识别失败 image=%s: %s", image_id, e, exc_info=True)
                    # F-06：异常详情仅记录日志，回显给客户端的错误码脱敏，避免泄露内部细节
                    return {"image_id": image_id, "error": "AI_RECOGNITION_FAILED"}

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
            result.is_demo = elements.is_demo
            result.needs_review = elements.needs_review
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
                is_demo=elements.is_demo,
                needs_review=elements.needs_review,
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

        # 聚合识别结果（保序去重，避免 set() 丢序）
        construction_parts = _ordered_dedup([r.construction_part for r in results if r.construction_part])
        processes = _ordered_dedup([r.process for r in results if r.process])
        personnel = _ordered_dedup([r.personnel for r in results if r.personnel])
        machinery = _ordered_dedup([r.machinery for r in results if r.machinery])
        materials = _ordered_dedup([r.materials for r in results if r.materials])
        completions = _ordered_dedup([r.completion_status for r in results if r.completion_status])
        issues = _ordered_dedup([r.issues for r in results if r.issues and r.issues != "无"])

        return {
            "construction_part": "；".join(construction_parts) if construction_parts else None,
            "process": "；".join(processes) if processes else None,
            "personnel": "；".join(personnel) if personnel else None,
            "machinery": "；".join(machinery) if machinery else None,
            "materials": "；".join(materials) if materials else None,
            "completion": "；".join(completions) if completions else None,
            "issues": "；".join(issues) if issues else "无",
        }


def _clean_text(value) -> Optional[str]:
    """清洗模型输出文本：去控制字符、限长、去首尾空白（保留换行/制表）"""
    if not isinstance(value, str):
        return value
    cleaned = "".join(
        ch for ch in value if ch in ("\n", "\t", "\r") or ord(ch) >= 0x20
    )
    return cleaned[:_FIELD_MAX_LEN].strip()


def _validate_and_sanitize(elements: RecognitionElements) -> RecognitionElements:
    """LLM 信任边界：落库前校验/清洗模型输出。

    - 字段白名单清洗（去控制字符 + 长度上限）；
    - 来源必须合法，否则降级标记待人工复核；
    - 关键字段（施工部位/工序/完成情况）全部缺失 → 标记待人工复核，
      提示前端/审核人不要直接采信模型输出。
    """
    for field in ["construction_part", "process", "personnel", "machinery",
                  "materials", "completion_status", "issues"]:
        setattr(elements, field, _clean_text(getattr(elements, field)))

    if elements.source not in _ALLOWED_SOURCES:
        elements.source = "rule_engine"
        elements.needs_review = True

    core = [elements.construction_part, elements.process, elements.completion_status]
    if all(not v for v in core):
        elements.needs_review = True

    return elements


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
            "is_demo": bool(rec.is_demo) if hasattr(rec, 'is_demo') else bool((rec.original_elements or {}).get("is_demo", False)),
            "needs_review": bool(rec.needs_review) if hasattr(rec, 'needs_review') else bool((rec.original_elements or {}).get("needs_review", False)),
            "created_at": rec.created_at.isoformat() if rec.created_at else None,
            "updated_at": rec.updated_at.isoformat() if rec.updated_at else None,
        }
