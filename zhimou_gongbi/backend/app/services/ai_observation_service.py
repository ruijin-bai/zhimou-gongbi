"""AIObservationService —— AI 观察留存、字段引用与人工确认（T11）

## 四条硬边界（01 §8 / R03 / R04 / R16）

1. **只追加**：识别尝试落成新观察，不覆盖任何旧观察，尤其不覆盖已被正式记录引用过的。
2. **只作建议**：`sufficiency`、`contradictions` 是建议；确认前**不得**进入实绩。
3. **不编置信度**：模型没给就不写；这里也不做任何"取平均/凑一个"的动作。
4. **失败留痕**：模型失败记为 `status=failed` 并保留错误码，人工通路不受影响。

确认动作单独留痕：`unknown=True` 表示"看不清/无法判断"，与"填了 0"严格区分 ——
把"看不清"当成 0 是这类系统最常见的隐性造假。
"""
import hashlib
import json
import logging
from datetime import datetime
from typing import Dict, List, Optional, Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException, NotFoundException, ValidationException
from app.core.time_utils import utcnow_naive
from app.models.ai_observation import (
    AIObservation, ObservationFieldConfirmation, ObservationStatus,
)

logger = logging.getLogger(__name__)

# 需要**人工确认**才能进入实绩的关键字段（R04：AI 估计工程量未经确认不得发布）
REQUIRES_CONFIRMATION = (
    "construction_part", "process", "personnel", "machinery",
    "materials", "completion_status", "issues",
    "personnel_count", "machinery_count", "quantity_done", "quantity_unit",
)


def _dump(value) -> Optional[str]:
    return None if value is None else json.dumps(value, ensure_ascii=False, sort_keys=True)


def _load(value, default):
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


