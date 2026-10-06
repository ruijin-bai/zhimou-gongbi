"""AI 产出的来历、人工反馈汇总与问工笔示例问题。只读汇总既有记录，不新增表，不改任何状态与审批语义。

- 来历（trace）：一条 AI 产出的“依据 → 哪次 AI 运行 → 谁在何时确认/驳回”，字段全部来自 findings / alerts / ai_runs / audit，
  没有记录的环节如实写“无记录”，不补；
- 反馈汇总（feedback_summary）：各 Agent 的产出被人采纳/驳回的次数与驳回原因。只数人已处置的事项，样本不足不给比例；
  这是“采纳率”，不是准确率；
- 示例问题（suggest_questions）：只在有对应真实数据时才出题，问题限定在问工笔能检索到的数据范围内。
"""
from __future__ import annotations

from collections import Counter
from datetime import date

from .. import roles as R
from ..agents import AGENT_BY_KEY, KIND_TO_AGENT
from ..db import all_, loads, one
from . import findings as findings_svc

MIN_DECIDED = 3          # 已处置样本少于此数不给比例
MAX_REASONS = 3
REASON_CHARS = 40
TRACE_TYPES = ("finding", "alert")

ACTION_NAME = {
    "finding.confirm": "确认并派单", "finding.confirm_edit": "修改后确认并派单", "finding.assign": "派单", "finding.nudge": "催办", "finding.resolved": "确认闭环", "finding.open": "退回重改",
    "finding.dismissed": "驳回/忽略", "finding.rejected": "复核未通过", "finding.rectifying": "提交整改",
    "cmd.assign": "指令派单", "cmd.nudge": "指令催办", "alert.feedback": "预警反馈",
}
ALERT_STATUS_NAME = {"open": "待确认", "confirmed": "已采纳", "false_alarm": "误报", "closed": "已关闭"}
FINDING_STATUS_NAME = {"open": "待处理", "rectifying": "待复核", "resolved": "已闭环", "rejected": "复核未通过", "dismissed": "已忽略"}


class NotFound(LookupError):
    pass


# ----------------------------------------------------------------------------- 来历

def _run_info(conn, run_id: int | None) -> dict | None:
    if not run_id:
        return None
    r = one(conn, "SELECT kind, provider, model, prompt_version, latency_ms, ok, created_at FROM ai_runs WHERE id=?", (run_id,))
    if not r:
        return None
    ag = AGENT_BY_KEY.get(KIND_TO_AGENT.get(r["kind"], ""), {})
    return {"id": run_id, "kind": r["kind"], "agent": ag.get("name", ""), "provider": r["provider"], "model": r["model"],
            "prompt_version": r["prompt_version"], "latency_ms": r["latency_ms"], "ok": bool(r["ok"]), "at": r["created_at"],
            "mock": r["provider"] == "mock"}


def _audit_steps(conn, target: str) -> list[dict]:
    rows = all_(conn, """SELECT a.action, a.detail, a.created_at, u.name, u.role FROM audit a LEFT JOIN users u ON u.id=a.user_id
                         WHERE a.target=? ORDER BY a.id""", (target,))
    return [{"at": r["created_at"], "who": r["name"] or "系统", "role_name": R.role_name(r["role"]) if r["role"] else "",
             "what": ACTION_NAME.get(r["action"], r["action"]), "note": (r["detail"] or "")[:120] if r["action"].endswith(("dismissed", "feedback")) else ""}
            for r in rows]


