"""固定模板周报/月报（报告编写员）。

模板 = 章节 + 指标口径 + 统计周期 + 数据来源，全部在代码中版本化（TEMPLATES）。
- 数值：程序按口径计算，附来源（账本行/问题/日报ID），冻结在版本里。
- 文字：只填各章节"解释"槽位；模型可用时由模型组织语言，但其中出现的数字必须来自本章节指标，
  否则丢弃并使用规则模板文字；engine 如实记录。
- 生命周期：draft（可重算、可人工改写解释文字）→ published（内容哈希冻结，不可改）
  → 修订另起 revision，旧版保留并标 superseded，修订说明列出指标差异。
"""
from __future__ import annotations

import calendar
import hashlib
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException, NotFoundException, ValidationException
from app.core.ids import normalize_uuid
from app.core.time_utils import utcnow_naive
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.fact_ledger import ActualEntry, WorkTask
from app.models.issue import Issue, IssueStatus
from app.models.project import Project
from app.models.siteloop import AgentSuggestion, ReportEdition
from app.models.workpoint import Workpoint
from app.services.siteloop import progress_engine
from app.services.siteloop.agent_runtime import AgentContext, llm_json, record_run

TEMPLATES: Dict[str, Dict[str, Any]] = {
    "weekly_v1": {
        "name": "项目周报（固定模板 v1）", "version": "1.0", "period": "week",
        "period_rule": "自然周：周一 00:00 至周日 24:00（项目当地日期）；事实截点=生成时刻，之后入账的实绩不计入本版",
        "sections": [
            {"key": "overview", "title": "一、本周概况", "metrics": ["period_ev", "cum_ev", "ev_pct", "pv_pct", "spi"]},
            {"key": "quantities", "title": "二、主要实物工程量", "metrics": ["quantity_table"]},
            {"key": "schedule", "title": "三、进度与工期风险", "metrics": ["risk_high", "risk_medium", "delay_lower_bound", "risk_table"]},
            {"key": "safety_quality", "title": "四、安全与质量", "metrics": ["issues_new", "issues_closed", "issues_overdue", "hazard_confirmed", "hazard_rejected"]},
            {"key": "resources", "title": "五、现场资源投入（日报申报口径）", "metrics": ["avg_personnel", "avg_machinery", "report_days"]},
            {"key": "data", "title": "六、数据状态", "metrics": ["pending_review", "returned", "audit_open"]},
            {"key": "next", "title": "七、下期计划与需决策事项", "metrics": ["next_activities", "decisions"]},
        ],
    },
    "monthly_v1": {
        "name": "项目月报（固定模板 v1）", "version": "1.0", "period": "month",
        "period_rule": "自然月：1日 00:00 至月末 24:00；事实截点=生成时刻",
        "sections": [
            {"key": "overview", "title": "一、本月概况", "metrics": ["period_ev", "cum_ev", "ev_pct", "pv_pct", "spi"]},
            {"key": "trend", "title": "二、周度产值趋势", "metrics": ["weekly_trend"]},
            {"key": "quantities", "title": "三、主要实物工程量", "metrics": ["quantity_table"]},
            {"key": "schedule", "title": "四、进度与工期风险", "metrics": ["risk_high", "risk_medium", "delay_lower_bound", "risk_table"]},
            {"key": "safety_quality", "title": "五、安全与质量", "metrics": ["issues_new", "issues_closed", "issues_overdue", "hazard_confirmed", "hazard_rejected"]},
            {"key": "resources", "title": "六、现场资源投入（日报申报口径）", "metrics": ["avg_personnel", "avg_machinery", "report_days"]},
            {"key": "data", "title": "七、数据状态", "metrics": ["pending_review", "returned", "audit_open"]},
            {"key": "next", "title": "八、下月计划与需决策事项", "metrics": ["next_activities", "decisions"]},
        ],
    },
}

