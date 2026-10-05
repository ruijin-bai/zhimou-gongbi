"""统一事实读取：发生日期与入账截点分开，量/币种/来源分别归集。"""
import json
from decimal import Decimal
from sqlalchemy import select

from app.core.ids import normalize_uuid
from app.models.fact_ledger import ActualEntry, WorkTask
from app.models.daily_log import DailyLog
from app.services.standard_vocabulary_service import normalize_unit


class LedgerStatisticsService:
    @staticmethod
    async def read_entries(db, *, project_id=None, work_task_id=None, workpoint_id=None,
                           start_date=None, as_of=None, fact_cutoff=None, limit=None, offset=0):
        conditions = []
        for value, column in ((project_id, ActualEntry.project_id), (work_task_id, ActualEntry.work_task_id),
                              (workpoint_id, WorkTask.workpoint_id)):
            if value is not None:
                conditions.append(column == value)
        if start_date is not None:
            conditions.append(ActualEntry.occurrence_date >= start_date)
        if as_of is not None:
            conditions.append(ActualEntry.occurrence_date <= as_of)
        if fact_cutoff is not None:
            conditions.append(ActualEntry.released_at <= fact_cutoff)
        query = (select(ActualEntry, WorkTask.workpoint_id, WorkTask.process_name, WorkTask.process_code).join(
            WorkTask, WorkTask.id == ActualEntry.work_task_id).where(*conditions)
            .order_by(ActualEntry.occurrence_date, ActualEntry.released_at, ActualEntry.id))
        if limit is not None:
            query = query.limit(limit).offset(offset)
        rows = (await db.execute(query)).all()
        return [{
            "id": str(entry.id), "work_task_id": str(entry.work_task_id), "workpoint_id": str(wp_id),
            "work_task_name": process_name or process_code,
            "metric_code": entry.metric_code, "unit": normalize_unit(entry.unit),
            "quantity": entry.quantity, "unit_price": entry.unit_price, "currency": entry.currency,
            "pricing_basis": entry.pricing_basis,
            "amount_snapshot": entry.amount_snapshot,
            "occurrence_date": entry.occurrence_date, "released_at": entry.released_at,
            "source_log_id": str(entry.source_log_id) if entry.source_log_id else None,
            "source_revision": entry.source_revision,
            "source_kind": entry.source_kind.value if hasattr(entry.source_kind, "value") else str(entry.source_kind),
            "evidence_image_ids": json.loads(entry.evidence_image_ids or "[]"),
            "kind": entry.kind.value if hasattr(entry.kind, "value") else str(entry.kind),
            "corrects_entry_id": str(entry.corrects_entry_id) if entry.corrects_entry_id else None,
        } for entry, wp_id, process_name, process_code in rows]

    @staticmethod
    def summarize_rows(rows):
        quantities, amounts = {}, {}
        for row in rows:
            key = (row["work_task_id"], row["metric_code"], row["unit"], row["source_kind"])
            item = quantities.setdefault(key, {"work_task_id": key[0], "metric_code": key[1], "unit": key[2],
                "work_task_name": row.get("work_task_name"), "source_kind": key[3], "net_quantity": Decimal(0), "entry_count": 0})
            item["net_quantity"] += row["quantity"]
            item["entry_count"] += 1
            if row["unit_price"] is not None and row["currency"]:
                amount_key = (row["currency"], row["source_kind"])
                amount = row.get("amount_snapshot")
                # Legacy rows retain their prior aggregate-rounding interpretation; no backfill.
                if amount is None:
                    amount = row["quantity"] * row["unit_price"]
                amounts[amount_key] = amounts.get(amount_key, Decimal(0)) + amount
        amount_rows = [{"currency": currency, "source_kind": source, "amount": amount.quantize(Decimal("0.01"))}
                       for (currency, source), amount in sorted(amounts.items())]
        missing_prices = sum(r["unit_price"] is None or not r["currency"] for r in rows)
        # 不把不同币种或未知/演示来源混成一个“正式产值”。
        return {
            "actuals": list(quantities.values()), "amounts": amount_rows,
            "total_amount": amount_rows[0]["amount"] if len(amount_rows) == 1 and not missing_prices else None,
            "currency": amount_rows[0]["currency"] if len(amount_rows) == 1 else None,
            "entry_count": len(rows),
            "entries_without_price": missing_prices,
            "source_kinds": sorted({r["source_kind"] for r in rows}),
            "entry_ids": [r["id"] for r in rows],
            "daily_log_ids": sorted({r["source_log_id"] for r in rows if r["source_log_id"]}),
            "image_ids": sorted({str(i) for r in rows for i in r["evidence_image_ids"]}),
        }

    @staticmethod
    async def snapshot(db, **scope):
        rows = await LedgerStatisticsService.read_entries(db, **scope)
        result = LedgerStatisticsService.summarize_rows(rows)
        conditions = [DailyLog.output_value_published_at.isnot(None), DailyLog.quantity_done.isnot(None)]
        for field, column in (("project_id", DailyLog.project_id), ("workpoint_id", DailyLog.workpoint_id),
                              ("work_task_id", DailyLog.work_task_id)):
            if scope.get(field) is not None:
                conditions.append(column == scope[field])
        if scope.get("as_of"):
            conditions.append(DailyLog.date <= scope["as_of"])
        if scope.get("start_date"):
            conditions.append(DailyLog.date >= scope["start_date"])
        if scope.get("fact_cutoff"):
            conditions.append(DailyLog.output_value_published_at <= scope["fact_cutoff"])
        conditions.append(~select(ActualEntry.id).where(ActualEntry.source_log_id == DailyLog.id).exists())
        unrecorded = (await db.execute(select(DailyLog.id, DailyLog.source_kind, DailyLog.work_task_id,
            DailyLog.quantity_done).where(*conditions))).all()
        result["approved_logs_without_ledger"] = [{"id": str(r.id), "source_kind": r.source_kind,
            "reason": "quantity_unknown" if r.quantity_done is None else "task_unbound" if r.work_task_id is None else "not_published"}
            for r in unrecorded]
        result["basis"] = "actual_entries"
        result["as_of"] = scope["as_of"].isoformat() if scope.get("as_of") else None
        result["fact_cutoff"] = scope["fact_cutoff"].isoformat() if scope.get("fact_cutoff") else None
        return result