def _finding_trace(conn, user: dict, fid: int) -> dict:
    f = one(conn, "SELECT * FROM findings WHERE id=? AND project_id=?", (fid, user["project_id"]))
    if not f:
        raise NotFound("事项不存在")
    body, verify = loads(f["body_json"], {}) or {}, loads(f["verify_json"]) or {}
    basis = []
    if body.get("desc"):
        basis.append(str(body["desc"])[:200])
    for k, label in (("basis", "依据"), ("standard", "规范"), ("evidence", "证据")):
        if body.get(k):
            basis.append(f"{label}：{str(body[k])[:200]}")
    src = {"log": "施工日志", "media": "现场照片", "note": "随手记"}.get(f["ref_type"] or "", "")
    if src:
        basis.append(f"来源：{src} #{f['ref_id']}" if f["ref_id"] else f"来源：{src}")
    if f["activity_code"]:
        basis.append(f"关联作业：{f['activity_code']}")
    steps = [{"at": f["created_at"], "who": AGENT_BY_KEY.get(f["agent"], {}).get("name", f["agent"]), "role_name": "智能体", "what": "发现并生成事项", "note": ""}]
    steps += _audit_steps(conn, f"finding:{fid}")
    if verify.get("reason"):
        steps.append({"at": verify.get("at") or "", "who": "智能体", "role_name": "智能体", "what": "整改照片复核", "note": str(verify["reason"])[:120]})
    steps.sort(key=lambda s: s["at"] or "")
    decider = one(conn, "SELECT name FROM users WHERE id=?", (f["feedback_by"],)) if f["feedback_by"] else None
    return {"type": "finding", "id": fid, "title": f["title"], "agent": AGENT_BY_KEY.get(f["agent"], {}).get("name", f["agent"]),
            "status": f["status"], "status_name": findings_svc.status_label(f),
            "detector": "AI 识别" if f["ai_run_id"] else "规则/日志提取（未调用 AI）", "basis": basis,
            "run": _run_info(conn, f["ai_run_id"]),
            "human": {"by": decider["name"] if decider else None, "at": f["feedback_at"], "note": f["feedback_note"] or ""} if f["feedback_by"] else None,
            "steps": steps}


def _alert_trace(conn, user: dict, aid: int) -> dict:
    a = one(conn, "SELECT * FROM alerts WHERE id=? AND project_id=?", (aid, user["project_id"]))
    if not a:
        raise NotFound("预警不存在")
    d, exp = loads(a["detail_json"], {}) or {}, loads(a["explanation_json"], {}) or {}
    basis = [f"触发规则：{a['rule']}（由 P6 与日志进度确定性计算，非 AI 判断）"]
    if d.get("slip_days") is not None:
        basis.append(f"滞后 {d['slip_days']} 天，总浮时 {d.get('total_float_d')} 天")
    basis.append(f"关联作业：{a['activity_code']} {a['activity_name']}；数据日期 {a['as_of']}")
    if exp.get("judgement"):
        basis.append(f"AI 解读：{str(exp['judgement'])[:200]}")
    steps = [{"at": a["first_detected"], "who": "规则引擎", "role_name": "系统", "what": "首次检出", "note": ""}]
    steps += _audit_steps(conn, f"alert:{aid}")
    steps.sort(key=lambda s: s["at"] or "")
    decider = one(conn, "SELECT name FROM users WHERE id=?", (a["feedback_by"],)) if a["feedback_by"] else None
    return {"type": "alert", "id": aid, "title": a["title"], "agent": "进度Agent", "status": a["status"],
            "status_name": ALERT_STATUS_NAME.get(a["status"], a["status"]),
            "detector": "规则检出，AI 只做解读" if a["ai_run_id"] else "规则检出（AI 解读未生成）", "basis": basis,
            "run": _run_info(conn, a["ai_run_id"]),
            "human": {"by": decider["name"] if decider else None, "at": a["feedback_at"], "note": a["feedback_note"] or ""} if a["feedback_by"] else None,
            "steps": steps}


def trace(conn, user: dict, ttype: str, tid: int) -> dict:
    if ttype not in TRACE_TYPES:
        raise ValueError("类型只能是 finding 或 alert")
    return _finding_trace(conn, user, tid) if ttype == "finding" else _alert_trace(conn, user, tid)


# ----------------------------------------------------------------------------- 反馈汇总

def _reasons(rows: list[dict]) -> list[dict]:
    c: Counter = Counter()
    for r in rows:
        t = " ".join(str(r["note"] or "").split())[:REASON_CHARS]
        if t:
            c[t] += 1
    return [{"text": t, "n": n} for t, n in c.most_common(MAX_REASONS)]


