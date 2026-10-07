"""RecognitionService — AI 识别调度 + 结果管理 + 日报草稿生成"""
import logging
import os
import hashlib
from time import perf_counter
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.factory import AIServiceFactory
from app.ai.factory import AIServiceUnavailable
from app.ai.base_provider import RecognitionElements
from app.ai.json_guard import RecognitionParseError
from app.ai.prompts import prompt_version
from app.core.exceptions import NotFoundException, ValidationException
from app.core.permissions import assert_project_access
from app.models.image import SiteImage, RecognitionStatus
from app.models.recognition import RecognitionResult, RecognitionSource
from app.models.workpoint import Workpoint
from app.services.recognition_job_service import RecognitionJobService
from app.services.ai_observation_service import AIObservationService, REQUIRES_CONFIRMATION
from app.config import settings
from app.schemas.recognition import RecognitionResultUpdate
from app.utils.video import VIDEO_EXTS, extract_video_frames

logger = logging.getLogger(__name__)

# 模型输出字段最大长度（防止异常长文本入库）
_FIELD_MAX_LEN = 2000
# 允许的来源取值（LLM 信任边界：来源必须白名单内）
# 唯一可采信来源：真实 AI。rule_engine/demo 不再接受（历史数据只读兼容）。
_ALLOWED_SOURCES = {"ai"}


def _ordered_dedup(values: List[str]) -> List[str]:
    """保序去重（替代 set() 丢序问题）"""
    return list(dict.fromkeys(values))


