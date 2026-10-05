"""工作台：按视角组织"先看什么、该做什么"，每个卡片都能下钻到依据。

视角与权限分离：视角只决定排序和默认展示，数据仍按项目权限与角色权限过滤。
"""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Any, Dict, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import normalize_uuid
from app.core.permission_codes import Permissions
from app.core.permissions import check_permission
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.fact_ledger import TaskPlanMapping, WorkTask, WorkTaskStatus
from app.models.issue import Issue, IssueStatus
from app.models.p6 import P6Task
from app.models.siteloop import AgentSuggestion, CaptureDraft
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.services.siteloop import progress_engine
from app.services.siteloop.agent_runtime import SEVERITY_ORDER, suggestion_to_dict

ROLE_DEFAULT = {
    UserRole.manager: "leader", UserRole.admin: "leader", UserRole.project_manager: "engineering",
    UserRole.documenter: "commercial", UserRole.technician: "field",
}
VIEWS = {
    "leader": "领导", "engineering": "工程", "commercial": "商务", "safety": "安全质量", "field": "现场",
}


def default_view(user: User) -> str:
    return user.workbench_role if user.workbench_role in VIEWS else ROLE_DEFAULT.get(user.role, "field")


async def _suggestions(db, project_id, *, audience=None, kinds=None, limit=10):
    q = select(AgentSuggestion).where(AgentSuggestion.project_id == project_id, AgentSuggestion.status == "open")
    if audience:
        q = q.where(AgentSuggestion.audience == audience)
    if kinds:
        q = q.where(AgentSuggestion.kind.in_(kinds))
    rows = (await db.execute(q.order_by(AgentSuggestion.created_at.desc()).limit(300))).scalars().all()
    rows.sort(key=lambda r: (SEVERITY_ORDER.get(r.severity, 9), -(r.created_at.timestamp() if r.created_at else 0)))
    return [suggestion_to_dict(r) for r in rows[:limit]], len(rows)


async def _issue_pipeline(db, project_id, categories=("安全", "质量")):
    rows = (await db.execute(select(Issue).where(Issue.project_id == project_id, Issue.category.in_(categories)))).scalars().all()
    today = date.today()
    counts = Counter(r.status.value for r in rows)
    overdue = [r for r in rows if r.deadline and r.deadline < today and r.status not in (IssueStatus.closed, IssueStatus.voided)]
    return {
        "counts": {"open": counts.get("open", 0), "dispatched": counts.get("dispatched", 0),
                   "rectifying": counts.get("rectifying", 0), "awaiting_review": counts.get("resolved", 0),
                   "closed": counts.get("closed", 0)},
        "overdue": [{"id": normalize_uuid(r.id), "title": r.title, "deadline": r.deadline.isoformat(), "risk_level": r.risk_level,
                     "status": r.status.value} for r in sorted(overdue, key=lambda r: r.deadline)[:8]],
        "high_open": sum(1 for r in rows if r.risk_level in ("high", "critical") and r.status not in (IssueStatus.closed, IssueStatus.voided)),
    }


def _briefing(analysis: dict, safety: dict, pending: int) -> str:
    parts = []
    for v in analysis.get("value", []):
        if v.get("ev_pct") is not None:
            parts.append(f"产值完成{v['ev_pct']}%（计划{v.get('pv_pct')}%，SPI {v.get('spi')}，{v['currency']}）")
    sch = analysis.get("schedule") or {}
    if sch:
        parts.append(f"高风险作业{sch.get('high', 0)}项、中风险{sch.get('medium', 0)}项")
        late = [m for m in sch.get("milestones") or [] if (m.get("slip_workdays") or 0) > 0]
        for m in late[:2]:
            parts.append(f"{m['task_name'].replace('里程碑：', '')}按逻辑前推预测{m['forecast_finish']}，推迟{m['slip_workdays']}个工作日")
        if not late and sch.get("max_completion_delay_lower_bound_workdays"):
            parts.append(f"有作业滞后超出P6浮时{sch['max_completion_delay_lower_bound_workdays']}个工作日")
    if safety["high_open"]:
        parts.append(f"高风险安全/质量问题未销项{safety['high_open']}项")
    if safety["overdue"]:
        parts.append(f"逾期整改{len(safety['overdue'])}项")
    if pending:
        parts.append(f"待审核报量{pending}份（未计入以上数字）")
    if not analysis.get("plan"):
        parts.append("尚未导入P6计划，无法判断计划偏差")
    return "；".join(parts) + "。" if parts else "暂无可汇总数据。"


