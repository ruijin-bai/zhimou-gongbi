"""数据资产服务：将已审核日报中的类型化字段转为可追溯台账与汇总指标。"""
from collections import defaultdict
from datetime import date, datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.daily_log import DailyLog, DailyLogFieldValue, DailyLogImage, DailyLogStatus
from app.models.workpoint import Workpoint
from app.services.ledger_statistics_service import LedgerStatisticsService
from app.core.source_kind import SOURCE_KIND_LABELS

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
        fact_cutoff: Optional[datetime] = None,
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
        if fact_cutoff:
            query = query.where(DailyLog.output_value_published_at <= fact_cutoff)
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
        confirmed_by_log = defaultdict(set)
        for item in value_rows:
            values_by_log[str(item.daily_log_id)][item.field_key] = _value(item)
            if item.is_confirmed:
                confirmed_by_log[str(item.daily_log_id)].add(item.field_key)

        ledger_rows = await LedgerStatisticsService.read_entries(db, project_id=project_id,
            workpoint_id=workpoint_id, start_date=date_from, as_of=date_to, fact_cutoff=fact_cutoff)
        ledger = await LedgerStatisticsService.snapshot(db, project_id=project_id,
            workpoint_id=workpoint_id, start_date=date_from, as_of=date_to, fact_cutoff=fact_cutoff)
        ledger_by_log = defaultdict(list)
        for item in ledger_rows:
            if item["source_log_id"]:
                ledger_by_log[item["source_log_id"]].append(item)

        field_defs = {}
        for log in logs:
            for field in (log.template_snapshot or {}).get("fields", []):
                if field.get("enabled", True) and field.get("analysis_enabled", False):
                    field_defs[field.get("key")] = field

        numeric_metrics = {
            "personnel_count": {"label": "人员投入", "aggregation": "sum", "unit": "人次"},
            "machinery_count": {"label": "机械投入", "aggregation": "sum", "unit": "台次"},
        }
        metrics = []
        for index, amount in enumerate(ledger["amounts"]):
            metrics.append({"key": f"ledger_amount:{index}", "label": f"已入账产值 · {SOURCE_KIND_LABELS.get(amount['source_kind'], '来源未知')}",
                "aggregation": "sum", "unit": amount["currency"], "value": float(amount["amount"]),
                "sample_count": ledger["entry_count"], "source_kind": amount["source_kind"], "basis": "actual_entries"})
        for actual in ledger["actuals"]:
            metrics.append({"key": f"ledger_quantity:{actual['work_task_id']}:{actual['metric_code']}:{actual['source_kind']}",
                "label": f"{actual['work_task_name'] or '施工任务'}净量 · {SOURCE_KIND_LABELS.get(actual['source_kind'], '来源未知')}", "aggregation": "sum", "unit": actual["unit"],
                "value": float(actual["net_quantity"]), "sample_count": actual["entry_count"],
                "work_task_id": actual["work_task_id"], "source_kind": actual["source_kind"], "basis": "actual_entries"})
        for key, info in numeric_metrics.items():
            by_source = defaultdict(list)
            for log in logs:
                if getattr(log, key) is not None:
                    by_source[(str(log.project_id), log.source_kind)].append(float(getattr(log, key)))
            for (project, source), vals in by_source.items():
                metrics.append({"key": f"{key}:{project}:{source}", **info, "label": f"{info['label']} · {SOURCE_KIND_LABELS.get(source, '来源未知')}",
                    "value": round(sum(vals), 2), "sample_count": len(vals), "source_kind": source})
        for key, definition in field_defs.items():
            if key in _CORE_FIELD_KEYS:
                continue  # 核心量价只读账本，模板不能绕过同单位/币种/来源约束重复求和。
            vals = [values_by_log[str(log.id)].get(key) for log in logs if key in confirmed_by_log[str(log.id)]]
            vals = [v for v in vals if v not in (None, "", [])]
            aggregation = definition.get("aggregation", "none")
            if aggregation == "none":
                continue
            if aggregation == "count":
                value = len(vals)
            elif aggregation in {"sum", "avg"}:
                numbers = [float(v) for v in vals if isinstance(v, (int, float))]
                sources = {log.source_kind for log in logs if key in confirmed_by_log[str(log.id)]}
                definitions = {(field.get("unit") or "", field.get("field_type"), log.template_version)
                    for log in logs for field in (log.template_snapshot or {}).get("fields", [])
                    if field.get("key") == key and key in confirmed_by_log[str(log.id)]}
                # 来源、单位或模板版本混合时仍列记录，但不能给一个混算数字。
                value = (round(sum(numbers) / len(numbers), 2) if aggregation == "avg" else round(sum(numbers), 2)) if numbers and len(sources) == 1 and len(definitions) == 1 else None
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
            actual = LedgerStatisticsService.summarize_rows(ledger_by_log[str(log.id)])
            quantity = actual["actuals"][0] if len(actual["actuals"]) == 1 else None
            record_values = dict(values_by_log[str(log.id)])
            record_values.update({key: getattr(log, key, None) for key in field_defs if key in _CORE_FIELD_KEYS})
            records.append({
                "id": str(log.id), "date": log.date.isoformat(), "workpoint_id": str(log.workpoint_id),
                "workpoint_name": workpoint_names.get(str(log.id), "—"), "crew": log.crew,
                "daily_output_value": float(actual["total_amount"]) if actual["total_amount"] is not None else None,
                "currency": actual["currency"], "amounts": actual["amounts"],
                "quantity_done": float(quantity["net_quantity"]) if quantity else None,
                "quantity_unit": quantity["unit"] if quantity else None, "field_values": record_values,
                "record_quantity_reference": float(log.quantity_done) if log.quantity_done is not None else None,
                "record_quantity_unit_reference": log.quantity_unit, "source_kind": log.source_kind,
                "work_task_id": str(log.work_task_id) if log.work_task_id else None,
                "entry_ids": actual["entry_ids"], "actual_basis": "actual_entries",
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
            "ledger": ledger, "basis": "actual_entries", "fact_cutoff": fact_cutoff.isoformat() if fact_cutoff else None,
        }
