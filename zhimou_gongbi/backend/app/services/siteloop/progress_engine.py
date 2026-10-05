"""进度三分法计算引擎：实物工程量进度 / 产值进度 / 工期风险。

口径（全部可核验，接口返回公式与输入）
1. 实物量：实际 = 已批准实绩账本净量（原始+冲正+替代）× 显式分配比例；
   计划至今 = 目标量 ×（基线窗口内已过工作日 / 窗口总工作日）。P6资源曲线未导入时采用此线性约定，
   并标注口径；日历缺失时以日历日计并标"参考"。
2. 产值：EV = Σ 实绩行数量 × 入账冻结单价 × 分配比例；PV = 目标量×单价×计划完成比例；
   BAC = 目标量×单价；按币种分列，缺价格不出金额，不补零。
3. 工期风险：近 N 个工作日实绩产量 → 剩余量所需工作日 → 预测完成日（按作业日历）；
   与当前计划完成日比较得滞后工作日，再与P6总浮时比较：超过浮时 ⇒ 可能推迟后续作业/项目完工，
   推迟下限≈滞后-总浮时（不重算全网排程）。沿P6逻辑关系列出受影响紧后作业。
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import normalize_uuid
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.fact_ledger import ActualEntry, TaskPlanMapping, WorkTask
from app.models.issue import Issue, IssueStatus
from app.models.p6 import P6Import, P6SourceCalendar, P6SourceRelation, P6Task
from app.models.workpoint import Workpoint
from app.services.siteloop.p6_calendar import WorkCalendar, calendar_days_reference, parse_clndr_data
from app.services.standard_vocabulary_service import normalize_unit
from app.utils.xer_parser import parse_p6_date

RECENT_WORKDAYS = 10
D0 = Decimal(0)



def _fmt_days(v) -> str:
    """工作日数展示：整数不带小数位。"""
    f = float(v)
    return str(int(f)) if f == int(f) else f"{f:.1f}"

def _f(v: Optional[Decimal], nd=3) -> Optional[float]:
    return None if v is None else round(float(v), nd)


async def latest_import(db: AsyncSession, project_id: str) -> Optional[P6Import]:
    return (await db.execute(select(P6Import).where(P6Import.project_id == project_id)
                             .order_by(P6Import.imported_at.desc().nullslast(), P6Import.created_at.desc()).limit(1))).scalar_one_or_none()


async def _calendars(db: AsyncSession, imp: P6Import) -> Dict[str, WorkCalendar]:
    rows = (await db.execute(select(P6SourceCalendar).where(P6SourceCalendar.import_id == imp.id))).scalars().all()
    out = {}
    for row in rows:
        cal = parse_clndr_data(row.calendar_data_raw, row.name or row.source_calendar_id,
                               float(row.day_hours) if row.day_hours else None)
        if cal and row.source_calendar_id:
            out[row.source_calendar_id] = cal
    return out


async def ledger_rows(db: AsyncSession, project_id: str, as_of: date, fact_cutoff=None) -> List[ActualEntry]:
    """已批准账本行（含冲正/替代）。fact_cutoff 给定时只取当时已入账的行，保证历史报告可重现。"""
    q = select(ActualEntry).where(ActualEntry.project_id == project_id, ActualEntry.occurrence_date <= as_of)
    if fact_cutoff is not None:
        q = q.where(ActualEntry.released_at <= fact_cutoff)
    return (await db.execute(q)).scalars().all()


def _planned_fraction(cal: WorkCalendar, start: Optional[date], finish: Optional[date], as_of: date) -> Optional[float]:
    if not start or not finish:
        return None
    if as_of < start:
        return 0.0
    if as_of >= finish:
        return 1.0
    total = cal.workdays_between(start, finish)
    if total <= 0:
        return None
    return cal.workdays_between(start, as_of) / total


async def compute(db: AsyncSession, project_id: str, as_of: Optional[date] = None, *,
                  include_causes: bool = True, fact_cutoff=None) -> Dict[str, Any]:
    as_of = as_of or date.today()
    imp = await latest_import(db, project_id)
    result: Dict[str, Any] = {
        "project_id": project_id, "as_of": as_of.isoformat(), "plan": None, "activities": [],
        "quantity_groups": [], "value": [], "schedule": {}, "weekly": [], "notes": [],
        "method": {
            "quantity": "实际=已批准账本净量×分配比例；计划至今=目标量×基线窗口已过工作日/总工作日（P6资源曲线未导入时的线性约定）",
            "value": "EV=Σ实绩×入账冻结单价×分配比例；PV=目标量×单价×计划完成比例；SPI=EV/PV；按币种分列，缺价不计",
            "schedule": f"近{RECENT_WORKDAYS}个工作日日均产量→剩余量所需工作日→按作业日历得预测完成日；滞后>总浮时⇒影响后续/完工，推迟下限≈滞后−总浮时；不重算全网",
        },
    }
    rows = await ledger_rows(db, project_id, as_of, fact_cutoff)
    result["fact_cutoff"] = fact_cutoff.isoformat() if fact_cutoff else None
    tasks = {normalize_uuid(t.id): t for t in (await db.execute(select(WorkTask).where(WorkTask.project_id == project_id))).scalars().all()}
    wps = {normalize_uuid(w.id): w for w in (await db.execute(select(Workpoint).where(Workpoint.project_id == project_id))).scalars().all()}

    by_task_qty: Dict[str, Decimal] = defaultdict(lambda: D0)
    by_task_daily: Dict[str, Dict[date, Decimal]] = defaultdict(lambda: defaultdict(lambda: D0))
    by_task_amount: Dict[str, Dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: D0))
    by_task_entries: Dict[str, List[str]] = defaultdict(list)
    unpriced_rows = 0
    for e in rows:
        k = normalize_uuid(e.work_task_id)
        q = Decimal(e.quantity)
        by_task_qty[k] += q
        by_task_daily[k][e.occurrence_date] += q
        by_task_entries[k].append(normalize_uuid(e.id))
        if e.unit_price is not None and e.currency:
            by_task_amount[k][e.currency] += q * Decimal(e.unit_price)
        else:
            unpriced_rows += 1
    if unpriced_rows:
        result["notes"].append(f"{unpriced_rows} 条实绩行无入账单价，不计入产值（数量仍计入实物进度）")

    # 待审核量（未进入账本，单列）
    pending = (await db.execute(select(DailyLog.work_task_id, DailyLog.quantity_done).where(
        DailyLog.project_id == project_id, DailyLog.status == DailyLogStatus.pending_review,
        DailyLog.work_task_id.is_not(None), DailyLog.quantity_done.is_not(None), DailyLog.date <= as_of))).all()
    pending_qty: Dict[str, Decimal] = defaultdict(lambda: D0)
    for tid, q in pending:
        pending_qty[normalize_uuid(tid)] += Decimal(q)

    if imp is None:
        result["notes"].append("尚未导入P6计划：只能统计实物量与产值实绩，无法判断计划偏差与工期风险")
        result["quantity_groups"] = _task_groups_without_plan(tasks, wps, by_task_qty)
        result["value"] = _value_totals_without_plan(by_task_amount)
        return result

    cals = await _calendars(db, imp)
    acts = (await db.execute(select(P6Task).where(P6Task.import_id == imp.id, P6Task.excluded.is_(False))
                             .order_by(P6Task.task_code))).scalars().all()
    rels = (await db.execute(select(P6SourceRelation).where(P6SourceRelation.import_id == imp.id))).scalars().all()
    succ: Dict[str, List[str]] = defaultdict(list)
    pred: Dict[str, List[tuple]] = defaultdict(list)
    for r in rels:
        if r.predecessor_task_id and r.successor_task_id:
            succ[normalize_uuid(r.predecessor_task_id)].append(normalize_uuid(r.successor_task_id))
            pred[normalize_uuid(r.successor_task_id)].append((normalize_uuid(r.predecessor_task_id), r.relation_type,
                                                               float(r.lag_hours or 0)))
    act_by_id = {normalize_uuid(a.id): a for a in acts}
    maps = (await db.execute(select(TaskPlanMapping).where(
        TaskPlanMapping.project_id == project_id, TaskPlanMapping.import_id == imp.id,
        TaskPlanMapping.is_active.is_(True)))).scalars().all()
    by_act: Dict[str, List[TaskPlanMapping]] = defaultdict(list)
    for m in maps:
        by_act[normalize_uuid(m.p6_task_id)].append(m)

    result["plan"] = {
        "import_id": normalize_uuid(imp.id), "file_name": imp.file_name, "data_date": imp.data_date.isoformat() if imp.data_date else None,
        "baseline_name": imp.baseline_name, "sha256": imp.sha256, "has_calendar": imp.has_calendar_data,
        "has_relations": imp.has_relation_data, "has_float": imp.has_float_data,
        "activity_count": len(acts), "mapped_activity_count": sum(1 for a in acts if by_act.get(normalize_uuid(a.id))),
        "calendars_parsed": len(cals),
    }
    if not cals:
        result["notes"].append("P6日历未能解析：工作日按日历日参考口径计算，结果标注为参考")

    activities = []
    value_tot: Dict[str, Dict[str, Decimal]] = defaultdict(lambda: {"bac": D0, "pv": D0, "ev": D0})
    issues_open = (await db.execute(select(Issue).where(
        Issue.project_id == project_id, Issue.status.notin_((IssueStatus.closed, IssueStatus.voided))))).scalars().all()

    for a in acts:
        aid = normalize_uuid(a.id)
        links = by_act.get(aid, [])
        cal = cals.get(a.calendar_id or "") or calendar_days_reference()
        b_start = a.baseline_start or a.target_start or a.planned_start
        b_finish = a.baseline_end or a.target_end or a.planned_end
        cur_finish = a.target_end or a.planned_end or a.baseline_end
        raw_fields = ((a.source_snapshot or {}).get("row") or {}).get("fields") or {}
        late_finish = parse_p6_date(raw_fields.get("late_end_date")) if raw_fields.get("late_end_date") else None
        critical, critical_basis = a.is_critical, "P6关键标记"
        if critical is None and a.total_float_hours is not None:
            critical, critical_basis = float(a.total_float_hours) <= 0, "总浮时≤0（P6默认关键阈值）"
        elif critical is None:
            critical_basis = "未知（导入无关键标记与浮时）"
        item: Dict[str, Any] = {
            "p6_task_id": aid, "task_code": a.task_code, "task_name": a.task_name, "wbs_path": a.wbs_path,
            "baseline_start": b_start.isoformat() if b_start else None,
            "baseline_finish": b_finish.isoformat() if b_finish else None,
            "current_finish": cur_finish.isoformat() if cur_finish else None,
            "is_critical": critical, "critical_basis": critical_basis, "total_float_hours": _f(a.total_float_hours, 1),
            "calendar": cal.name, "calendar_basis": cal.basis,
            "mapped": bool(links), "work_tasks": [], "risk": "unknown", "risk_reasons": [],
        }
        if not links:
            task_type = raw_fields.get("task_type")
            is_milestone = task_type in ("TT_Mile", "TT_FinMile") if task_type else bool(
                b_start and b_finish and b_start == b_finish and float(a.remaining_duration_hours or 0) == 0)
            if is_milestone:
                item["milestone"] = True
                item["risk"] = "milestone"
            else:
                item["risk_reasons"].append("未确认施工任务映射，不计算偏差（不按名称猜配）")
            activities.append(item)
            continue
        units, bac_q, aq, pq_known = set(), D0, D0, True
        bac_v: Dict[str, Decimal] = defaultdict(lambda: D0)
        ev: Dict[str, Decimal] = defaultdict(lambda: D0)
        daily: Dict[date, Decimal] = defaultdict(lambda: D0)
        pend = D0
        entry_ids: List[str] = []
        task_ids = []
        for m in links:
            t = tasks.get(normalize_uuid(m.work_task_id))
            if t is None:
                continue
            r = Decimal(m.allocation_ratio)
            tid = normalize_uuid(t.id)
            task_ids.append(tid)
            units.add(normalize_unit(t.unit))
            if t.target_quantity is None:
                pq_known = False
            else:
                bac_q += Decimal(t.target_quantity) * r
                if t.unit_price is not None and t.currency:
                    bac_v[t.currency] += Decimal(t.target_quantity) * Decimal(t.unit_price) * r
            aq += by_task_qty.get(tid, D0) * r
            pend += pending_qty.get(tid, D0) * r
            for cur, amt in by_task_amount.get(tid, {}).items():
                ev[cur] += amt * r
            for d, q in by_task_daily.get(tid, {}).items():
                daily[d] += q * r
            entry_ids += by_task_entries.get(tid, [])
            wp = wps.get(normalize_uuid(t.workpoint_id))
            item["work_tasks"].append({"work_task_id": tid, "label": f"{wp.name if wp else ''} {t.process_name or t.process_code}",
                                       "process_name": t.process_name or t.process_code,
                                       "allocation_ratio": float(r), "target_quantity": _f(t.target_quantity), "unit": t.unit,
                                       "unit_price": _f(t.unit_price, 2), "currency": t.currency})
        unit = next(iter(units)) if len(units) == 1 else None
        frac = _planned_fraction(cal, b_start, b_finish, as_of)
        item.update({"unit": unit, "entry_count": len(entry_ids), "entry_ids": entry_ids[:50],
                     "pending_quantity": _f(pend)})
        if unit is None:
            item["risk_reasons"].append("映射任务单位不一致，不合计数量")
            activities.append(item)
            continue
        item["actual_quantity"] = _f(aq)
        item["target_quantity"] = _f(bac_q) if pq_known else None
        if pq_known and bac_q > 0:
            item["actual_pct"] = round(float(aq / bac_q * 100), 1)
            if frac is not None:
                pq = bac_q * Decimal(str(frac))
                item["planned_quantity_to_date"] = _f(pq)
                item["planned_pct"] = round(frac * 100, 1)
                item["quantity_gap"] = _f(aq - pq)
                item["pct_gap"] = round(item["actual_pct"] - item["planned_pct"], 1)
        # 产值
        values = []
        for cur, bac in bac_v.items():
            pv = bac * Decimal(str(frac)) if frac is not None else None
            evc = ev.get(cur, D0)
            values.append({"currency": cur, "bac": _f(bac, 2), "pv": _f(pv, 2), "ev": _f(evc, 2),
                           "spi": round(float(evc / pv), 2) if pv and pv > 0 else None})
            value_tot[cur]["bac"] += bac
            value_tot[cur]["pv"] += pv or D0
            value_tot[cur]["ev"] += evc
        item["value"] = values

        # 工期：近期产量→预测
        recent_start = as_of
        n = 0
        while n < RECENT_WORKDAYS and (as_of - recent_start).days < 60:
            if cal.is_workday(recent_start):
                n += 1
            if n < RECENT_WORKDAYS:
                recent_start -= timedelta(days=1)
        recent_q = sum((q for d, q in daily.items() if recent_start <= d <= as_of), D0)
        recent_days = cal.workdays_between(recent_start, as_of)
        rate = (recent_q / recent_days) if recent_days else D0
        item["recent_rate"] = _f(rate)
        item["recent_window"] = f"{recent_start.isoformat()}~{as_of.isoformat()}（{recent_days}个工作日）"
        remaining = (bac_q - aq) if pq_known else None
        if remaining is not None:
            item["remaining_quantity"] = _f(max(remaining, D0))
        if cur_finish and remaining is not None and remaining > 0:
            days_left_plan = cal.workdays_between(as_of + timedelta(days=1), cur_finish)
            item["required_rate"] = _f(remaining / days_left_plan) if days_left_plan > 0 else None
            item["workdays_left_in_plan"] = days_left_plan
            if rate > 0:
                need = math.ceil(float(remaining / rate))
                forecast = cal.add_workdays(as_of, need)
                item["forecast_finish"] = forecast.isoformat()
                slip = (cal.workdays_between(cur_finish + timedelta(days=1), forecast) if forecast > cur_finish
                        else -cal.workdays_between(forecast + timedelta(days=1), cur_finish))
                item["slip_workdays"] = slip
            elif b_start and as_of >= b_start:
                item["forecast_finish"] = None
                item["slip_workdays"] = None
                item["risk_reasons"].append(f"近{RECENT_WORKDAYS}个工作日无已批准产量，无法按产量预测完成日")
        elif remaining is not None and remaining <= 0:
            item["slip_workdays"] = 0
            item["forecast_finish"] = "已完成目标量"
        tf_days = None
        if a.total_float_hours is not None:
            tf_days = round(float(a.total_float_hours) / (cal.day_hours or 8.0), 1)
        item["total_float_days"] = tf_days
        # 已开工作业的风险看"完成浮时"（P6最晚完成−当前完成）；无最晚日期时退回总浮时
        compare_float, float_basis = tf_days, "P6总浮时"
        if late_finish and cur_finish and aq > 0:
            ff = (cal.workdays_between(cur_finish + timedelta(days=1), late_finish) if late_finish > cur_finish
                  else -cal.workdays_between(late_finish + timedelta(days=1), cur_finish))
            compare_float, float_basis = float(ff), "P6最晚完成−当前完成（完成浮时）"
        item["finish_float_days"] = compare_float
        item["float_basis"] = float_basis
        tf_days_cmp = compare_float
        risk, reasons = "low", item["risk_reasons"]
        slip = item.get("slip_workdays")
        stalled = item.get("forecast_finish") is None and b_start and as_of >= b_start and (remaining or 0) > 0
        if slip is not None and slip > 0:
            if tf_days_cmp is not None and slip > tf_days_cmp:
                risk = "high"
                item["completion_delay_lower_bound_workdays"] = round(slip - tf_days_cmp, 1)
                reasons.append(f"预测滞后{slip}个工作日，超过可用浮时{tf_days_cmp}天（{float_basis}），可能推迟后续作业/完工约{round(slip - tf_days_cmp, 1)}个工作日")
            elif critical and (tf_days_cmp is None or tf_days_cmp <= 0):
                risk = "high"
                reasons.append(f"关键作业预测滞后{slip}个工作日")
            else:
                risk = "medium"
                reasons.append(f"预测滞后{slip}个工作日，仍在可用浮时{tf_days_cmp if tf_days_cmp is not None else '未知'}天内（{float_basis}）")
        elif stalled:
            risk = "high" if critical else "medium"
        if item.get("pct_gap") is not None and item["pct_gap"] < -10 and risk == "low":
            risk = "medium"
            reasons.append(f"实物进度落后计划{abs(item['pct_gap'])}个百分点")
        if tf_days_cmp is None and risk in ("medium", "high"):
            reasons.append("导入无浮时数据，无法判断是否影响完工")
        item["risk"] = risk
        # 影响链
        if risk in ("medium", "high") and succ.get(aid):
            seen, queue, chain = {aid}, list(succ[aid]), []
            while queue and len(chain) < 12:
                sid = queue.pop(0)
                if sid in seen:
                    continue
                seen.add(sid)
                s = act_by_id.get(sid)
                if s:
                    chain.append({"p6_task_id": sid, "task_code": s.task_code, "task_name": s.task_name,
                                  "is_critical": s.is_critical, "total_float_hours": _f(s.total_float_hours, 1)})
                    queue += succ.get(sid, [])
            item["downstream"] = chain
        if include_causes and risk in ("medium", "high"):
            item["causes"] = await _causes(db, project_id, task_ids, as_of, recent_start, rate, item, issues_open, daily)
        activities.append(item)

    # 前推：未开工作业与里程碑按紧前作业的预测完成日前推（FS/SS+滞后，计划工期不变），不重排已开工作业
    by_aid = {x["p6_task_id"]: x for x in activities}

    def _d(v):
        try:
            return date.fromisoformat(v) if v and v != "已完成目标量" else None
        except ValueError:
            return None

    for _ in range(len(activities)):
        changed = False
        for x in activities:
            started = (x.get("actual_quantity") or 0) > 0
            if started or _d(x.get("forecast_finish")) or x.get("forecast_finish") == "已完成目标量":
                continue
            act = act_by_id[x["p6_task_id"]]
            cal = cals.get(act.calendar_id or "") or calendar_days_reference()
            cands, waiting, driver = [], False, None
            for pid, rtype, lag_h in pred.get(x["p6_task_id"], []):
                p_item = by_aid.get(pid)
                if p_item is None:
                    continue
                lag = int(round(lag_h / (cal.day_hours or 8.0)))
                pf = p_item.get("forecast_finish")
                if rtype == "SS":
                    ps = _d(p_item.get("forecast_start")) or _d(p_item.get("baseline_start"))
                    if (p_item.get("actual_quantity") or 0) > 0 or pf == "已完成目标量":
                        continue
                    if ps is None:
                        waiting = True
                        continue
                    cands.append((cal.add_workdays(ps, lag), p_item["task_code"]))
                else:
                    if pf == "已完成目标量":
                        continue
                    pfd = _d(pf)
                    if pfd is None:
                        waiting = True
                        continue
                    cands.append((cal.add_workdays(pfd, lag + 1), p_item["task_code"]))
            if waiting:
                continue
            bs, bf = _d(x.get("baseline_start")), _d(x.get("current_finish")) or _d(x.get("baseline_finish"))
            start = max([c[0] for c in cands] + [cal.add_workdays(as_of, 1)] + ([bs] if bs else []))
            if cands:
                driver = max(cands)[1]
            dur = cal.workdays_between(bs, _d(x.get("baseline_finish"))) if bs and _d(x.get("baseline_finish")) else 1
            finish = start if x.get("milestone") else cal.add_workdays(start, max(dur, 1) - 1)
            x["forecast_start"] = start.isoformat()
            x["forecast_finish"] = finish.isoformat()
            x["forecast_driver"] = driver
            x["forecast_basis"] = "按紧前作业预测完成日前推（FS/SS+滞后，计划工期不变，未重排资源）"
            if bf:
                x["slip_workdays"] = cal.workdays_between(bf + timedelta(days=1), finish) if finish > bf else -cal.workdays_between(finish + timedelta(days=1), bf)
                tfd = x.get("total_float_days")
                if x.get("milestone") and x["slip_workdays"] > 0:
                    x["risk_reasons"] = [f"由紧前作业{driver}推算，预测推迟{x['slip_workdays']}个工作日"]
                elif x["slip_workdays"] > 0 and x["risk"] in ("low", "unknown") and tfd is not None and x["slip_workdays"] > tfd:
                    x["risk_reasons"].append(f"受紧前作业{driver}影响，开工推迟，预测完成晚于计划{x['slip_workdays']}个工作日（已超出本作业总浮时）")
            changed = True
        if not changed:
            break
    activities.sort(key=lambda x: ({"high": 0, "medium": 1, "low": 2, "milestone": 3, "unknown": 4}[x["risk"]],
                                   -(x.get("slip_workdays") or 0)))
    result["activities"] = activities
    result["value"] = [{"currency": c, "bac": _f(v["bac"], 2), "pv": _f(v["pv"], 2), "ev": _f(v["ev"], 2),
                        "spi": round(float(v["ev"] / v["pv"]), 2) if v["pv"] > 0 else None,
                        "ev_pct": round(float(v["ev"] / v["bac"] * 100), 1) if v["bac"] > 0 else None,
                        "pv_pct": round(float(v["pv"] / v["bac"] * 100), 1) if v["bac"] > 0 else None}
                       for c, v in sorted(value_tot.items())]
    result["quantity_groups"] = _quantity_groups(activities)
    high = [x for x in activities if x["risk"] == "high"]
    delays = [x.get("completion_delay_lower_bound_workdays") for x in activities if x.get("completion_delay_lower_bound_workdays")]
    result["schedule"] = {
        "high": len(high), "medium": sum(1 for x in activities if x["risk"] == "medium"),
        "low": sum(1 for x in activities if x["risk"] == "low"),
        "unknown": sum(1 for x in activities if x["risk"] == "unknown"),
        "milestones": [{k: x.get(k) for k in ("p6_task_id", "task_code", "task_name", "current_finish", "forecast_finish", "slip_workdays", "forecast_driver", "forecast_basis")}
                       for x in activities if x.get("milestone")],
        "max_completion_delay_lower_bound_workdays": max(delays) if delays else 0,
        "statement": "；".join(
            [f"按逻辑前推，{m['task_name']}预测{m['forecast_finish']}（较计划{m['current_finish']}推迟{m['slip_workdays']}个工作日，驱动作业{m.get('forecast_driver') or '—'}）"
             for m in activities if m.get("milestone") and (m.get("slip_workdays") or 0) > 0]
            + ([f"{len(delays)}项作业预测滞后超过P6可用浮时（最大超出{_fmt_days(max(delays))}个工作日）"] if delays else [])
        ) + "。未重算全网资源与约束，需计划工程师在P6中复核。" if (delays or any(m.get("milestone") and (m.get("slip_workdays") or 0) > 0 for m in activities))
        else "未发现预测滞后超过可用浮时的作业，里程碑按逻辑前推未见推迟。",
    }
    result["weekly"] = await weekly_series(db, project_id, as_of, activities, cals, fact_cutoff)
    return result


async def _causes(db, project_id, task_ids, as_of, recent_start, rate, item, issues_open, daily) -> List[dict]:
    """收集偏差可能原因的数据依据（不下结论，由解释层组织语言）。"""
    causes = []
    logs = (await db.execute(select(DailyLog).where(
        DailyLog.project_id == project_id, DailyLog.work_task_id.in_(task_ids),
        DailyLog.date >= as_of - timedelta(days=42), DailyLog.date <= as_of))).scalars().all()
    recent = [l for l in logs if l.date >= recent_start]
    earlier = [l for l in logs if l.date < recent_start]

    def avg(rows, attr):
        vals = [getattr(r, attr) for r in rows if getattr(r, attr) is not None]
        return round(sum(vals) / len(vals), 1) if vals else None

    rp, ep = avg(recent, "personnel_count"), avg(earlier, "personnel_count")
    rm, em = avg(recent, "machinery_count"), avg(earlier, "machinery_count")
    if rp is not None and ep is not None and rp < ep * 0.85:
        causes.append({"code": "resource_drop", "text": f"近期日均人数{rp}，低于前期{ep}",
                       "evidence": {"type": "daily_logs", "ids": [str(l.id) for l in recent[:10]]}})
    if rm is not None and em is not None and rm < em * 0.85:
        causes.append({"code": "machine_drop", "text": f"近期日均机械{rm}台，低于前期{em}台",
                       "evidence": {"type": "daily_logs", "ids": [str(l.id) for l in recent[:10]]}})
    rain = [l for l in recent if l.weather and "雨" in l.weather]
    if rain:
        causes.append({"code": "weather", "text": f"近期{len(rain)}天日报记录降雨",
                       "evidence": {"type": "daily_logs", "ids": [str(l.id) for l in rain]}})
    report_days = {l.date for l in recent}
    if item.get("recent_window") and len(report_days) < 4:
        causes.append({"code": "few_reports", "text": f"近期仅{len(report_days)}天有报量记录，可能停工或漏报",
                       "evidence": {"type": "daily_logs", "ids": [str(l.id) for l in recent]}})
    if item.get("pending_quantity"):
        causes.append({"code": "pending_review", "text": f"另有{item['pending_quantity']}{item.get('unit') or ''}待审核未入账",
                       "evidence": {"type": "daily_logs_pending", "ids": []}})
    related = [i for i in issues_open if normalize_uuid(i.work_task_id) in task_ids]
    if related:
        causes.append({"code": "open_issues", "text": f"关联未销项问题{len(related)}项：" + "；".join(i.title for i in related[:3]),
                       "evidence": {"type": "issues", "ids": [str(i.id) for i in related]}})
    if item.get("required_rate") and rate is not None and item["required_rate"] > 0:
        causes.append({"code": "productivity", "text": f"近期日均产量{_f(rate)}{item.get('unit') or ''}，按期完成需{item['required_rate']}{item.get('unit') or ''}/工作日",
                       "evidence": {"type": "actual_entries", "ids": item.get("entry_ids", [])[:20]}})
    return causes


def _quantity_groups(activities: List[dict]) -> List[dict]:
    groups: Dict[tuple, Dict[str, Any]] = {}
    for a in activities:
        if not a.get("mapped") or a.get("unit") is None or a.get("target_quantity") is None:
            continue
        name = (a.get("work_tasks") or [{}])[0].get("process_name") or a.get("task_name")
        key = (name, a["unit"])
        g = groups.setdefault(key, {"group": name, "unit": a["unit"], "target": 0.0, "actual": 0.0, "planned_to_date": 0.0, "activities": 0})
        g["target"] += a["target_quantity"]
        g["actual"] += a.get("actual_quantity") or 0
        g["planned_to_date"] += a.get("planned_quantity_to_date") or 0
        g["activities"] += 1
    out = []
    for g in groups.values():
        g["actual_pct"] = round(g["actual"] / g["target"] * 100, 1) if g["target"] else None
        g["planned_pct"] = round(g["planned_to_date"] / g["target"] * 100, 1) if g["target"] else None
        for k in ("target", "actual", "planned_to_date"):
            g[k] = round(g[k], 3)
        out.append(g)
    return sorted(out, key=lambda g: g["group"])


def _task_groups_without_plan(tasks, wps, by_task_qty) -> List[dict]:
    out = []
    for tid, t in tasks.items():
        wp = wps.get(normalize_uuid(t.workpoint_id))
        out.append({"group": f"{wp.name if wp else ''} {t.process_name or t.process_code}", "unit": t.unit,
                    "target": _f(t.target_quantity), "actual": _f(by_task_qty.get(tid, D0)), "planned_to_date": None,
                    "actual_pct": round(float(by_task_qty.get(tid, D0) / Decimal(t.target_quantity) * 100), 1)
                    if t.target_quantity else None, "planned_pct": None})
    return out


def _value_totals_without_plan(by_task_amount) -> List[dict]:
    tot: Dict[str, Decimal] = defaultdict(lambda: D0)
    for amounts in by_task_amount.values():
        for c, v in amounts.items():
            tot[c] += v
    return [{"currency": c, "ev": _f(v, 2), "bac": None, "pv": None, "spi": None} for c, v in tot.items()]


async def weekly_series(db, project_id, as_of, activities, cals, fact_cutoff=None) -> List[dict]:
    """周度 EV（账本按周汇总）、PV（计划按周分布）与外部周产值记录（真实导入/仿真分列）。"""
    from app.models.siteloop import WeeklyValueRecord
    rows = await ledger_rows(db, project_id, as_of, fact_cutoff)
    ev_week: Dict[tuple, Decimal] = defaultdict(lambda: D0)
    for e in rows:
        if e.unit_price is None or not e.currency:
            continue
        ws = e.occurrence_date - timedelta(days=e.occurrence_date.weekday())
        ev_week[(ws, e.currency)] += Decimal(e.quantity) * Decimal(e.unit_price)
    pv_week: Dict[tuple, Decimal] = defaultdict(lambda: D0)
    for a in activities:
        if not a.get("mapped") or not a.get("baseline_start") or not a.get("baseline_finish"):
            continue
        start, finish = date.fromisoformat(a["baseline_start"]), date.fromisoformat(a["baseline_finish"])
        cal = calendar_days_reference()
        for v in a.get("value") or []:
            total = cal.workdays_between(start, finish) or 1
            per_day = Decimal(str(v["bac"])) / total
            d = start
            while d <= finish:
                ws = d - timedelta(days=d.weekday())
                pv_week[(ws, v["currency"])] += per_day
                d += timedelta(days=1)
    ext = (await db.execute(select(WeeklyValueRecord).where(WeeklyValueRecord.project_id == project_id))).scalars().all()
    ext_map = {(r.week_start, r.currency, r.source_kind): r for r in ext}
    keys = {k for k in ev_week} | {k for k in pv_week if k[0] <= as_of + timedelta(days=28)} | {(r.week_start, r.currency) for r in ext}
    out = []
    for ws, cur in sorted(keys):
        real = ext_map.get((ws, cur, "real_import"))
        sim = ext_map.get((ws, cur, "synthetic"))
        out.append({"week_start": ws.isoformat(), "currency": cur,
                    "ev": _f(ev_week.get((ws, cur)), 2) if (ws, cur) in ev_week else (0.0 if ws <= as_of else None),
                    "pv": _f(pv_week.get((ws, cur)), 2),
                    "external_real": _f(Decimal(real.output_value), 2) if real else None,
                    "external_synthetic": _f(Decimal(sim.output_value), 2) if sim else None})
    return out