async def summary(db: AsyncSession, *, project_id: str, user: User, view: Optional[str] = None,
                  as_of: Optional[date] = None) -> Dict[str, Any]:
    view = view if view in VIEWS else default_view(user)
    as_of = as_of or date.today()
    uid = normalize_uuid(user.id)
    out: Dict[str, Any] = {"view": view, "views": VIEWS, "default_view": default_view(user), "as_of": as_of.isoformat(),
                           "project_id": project_id}
    pending = int((await db.execute(select(func.count()).select_from(DailyLog).where(
        DailyLog.project_id == project_id, DailyLog.status == DailyLogStatus.pending_review))).scalar() or 0)
    if view in ("leader", "engineering", "commercial"):
        analysis = await progress_engine.compute(db, project_id, as_of)
    else:
        analysis = None
    safety = await _issue_pipeline(db, project_id)

    if view == "leader":
        decisions, n_dec = await _suggestions(db, project_id, audience="leader", limit=6)
        out["briefing"] = {"text": _briefing(analysis, safety, pending), "engine": "rules:v1（由计算结果直接生成）"}
        out["kpis"] = {"value": analysis["value"], "schedule": analysis["schedule"], "safety": {"high_open": safety["high_open"], "overdue": len(safety["overdue"])},
                       "pending_review": pending, "plan": analysis.get("plan")}
        out["decisions"] = {"items": decisions, "total": n_dec}
        out["deviations"] = [_act_brief(a) for a in analysis["activities"] if a["risk"] in ("high", "medium")][:6]
        out["quantity_groups"] = analysis["quantity_groups"]
        out["weekly"] = analysis["weekly"]
        out["safety"] = safety
        out["method"] = analysis["method"]
        out["notes"] = analysis["notes"]
    elif view == "engineering":
        reviews = []
        if check_permission(user.role, Permissions.DAILY_LOGS_APPROVE):
            logs = (await db.execute(select(DailyLog).where(DailyLog.project_id == project_id, DailyLog.status == DailyLogStatus.pending_review)
                                     .order_by(DailyLog.date.desc()).limit(20))).scalars().all()
            flags = (await db.execute(select(AgentSuggestion.subject_id, AgentSuggestion.kind, AgentSuggestion.severity).where(
                AgentSuggestion.project_id == project_id, AgentSuggestion.agent_code == "data_audit",
                AgentSuggestion.status == "open", AgentSuggestion.subject_type == "daily_log"))).all()
            fmap: Dict[str, list] = {}
            for sid, kind, sev in flags:
                fmap.setdefault(sid, []).append({"kind": kind, "severity": sev})
            reviews = [{"id": normalize_uuid(l.id), "date": l.date.isoformat(), "process": l.process, "construction_part": l.construction_part,
                        "quantity": str(l.quantity_done) if l.quantity_done is not None else None, "unit": l.quantity_unit,
                        "created_by_self": normalize_uuid(l.created_by) == uid, "version": l.version,
                        "flags": fmap.get(normalize_uuid(l.id), [])} for l in logs]
        mine_issues = (await db.execute(select(Issue).where(Issue.project_id == project_id, Issue.owner_id == user.id,
                                                            Issue.status.in_((IssueStatus.dispatched, IssueStatus.rectifying))))).scalars().all()
        returned = (await db.execute(select(DailyLog).where(DailyLog.project_id == project_id, DailyLog.created_by == user.id,
                                                            DailyLog.status == DailyLogStatus.returned))).scalars().all()
        audit, n_audit = await _suggestions(db, project_id, audience="engineering", limit=8)
        out["todo"] = {"reviews": reviews, "pending_review": pending,
                       "my_issues": [{"id": normalize_uuid(i.id), "title": i.title, "status": i.status.value, "deadline": i.deadline.isoformat() if i.deadline else None} for i in mine_issues],
                       "returned": [{"id": normalize_uuid(l.id), "date": l.date.isoformat(), "process": l.process} for l in returned]}
        out["unreported_today"] = await _unreported(db, project_id, as_of, analysis)
        out["risks"] = [_act_brief(a) for a in analysis["activities"] if a["risk"] in ("high", "medium")][:8]
        out["agent_flags"] = {"items": audit, "total": n_audit}
        out["quantity_groups"] = analysis["quantity_groups"]
    elif view == "commercial":
        sugg, n = await _suggestions(db, project_id, audience="commercial", limit=10)
        tasks = (await db.execute(select(WorkTask).where(WorkTask.project_id == project_id, WorkTask.status == WorkTaskStatus.open))).scalars().all()
        week_start = as_of - timedelta(days=as_of.weekday())
        out["value"] = analysis["value"]
        out["weekly"] = analysis["weekly"]
        out["coverage"] = {"tasks": len(tasks), "priced": sum(1 for t in tasks if t.unit_price is not None and t.currency),
                           "with_target": sum(1 for t in tasks if t.target_quantity is not None),
                           "mapped_activities": (analysis.get("plan") or {}).get("mapped_activity_count"),
                           "activities": (analysis.get("plan") or {}).get("activity_count")}
        out["this_week"] = [w for w in analysis["weekly"] if w["week_start"] == week_start.isoformat()]
        out["suggestions"] = {"items": sugg, "total": n}
        out["pending_review"] = pending
        out["notes"] = analysis["notes"]
    elif view == "safety":
        hazards, n_h = await _suggestions(db, project_id, kinds=["safety_hazard", "quality_issue"], limit=10)
        out["hazards"] = {"items": hazards, "total": n_h}
        out["pipeline"] = safety
        awaiting = (await db.execute(select(Issue).where(Issue.project_id == project_id, Issue.status == IssueStatus.resolved,
                                                         Issue.category.in_(("安全", "质量"))))).scalars().all()
        out["awaiting_review"] = [{"id": normalize_uuid(i.id), "title": i.title, "rectification_note": i.rectification_note,
                                   "rectification_image_id": normalize_uuid(i.rectification_image_id) or None,
                                   "discovery_image_id": normalize_uuid(i.discovery_image_id) or None} for i in awaiting[:10]]
    else:  # field
        drafts = (await db.execute(select(CaptureDraft).where(CaptureDraft.project_id == project_id, CaptureDraft.created_by == user.id)
                                   .order_by(CaptureDraft.created_at.desc()).limit(10))).scalars().all()
        returned = (await db.execute(select(DailyLog).where(DailyLog.project_id == project_id, DailyLog.created_by == user.id,
                                                            DailyLog.status == DailyLogStatus.returned))).scalars().all()
        mine_issues = (await db.execute(select(Issue).where(Issue.project_id == project_id, Issue.owner_id == user.id,
                                                            Issue.status.in_((IssueStatus.dispatched, IssueStatus.rectifying))))).scalars().all()
        out["drafts"] = [{"id": normalize_uuid(d.id), "status": d.status, "text": d.raw_text, "daily_log_id": normalize_uuid(d.daily_log_id) or None,
                          "created_at": d.created_at.isoformat()} for d in drafts]
        out["returned"] = [{"id": normalize_uuid(l.id), "date": l.date.isoformat(), "process": l.process} for l in returned]
        out["my_issues"] = [{"id": normalize_uuid(i.id), "title": i.title, "status": i.status.value, "version": i.version,
                             "deadline": i.deadline.isoformat() if i.deadline else None} for i in mine_issues]
    return out