METRIC_DEFS: Dict[str, Dict[str, str]] = {
    "period_ev": {"label": "本期完成产值（已批准）", "rule": "Σ 本期发生且截点前入账的实绩行 数量×入账冻结单价；按币种分列；缺价行不计", "source": "actual_entries"},
    "cum_ev": {"label": "累计完成产值（已批准）", "rule": "Σ 期末前发生且截点前入账的实绩行 数量×单价", "source": "actual_entries"},
    "ev_pct": {"label": "产值完成率", "rule": "累计EV / 已映射作业BAC（目标量×单价×分配比例）", "source": "actual_entries+work_tasks"},
    "pv_pct": {"label": "计划产值完成率（期末）", "rule": "PV/BAC，PV按基线窗口工作日线性分布", "source": "p6_tasks+work_tasks"},
    "spi": {"label": "进度绩效指数SPI", "rule": "EV/PV（产值口径）", "source": "derived"},
    "quantity_table": {"label": "实物工程量", "rule": "按作业WBS末级分组，同单位合计；本期=本期发生账本净量", "source": "actual_entries"},
    "risk_high": {"label": "高风险作业数", "rule": "预测滞后超过总浮时，或关键作业滞后/停滞", "source": "progress_engine"},
    "risk_medium": {"label": "中风险作业数", "rule": "预测滞后在浮时内或实物进度落后>10个百分点", "source": "progress_engine"},
    "delay_lower_bound": {"label": "完工推迟下限（工作日）", "rule": "max(滞后−总浮时)，未重算全网", "source": "progress_engine"},
    "risk_table": {"label": "重点风险作业", "rule": "高/中风险作业前8项", "source": "progress_engine"},
    "issues_new": {"label": "本期新增安全/质量问题", "rule": "本期创建的问题数（含AI建议经人确认生成）", "source": "issues"},
    "issues_closed": {"label": "本期销项", "rule": "本期完成复查关闭的问题数", "source": "issues"},
    "issues_overdue": {"label": "逾期未销项", "rule": "期末时整改期限已过且未关闭/作废", "source": "issues"},
    "hazard_confirmed": {"label": "AI隐患建议经确认", "rule": "本期安全巡检员建议中被采纳/修正的数量", "source": "agent_suggestions"},
    "hazard_rejected": {"label": "AI隐患建议被驳回", "rule": "本期被驳回的数量（用于评估误报）", "source": "agent_suggestions"},
    "avg_personnel": {"label": "日均现场人数", "rule": "本期已批准日报人数之和/有报日数（申报口径，非考勤）", "source": "daily_logs"},
    "avg_machinery": {"label": "日均机械台数", "rule": "本期已批准日报机械台数之和/有报日数（申报口径，不含照片识别）", "source": "daily_logs"},
    "report_days": {"label": "有报日数", "rule": "本期有已批准日报的日历日数", "source": "daily_logs"},
    "pending_review": {"label": "待审核报量", "rule": "截点时待复核日报数（未计入本报告任何数值）", "source": "daily_logs"},
    "returned": {"label": "本期退回", "rule": "本期被退回修改的日报数", "source": "daily_logs"},
    "audit_open": {"label": "数据审核未处理提示", "rule": "数据审核员open状态建议数", "source": "agent_suggestions"},
    "next_activities": {"label": "下期计划作业", "rule": "当前计划窗口与下一期重叠的已映射作业", "source": "p6_tasks"},
    "decisions": {"label": "待决策事项", "rule": "open状态的高风险进度建议", "source": "agent_suggestions"},
    "weekly_trend": {"label": "周度产值", "rule": "本月各周EV（账本）、PV（计划）、外部台账（真实导入/仿真分列）", "source": "actual_entries+weekly_value_records"},
}


def period_of(template_code: str, any_day: date) -> Tuple[date, date]:
    tpl = TEMPLATES[template_code]
    if tpl["period"] == "week":
        start = any_day - timedelta(days=any_day.weekday())
        return start, start + timedelta(days=6)
    start = any_day.replace(day=1)
    return start, start.replace(day=calendar.monthrange(start.year, start.month)[1])


def _money(v: Decimal) -> float:
    return round(float(v), 2)


