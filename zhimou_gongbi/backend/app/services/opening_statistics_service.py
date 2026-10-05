"""Opening + post-cutoff net facts; included histories are never added again."""
from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy import select
from app.models.historical_value import OpeningTaskQuantity, HistoricalPeriodValue
from app.services.historical_value_service import HistoricalValueService
from app.services.ledger_statistics_service import LedgerStatisticsService
from app.services.value_workbook_parser import money


class OpeningStatisticsService:
    @staticmethod
    async def snapshot(db, *, project_id, as_of, fact_cutoff=None, year=None):
        year = year or as_of.year
        openings = await HistoricalValueService.active_openings(db, project_id, fact_cutoff=fact_cutoff)
        rows = await LedgerStatisticsService.read_entries(db, project_id=project_id, as_of=as_of, fact_cutoff=fact_cutoff)
        usable = [r for r in rows if r["source_kind"] not in ("demo", "synthetic")]
        excluded_sources = [r["id"] for r in rows if r["source_kind"] in ("demo", "synthetic")]
        if not openings:
            stats = LedgerStatisticsService.summarize_rows(usable)
            annual = LedgerStatisticsService.summarize_rows([r for r in usable if r["occurrence_date"].year == year])
            return {"basis": "actual_entries", "as_of": as_of.isoformat(), "year": year, "opening_ids": [],
                "cumulative": stats, "annual": annual, "excluded_demo_synthetic_ids": excluded_sources,
                "overlap_entries": [], "quantity_totals": stats["actuals"], "history_included_twice": False}
        cutoffs = {o.cutoff_date for o in openings}
        if len(cutoffs) != 1:
            return {"basis": "opening_plus_net_actual", "opening_ids": [str(o.id) for o in openings],
                "cumulative": None, "annual": None, "quantity_totals": [], "data_gaps": ["opening_cutoff_conflict"]}
        cutoff = next(iter(cutoffs))
        if as_of < cutoff:
            period = await OpeningStatisticsService.history_period(db, openings=openings, start_date=date.min, end_date=as_of)
            return {"basis": "historical_periods_before_opening", "as_of": as_of.isoformat(), "year": year,
                "opening_ids": [str(o.id) for o in openings], "cumulative": period, "annual": None,
                "quantity_totals": [], "data_gaps": ["historical_quantities_not_daily"], "history_included_twice": False}
        post = [r for r in usable if r["occurrence_date"] > cutoff]
        overlap = [r for r in usable if r["occurrence_date"] <= cutoff]
        post_stats = LedgerStatisticsService.summarize_rows(post)
        annual_post = LedgerStatisticsService.summarize_rows([r for r in post if r["occurrence_date"].year == year])
        cumulative_values, annual_values, gaps = {}, {}, []
        for o in openings:
            value = cumulative_values.setdefault(o.currency, {"known": Decimal(0), "missing": 0})
            if o.amount is None:
                value["missing"] += 1
            else:
                value["known"] += o.amount
            annual_value = annual_values.setdefault(o.currency, {"known": Decimal(0), "missing": 0})
            if year > cutoff.year:
                continue  # opening precedes this calendar year; it contributes no prior-year amount
            allocation = o.year_allocations.get(str(year))
            confirmed_zero = year in o.source.get('confirmed_zero_production_years', []) and allocation == '0.00'
            if allocation is None or not o.allocation_complete and not confirmed_zero:
                annual_value["missing"] += 1
                gaps.append(f"annual_opening_amount_unknown:{o.scope_key}:{year}")
            else:
                annual_value["known"] += Decimal(allocation)
        for stats, values in ((post_stats, cumulative_values), (annual_post, annual_values)):
            for amount in stats["amounts"]:
                value = values.setdefault(amount["currency"], {"known": Decimal(0), "missing": 0})
                value["known"] += amount["amount"]
            if stats["entries_without_price"]:
                # Missing currency prevents selecting a currency-specific complete total.
                for value in values.values():
                    value["missing"] += stats["entries_without_price"]
        def amounts(values):
            return [{"currency": currency, "amount": money(value["known"]) if not value["missing"] else None,
                "known_subtotal": money(value["known"]), "missing_amount_records": value["missing"]} for currency, value in sorted(values.items())]
        quantities = {}
        opening_quantities = (await db.execute(select(OpeningTaskQuantity).where(OpeningTaskQuantity.opening_id.in_([o.id for o in openings])))).scalars().all()
        for q in opening_quantities:
            key = (str(q.work_task_id), "quantity", q.unit)
            quantities[key] = {"work_task_id": key[0], "metric_code": key[1], "unit": key[2], "opening_quantity": Decimal(q.quantity),
                "net_increment": None, "cumulative_quantity": Decimal(q.quantity), "opening_id": str(q.opening_id)}
        for row in post_stats["actuals"]:
            key = (row["work_task_id"], row["metric_code"], row["unit"])
            q = quantities.setdefault(key, {"work_task_id": key[0], "metric_code": key[1], "unit": key[2],
                "opening_quantity": None, "net_increment": None, "cumulative_quantity": None, "opening_id": None})
            q["net_increment"] = (q["net_increment"] or Decimal(0)) + row["net_quantity"]
            q["cumulative_quantity"] = q["opening_quantity"] + q["net_increment"] if q["opening_quantity"] is not None else None
            if q["opening_quantity"] is None:
                gaps.append(f"task_opening_quantity_unknown:{key[0]}")
        return {"basis": "opening_plus_net_actual", "as_of": as_of.isoformat(), "year": year,
            "fact_cutoff": fact_cutoff.isoformat() if fact_cutoff else None, "cutoff_date": cutoff.isoformat(),
            "opening_ids": [str(o.id) for o in openings], "opening_batch_ids": sorted({str(o.batch_id) for o in openings}),
            "cumulative": {"amounts": amounts(cumulative_values)}, "annual": {"amounts": amounts(annual_values)},
            "post_cutoff": post_stats, "post_cutoff_state": "known_entries" if post else "no_entries",
            "quantity_totals": [{k: str(v) if isinstance(v, Decimal) else v for k, v in q.items()} for q in quantities.values()],
            "overlap_entries": [{"id": r["id"], "occurrence_date": r["occurrence_date"].isoformat(),
                "reason": "at_or_before_opening_cutoff; excluded pending replacement/correction relation"} for r in overlap],
            "excluded_demo_synthetic_ids": excluded_sources, "data_gaps": gaps, "history_included_twice": False}

    @staticmethod
    async def history_period(db, *, openings, start_date, end_date):
        records = (await db.execute(select(HistoricalPeriodValue).where(HistoricalPeriodValue.batch_id.in_([o.batch_id for o in openings]),
            HistoricalPeriodValue.kind == "value_summary", HistoricalPeriodValue.period_end >= start_date,
            HistoricalPeriodValue.period_start <= end_date).order_by(HistoricalPeriodValue.period_start))).scalars().all()
        scope_pairs = {(str(o.batch_id), o.scope_key) for o in openings}
        values, overlaps, included, conflicts, gaps = {}, [], [], [], []
        for opening in openings:
            coverage_start = max(start_date, date.fromisoformat(opening.source['coverage_from']))
            coverage_end = min(end_date, opening.cutoff_date)
            if coverage_start > coverage_end:
                continue
            source_rows = sorted((r for r in records if r.batch_id == opening.batch_id and r.scope_key == opening.scope_key), key=lambda r: r.period_start)
            cursor = coverage_start
            for row in source_rows:
                if row.period_start > cursor:
                    gaps.append({'scope_key': opening.scope_key, 'start_date': cursor.isoformat(),
                        'end_date': min(row.period_start - timedelta(days=1), coverage_end).isoformat(), 'code': 'historical_period_missing'})
                cursor = max(cursor, row.period_end + timedelta(days=1))
            if cursor <= coverage_end:
                gaps.append({'scope_key': opening.scope_key, 'start_date': cursor.isoformat(), 'end_date': coverage_end.isoformat(), 'code': 'historical_period_missing'})
            if start_date != date.min and start_date < date.fromisoformat(opening.source['coverage_from']):
                gaps.append({'scope_key': opening.scope_key, 'code': 'before_known_source_coverage'})
            if any(g['scope_key'] == opening.scope_key for g in gaps):
                values.setdefault(opening.currency, {'known': Decimal(0), 'unknown': 0})['unknown'] += 1
        for row in records:
            if (str(row.batch_id), row.scope_key) not in scope_pairs:
                continue
            value = values.setdefault(row.currency, {"known": Decimal(0), "unknown": 0})
            delta = row.source.get("cumulative_vs_period_cent_delta")
            selected = row.source.get("selected_report_amount")
            if delta is not None and Decimal(delta) != 0 and selected is None:
                conflicts.append({"id": str(row.id), "scope_key": row.scope_key, "amount": money(row.amount),
                    "period_start": row.period_start.isoformat(), "period_end": row.period_end.isoformat(),
                    "source_cumulative_delta": delta, "reason": "source period contradicts cumulative; original amount retained, complete period total unavailable"})
                value["unknown"] += 1
            elif row.period_start < start_date or row.period_end > end_date:
                overlaps.append({"id": str(row.id), "granularity": row.granularity, "period_start": row.period_start.isoformat(),
                    "period_end": row.period_end.isoformat(), "amount": money(row.amount), "currency": row.currency,
                    "reason": "source period crosses requested boundary; no daily allocation supplied"})
                value["unknown"] += 1
            elif row.amount is None and selected is None:
                value["unknown"] += 1
                gaps.append({'scope_key': row.scope_key, 'code': 'historical_amount_unknown', 'record_id': str(row.id)})
            else:
                value["known"] += Decimal(selected) if selected is not None else row.amount
                included.append(str(row.id))
        return {"basis": "historical_periods", "start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
            "amounts": [{"currency": c, "amount": money(v["known"]) if not v["unknown"] else None,
                "known_subtotal": money(v["known"]), "unknown_periods": v["unknown"]} for c, v in sorted(values.items())],
            "overlapping_periods": overlaps, "source_conflicts": conflicts, "record_ids": included, "data_gaps": gaps, "history_included_twice": False,
            "state": "unknown" if not records else "partial" if overlaps or conflicts or gaps else "source_periods"}