def _public_recognition_error(exc: Exception) -> str:
    """将供应商/网络异常转换为可行动且不泄露密钥或内部地址的提示。"""
    if isinstance(exc, FileNotFoundError):
        return "原始影像文件不存在或无法读取，请重新上传后再识别"
    if isinstance(exc, httpx.TimeoutException):
        return "AI 服务响应超时，请稍后重试"
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status in {401, 403}:
            return "AI 服务鉴权失败，请检查模型密钥和访问权限"
        if status == 413:
            return "影像文件过大，AI 服务拒绝处理，请压缩后重试"
        if status == 429:
            return "AI 服务繁忙，请稍后重试"
        if 500 <= status < 600:
            return "AI 服务暂时异常，请稍后重试"
        return f"AI 服务请求失败（HTTP {status}），请检查模型配置"
    if isinstance(exc, (httpx.RequestError, OSError)):
        return "无法连接 AI 服务，请检查网络或服务地址"
    return "AI 识别处理失败，请稍后重试"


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
            .with_for_update(of=SiteImage)
        )
        image = result.scalar_one_or_none()
        if not image:
            raise NotFoundException("影像不存在")
        if user is not None:
            await assert_project_access(user, str(image.project_id) if image.project_id else None, db)

        from app.services.ai_automation_policy import require_enabled
        automation = await require_enabled(db, str(image.project_id), 'recognition_enabled')
        if automation['id']:
            from app.models.recognition_job import RecognitionJob
            attempts = await db.scalar(select(func.count()).select_from(RecognitionJob).where(RecognitionJob.image_id == image.id))
            if attempts >= automation['payload']['max_attempts']:
                raise ValidationException('已达到项目策略规定的影像尝试次数上限，请人工核查或审批调整策略')

        # 构建元数据
        metadata: Dict[str, Any] = {
            "workpoint_name": image.workpoint.name if image.workpoint else "",
            "capture_method": image.capture_method.value if image.capture_method else "phone",
            "capture_time": image.capture_time.isoformat() if image.capture_time else None,
        }

        # 同步调用也必须留下任务记录：失败信息在请求事务回滚前显式提交，
        # 使运维和后续模型评测能够还原每一次实际尝试。
        from app.core.upload_paths import upload_reference_path
        located = upload_reference_path(image.file_path)
        image_sha256 = _file_sha256(located) if located and os.path.isfile(located) else None
        job = await RecognitionJobService.create(
            db,
            project_id=str(image.project_id),
            image_id=str(image.id),
            created_by=str(user.id) if user is not None and getattr(user, "id", None) else None,
            image_sha256=image_sha256,
            provider=settings.AI_PROVIDER,
            model_name=settings.AI_MODEL or None,
            prompt_version=prompt_version(),
            input_bytes=os.path.getsize(located) if located and os.path.isfile(located) else None,
        )
        started = perf_counter()
        job.automation_reference = automation

        # 调用真实识别服务。先校验原始文件，避免向用户返回不明所以的“识别失败”。
        ext = os.path.splitext(located)[1].lower() if located else ""
        try:
            if not located or not os.path.isfile(located):
                raise AIServiceUnavailable("原始影像文件不存在或无法读取，请重新上传后再识别")

            provider = AIServiceFactory.get_active_provider()
            # 配置可为空或是供应商别名；任务台账以本次实际实例的模型为准。
            job.provider = provider.get_provider_name()
            job.model_name = getattr(provider, "model", None) or job.model_name
            await db.flush()
            if ext in VIDEO_EXTS:
                # 短视频/无人机航拍：抽帧逐帧识别后聚合
                elements = await RecognitionService._recognize_video(provider, located, metadata)
            else:
                elements = await provider.recognize(located, metadata)
        except AIServiceUnavailable as exc:
            image.recognition_status = RecognitionStatus.failed
            await db.flush()
            await RecognitionJobService.fail(
                db, job, "AI_SERVICE_UNAVAILABLE", str(exc.message), _elapsed_ms(started)
            )
            await db.commit()
            raise exc
        except RecognitionParseError as exc:
            # 模型有返回但解析不出结构 —— 与"服务不可用"是**不同**的故障，
            # 必须分类记录：前者要改提示词/换模型，后者要查网络与密钥。
            # 早期实现把它静默存成"成功但字段全空"，现场只会以为"AI 没看出来"，
            # 真正的问题永远暴露不出来，评测数据也被污染。
            logger.error("模型输出无法解析 image=%s: %s", image_id, exc.message)
            image.recognition_status = RecognitionStatus.failed
            await db.flush()
            await RecognitionJobService.fail(
                db, job, "AI_OUTPUT_UNPARSABLE",
                f"{exc.message}；原文片段：{exc.raw_excerpt[:200]}",
                _elapsed_ms(started),
            )
            await db.commit()
            raise AIServiceUnavailable(
                "AI 返回内容格式异常，本次识别未产生结果（已记为失败任务，可重试）。"
                "这不是「没看出内容」，请重试或联系管理员检查模型配置。"
            ) from exc
        except Exception as e:
            logger.error("AI 识别调用失败，不降级: %s", e, exc_info=True)
            image.recognition_status = RecognitionStatus.failed
            await db.flush()
            message = _public_recognition_error(e)
            await RecognitionJobService.fail(db, job, "AI_RECOGNITION_FAILED", message, _elapsed_ms(started))
            await db.commit()
            raise AIServiceUnavailable(message)

        # LLM 信任边界：落库前校验/清洗模型输出，过滤异常值，缺失关键字段标记待人工复核
        elements = _validate_and_sanitize(elements)

        # recognition_results 是当前建议；正式依据保存在只追加的尝试历史中。
        fields = {key: getattr(elements, key, None) for key in REQUIRES_CONFIRMATION}
        await AIObservationService.record_attempt(
            db, project_id=str(job.project_id), job_id=str(job.id), attempt=job.attempt,
            primary_image_id=str(image.id),
            input_images=[{"id": str(image.id), "sha256": job.image_sha256}],
            provider=job.provider, model_name=job.model_name, prompt_version=job.prompt_version,
            fields=fields,
            field_citations={key: [str(image.id)] if _has_citable_value(key, value) else []
                            for key, value in fields.items()},
            rationale=elements.rationale,
        )

        # 保存/更新识别结果
        recognition_result_id = await RecognitionService._save_result(image_id, elements, db)

        # 更新影像状态
        image.recognition_status = RecognitionStatus.recognized
        await db.flush()
        await RecognitionJobService.succeed(db, job, recognition_result_id, _elapsed_ms(started))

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

        # 聚合：各字段保序去重合并
        return RecognitionService._merge_elements(results)

    @staticmethod
    def _merge_elements(results: List[RecognitionElements]) -> RecognitionElements:
        """多帧/多图识别结果合并（抽成独立方法以便单测直接验证口径）。

        纠错记录：早期实现用 `sum(r.confidence ...)/len` 合并置信度，
        在"模型未给置信度（None）"成为常态后必然 `TypeError`；即便不崩，
        用"部分有值"平均出一个看起来可信的数字也违反不编造原则。
        现在：**任一来源未给置信度 → 整体 None**。
        """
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

        # 置信度：任一层未给出 → 整体置 None（不拿"部分有值"平均出一个看起来可信的数）
        if all(r.confidence is not None for r in results):
            merged.confidence = round(sum(r.confidence for r in results) / len(results), 3)
        else:
            merged.confidence = None

        # 判断依据：各帧理由去重合并，让人能看到"结论是从哪几帧的哪些特征得出的"
        rationales = [r.rationale.strip() for r in results if getattr(r, "rationale", None)]
        if rationales:
            merged.rationale = " ｜ ".join(_ordered_dedup(rationales))

        # 引用来源：多帧聚合时，字段可能来自不同帧 —— 记录本次聚合覆盖的全部来源
        merged.original_elements = {
            **(merged.original_elements or {}),
            "frame_sources": [
                {"index": i, "supplier": r.ai_provider, "has_content": bool(r.process or r.completion_status)}
                for i, r in enumerate(results)
            ],
        }
        return merged

    @staticmethod
    async def recognize_batch(image_ids: List[str], db: AsyncSession, user: Optional[object] = None) -> List[dict]:
        """批量识别（逐张处理，避免并发复用同一数据库会话导致随机失败）。"""
        from app.services.ai_automation_policy import require_enabled
        unique_ids = _ordered_dedup(image_ids)
        images = (await db.scalars(select(SiteImage).where(SiteImage.id.in_(unique_ids)))).all()
        if len(images) != len(unique_ids):
            raise NotFoundException('批量识别包含不存在的影像')
        for project_id in {str(image.project_id) for image in images}:
            if user is not None:
                await assert_project_access(user, project_id, db)
            ref = await require_enabled(db, project_id, 'recognition_enabled')
            if ref['id'] and len(unique_ids) > ref['payload']['batch_limit']:
                raise ValidationException('批次超过项目AI策略上限，请拆分后重试')
        image_ids = unique_ids
        results = []
        for image_id in image_ids:
            try:
                results.append(await RecognitionService.recognize_single(image_id, db, user))
            except Exception as exc:
                logger.error("识别失败 image=%s: %s", image_id, exc, exc_info=True)
                # 回传可执行的脱敏原因；完整堆栈仅写服务端日志。
                message = exc.message if isinstance(exc, AIServiceUnavailable) else "识别服务处理失败，请稍后重试"
                results.append({"image_id": image_id, "error": "AI_RECOGNITION_FAILED", "message": message})
        return results

    @staticmethod
    async def _save_result(image_id: str, elements: RecognitionElements, db: AsyncSession) -> str:
        """保存识别结果到数据库"""
        # 检查是否已有结果
        existing = await db.execute(
            select(RecognitionResult).where(RecognitionResult.image_id == image_id)
        )
        result = existing.scalar_one_or_none()

        if result:
            # 更新现有结果
            result.rationale = getattr(elements, "rationale", None)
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
                rationale=getattr(elements, "rationale", None),
                source=RecognitionSource(elements.source),
                ai_provider=elements.ai_provider,
                original_elements=elements.original_elements,
                is_demo=elements.is_demo,
                needs_review=elements.needs_review,
            )
            db.add(result)

        await db.flush()
        return str(result.id)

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
    async def update_result(result_id: str, data: RecognitionResultUpdate, db: AsyncSession, actor_id: Optional[str] = None) -> dict:
        """更新识别结果（人工校核）"""
        result = await db.execute(
            select(RecognitionResult).where(RecognitionResult.id == result_id)
        )
        rec = result.scalar_one_or_none()
        if not rec:
            raise NotFoundException("识别结果不存在")

        from app.models.ai_observation import AIObservation
        observation = (await db.execute(select(AIObservation).where(
            AIObservation.primary_image_id == rec.image_id
        ).order_by(AIObservation.created_at.desc(), AIObservation.attempt.desc()).limit(1))).scalar_one_or_none()
        decisions = [{"field_key": field, "confirmed_value": getattr(data, field)}
                     for field in ("construction_part", "process", "personnel", "machinery", "materials", "completion_status", "issues")
                     if getattr(data, field, None) is not None]
        async with db.begin_nested():
            if observation is not None and decisions:
                if not actor_id:
                    raise ValidationException("人工修正识别结果必须记录操作者")
                # 正常旧入口也进入字段确认，不再仅修改易被重识别覆盖的当前结果。
                await AIObservationService.confirm_fields(db, observation_id=str(observation.id),
                    decisions=decisions, actor_id=actor_id)
            for decision in decisions:
                setattr(rec, decision["field_key"], decision["confirmed_value"])
            await db.flush()
        return _result_to_dict(rec)

    @staticmethod
    def get_status() -> dict:
        """获取 AI 服务状态"""
        return AIServiceFactory.get_status()

    @staticmethod
    async def generate_daily_log_draft(image_ids: List[str], db: AsyncSession) -> dict:
        """根据识别结果生成日报草稿数据"""
        from app.services.ai_automation_policy import require_enabled
        projects = (await db.scalars(select(SiteImage.project_id).where(SiteImage.id.in_(image_ids)).distinct())).all()
        automation_refs = [await require_enabled(db, str(project), 'daily_draft_enabled') for project in projects]
        # 获取所有识别结果
        results = []
        observation_refs = []
        from types import SimpleNamespace
        from app.models.ai_observation import AIObservation, ObservationStatus
        for image_id in image_ids:
            observation = (await db.execute(select(AIObservation).where(
                AIObservation.primary_image_id == image_id,
            ).order_by(AIObservation.created_at.desc(), AIObservation.attempt.desc()).limit(1))).scalar_one_or_none()
            if observation is not None:
                if observation.status in (ObservationStatus.failed, ObservationStatus.rejected):
                    raise ValidationException("所选影像最近一次识别失败或已判定不可用，请重新识别或使用人工编制；不会自动采用旧结果")
                if observation.daily_log_id:
                    raise ValidationException("所选影像的AI依据已被正式日报引用，请使用人工编制或新的识别依据")
                frozen = AIObservationService.to_dict(observation)
                fields = dict(frozen.get("fields") or {})
                confirmations = await AIObservationService.confirmation_snapshot(db, str(observation.id))
                for decision in confirmations:
                    fields[decision["field_key"]] = None if decision["unknown"] else decision["confirmed_value"]
                results.append(SimpleNamespace(image_id=image_id, rationale=observation.rationale,
                    **{key: fields.get(key) for key in ("construction_part", "process", "personnel", "machinery", "materials", "completion_status", "issues")}))
                ref = {key: frozen[key] for key in (
                    "id", "job_id", "attempt", "primary_image_id", "input_image_ids", "input_image_sha256",
                    "fields", "field_citations", "provider", "model_name", "prompt_version", "prompt_hash", "rationale",
                )}
                ref["confirmations"] = confirmations
                observation_refs.append(ref)
                continue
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
        # issues 用"无问题"归一判定，不能只比字符串"无"：
        # 英文模型返回的 "none" 同样表示没有问题，漏判会把它当成一条现场问题录进台账
        from app.ai.prompts import is_no_issue
        issues = _ordered_dedup([r.issues for r in results if not is_no_issue(r.issues)])

        # 逐字段引用：多图合成时，每个字段要能回答"这句话是哪张图看出来的"。
        # 没有引用，现场就只能整体信任或整体怀疑一份草稿。
        field_map = {
            "construction_part": "construction_part",
            "process": "process",
            "personnel": "personnel",
            "machinery": "machinery",
            "materials": "materials",
            "completion": "completion_status",
            "issues": "issues",
        }
        citations: Dict[str, List[str]] = {}
        for draft_field, rec_field in field_map.items():
            sources = [
                str(r.image_id) for r in results
                if _has_citable_value(rec_field, getattr(r, rec_field, None))
            ]
            # 去重保序
            seen = set()
            citations[draft_field] = [s for s in sources if not (s in seen or seen.add(s))]

        return {
            "construction_part": "；".join(construction_parts) if construction_parts else None,
            "process": "；".join(processes) if processes else None,
            "personnel": "；".join(personnel) if personnel else None,
            "machinery": "；".join(machinery) if machinery else None,
            "materials": "；".join(materials) if materials else None,
            "completion": "；".join(completions) if completions else None,
            "issues": "；".join(issues) if issues else "无",
            # 溯源与理由（渲染由前端决定；后端保证不编造、有则给）
            "field_citations": citations,
            "observation_refs": observation_refs,
            "automation_refs": automation_refs,
            "rationales": [
                {"image_id": str(r.image_id), "rationale": r.rationale}
                for r in results if getattr(r, "rationale", None)
            ],
        }