async def compute_metrics(db: AsyncSession, project_id: str, template_code: str, start: date, end: date,
                          cutoff: datetime) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    metrics: Dict[str, Any] = {}
    refs: Dict[str, Any] = {}
    rows = (await db.execute(select(ActualEntry).where(
        ActualEntry.project_id == project_id, ActualEntry.occurrence_date <= end,
        ActualEntry.released_at <= cutoff))).scalars().all()
    period_rows = [r for r in rows if start <= r.occurrence_date <= end]
    pev, cev = defaultdict(Decimal), defaultdict(Decimal)
    for r in rows:
        if r.unit_price is not None and r.currency:
            amt = Decimal(r.quantity) * Decimal(r.unit_price)
            cev[r.currency] += amt
            if start <= r.occurrence_date <= end:
                pev[r.currency] += amt
    metrics["period_ev"] = [{"currency": c, "value": _money(v)} for c, v in sorted(pev.items())]
    metrics["cum_ev"] = [{"currency": c, "value": _money(v)} for c, v in sorted(cev.items())]
    refs["period_ev"] = [normalize_uuid(r.id) for r in period_rows]
    refs["cum_ev"] = {"count": len(rows)}

    analysis = await progress_engine.compute(db, project_id, end, fact_cutoff=cutoff)
    metrics["ev_pct"] = [{"currency": v["currency"], "value": v.get("ev_pct")} for v in analysis["value"]]
    metrics["pv_pct"] = [{"currency": v["currency"], "value": v.get("pv_pct")} for v in analysis["value"]]
    metrics["spi"] = [{"currency": v["currency"], "value": v.get("spi")} for v in analysis["value"]]

    # 实物量：本期 / 累计
    tasks = {normalize_uuid(t.id): t for t in (await db.execute(select(WorkTask).where(WorkTask.project_id == project_id))).scalars().all()}
    period_by_task = defaultdict(Decimal)
    for r in period_rows:
        period_by_task[normalize_uuid(r.work_task_id)] += Decimal(r.quantity)
    table = []
    for g in analysis["quantity_groups"]:
        table.append({**g, "period": None})
    # 本期按作业分组：借用活动映射
    act_period = defaultdict(Decimal)
    for a in analysis["activities"]:
        if not a.get("mapped") or not a.get("unit"):
            continue
        name = (a.get("work_tasks") or [{}])[0].get("process_name") or a.get("task_name")
        for wt in a.get("work_tasks", []):
            act_period[(name, a["unit"])] += period_by_task.get(wt["work_task_id"], Decimal(0)) * Decimal(str(wt["allocation_ratio"]))
    for row in table:
        row["period"] = round(float(act_period.get((row["group"], row["unit"]), Decimal(0))), 3)
    if not analysis.get("plan"):
        table = [{"group": g["group"], "unit": g["unit"], "target": g["target"], "actual": g["actual"],
                  "planned_to_date": None, "actual_pct": g["actual_pct"], "planned_pct": None,
                  "period": round(float(period_by_task.get(tid, 0)), 3)} for tid, g in zip(tasks, analysis["quantity_groups"])]
    metrics["quantity_table"] = table
    refs["quantity_table"] = refs["period_ev"]

    sch = analysis.get("schedule") or {}
    metrics["risk_high"] = sch.get("high", 0)
    metrics["risk_medium"] = sch.get("medium", 0)
    metrics["delay_lower_bound"] = sch.get("max_completion_delay_lower_bound_workdays", 0)
    risky = [a for a in analysis["activities"] if a["risk"] in ("high", "medium")][:8]
    metrics["risk_table"] = [{"task_code": a["task_code"], "task_name": a["task_name"], "risk": a["risk"],
                              "actual_pct": a.get("actual_pct"), "planned_pct": a.get("planned_pct"),
                              "slip_workdays": a.get("slip_workdays"), "total_float_days": a.get("total_float_days"),
                              "forecast_finish": a.get("forecast_finish"), "current_finish": a.get("current_finish")} for a in risky]
    refs["risk_table"] = [a["p6_task_id"] for a in risky]
    metrics["schedule_statement"] = sch.get("statement")

    start_dt, end_dt = datetime.combine(start, datetime.min.time()), datetime.combine(end + timedelta(days=1), datetime.min.time())
    end_dt = min(end_dt, cutoff)
    issues = (await db.execute(select(Issue).where(Issue.project_id == project_id, Issue.created_at <= cutoff))).scalars().all()
    new = [i for i in issues if start_dt <= i.created_at < end_dt and (i.category in ("安全", "质量"))]
    closed = [i for i in issues if i.status == IssueStatus.closed and i.reviewed_at and start_dt <= i.reviewed_at < end_dt]
    overdue = [i for i in issues if i.deadline and i.deadline < end and i.status not in (IssueStatus.closed, IssueStatus.voided)]
    metrics["issues_new"] = {"total": len(new), "安全": sum(1 for i in new if i.category == "安全"), "质量": sum(1 for i in new if i.category == "质量")}
    metrics["issues_closed"] = len(closed)
    metrics["issues_overdue"] = len(overdue)
    refs["issues_new"] = [normalize_uuid(i.id) for i in new]
    refs["issues_closed"] = [normalize_uuid(i.id) for i in closed]
    refs["issues_overdue"] = [normalize_uuid(i.id) for i in overdue]
    sugs = (await db.execute(select(AgentSuggestion).where(
        AgentSuggestion.project_id == project_id, AgentSuggestion.created_at <= cutoff))).scalars().all()
    hz = [s for s in sugs if s.kind == "safety_hazard" and s.decided_at and start_dt <= s.decided_at < end_dt]
    metrics["hazard_confirmed"] = sum(1 for s in hz if s.status in ("accepted", "corrected", "resolved"))
    metrics["hazard_rejected"] = sum(1 for s in hz if s.status == "rejected")
    refs["hazard_confirmed"] = [normalize_uuid(s.id) for s in hz]

    logs = (await db.execute(select(DailyLog).where(
        DailyLog.project_id == project_id, DailyLog.date >= start, DailyLog.date <= end))).scalars().all()
    approved = [l for l in logs if l.status == DailyLogStatus.submitted and l.approved_at and l.approved_at <= cutoff]
    by_day_p, by_day_m = defaultdict(int), defaultdict(int)
    for l in approved:
        if l.personnel_count is not None:
            by_day_p[l.date] += l.personnel_count
        if l.machinery_count is not None:
            by_day_m[l.date] += l.machinery_count
    days = {l.date for l in approved}
    metrics["avg_personnel"] = round(sum(by_day_p.values()) / len(by_day_p), 1) if by_day_p else None
    metrics["avg_machinery"] = round(sum(by_day_m.values()) / len(by_day_m), 1) if by_day_m else None
    metrics["report_days"] = len(days)
    refs["avg_personnel"] = [normalize_uuid(l.id) for l in approved]
    pending = (await db.execute(select(func.count()).select_from(DailyLog).where(
        DailyLog.project_id == project_id, DailyLog.status == DailyLogStatus.pending_review))).scalar() or 0
    metrics["pending_review"] = int(pending)
    metrics["returned"] = sum(1 for l in logs if l.status == DailyLogStatus.returned)
    metrics["audit_open"] = sum(1 for s in sugs if s.agent_code == "data_audit" and s.status == "open")

    n_start = end + timedelta(days=1)
    n_end = period_of(template_code, n_start)[1]
    nxt = []
    for a in analysis["activities"]:
        if not a.get("mapped"):
            continue
        s = a.get("baseline_start")
        f = a.get("current_finish") or a.get("baseline_finish")
        if s and f and date.fromisoformat(s) <= n_end and date.fromisoformat(f) >= n_start and (a.get("actual_pct") or 0) < 100:
            nxt.append({"task_code": a["task_code"], "task_name": a["task_name"], "remaining_quantity": a.get("remaining_quantity"),
                        "unit": a.get("unit"), "required_rate": a.get("required_rate")})
    metrics["next_activities"] = nxt[:12]
    dec = [s for s in sugs if s.kind == "schedule_risk" and s.status == "open" and s.severity in ("high", "critical")]
    metrics["decisions"] = [{"suggestion_id": normalize_uuid(s.id), "title": s.title} for s in dec[:8]]
    refs["decisions"] = [normalize_uuid(s.id) for s in dec]
    if template_code.startswith("monthly"):
        metrics["weekly_trend"] = [w for w in analysis["weekly"] if start - timedelta(days=6) <= date.fromisoformat(w["week_start"]) <= end]
    metrics["_analysis_notes"] = analysis.get("notes", [])
    metrics["_plan"] = analysis.get("plan")
    return metrics, refs


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:,.2f}".rstrip("0").rstrip(".") if abs(v) < 1e15 else str(v)
    return str(v)