def feedback_summary(conn, project_id: int) -> dict[str, dict]:
    """agent key → {decided, adopted, rejected, rate(采纳率，样本足够才有), reasons[{text,n}]}。
    事项：已闭环=采纳，已忽略=驳回；预警：确认属实=采纳，误报=驳回（归进度Agent）。待处理和系统自动关闭的不计。"""
    out: dict[str, dict] = {}

    def slot(key):
        return out.setdefault(key, {"adopted": 0, "rejected": 0, "notes": []})

    for r in all_(conn, "SELECT agent, status, feedback_note note FROM findings WHERE project_id=? AND status IN ('resolved','dismissed')", (project_id,)):
        s = slot(r["agent"])
        if r["status"] == "resolved":
            s["adopted"] += 1
        else:
            s["rejected"] += 1
            s["notes"].append(r)
    for r in all_(conn, "SELECT status, feedback_note note FROM alerts WHERE project_id=? AND rule<>'stale' AND status IN ('confirmed','false_alarm') AND feedback_by IS NOT NULL", (project_id,)):
        s = slot("progress")
        if r["status"] == "confirmed":
            s["adopted"] += 1
        else:
            s["rejected"] += 1
            s["notes"].append(r)
    res = {}
    for key, s in out.items():
        decided = s["adopted"] + s["rejected"]
        res[key] = {"decided": decided, "adopted": s["adopted"], "rejected": s["rejected"],
                    "rate": round(s["adopted"] / decided, 3) if decided >= MIN_DECIDED else None, "reasons": _reasons(s["notes"])}
    return res


# ----------------------------------------------------------------------------- 示例问题

_ROLE_TOPICS = {"safety_sup": {"safety"}, "eng_sup": {"quality", "progress", "logs"}}


def suggest_questions(conn, user: dict, today: date | None = None, limit: int = 5) -> list[dict]:
    """按岗位和项目里真实存在的数据出示例问题；没有对应数据就不出，不引导到查不到的问题上。"""
    today = today or date.today()
    pid = user["project_id"]
    topics = _ROLE_TOPICS.get(user["role"])
    want = (lambda t: True) if topics is None else (lambda t: t in topics)
    d = today.isoformat()
    out: list[dict] = []

    def add(topic: str, q: str, why: str):
        if want(topic):
            out.append({"q": q, "why": why})

    sf = one(conn, """SELECT SUM(status IN ('open','rectifying','rejected') AND level='high') high,
                      SUM(status IN ('open','rejected') AND due_date < ?) overdue FROM findings WHERE project_id=? AND agent='safety' AND confirmed_at IS NOT NULL""", (d, pid))
    if (sf["high"] or 0) > 0:
        add("safety", "当前未闭环的高风险隐患有哪些？责任人和期限是什么？", f"有 {sf['high']} 项高风险隐患未闭环")
    if (sf["overdue"] or 0) > 0:
        add("safety", "哪些安全隐患已经超期没整改？", f"有 {sf['overdue']} 项隐患已超期")
    ql = one(conn, "SELECT COUNT(*) n FROM findings WHERE project_id=? AND agent='quality' AND kind<>'qc_reminder' AND status IN ('open','rectifying','rejected')", (pid,))
    if ql["n"]:
        add("quality", "质量问题还有哪些没闭环？集中在哪些工序？", f"有 {ql['n']} 项质量问题未闭环")
    al = one(conn, "SELECT COUNT(*) n FROM alerts WHERE project_id=? AND status='open' AND rule<>'stale' AND level IN ('red','orange')", (pid,))
    if al["n"]:
        add("progress", "红橙预警涉及哪些关键作业？滞后原因是什么？", f"有 {al['n']} 条红橙预警待确认")
    lg = one(conn, "SELECT COUNT(*) n FROM logs WHERE project_id=? AND mode='ai' AND status IN ('submitted','approved')", (pid,))
    if lg["n"]:
        add("logs", "上周日志里反映了哪些问题？", f"已有 {lg['n']} 份已提交日志可检索")
        add("logs", "最近一周各作业的进度推进情况怎么样？", "依据已提交日志的进度记录")
    return out[:limit]
