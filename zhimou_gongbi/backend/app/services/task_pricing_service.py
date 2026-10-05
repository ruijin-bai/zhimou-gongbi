"""版本化互斥清单构成、同维度精确换算及批准时冻结。"""
import hashlib
import json
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import select, or_, func
from sqlalchemy.exc import IntegrityError
from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.ids import normalize_uuid
from app.core.time_utils import utcnow_naive
from app.models.fact_ledger import ProjectSourceMapping, WorkTask, WorkTaskStatus
from app.models.task_pricing import TaskPricingVersion, TaskPriceComponent
from app.services.standard_vocabulary_service import normalize_unit

PRICE_SCALE = Decimal("0.000001")
MONEY_SCALE = Decimal("0.01")
# factor converts one task unit into the number of BOQ units. No density conversions.
UNIT_BASE = {"mm": ("length", Decimal(".001")), "cm": ("length", Decimal(".01")),
    "m": ("length", Decimal(1)), "km": ("length", Decimal(1000)),
    "mm2": ("area", Decimal(".000001")), "cm2": ("area", Decimal(".0001")), "m2": ("area", Decimal(1)),
    "mm3": ("volume", Decimal(".000000001")), "cm3": ("volume", Decimal(".000001")), "m3": ("volume", Decimal(1)),
    "kg": ("mass", Decimal(1)), "t": ("mass", Decimal(1000))}


def pricing_unit(value):
    return (normalize_unit(value) or "").replace("³", "3").replace("²", "2")


def conversion(task_unit, boq_unit):
    task, boq = pricing_unit(task_unit), pricing_unit(boq_unit)
    if task == boq:
        return Decimal(1)
    left, right = UNIT_BASE.get(task), UNIT_BASE.get(boq)
    if not left or not right or left[0] != right[0]:
        raise ValidationException("清单与任务单位不在可精确换算的同一维度；首期不支持密度或复合计价换算")
    return left[1] / right[1]


def line_amount(quantity, price):
    amount = (Decimal(str(quantity)) * Decimal(str(price))).quantize(MONEY_SCALE, rounding=ROUND_HALF_UP) if price is not None else None
    if amount is not None and abs(amount) >= Decimal("10000000000000000"):
        raise ValidationException("金额超出账本精度，请核对数量及价格")
    return amount


def version_dict(row):
    return {"id": str(row.id), "work_task_id": str(row.work_task_id), "version_number": row.version_number,
        "effective_from": row.effective_from.isoformat(), "effective_to": row.effective_to.isoformat() if row.effective_to else None,
        "supersedes_id": str(row.supersedes_id) if row.supersedes_id else None,
        "superseded_at": row.superseded_at.isoformat() if row.superseded_at else None,
        "confirmed_by": str(row.confirmed_by), "confirmed_at": row.confirmed_at.isoformat(),
        "currency": row.currency, "effective_unit_price": str(row.effective_unit_price) if row.effective_unit_price is not None else None,
        "gaps": row.gaps, "basis": row.basis, "note": row.note}