def _money_list(items) -> str:
    return "；".join(f"{i['currency']} {_fmt(i['value'])}" for i in items if i.get("value") is not None) or "无已定价实绩"


def rule_narrative(key: str, m: Dict[str, Any]) -> str:
    if key == "overview":
        spi = "；".join(f"{i['currency']} SPI {i['value']}" for i in m["spi"] if i.get("value") is not None) or "SPI无法计算（缺计划或价格）"
        ev = "；".join(f"{i['currency']} {i['value']}%" for i in m["ev_pct"] if i.get("value") is not None)
        pv = "；".join(f"{i['currency']} {i['value']}%" for i in m["pv_pct"] if i.get("value") is not None)
        return f"本期完成产值 {_money_list(m['period_ev'])}，累计 {_money_list(m['cum_ev'])}。产值完成率 {ev or '未知'}，计划应完成 {pv or '未知'}，{spi}。"
    if key == "quantities":
        rows = sorted([r for r in m["quantity_table"] if r.get("target")], key=lambda r: (r.get("actual_pct") or 0) - (r.get("planned_pct") or 0))
        if not rows:
            return "暂无可统计的实物工程量（缺少目标量或计划映射）。"
        worst = rows[0]
        return (f"共{len(rows)}类主要工程量。差距最大的是{worst['group']}：累计{_fmt(worst['actual'])}{worst['unit']}，"
                f"完成{worst.get('actual_pct')}%，计划至今{worst.get('planned_pct')}%。")
    if key == "schedule":
        return f"高风险作业{m['risk_high']}项、中风险{m['risk_medium']}项。{m.get('schedule_statement') or ''}"
    if key == "safety_quality":
        n = m["issues_new"]
        return (f"本期新增安全问题{n['安全']}项、质量问题{n['质量']}项，销项{m['issues_closed']}项，逾期未销项{m['issues_overdue']}项。"
                f"安全巡检员建议经确认{m['hazard_confirmed']}条、驳回{m['hazard_rejected']}条。")
    if key == "resources":
        if m["report_days"] == 0:
            return "本期无已批准日报，资源投入未知（不按0计）。"
        return f"本期{m['report_days']}天有已批准日报，日均现场{m['avg_personnel']}人、机械{m['avg_machinery']}台（日报申报口径）。"
    if key == "data":
        return f"截至截点待审核日报{m['pending_review']}份（未计入本报告），本期退回{m['returned']}份，数据审核提示未处理{m['audit_open']}条。"
    if key == "next":
        return f"下期计划推进作业{len(m['next_activities'])}项；需领导决策事项{len(m['decisions'])}项。"
    if key == "trend":
        weeks = [w for w in m.get("weekly_trend", []) if w.get("ev") is not None]
        return f"本月覆盖{len(weeks)}周的账本产值记录；外部台账（若有）按真实导入与仿真分列，不混算。"
    return ""


