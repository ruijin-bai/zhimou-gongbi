"""Value-first report facts: original history grain + post-opening net ledger.

Read-only calculator. It never allocates a historical week across a month,
creates daily facts, activates an import, or infers cost/payment/certification.
"""
from datetime import date, timedelta
from decimal import Decimal

from app.services.historical_value_service import HistoricalValueService
from app.services.opening_statistics_service import OpeningStatisticsService
from app.services.ledger_statistics_service import LedgerStatisticsService
from app.services.value_workbook_parser import money

VERSION = "value-report-v1"


def amount_groups(stats, *, force_unknown=False):
    groups = {}
    for row in (stats or {}).get("amounts", []):
        slot = groups.setdefault(row["currency"], {"known": Decimal(0), "missing": 0})
        value = row.get("known_subtotal", row.get("amount"))
        if value is not None:
            slot["known"] += Decimal(str(value))
        row_missing = int(row.get("missing_amount_records", row.get("unknown_periods", 0)))
        slot["missing"] += row_missing or int(row.get("amount") is None)
    missing_prices = (stats or {}).get("entries_without_price", 0)
    return [{"currency": currency,
        "amount": money(slot["known"]) if not (slot["missing"] or missing_prices or force_unknown) else None,
        "known_subtotal": money(slot["known"]),
        "missing_amount_records": slot["missing"] + missing_prices + int(force_unknown)}
        for currency, slot in sorted(groups.items())]


def combine(history, net, *, unknown_currencies=()):
    net = net or {}
    amounts = [*amount_groups(history), *amount_groups({**net, "entries_without_price": 0})]
    for currency in unknown_currencies:
        amounts.append({"currency": currency, "amount": None, "known_subtotal": "0.00", "missing_amount_records": 1})
    return amount_groups({"amounts": amounts, "entries_without_price": net.get("entries_without_price", 0)})


class ReportValueService:
    @staticmethod
    async def capture(db, *, project_id, start_date, as_of, fact_cutoff, workpoint_id=None):
        openings = await HistoricalValueService.active_openings(db, project_id, fact_cutoff=fact_cutoff)
        cutoffs = {o.cutoff_date for o in openings}
        cutoff = next(iter(cutoffs)) if len(cutoffs) == 1 else None
        entries = await LedgerStatisticsService.read_entries(db, project_id=project_id, workpoint_id=workpoint_id,
            as_of=as_of, fact_cutoff=fact_cutoff)
        excluded = [r["id"] for r in entries if r["source_kind"] in ("demo", "synthetic")]
        rows = [r for r in entries if r["id"] not in excluded]
        overlaps = [r["id"] for r in rows if cutoff and r["occurrence_date"] <= cutoff]
        post = [r for r in rows if not cutoff or r["occurrence_date"] > cutoff]
        gaps = []
        if openings and cutoff is None:
            gaps.append("opening_cutoff_conflict")
        if openings and workpoint_id:
            gaps.append("project_opening_value_not_allocated_to_workpoint")
        async def period(start, end):
            selected = [r for r in post if start <= r["occurrence_date"] <= end]
            net = LedgerStatisticsService.summarize_rows(selected)
            historical = None
            unknown = []
            if openings and (cutoff is None or workpoint_id):
                unknown = sorted({o.currency for o in openings if o.currency})
            elif cutoff and start <= cutoff:
                historical = await OpeningStatisticsService.history_period(db, openings=openings,
                    start_date=start, end_date=min(end, cutoff))
                if historical["state"] == "unknown":
                    unknown = sorted({o.currency for o in openings if o.currency})
            amounts = combine(historical, net, unknown_currencies=unknown)
            return {"start_date": start.isoformat(), "end_date": end.isoformat(), "amounts": amounts,
                "entry_ids": net["entry_ids"], "entry_count": net["entry_count"],
                "entries_without_price": net["entries_without_price"], "actuals": net["actuals"],
                "historical": historical, "state": "no_records" if not selected and historical is None and not unknown
                    else "partial" if unknown or net["entries_without_price"] or any(a["amount"] is None for a in amounts)
                    else "known"}
        current = await period(start_date, as_of)
        previous_end = start_date - timedelta(days=1)
        previous_start = start_date - timedelta(days=(as_of - start_date).days + 1)
        previous = await period(previous_start, previous_end)
        year_start = date(as_of.year, 1, 1)
        if workpoint_id:
            cumulative_stats = LedgerStatisticsService.summarize_rows(post)
            annual_stats = LedgerStatisticsService.summarize_rows([r for r in post if r["occurrence_date"].year == as_of.year])
            unknown = sorted({o.currency for o in openings if o.currency})
            cumulative = {"amounts": combine(None, cumulative_stats, unknown_currencies=unknown)}
            annual = {"amounts": combine(None, annual_stats, unknown_currencies=unknown)}
            opening_snapshot = None
        else:
            opening_snapshot = await OpeningStatisticsService.snapshot(db, project_id=project_id,
                as_of=as_of, fact_cutoff=fact_cutoff, year=as_of.year)
            cumulative = {"amounts": amount_groups(opening_snapshot.get("cumulative"), force_unknown=bool(openings and cutoff is None))}
            annual = {"amounts": amount_groups(opening_snapshot.get("annual"))} if opening_snapshot.get("annual") is not None else await period(year_start, as_of)
            gaps.extend(opening_snapshot.get("data_gaps", []))
        result = {"version": VERSION, "value_basis": "historical_internal_value_plus_approved_net_actual",
            "scope": {"project_id": str(project_id), "workpoint_id": str(workpoint_id) if workpoint_id else None,
                "start_date": start_date.isoformat(), "as_of": as_of.isoformat(), "fact_cutoff": fact_cutoff.isoformat()},
            "period": current, "previous_period": previous, "previous_period_basis": "preceding_equal_day_window",
            "annual": annual, "cumulative": cumulative,
            "opening": opening_snapshot, "opening_ids": [str(o.id) for o in openings],
            "opening_batch_ids": sorted({str(o.batch_id) for o in openings}),
            "opening_cutoff_date": cutoff.isoformat() if cutoff else None,
            "overlap_entry_ids": overlaps, "excluded_demo_synthetic_ids": excluded,
            "data_gaps": sorted(set(gaps)), "cost": None, "payment": None, "client_certification": None,
            "value_progress_percent": None, "value_progress_basis": "confirmed_value_denominator_not_configured",
            "limits": ["内部产值与成本、支付、业主认证分开。", "跨期间历史汇总不均摊，不反推每日工程量。",
                "期初已包含的历史明细不重复累加；无记录不等于确认零产出。"]}
        from app.services.report_ledger_service import json_value, content_digest
        result = json_value(result)
        result["content_sha256"] = content_digest(result)
        return result