def _clean_text(value) -> Optional[str]:
    """清洗模型输出文本：去控制字符、限长、去首尾空白（保留换行/制表）"""
    if not isinstance(value, str):
        return value
    cleaned = "".join(
        ch for ch in value if ch in ("\n", "\t", "\r") or ord(ch) >= 0x20
    )
    return cleaned[:_FIELD_MAX_LEN].strip()


def _file_sha256(file_path: str) -> Optional[str]:
    """流式计算影像哈希；哈希失败不阻断识别，但任务台账保留空值。"""
    try:
        digest = hashlib.sha256()
        with open(file_path, "rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError as exc:
        logger.warning("无法计算影像哈希 image=%s: %s", file_path, exc)
        return None


def _has_citable_value(rec_field: str, value) -> bool:
    """该字段的取值是否值得作为"引用来源"（空值与"无问题"不算来源）。

    issues 字段要单独判：模型说"无"或"none"不代表这张图提供了问题信息，
    把它当来源会让引用列表虚增，反而降低可信度。
    """
    if value is None:
        return False
    text = str(value).strip()
    if not text:
        return False
    if rec_field == "issues":
        from app.ai.prompts import is_no_issue
        return not is_no_issue(text)
    return True


def _elapsed_ms(started: float) -> int:
    return max(0, round((perf_counter() - started) * 1000))


def _validate_and_sanitize(elements: RecognitionElements) -> RecognitionElements:
    """LLM 信任边界：落库前校验/清洗模型输出。

    - 字段白名单清洗（去控制字符 + 长度上限）；
    - 来源必须合法，否则降级标记待人工复核；
    - 关键字段（施工部位/工序/完成情况）全部缺失 → 标记待人工复核，
      提示前端/审核人不要直接采信模型输出。
    """
    for field in ["construction_part", "process", "personnel", "machinery",
                  "materials", "completion_status", "issues", "rationale"]:
        setattr(elements, field, _clean_text(getattr(elements, field)))

    if elements.source != "ai":
        # 来源不是真实 AI 一律标 unknown 并转人工复核。
        # 历史实现此处回退为 "rule_engine"，等于把不可信输出伪装成规则引擎结果，
        # 与「只呈现真实 AI 识别」的产品原则冲突，故改为诚实标注。
        elements.source = "unknown"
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
            "rationale": getattr(rec, "rationale", None),
            "source": rec.source.value if rec.source else "unknown",
            "ai_provider": rec.ai_provider,
            "original_elements": rec.original_elements,
            "is_demo": bool(rec.is_demo) if hasattr(rec, 'is_demo') else bool((rec.original_elements or {}).get("is_demo", False)),
            "needs_review": bool(rec.needs_review) if hasattr(rec, 'needs_review') else bool((rec.original_elements or {}).get("needs_review", False)),
            "created_at": rec.created_at.isoformat() if rec.created_at else None,
            "updated_at": rec.updated_at.isoformat() if rec.updated_at else None,
        }
