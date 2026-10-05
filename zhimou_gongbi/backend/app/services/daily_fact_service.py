"""日报与施工任务、固定AI依据及实绩的单一接线层。"""
import json

from sqlalchemy import select

from app.core.exceptions import ConflictException, ForbiddenException, ValidationException
from app.core.ids import normalize_uuid
from app.core.time_utils import utcnow_naive
from app.models.ai_observation import ObservationStatus
from app.models.daily_log import DailyLogImage
from app.models.fact_ledger import ActualEntry, ActualEntryKind, WorkTaskStatus
from app.models.image import SiteImage
from app.services.ai_observation_service import AIObservationService
from app.services.fact_ledger_service import FactLedgerService
from app.services.standard_vocabulary_service import normalize_unit


class DailyFactService:
    @staticmethod
    async def validate_task(db, log, *, lock=False):
        if not log.work_task_id:
            return None
        task = await FactLedgerService.get_work_task(str(log.work_task_id), db, lock=lock)
        if normalize_uuid(task.project_id) != normalize_uuid(log.project_id):
            raise ForbiddenException("施工任务不属于日报项目")
        if normalize_uuid(task.workpoint_id) != normalize_uuid(log.workpoint_id):
            raise ValidationException("施工任务不属于日报施工部位")
        if task.status != WorkTaskStatus.open:
            raise ConflictException("施工任务已关闭，请核对归属")
        if log.quantity_done is not None:
            if not normalize_unit(task.unit):
                raise ValidationException("施工任务尚未配置计量单位，不能记录数量实绩")
            if normalize_unit(log.quantity_unit) != normalize_unit(task.unit):
                raise ValidationException("日报工程量单位与施工任务不一致，请核实；不会自动换算")
        return task

    @staticmethod
    def confirm(log, actor_id):
        custom_fields = {}
        for row in log.__dict__.get("field_values", []):
            value = next((getattr(row, key) for key in (
                "value_text", "value_number", "value_date", "value_boolean", "value_json"
            ) if getattr(row, key) is not None), None)
            if hasattr(value, "isoformat"):
                value = value.isoformat()
            elif value is not None and row.field_type == "number":
                value = str(value)
            custom_fields[row.field_key] = {"value": value, "unit": row.unit,
                "source": row.source, "confirmed_by": actor_id}
            row.is_confirmed = True
        log.confirmed_facts = {
            "version": int(log.version or 1), "confirmed_by": actor_id,
            "confirmed_at": utcnow_naive().isoformat(),
            "work_task_id": normalize_uuid(log.work_task_id),
            "quantity_done": str(log.quantity_done) if log.quantity_done is not None else None,
            "quantity_unit": normalize_unit(log.quantity_unit),
            "observation_ids": [r["id"] for r in (log.ai_observation_refs or [])],
            "custom_fields": custom_fields,
            "fields": {key: getattr(log, key) for key in (
                "weather", "crew", "construction_part", "process", "personnel", "machinery",
                "materials", "completion", "issues", "next_day_plan", "personnel_count", "machinery_count", "completion_percent",
            )},
        }

    @staticmethod
    async def freeze_observations(db, log):
        await DailyFactService.validate_observations(db, log, freeze=True)

    @staticmethod
    async def validate_observations(db, log, *, freeze=False):
        refs = log.ai_observation_refs or []
        if not refs:
            return
        image_ids = (await db.execute(select(DailyLogImage.image_id).where(DailyLogImage.daily_log_id == log.id))).scalars().all()
        images = (await db.execute(select(SiteImage).where(SiteImage.id.in_(image_ids)))).scalars().all()
        images_by_id = {normalize_uuid(image.id): image for image in images}
        for ref in sorted(refs, key=lambda r: r["id"]):
            observation = await AIObservationService.get_observation(db, ref["id"], lock=freeze)
            if normalize_uuid(observation.project_id) != normalize_uuid(log.project_id):
                raise ForbiddenException("AI依据不属于日报项目")
            if observation.status in (ObservationStatus.failed, ObservationStatus.rejected):
                raise ConflictException("日报所引用的AI依据已失败或被判定不可用，请走人工复核")
            if json.loads(observation.fields or "{}") != (ref.get("fields") or {}):
                raise ConflictException("固定AI依据发生变化，不能按旧草稿批准")
            if sorted(json.loads(observation.input_image_ids or "[]")) != sorted(ref.get("input_image_ids") or []):
                raise ConflictException("固定AI输入影像清单发生变化，请重新复核")
            if json.loads(observation.input_image_sha256 or "{}") != (ref.get("input_image_sha256") or {}):
                raise ConflictException("固定AI输入摘要发生变化，请重新复核")
            if "confirmations" in ref:
                current = await AIObservationService.confirmation_snapshot(db, str(observation.id))
                if current != ref["confirmations"]:
                    raise ConflictException("草稿采用的人工修正依据已变化，请重新核对并生成草稿")
            if observation.daily_log_id and normalize_uuid(observation.daily_log_id) != normalize_uuid(log.id):
                raise ConflictException("AI依据已被另一份正式日报引用，不能重复挂接")
            for image_id in ref.get("input_image_ids") or []:
                image = images_by_id.get(normalize_uuid(image_id))
                if image is None:
                    raise ValidationException("固定AI依据的输入影像没有绑定到当前日报")
                evidence_date = (image.capture_time or image.created_at).date()
                if evidence_date != log.date:
                    raise ValidationException("AI输入影像施工日期与日报不一致")
                original_hash = (ref.get("input_image_sha256") or {}).get(str(image_id))
                if original_hash and image.content_sha256 and original_hash != image.content_sha256:
                    raise ConflictException("AI输入影像摘要已变化，请重新复核，不能重签旧依据")
            if freeze:
                await AIObservationService.reference_from_daily_log(db, observation_id=ref["id"], daily_log_id=str(log.id))

    @staticmethod
    async def publish(db, log, actor_id):
        task = await DailyFactService.validate_task(db, log, lock=True)
        if task is None or log.quantity_done is None:
            return None  # 未绑定或未知量不造零；记录仍可独立批准。
        confirmation = log.confirmed_facts or {}
        if (confirmation.get("version") != int(log.version or 1)
                or confirmation.get("work_task_id") != normalize_uuid(task.id)
                or confirmation.get("quantity_done") is None
                or normalize_unit(confirmation.get("quantity_unit")) != normalize_unit(log.quantity_unit)):
            raise ValidationException("当前任务工程量尚未由提交人确认，请退回核对后重新提交")
        from decimal import Decimal
        if Decimal(confirmation["quantity_done"]) != log.quantity_done:
            raise ConflictException("提交确认工程量与当前日报不同，不能按旧确认发布")
        image_ids = (await db.execute(select(DailyLogImage.image_id).where(DailyLogImage.daily_log_id == log.id))).scalars().all()
        entry = await FactLedgerService.release_actual_entry(
            db, work_task_id=str(task.id), quantity=log.quantity_done,
            unit=log.quantity_unit, occurrence_date=log.date, released_by=actor_id,
            source_log_id=str(log.id), evidence_image_ids=sorted(str(i) for i in image_ids),
            unit_price=task.unit_price, currency=task.currency,
        )
        # 批准时采用当前有效量价依据，正文留底与入账金额必须一致。
        log.daily_output_value = entry.amount_snapshot if entry.amount_snapshot is not None else ((entry.quantity * entry.unit_price).quantize(Decimal("0.01")) if entry.unit_price is not None else None)
        await db.flush()
        return entry

    @staticmethod
    async def reverse_log(db, log, *, reason, actor_id, report_impacts=None):
        rows = (await db.execute(select(ActualEntry).where(ActualEntry.source_log_id == log.id).with_for_update())).scalars().all()
        reversed_ids = {r.corrects_entry_id for r in rows if r.kind == ActualEntryKind.reversal}
        ids, original_ids = [], []
        for entry in rows:
            if entry.kind != ActualEntryKind.reversal and entry.id not in reversed_ids:
                correction = await FactLedgerService.correct_actual_entry(
                    db, entry_id=str(entry.id), reason=reason, corrected_by=actor_id,
                    propagate_reports=False,
                )
                ids.append(correction["reversal_id"])
                original_ids.append(str(entry.id))
        # 全部冲正和日报最终状态就绪后才冻结报告，避免第一条更正拍到中间状态。
        from app.services.report_source_service import ReportSourceService
        for original_id in original_ids:
            impact = await ReportSourceService.propagate_correction(db, original_entry_id=original_id,
                correction_reason=reason, actor_id=actor_id)
            if report_impacts is not None:
                report_impacts.append(impact)
        return ids
