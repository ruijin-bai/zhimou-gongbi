"""商务核算员：清单退到后台后的"量价依据"守门人。

- 施工任务缺单价/币种 → 推荐本项目清单（BOQ）项（工序+单位匹配），经商务确认后写入任务价格依据（留痕）。
- 施工任务未映射到当前P6作业 → 推荐作业（工序/桩号/名称匹配），经计划确认后建立显式分配（不自动建立）。
- 同一施工任务在同一计划版本的分配合计≠1 → 提示（<1 有实绩未进入作业统计；>1 不可能，已由服务拦截）。
- 外部周产值（真实导入）与账本EV差异超过10% → 提示对账。
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationException
from app.core.ids import normalize_uuid
from app.models.fact_ledger import TaskPlanMapping, WorkTask, WorkTaskStatus
from app.models.p6 import P6Task
from app.models.siteloop import AgentSuggestion, WeeklyValueRecord
from app.models.workpoint import Workpoint
from app.services.siteloop.agent_runtime import AgentContext, decide, record_run, run_to_dict, suggestion_to_dict
from app.services.siteloop.capture_agent import _bigrams, _task_groups, chainage_range
from app.services.siteloop.progress_engine import latest_import, weekly_series
from app.services.standard_vocabulary_service import normalize_unit


def _match_score(a_text: str, b_text: str) -> float:
    ga, gb = set(_task_groups(a_text)), set(_task_groups(b_text))
    score = 40.0 if ga & gb else (-10.0 if ga and gb else 0.0)
    ra, rb = chainage_range(a_text), chainage_range(b_text)
    if ra and rb:
        score += 30 if min(ra[1], rb[1]) >= max(ra[0], rb[0]) else -20
    score += min(20, len(_bigrams(a_text) & _bigrams(b_text)) * 3)
    return score


async def run(db: AsyncSession, *, project_id: str, actor_id: Optional[str], trigger: str = "manual") -> dict:
    ctx = AgentContext(db=db, project_id=project_id, agent_code="commercial", actor_id=actor_id, trigger=trigger)
    rows = (await db.execute(select(WorkTask, Workpoint).join(Workpoint, Workpoint.id == WorkTask.workpoint_id)
                             .where(WorkTask.project_id == project_id, WorkTask.status == WorkTaskStatus.open))).all()
    ctx.tool("work_tasks", {}, {"open": len(rows)})
    boq = (await db.execute(select(Workpoint).where(Workpoint.project_id == project_id, Workpoint.unit_price.is_not(None)))).scalars().all()
    ctx.tool("boq_items", {}, {"priced_items": len(boq)})
    counts = defaultdict(int)
    for task, wp in rows:
        tid = normalize_uuid(task.id)
        label = f"{wp.name} {task.process_name or task.process_code}"
        if task.unit_price is None or not task.currency:
            counts["missing_price"] += 1
            cands = []
            for item in boq:
                if normalize_unit(item.quantity_unit) != normalize_unit(task.unit):
                    continue
                s = _match_score(label, f"{item.name} {item.code or ''} {item.description or ''}")
                if s > 20:
                    cands.append((s, item))
            cands.sort(key=lambda x: -x[0])
            evidence = [{"type": "work_task", "id": tid, "label": label, "value": {"unit": task.unit}}]
            action = {"type": "configure_price"}
            if cands:
                s, best = cands[0]
                evidence.append({"type": "boq_item", "id": normalize_uuid(best.id), "label": f"{best.code or ''} {best.name}",
                                 "value": {"unit_price": str(best.unit_price), "unit": best.quantity_unit, "score": s}})
                action = {"type": "apply_price", "boq_item_id": normalize_uuid(best.id), "unit_price": str(best.unit_price),
                          "price_basis": f"清单 {best.code or ''} {best.name}（商务确认）",
                          "alternatives": [{"boq_item_id": normalize_uuid(i.id), "label": f"{i.code or ''} {i.name}", "unit_price": str(i.unit_price)} for _, i in cands[1:4]]}
            ctx.suggest(kind="missing_price", severity="medium" if cands else "low",
                        title=f"施工任务缺单价依据：{label}" + (f"，推荐清单 {cands[0][1].code or cands[0][1].name}" if cands else ""),
                        body="缺单价时该任务的批准实绩不计产值。推荐来自本项目清单的工序与单位匹配，需商务确认币种与单价后生效。",
                        evidence=evidence, proposed_action=action, subject_type="work_task", subject_id=tid,
                        dedupe_key=f"price:{tid}", audience="commercial")
    imp = await latest_import(db, project_id)
    if imp is not None:
        acts = (await db.execute(select(P6Task).where(P6Task.import_id == imp.id, P6Task.excluded.is_(False)))).scalars().all()
        maps = (await db.execute(select(TaskPlanMapping).where(TaskPlanMapping.import_id == imp.id, TaskPlanMapping.is_active.is_(True)))).scalars().all()
        ctx.tool("task_plan_mappings", {"import_id": normalize_uuid(imp.id)}, {"active": len(maps), "activities": len(acts)})
        ratio = defaultdict(Decimal)
        for m in maps:
            ratio[normalize_uuid(m.work_task_id)] += Decimal(m.allocation_ratio)
        for task, wp in rows:
            tid = normalize_uuid(task.id)
            label = f"{wp.name} {task.process_name or task.process_code}"
            if tid not in ratio:
                counts["unmapped_task"] += 1
                scored = sorted(((_match_score(label, f"{a.task_name or ''} {a.wbs_path or ''} {a.task_code or ''}"), a) for a in acts), key=lambda x: -x[0])
                best = [x for x in scored if x[0] > 30][:3]
                if not best:
                    continue
                ctx.suggest(kind="unmapped_task", severity="low",
                            title=f"施工任务未关联P6作业：{label}，推荐 {best[0][1].task_code}",
                            body="未关联的任务实绩不进入作业进度统计。推荐依据为工序/桩号/名称匹配，须计划工程师确认分配比例后生效。",
                            evidence=[{"type": "work_task", "id": tid, "label": label, "value": None}] +
                                     [{"type": "p6_task", "id": normalize_uuid(a.id), "label": f"{a.task_code} {a.task_name}", "value": {"score": s}} for s, a in best],
                            proposed_action={"type": "map_plan", "p6_task_id": normalize_uuid(best[0][1].id), "allocation_ratio": "1"},
                            subject_type="work_task", subject_id=tid, dedupe_key=f"map:{tid}:{normalize_uuid(imp.id)}", audience="commercial")
            elif ratio[tid] < Decimal("0.999"):
                counts["partial_allocation"] += 1
                ctx.suggest(kind="partial_allocation", severity="low", title=f"施工任务分配比例合计{ratio[tid]}：{label}",
                            body="分配合计小于1，部分实绩未进入任何作业统计。",
                            evidence=[{"type": "work_task", "id": tid, "label": label, "value": {"ratio_sum": str(ratio[tid])}}],
                            proposed_action={"type": "review_allocation"}, subject_type="work_task", subject_id=tid,
                            dedupe_key=f"alloc:{tid}:{normalize_uuid(imp.id)}", audience="commercial")
    # 外部周产值对账（仅真实导入）
    real = (await db.execute(select(WeeklyValueRecord).where(WeeklyValueRecord.project_id == project_id,
                                                             WeeklyValueRecord.source_kind == "real_import"))).scalars().all()
    ctx.tool("weekly_value_records", {"source_kind": "real_import"}, {"weeks": len(real)})
    if real:
        from datetime import date
        series = {(w["week_start"], w["currency"]): w for w in await weekly_series(db, project_id, date.today(), [], {})}
        for r in real:
            w = series.get((r.week_start.isoformat(), r.currency))
            ev = Decimal(str(w["ev"])) if w and w.get("ev") is not None else Decimal(0)
            ext = Decimal(r.output_value)
            if ext > 0 and abs(ev - ext) / ext > Decimal("0.10"):
                counts["value_gap"] += 1
                ctx.suggest(kind="value_reconciliation", severity="medium",
                            title=f"{r.week_start} 周产值对账差异：台账{ext} vs 系统已批准{ev}（{r.currency}）",
                            body="差异可能来自未审批报量、缺单价任务、或台账口径不同。请商务核对。",
                            evidence=[{"type": "weekly_value_record", "id": normalize_uuid(r.id), "label": f"{r.source_file or '导入'}第{r.source_row}行", "value": str(ext)},
                                      {"type": "metric", "id": "ledger_ev_week", "label": "账本按周EV", "value": str(ev)}],
                            proposed_action={"type": "reconcile"}, subject_type="weekly_value_record", subject_id=normalize_uuid(r.id),
                            dedupe_key=f"recon:{normalize_uuid(r.id)}", audience="commercial")
    run_row = await record_run(ctx, output=dict(counts))
    return {"run": run_to_dict(run_row), "counts": dict(counts)}


async def apply_price(db: AsyncSession, *, suggestion: AgentSuggestion, actor_id: str, currency: str,
                      unit_price: Optional[str] = None, price_basis: Optional[str] = None, note: Optional[str] = None) -> dict:
    """商务确认推荐价格：通过既有任务配置服务写入（留痕），记录采纳/修正。"""
    from app.schemas.fact_ledger import WorkTaskUpdate
    from app.services.task_configuration_service import TaskConfigurationService
    if suggestion.kind != "missing_price" or (suggestion.proposed_action or {}).get("type") != "apply_price":
        raise ValidationException("该建议没有可采纳的清单价格")
    action = suggestion.proposed_action
    price = unit_price or action["unit_price"]
    basis = price_basis or action.get("price_basis")
    task = await TaskConfigurationService.update_task(db, task_id=suggestion.subject_id, data=WorkTaskUpdate(
        unit_price=Decimal(str(price)), currency=currency, price_basis=basis,
        reason=f"商务核算员推荐清单价经人工确认：{basis}"), actor_id=actor_id)
    corrected = str(price) != str(action["unit_price"])
    await decide(db, suggestion, decision="corrected" if corrected else "accepted", actor_id=actor_id, note=note,
                 correction={"unit_price": str(price)} if corrected else None, result_type="work_task", result_id=suggestion.subject_id)
    return {"task": task, "suggestion": suggestion_to_dict(suggestion)}
