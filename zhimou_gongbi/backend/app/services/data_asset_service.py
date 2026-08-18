"""数据资产服务：将已审核日报中的类型化字段转为可追溯台账与汇总指标。"""
from collections import defaultdict
from datetime import date
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.daily_log import DailyLog, DailyLogFieldValue, DailyLogImage, DailyLogStatus
from app.models.workpoint import Workpoint

_CORE_FIELD_KEYS = {
    "weather", "crew", "construction_part", "process", "personnel", "machinery", "materials",
    "completion", "issues", "next_day_plan", "personnel_count", "machinery_count", "quantity_done",
    "quantity_unit", "completion_percent", "daily_output_value",
}


def _value(value: DailyLogFieldValue):
    if value.field_type == "number":
        return float(value.value_number) if value.value_number is not None else None
    if value.field_type == "date":
        return value.value_date.isoformat() if value.value_date else None
    if value.field_type == "boolean":
        return bool(value.value_boolean) if value.value_boolean is not None else None
    if value.field_type == "multiselect":
        return value.value_json or []
    return value.value_text


class DataAssetService:
    @staticmethod
    async def overview(
        db: AsyncSession,
        project_id: Optional[str] = None,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
        workpoint_id: Optional[str] = None,
    ) -> dict:
        """只汇总已审核日报，确保分析结果口径稳定、可追溯。"""
        query = select(DailyLog, Workpoint.name).join(Workpoint, Workpoint.id == DailyLog.workpoint_id)
        query = query.where(DailyLog.status == DailyLogStatus.submitted).order_by(DailyLog.date.desc())
        if project_id:
            query = query.where(DailyLog.project_id == project_id)
        if date_from:
            query = query.where(DailyLog.date >= date_from)
        if date_to:
            query = query.where(DailyLog.date <= date_to)
        if workpoint_id:
            query = query.where(DailyLog.workpoint_id == workpoint_id)
        rows = (await db.execute(query)).all()
        logs = [row[0] for row in rows]
        workpoint_names = {str(log.id): name for log, name in rows}
        log_ids = [log.id for log in logs]
        value_rows = []
        image_log_ids: set[str] = set()
        if log_ids:
            value_rows = (await db.execute(
                select(DailyLogFieldValue).where(DailyLogFieldValue.daily_log_id.in_(log_ids))
            )).scalars().all()
            image_log_ids = {str(row[0]) for row in (await db.execute(
                select(DailyLogImage.daily_log_id).where(DailyLogImage.daily_log_id.in_(log_ids)).distinct()
            )).all()}
        values_by_log = defaultdict(dict)
        for item in value_rows:
            values_by_log[str(item.daily_log_id)][item.field_key] = _value(item)

        field_defs = {}
        for log in logs:
            for field in (log.template_snapshot or {}).get("fields", []):
                if field.get("enabled", True) and field.get("analysis_enabled", False):
                    field_defs[field.get("key")] = field

        numeric_metrics = {
            "daily_output_value": {"label": "当日产值", "aggregation": "sum", "unit": "元"},
            "quantity_done": {"label": "完成工程量", "aggregation": "sum", "unit": ""},
            "personnel_count": {"label": "人员投入", "aggregation": "sum", "unit": "人次"},
            "machinery_count": {"label": "机械投入", "aggregation": "sum", "unit": "台次"},
        }
        metrics = []
        for key, info in numeric_metrics.items():
            vals = [float(getattr(log, key)) for log in logs if getattr(log, key) is not None]
            metrics.append({"key": key, **info, "value": round(sum(vals), 2), "sample_count": len(vals)})
        for key, definition in field_defs.items():
            vals = [getattr(log, key, None) if key in _CORE_FIELD_KEYS else values_by_log[str(log.id)].get(key) for log in logs]
            vals = [v for v in vals if v not in (None, "", [])]
            aggregation = definition.get("aggregation", "none")
            if aggregation == "none":
                continue
            if aggregation == "count":
                value = len(vals)
            elif aggregation in {"sum", "avg"}:
                numbers = [float(v) for v in vals if isinstance(v, (int, float))]
                value = round(sum(numbers) / len(numbers), 2) if aggregation == "avg" and numbers else round(sum(numbers), 2)
            elif aggregation == "latest":
                value = vals[0] if vals else None
            else:
                value = None
            metrics.append({
                "key": key, "label": definition.get("label", key), "aggregation": aggregation,
                "unit": definition.get("unit") or "", "value": value, "sample_count": len(vals),
            })

        records = []
        for log in logs:
            record_values = dict(values_by_log[str(log.id)])
            record_values.update({key: getattr(log, key, None) for key in field_defs if key in _CORE_FIELD_KEYS})
            records.append({
                "id": str(log.id), "date": log.date.isoformat(), "workpoint_id": str(log.workpoint_id),
                "workpoint_name": workpoint_names.get(str(log.id), "—"), "crew": log.crew,
                "daily_output_value": float(log.daily_output_value) if log.daily_output_value is not None else None,
                "quantity_done": float(log.quantity_done) if log.quantity_done is not None else None,
                "quantity_unit": log.quantity_unit, "field_values": record_values,
            })
        structured_ready = sum(
            log.personnel_count is not None
            and log.machinery_count is not None
            and (
                log.completion_percent is not None
                or (log.quantity_done is not None and bool((log.quantity_unit or "").strip()))
            )
            for log in logs
        )
        evidence_ready = sum(str(log.id) in image_log_ids for log in logs)
        denominator = len(logs)
        return {
            "summary": {"approved_log_count": len(logs), "workpoint_count": len({r["workpoint_id"] for r in records})},
            "quality": {
                "evidence_ready_count": evidence_ready,
                "evidence_coverage_rate": round(evidence_ready / denominator * 100, 1) if denominator else None,
                "structured_ready_count": structured_ready,
                "structured_coverage_rate": round(structured_ready / denominator * 100, 1) if denominator else None,
            },
            "metrics": metrics,
            "fields": [{"key": key, "label": field.get("label", key), "field_type": field.get("field_type"), "unit": field.get("unit")} for key, field in field_defs.items()],
            "records": records,
        }