class AIObservationService:
    # ------------------------------------------------------------------ #
    # 留存
    # ------------------------------------------------------------------ #

    @staticmethod
    async def record_attempt(
        db: AsyncSession,
        *,
        project_id: str,
        job_id: str,
        attempt: int = 1,
        primary_image_id: Optional[str] = None,
        input_images: Optional[Sequence[dict]] = None,
        provider: Optional[str] = None,
        model_name: Optional[str] = None,
        prompt_version: Optional[str] = None,
        prompt_text: Optional[str] = None,
        fields: Optional[dict] = None,
        field_citations: Optional[dict] = None,
        rationale: Optional[str] = None,
        sufficiency: Optional[dict] = None,
        contradictions: Optional[Sequence[dict]] = None,
        suggested_actions: Optional[Sequence[dict]] = None,
        failure_code: Optional[str] = None,
        failure_reason: Optional[str] = None,
        daily_log_id: Optional[str] = None,
    ) -> AIObservation:
        """记录一次识别尝试。

        `input_images` = `[{"id": ..., "sha256": ...}, ...]`，用于固定"看的是哪一版原件"。
        模型失败时传 `failure_code`，本方法会记成 `failed` 而不是伪造成空结果。
        """
        existing = (
            await db.execute(select(AIObservation).where(AIObservation.job_id == job_id))
        ).scalars().first()
        if existing is not None:
            # 同一 job 只允许一条观察（重试是新 job）。重复上报返回既有行，不覆盖。
            return existing

        image_ids = [str(item.get("id")) for item in (input_images or []) if item.get("id")]
        sha_map = {str(item.get("id")): item.get("sha256") for item in (input_images or []) if item.get("id")}
        prompt_hash = None
        if prompt_text:
            prompt_hash = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()[:32]

        failed = bool(failure_code or failure_reason)
        observation = AIObservation(
            project_id=project_id,
            job_id=job_id,
            attempt=attempt,
            primary_image_id=primary_image_id or (image_ids[0] if image_ids else None),
            input_image_ids=_dump(image_ids) if image_ids else None,
            input_image_sha256=_dump(sha_map) if sha_map else None,
            provider=provider,
            model_name=model_name,
            prompt_version=prompt_version,
            prompt_hash=prompt_hash,
            fields=_dump(fields) if fields else None,
            field_citations=_dump(field_citations) if field_citations else None,
            rationale=rationale,
            sufficiency=_dump(sufficiency) if sufficiency else None,
            contradictions=_dump(list(contradictions)) if contradictions else None,
            suggested_actions=_dump(list(suggested_actions)) if suggested_actions else None,
            status=ObservationStatus.failed if failed else ObservationStatus.pending,
            failure_code=failure_code,
            failure_reason=failure_reason,
            daily_log_id=daily_log_id,
        )
        db.add(observation)
        await db.flush()
        if failed:
            logger.info("AI 观察记录为失败：job=%s code=%s", job_id, failure_code)
        return observation

    @staticmethod
    async def reference_from_daily_log(
        db: AsyncSession, *, observation_id: str, daily_log_id: str
    ) -> AIObservation:
        """正式记录引用该观察：打上引用时间，此后该观察进入"不得覆盖"状态。"""
        observation = await AIObservationService.get_observation(db, observation_id, lock=True)
        if observation.status == ObservationStatus.failed:
            raise ConflictException("失败的识别观察不能被正式记录引用")
        if observation.status == ObservationStatus.rejected:
            raise ConflictException("已被判定不可用的识别观察不能被正式记录引用")
        if observation.daily_log_id and str(observation.daily_log_id) != str(daily_log_id):
            raise ConflictException("该观察已被另一条日报引用，不能改挂到别的日报")
        observation.daily_log_id = daily_log_id
        observation.referenced_at = observation.referenced_at or utcnow_naive()
        await db.flush()
        return observation

    @staticmethod
    async def get_observation(db: AsyncSession, observation_id: str, *, lock: bool = False) -> AIObservation:
        query = select(AIObservation).where(AIObservation.id == observation_id)
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        observation = (await db.execute(query)).scalars().first()
        if observation is None:
            raise NotFoundException("AI 观察不存在")
        return observation

    # ------------------------------------------------------------------ #
    # 确认
    # ------------------------------------------------------------------ #

    @staticmethod
    async def _confirm_fields(
        db: AsyncSession,
        *,
        observation_id: str,
        decisions: Sequence[dict],
        actor_id: str,
        actor_name: Optional[str] = None,
    ) -> dict:
        """字段级人工确认。`decisions = [{field_key, confirmed_value, unknown?, note?}]`。

        - 与 AI 值不同 → `is_modified=True`（可统计"AI 字段修改率"）；
        - `unknown=True` → 记为无法判断，聚合按未知处理，**不写 0**；
        - 确认的是 AI 没提过的字段：允许（现场补充是常态），但 `ai_value` 留空以便区分。
        - AI 自己不能调用这个入口（只有人工动作会带 actor_id）。
        """
        observation = await AIObservationService.get_observation(db, observation_id, lock=True)
        if observation.referenced_at is not None or observation.daily_log_id is not None:
            raise ConflictException("该观察已被日报引用，确认记录不可覆盖；请重新识别并走更正流程")
        if observation.status == ObservationStatus.failed:
            raise ConflictException("失败的识别观察没有可确认字段")
        if observation.status == ObservationStatus.rejected:
            raise ConflictException("该观察已被判定不可用，不能再确认字段")

        ai_fields = _load(observation.fields, {}) or {}
        recorded = []
        for decision in decisions:
            field_key = (decision.get("field_key") or "").strip()
            if not field_key:
                raise ValidationException("确认项缺少 field_key")
            if field_key not in REQUIRES_CONFIRMATION:
                raise ValidationException(f"字段 {field_key} 不在需确认范围内")
            unknown = bool(decision.get("unknown"))
            confirmed_value = decision.get("confirmed_value")
            if not unknown and confirmed_value is None:
                raise ValidationException(f"字段 {field_key} 既未给确认值也未标记为无法判断")

            ai_value = ai_fields.get(field_key)
            ai_text = None if ai_value is None else str(ai_value)
            confirmed_text = None if unknown else str(confirmed_value)
            is_modified = (ai_text or "").strip() != (confirmed_text or "").strip()

            row = ObservationFieldConfirmation(
                observation_id=observation.id, field_key=field_key, ai_value=ai_text,
                confirmed_value=confirmed_text, is_modified=is_modified, unknown=unknown,
                confirmed_by=actor_id, note=decision.get("note"),
            )
            db.add(row)  # 修正追加新确认；不能抹掉此前谁改过什么。
            recorded.append((row, unknown, is_modified))

        observation.status = ObservationStatus.confirmed
        observation.updated_at = utcnow_naive()
        await db.flush()

        confirmed_values = {}
        unknown_fields = []
        modified_fields = []
        for row, unknown, is_modified in recorded:
            if unknown:
                unknown_fields.append(row.field_key)
                continue
            confirmed_values[row.field_key] = row.confirmed_value
            if is_modified:
                modified_fields.append(row.field_key)

        return {
            "observation_id": str(observation.id),
            "status": observation.status.value,
            "confirmed_values": confirmed_values,
            "unknown_fields": sorted(unknown_fields),
            "modified_fields": sorted(modified_fields),
            "confirmed_by": actor_id,
            "actor_name": actor_name,
        }

    @staticmethod
    async def confirm_fields(db: AsyncSession, **kwargs) -> dict:
        async with db.begin_nested():
            return await AIObservationService._confirm_fields(db, **kwargs)

    @staticmethod
    async def reject(db: AsyncSession, *, observation_id: str, reason: str, actor_id: str) -> AIObservation:
        if not (reason or "").strip():
            raise ValidationException("判定 AI 观察不可用必须写明原因")
        observation = await AIObservationService.get_observation(db, observation_id, lock=True)
        if observation.daily_log_id is not None or observation.referenced_at is not None:
            raise ConflictException("该观察已被正式记录引用，不能标记为不可用（需走更正流程）")
        observation.status = ObservationStatus.rejected
        observation.failure_reason = reason.strip()
        observation.updated_at = utcnow_naive()
        await db.flush()
        return observation

    # ------------------------------------------------------------------ #
    # 查询与门禁
    # ------------------------------------------------------------------ #

    @staticmethod
    async def confirmation_snapshot(db: AsyncSession, observation_id: str) -> list:
        """固定草稿采用的人工修正；保留原 AI 字段，批准时逐项验证此快照。"""
        rows = (await db.execute(select(ObservationFieldConfirmation).where(
            ObservationFieldConfirmation.observation_id == observation_id
        ).order_by(ObservationFieldConfirmation.field_key, ObservationFieldConfirmation.confirmed_at,
                   ObservationFieldConfirmation.id))).scalars().all()
        return [{"id": str(row.id), "field_key": row.field_key,
                 "ai_value": row.ai_value, "confirmed_value": row.confirmed_value,
                 "unknown": bool(row.unknown), "is_modified": bool(row.is_modified),
                 "confirmed_by": str(row.confirmed_by) if row.confirmed_by else None,
                 "confirmed_at": row.confirmed_at.isoformat() if row.confirmed_at else None,
                 "note": row.note} for row in rows]

    @staticmethod
    def confirmation_map(observation: AIObservation) -> Dict[str, dict]:
        rows = observation.__dict__.get("confirmations")
        if rows is None:
            return {}
        return {
            row.field_key: {
                "confirmed_value": row.confirmed_value,
                "unknown": bool(row.unknown),
                "is_modified": bool(row.is_modified),
                "confirmed_at": row.confirmed_at.isoformat() if row.confirmed_at else None,
            }
            for row in sorted(rows, key=lambda r: (r.confirmed_at, str(r.id)))
        }

    @staticmethod
    async def confirmed_values(db: AsyncSession, observation_id: str) -> Dict[str, dict]:
        """取某个观察的已确认字段（供日报/实绩使用）。未确认的字段**不返回**。"""
        rows = (
            await db.execute(
                select(ObservationFieldConfirmation).where(
                    ObservationFieldConfirmation.observation_id == observation_id
                ).order_by(ObservationFieldConfirmation.confirmed_at, ObservationFieldConfirmation.id)
            )
        ).scalars().all()
        return {
            row.field_key: {
                "value": row.confirmed_value,
                "unknown": bool(row.unknown),
                "is_modified": bool(row.is_modified),
            }
            for row in rows
        }

    @staticmethod
    async def assert_quantity_releasable(db: AsyncSession, observation_id: str) -> dict:
        """发布前的门禁：AI 的工程量必须已人工确认，且不能是"无法判断"。

        返回确认值；不满足则抛错。**AI 不能自己满足这条门禁。**
        """
        values = await AIObservationService.confirmed_values(db, observation_id)
        quantity = values.get("quantity_done")
        unit = values.get("quantity_unit")
        if quantity is None:
            raise ValidationException(
                "AI 估计的工程量尚未经人工确认，不能发布为实绩（R04）"
            )
        if quantity.get("unknown"):
            raise ValidationException("该图片的工程量被确认为'无法判断'，不能据此发布实绩")
        if unit is None or unit.get("unknown") or not (unit.get("value") or "").strip():
            raise ValidationException("工程量有值但单位未确认，不能发布实绩（数量与单位必须成对）")
        return {"quantity_done": quantity.get("value"), "quantity_unit": unit.get("value")}

    @staticmethod
    def to_dict(observation: AIObservation) -> dict:
        return {
            "id": str(observation.id),
            "project_id": str(observation.project_id) if observation.project_id else None,
            "job_id": str(observation.job_id),
            "attempt": observation.attempt,
            "primary_image_id": str(observation.primary_image_id) if observation.primary_image_id else None,
            "input_image_ids": _load(observation.input_image_ids, []),
            "input_image_sha256": _load(observation.input_image_sha256, {}),
            "provider": observation.provider,
            "model_name": observation.model_name,
            "prompt_version": observation.prompt_version,
            "prompt_hash": observation.prompt_hash,
            "fields": _load(observation.fields, {}),
            "field_citations": _load(observation.field_citations, {}),
            "rationale": observation.rationale,
            "sufficiency": _load(observation.sufficiency, None),
            "contradictions": _load(observation.contradictions, []),
            "suggested_actions": _load(observation.suggested_actions, []),
            "status": observation.status.value if observation.status else None,
            "failure_code": observation.failure_code,
            "failure_reason": observation.failure_reason,
            "daily_log_id": str(observation.daily_log_id) if observation.daily_log_id else None,
            "referenced_at": observation.referenced_at.isoformat() if observation.referenced_at else None,
            "is_referenced": observation.daily_log_id is not None,
            "created_at": observation.created_at.isoformat() if observation.created_at else None,
            "confirmations": {
                key: value for key, value in (AIObservationService.confirmation_map(observation) or {}).items()
            },
        }

    @staticmethod
    async def list_for_image(db: AsyncSession, *, image_id: str, limit: int = 20) -> List[dict]:
        """某影像的全部识别尝试（**历史都返回**，不返回"最新一条"糊弄人）。"""
        from sqlalchemy.orm import selectinload

        rows = (
            await db.execute(
                select(AIObservation)
                .options(selectinload(AIObservation.confirmations))
                .where(AIObservation.primary_image_id == image_id)
                .order_by(AIObservation.created_at.desc())
                .limit(limit)
            )
        ).scalars().all()
        return [AIObservationService.to_dict(row) for row in rows]