class TaskPricingService:
    @staticmethod
    async def list_versions(db, task_id):
        rows = (await db.execute(select(TaskPricingVersion).where(TaskPricingVersion.work_task_id == task_id)
            .order_by(TaskPricingVersion.version_number.desc()))).scalars().all()
        return {"items": [version_dict(r) for r in rows]}

    @staticmethod
    async def create_version(db, task_id, data, actor_id):
        # Shared task lock also serializes release/configuration and prevents phantom period overlaps.
        task = (await db.execute(select(WorkTask).where(WorkTask.id == task_id).with_for_update()
            .execution_options(populate_existing=True))).scalar_one_or_none()
        if task is None:
            raise NotFoundException("施工任务不存在")
        digest = hashlib.sha256(json.dumps(data.model_dump(mode="json"), sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        replay = (await db.execute(select(TaskPricingVersion).where(TaskPricingVersion.work_task_id == task.id,
            TaskPricingVersion.request_id == data.request_id))).scalar_one_or_none()
        if replay:
            if replay.input_sha256 != digest:
                raise ConflictException("同一价格请求内容已改变，请用新请求保存新版本")
            return version_dict(replay)
        if task.status != WorkTaskStatus.open or not normalize_unit(task.unit):
            raise ValidationException("价格只能配置到有计量单位的开放任务")
        components, currencies, gaps = [], set(), []
        for i, part in enumerate(data.components):
            for field in ("boq_code", "source_ref", "source_version", "unit"):
                if not getattr(part, field).strip():
                    raise ValidationException("清单编码、来源、版本与单位不能为空")
            factor = conversion(task.unit, part.unit)
            if part.conversion_factor is not None and part.conversion_factor != factor:
                raise ValidationException("换算系数不符合字典精确常数，不能使用未确认的换算")
            source = {"source_ref": part.source_ref, "source_version": part.source_version}
            if part.source_mapping_id:
                mapping = await db.get(ProjectSourceMapping, str(part.source_mapping_id))
                if mapping is None or normalize_uuid(mapping.project_id) != normalize_uuid(task.project_id):
                    raise ForbiddenException("价格来源映射不属于当前项目")
                if (mapping.source_system != "boq" or mapping.external_id != part.boq_code
                        or mapping.source_version != part.source_version or not mapping.is_active
                        or not mapping.confirmed_at or not mapping.confirmed_by):
                    raise ValidationException("必须引用经确认的有效BOQ来源版本，清单编码须一致")
                if mapping.target_type == "work_task" and normalize_uuid(mapping.target_id) != normalize_uuid(task.id):
                    raise ValidationException("BOQ映射属于其他任务")
                source.update(id=str(mapping.id), governance_revision=mapping.governance_revision,
                    confirmed_by=str(mapping.confirmed_by), confirmed_at=mapping.confirmed_at.isoformat(),
                    target_type=mapping.target_type, target_id=str(mapping.target_id))
            component = {"component_index": i, "source_mapping_id": str(part.source_mapping_id) if part.source_mapping_id else None,
                "source_snapshot": source, "boq_code": part.boq_code.strip(), "source_ref": part.source_ref.strip(),
                "source_version": part.source_version.strip(), "unit": pricing_unit(part.unit),
                "share": str(part.share) if part.share is not None else None,
                "rate": str(part.rate) if part.rate is not None else None, "currency": part.currency,
                "conversion_factor": str(factor)}
            components.append(component)
            if part.currency:
                currencies.add(part.currency)
            for field in ("share", "rate", "currency"):
                if getattr(part, field) is None:
                    gaps.append(f"component[{i}].{field}_missing")
        if len(currencies) > 1:
            raise ValidationException("同一任务价格期间不能混合币种；请分别核定")
        known_share = sum((p.share for p in data.components if p.share is not None), Decimal(0))
        if known_share > 1:
            raise ValidationException("互斥份额合计不得超过1")
        if known_share != 1:
            gaps.append("share_total_not_one")
        raw_price = sum((p.share * Decimal(c["conversion_factor"]) * p.rate for p, c in zip(data.components, components)), Decimal(0)) if not gaps else None
        price = raw_price.quantize(PRICE_SCALE, rounding=ROUND_HALF_UP) if raw_price is not None else None
        if price is not None and price >= Decimal("1000000000000"):
            raise ValidationException("换算后的有效单价超出账本精度")
        overlaps = (await db.execute(select(TaskPricingVersion).where(TaskPricingVersion.work_task_id == task.id,
            TaskPricingVersion.superseded_at.is_(None),
            or_(TaskPricingVersion.effective_to.is_(None), TaskPricingVersion.effective_to >= data.effective_from),
            TaskPricingVersion.effective_from <= (data.effective_to or date.max)))).scalars().all()
        old = None
        if data.supersedes_id:
            old = next((r for r in overlaps if normalize_uuid(r.id) == normalize_uuid(data.supersedes_id)), None)
            if old is None or len(overlaps) != 1 or old.effective_from != data.effective_from or old.effective_to != data.effective_to:
                raise ConflictException("替代价格须明确引用同一完整期间的当前版本；其他重叠期间不允许覆盖")
        elif overlaps:
            raise ConflictException("价格有效期间重叠，请明确选择同期间旧版本进行修订")
        now = utcnow_naive()
        number = (await db.scalar(select(func.max(TaskPricingVersion.version_number)).where(TaskPricingVersion.work_task_id == task.id)) or 0) + 1
        basis = {"policy_version": "valuation-v1", "task_unit": normalize_unit(task.unit), "components": components,
            "share_total": str(known_share), "raw_unit_price": str(raw_price) if raw_price is not None else None,
            "rounding": {"price": "HALF_UP_6", "amount": "HALF_UP_2_PER_ENTRY"}}
        row = TaskPricingVersion(project_id=task.project_id, work_task_id=task.id, version_number=number,
            request_id=data.request_id, input_sha256=digest, effective_from=data.effective_from, effective_to=data.effective_to,
            supersedes_id=old.id if old else None, task_unit=normalize_unit(task.unit), currency=next(iter(currencies), None),
            effective_unit_price=price, basis=basis, gaps=gaps, note=data.note.strip(), confirmed_by=actor_id, confirmed_at=now)
        try:
            async with db.begin_nested():
                if old:
                    old.superseded_at = now
                db.add(row)
                await db.flush()
                for component in components:
                    values = dict(component)
                    for key in ("share", "rate", "conversion_factor"):
                        values[key] = Decimal(values[key]) if values[key] is not None else None
                    db.add(TaskPriceComponent(version_id=row.id, **values))
                await db.flush()
        except IntegrityError as exc:
            raise ConflictException("价格版本并发冲突，请重新读取后保存") from exc
        return version_dict(row)

    @staticmethod
    async def resolve(db, task, occurrence_date, *, cutoff=None):
        """Any configured version disables silent legacy-price fallback in uncovered periods."""
        cutoff = cutoff or utcnow_naive()
        known = (await db.execute(select(TaskPricingVersion).where(TaskPricingVersion.work_task_id == task.id,
            TaskPricingVersion.confirmed_at <= cutoff).execution_options(populate_existing=True))).scalars().all()
        if not known:
            return None
        versions = [v for v in known if v.effective_from <= occurrence_date and (v.effective_to is None or occurrence_date <= v.effective_to)
            and (v.superseded_at is None or v.superseded_at > cutoff)]
        if len(versions) > 1:
            raise ConflictException("价格期间存在多个当前版本，不能猜测单价")
        if not versions:
            return {"price": None, "currency": None, "basis": {"source": "task_price_version", "policy_version": "valuation-v1", "gaps": ["price_period_missing"]}}
        v = versions[0]
        if normalize_unit(v.task_unit) != normalize_unit(task.unit):
            raise ConflictException("任务单位与确认价格版本不一致，不能继续计价")
        return {"price": v.effective_unit_price, "currency": v.currency if v.effective_unit_price is not None else None,
            "basis": {**v.basis, "source": "task_price_version", "version_id": str(v.id), "version_number": v.version_number,
                "effective_from": v.effective_from.isoformat(), "effective_to": v.effective_to.isoformat() if v.effective_to else None,
                "confirmed_at": v.confirmed_at.isoformat(), "confirmed_by": str(v.confirmed_by), "gaps": v.gaps}}