def _numbers(text: str) -> set:
    return set(n.rstrip("0").rstrip(".") if "." in n else n for n in re.findall(r"\d+(?:\.\d+)?", (text or "").replace(",", "")))


async def build_sections(db: AsyncSession, project_id: str, template_code: str, metrics: Dict[str, Any],
                         actor_id: Optional[str]) -> Tuple[List[dict], str]:
    tpl = TEMPLATES[template_code]
    sections = []
    for sec in tpl["sections"]:
        sections.append({"key": sec["key"], "title": sec["title"], "metric_keys": sec["metrics"],
                         "narrative": rule_narrative(sec["key"], metrics), "narrative_source": "rules:v1", "edited_by": None})
    engine = "rules:v1"
    ctx = AgentContext(db=db, project_id=project_id, agent_code="report", actor_id=actor_id, trigger="manual")
    ctx.tool("report_metrics", {"template": template_code}, {"sections": len(sections)})
    payload = {s["key"]: {k: metrics.get(k) for k in s["metric_keys"]} for s in sections}
    result = await llm_json(
        "你是工程项目报告编写员。根据各章节已计算指标，为每章写不超过80字的解释性文字，只能使用给出的数字，"
        "不得自行计算或补造。输出JSON {\"sections\":{\"<key>\":\"...\"}}。\n" + json.dumps(payload, ensure_ascii=False, default=str),
        "只输出JSON。")
    if result:
        data, llm_engine = result
        used = 0
        for s in sections:
            text = (data.get("sections") or {}).get(s["key"])
            allowed = _numbers(json.dumps(payload[s["key"]], ensure_ascii=False, default=str))
            if isinstance(text, str) and text.strip() and _numbers(text) <= allowed:
                s["narrative"], s["narrative_source"] = text.strip(), llm_engine
                used += 1
        engine = f"{llm_engine}({used}/{len(sections)}章通过数字校验，其余规则文字)" if used else f"rules:v1({llm_engine}未通过校验)"
    ctx.engine = engine
    await record_run(ctx, output={"sections": len(sections), "engine": engine})
    return sections, engine