def _act_brief(a: dict) -> dict:
    return {k: a.get(k) for k in ("p6_task_id", "task_code", "task_name", "risk", "risk_reasons", "actual_pct", "planned_pct", "pct_gap",
                                  "slip_workdays", "total_float_days", "forecast_finish", "current_finish", "is_critical", "unit",
                                  "recent_rate", "required_rate", "completion_delay_lower_bound_workdays", "causes", "downstream")}


async def _unreported(db, project_id, as_of, analysis) -> list:
    """计划窗口内、今天尚无快报/日报的施工任务（提醒现场，不是缺勤判断）。"""
    if not analysis or not analysis.get("plan"):
        return []
    active_tasks = set()
    for a in analysis["activities"]:
        s, f = a.get("baseline_start"), a.get("current_finish") or a.get("baseline_finish")
        if a.get("mapped") and s and f and date.fromisoformat(s) <= as_of <= date.fromisoformat(f) and (a.get("actual_pct") or 0) < 100:
            for wt in a.get("work_tasks", []):
                active_tasks.add((wt["work_task_id"], wt["label"], a["task_code"]))
    reported = {normalize_uuid(t) for t in (await db.execute(select(DailyLog.work_task_id).where(
        DailyLog.project_id == project_id, DailyLog.date == as_of, DailyLog.work_task_id.is_not(None)))).scalars().all()}
    return [{"work_task_id": t, "label": l, "task_code": c} for t, l, c in sorted(active_tasks, key=lambda x: x[2]) if t not in reported][:12]