def edition_to_dict(e: ReportEdition, *, include_content: bool = True) -> dict:
    tpl = TEMPLATES.get(e.template_code, {})
    out = {
        "id": normalize_uuid(e.id), "project_id": normalize_uuid(e.project_id), "template_code": e.template_code,
        "template_name": tpl.get("name"), "template_version": e.template_version,
        "period_start": e.period_start.isoformat(), "period_end": e.period_end.isoformat(),
        "revision": e.revision, "revision_of_id": normalize_uuid(e.revision_of_id) or None, "status": e.status,
        "data_cutoff": e.data_cutoff.isoformat(), "narrative_engine": e.narrative_engine,
        "content_sha256": e.content_sha256, "change_note": e.change_note,
        "created_at": e.created_at.isoformat() if e.created_at else None,
        "published_at": e.published_at.isoformat() if e.published_at else None,
    }
    if include_content:
        out.update({"metrics": e.metrics, "sections": e.sections, "source_refs": e.source_refs,
                    "metric_defs": METRIC_DEFS, "period_rule": tpl.get("period_rule")})
    return out


def _hash(e: ReportEdition) -> str:
    body = json.dumps({"metrics": e.metrics, "sections": e.sections, "refs": e.source_refs,
                       "period": [e.period_start.isoformat(), e.period_end.isoformat()], "cutoff": e.data_cutoff.isoformat(),
                       "template": [e.template_code, e.template_version], "revision": e.revision},
                      sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(body.encode()).hexdigest()


def _metric_diff(old: dict, new: dict) -> List[str]:
    out = []
    for key in ("period_ev", "cum_ev", "risk_high", "risk_medium", "issues_overdue", "pending_review", "avg_personnel"):
        if json.dumps(old.get(key), sort_keys=True, default=str) != json.dumps(new.get(key), sort_keys=True, default=str):
            out.append(f"{METRIC_DEFS[key]['label']}：{old.get(key)} → {new.get(key)}")
    return out


async def generate(db: AsyncSession, *, project_id: str, template_code: str, any_day: date, actor_id: str,
                   cutoff: Optional[datetime] = None) -> ReportEdition:
    if template_code not in TEMPLATES:
        raise ValidationException("未知报告模板")
    if await db.get(Project, project_id) is None:
        raise NotFoundException("项目不存在")
    start, end = period_of(template_code, any_day)
    cutoff = cutoff or utcnow_naive()
    if start > cutoff.date():
        raise ValidationException("统计周期尚未开始，不能生成报告")
    editions = (await db.execute(select(ReportEdition).where(
        ReportEdition.project_id == project_id, ReportEdition.template_code == template_code,
        ReportEdition.period_start == start).order_by(ReportEdition.revision.desc()).with_for_update())).scalars().all()
    latest = editions[0] if editions else None
    metrics, refs = await compute_metrics(db, project_id, template_code, start, end, cutoff)
    sections, engine = await build_sections(db, project_id, template_code, metrics, actor_id)
    if latest is not None and latest.status == "draft":
        latest.metrics, latest.sections, latest.source_refs = metrics, sections, refs
        latest.data_cutoff, latest.narrative_engine = cutoff, engine
        published = next((e for e in editions if e.status == "published"), None)
        if published is not None:
            latest.change_note = "修订（相对已发布第%d版）：" % published.revision + ("；".join(_metric_diff(published.metrics, metrics)) or "指标无变化，文字或截点更新")
        await db.flush()
        return latest
    revision = (latest.revision + 1) if latest else 1
    edition = ReportEdition(project_id=project_id, template_code=template_code, template_version=TEMPLATES[template_code]["version"],
                            period_start=start, period_end=end, revision=revision, revision_of_id=latest.id if latest else None,
                            status="draft", data_cutoff=cutoff, metrics=metrics, sections=sections, source_refs=refs,
                            narrative_engine=engine, created_by=actor_id)
    if latest is not None:
        edition.change_note = f"修订（相对已发布第{latest.revision}版）：" + ("；".join(_metric_diff(latest.metrics, metrics)) or "指标无变化，文字或截点更新")
    db.add(edition)
    await db.flush()
    return edition


async def edit_narrative(db: AsyncSession, edition: ReportEdition, *, section_key: str, text: str, actor_id: str) -> ReportEdition:
    if edition.status != "draft":
        raise ConflictException("已发布版本不可修改，请生成修订版")
    if not text.strip():
        raise ValidationException("解释文字不能为空")
    sections = [dict(s) for s in edition.sections]
    hit = next((s for s in sections if s["key"] == section_key), None)
    if hit is None:
        raise NotFoundException("章节不存在")
    hit["narrative"], hit["narrative_source"], hit["edited_by"] = text.strip(), "human", actor_id
    edition.sections = sections
    await db.flush()
    return edition


async def publish(db: AsyncSession, edition: ReportEdition, *, actor_id: str) -> ReportEdition:
    if edition.status != "draft":
        raise ConflictException("只有草稿可以发布")
    cas = await db.execute(update(ReportEdition).where(ReportEdition.id == edition.id, ReportEdition.status == "draft")
                           .values(status="published", published_at=utcnow_naive()))
    if cas.rowcount == 0:
        raise ConflictException("该版本已被发布，请刷新")
    await db.execute(update(ReportEdition).where(
        ReportEdition.project_id == edition.project_id, ReportEdition.template_code == edition.template_code,
        ReportEdition.period_start == edition.period_start, ReportEdition.status == "published",
        ReportEdition.id != edition.id).values(status="superseded"))
    await db.refresh(edition)
    edition.published_by = actor_id
    edition.content_sha256 = _hash(edition)
    await db.flush()
    return edition


async def trace(db: AsyncSession, edition: ReportEdition, metric_key: str) -> dict:
    """关键数字溯源：返回该指标引用的账本行/问题/日报明细。"""
    if metric_key not in METRIC_DEFS:
        raise NotFoundException("指标不存在")
    ids = (edition.source_refs or {}).get(metric_key)
    out: Dict[str, Any] = {"metric": metric_key, "definition": METRIC_DEFS[metric_key], "value": (edition.metrics or {}).get(metric_key),
                           "data_cutoff": edition.data_cutoff.isoformat(), "items": []}
    if not isinstance(ids, list) or not ids:
        out["note"] = "该指标为汇总/派生值，来源见口径说明" if not isinstance(ids, list) else "本期无来源记录"
        return out
    src = METRIC_DEFS[metric_key]["source"]
    if src.startswith("actual_entries"):
        rows = (await db.execute(select(ActualEntry, WorkTask, Workpoint, DailyLog)
                                 .join(WorkTask, WorkTask.id == ActualEntry.work_task_id)
                                 .join(Workpoint, Workpoint.id == WorkTask.workpoint_id)
                                 .outerjoin(DailyLog, DailyLog.id == ActualEntry.source_log_id)
                                 .where(ActualEntry.id.in_(ids[:500])).order_by(ActualEntry.occurrence_date))).all()
        for e, t, w, log in rows:
            out["items"].append({"type": "actual_entry", "id": normalize_uuid(e.id), "date": e.occurrence_date.isoformat(),
                                 "task": f"{w.name} {t.process_name or t.process_code}", "kind": e.kind.value,
                                 "quantity": str(e.quantity), "unit": e.unit, "unit_price": str(e.unit_price) if e.unit_price is not None else None,
                                 "currency": e.currency, "amount": str((Decimal(e.quantity) * Decimal(e.unit_price)).quantize(Decimal("0.01"))) if e.unit_price is not None else None,
                                 "source_kind": e.source_kind.value if hasattr(e.source_kind, "value") else e.source_kind,
                                 "daily_log_id": normalize_uuid(e.source_log_id) or None, "released_at": e.released_at.isoformat(),
                                 "approved_by": normalize_uuid(log.approved_by) if log else None})
    elif src == "issues":
        rows = (await db.execute(select(Issue).where(Issue.id.in_(ids[:500])))).scalars().all()
        out["items"] = [{"type": "issue", "id": normalize_uuid(i.id), "title": i.title, "category": i.category,
                         "status": i.status.value, "deadline": i.deadline.isoformat() if i.deadline else None} for i in rows]
    elif src == "daily_logs":
        rows = (await db.execute(select(DailyLog).where(DailyLog.id.in_(ids[:500])))).scalars().all()
        out["items"] = [{"type": "daily_log", "id": normalize_uuid(l.id), "date": l.date.isoformat(), "process": l.process,
                         "personnel_count": l.personnel_count, "machinery_count": l.machinery_count} for l in rows]
    else:
        out["items"] = [{"type": src, "id": i} for i in ids[:200]]
    return out
