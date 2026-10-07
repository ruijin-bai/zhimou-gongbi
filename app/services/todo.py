"""各岗位首页统一待办队列：把分散在各处的“要我办的事”汇成一张表，只汇总现有数据，不新增业务流程。

口径与边界（AGENTS.md）：
- 每个来源只读已有记录；角色权限沿用 app/roles.py 的 can() 与既有数据范围（分包单位只见本单位）；
- 项目经理只关注进度、质量、安全：日志预审、日志/周确认缺报、数据缺口、清单映射/产值不进项目经理的待办，
  来源按角色白名单挂接，最后再用简报同一套 scope_ok 做一次兜底过滤；
- AI 候选隐患是待办来源之一，确认/修改后确认/不采纳仍就地处理（前端沿用 CandidateBox），首页不再另放“待确认隐患”区块；
- 未知数据不补零：没有数据的来源不出条目，空库给出带按钮的引导。
每个条目：id, module, title, reason, status, due, action_label, action_route（hash 路由，如 finding?id=3）, overdue，
以及 tone（状态色）、source、可选的就地操作 quick / inline 与展示用附加字段。
"""
from __future__ import annotations

import logging
import re
from datetime import date, timedelta

from .. import roles as R
from ..db import all_, loads, one
from . import brief as brief_svc
from . import features as feat_svc
from . import findings as find_svc
from . import p6, role_views

log = logging.getLogger("zhimou.todo")

MODULES = [("site", "现场"), ("progress", "进度"), ("safety", "安全"), ("quality", "质量"), ("report", "报表")]
MODULE_NAME = dict(MODULES)
TONE_RANK = {"red": 0, "orange": 1, "blue": 2, "gray": 3, "green": 4}
MAX_ITEMS = 200
PER_SOURCE = 8          # 同一来源最多逐条列出几项，其余折成“另有 N 项”
BOUNDARY = "AI 只整理线索与依据，办理结论由人员确认。"
PM_FORBIDDEN = frozenset({"log_review", "log_low", "log_missing", "week_missing", "data_gap", "mapping"})  # 项目经理的待办里不得出现的来源
READONLY_ROLES = frozenset({"leader", "admin"})
# 项目经理“智能体今日处理”只列进度、质量、安全相关的 Agent（与智能应用页同一份，定义在 roles.py）
PM_AGENTS = R.PM_AGENTS
# “事项”列的小标签：按来源选词，只给 ai=True 的条目；人工来源（派单整改、扫码上报、例会、缺报提醒、放行清单、数据缺口）不加
AI_TAG = {
    "candidate": "AI 发现",      # 安全 Agent 照片识别的候选隐患
    "alert": "AI 分析",          # 进度预警由规则判定，AI 只做原因分析
    "finding": "AI 发现",        # 项目经理待决策里安全/质量 Agent 发现的事项
    "log_review": "AI 发现",     # 数据审核 Agent 预审出的疑点
    "log_low": "AI 发现",        # 数据审核 Agent 逐份预审的低风险日志
    "ticket_risk": "AI 发现",    # 材料与砼疑点
    "conceal_gap": "AI 发现",    # 疑似缺验收资料
    "report": "AI 起草",         # 报表 Agent 起草的周/月报
    "mapping": "AI 起草",        # AI 建议的清单映射
    "ticket_pending": "AI 起草",  # 小票识别成的草稿
}


class Ctx:
    def __init__(self, conn, user: dict, today: date | None = None):
        self.conn, self.user = conn, user
        self.role, self.pid, self.uid = user["role"], user["project_id"], user["id"]
        self.today = today or date.today()
        self.iso = self.today.isoformat()
        self._users: dict[int, dict] | None = None
        self._cand_ids: set[int] = set()
        self.features = feat_svc.flags(conn, self.pid)      # 项目设置里隐藏的增强能力：其待办来源不出条目

    def feat(self, key: str) -> bool:
        return self.features.get(key, True)

    @property
    def users(self) -> dict[int, dict]:
        if self._users is None:
            self._users = {u["id"]: u for u in all_(self.conn, "SELECT id, name, role, company, active FROM users WHERE project_id=?", (self.pid,))}
        return self._users

    def name(self, uid: int | None) -> str:
        return (self.users.get(uid) or {}).get("name", "") if uid else ""


def item(source: str, key, module: str, title: str, reason: str, status: str, *, tone: str = "blue", due: str | None = None,
         overdue: bool = False, label: str = "去处理", route: str = "", quick: list | None = None, inline: str | None = None,
         finding: dict | None = None, thumb: int | None = None, trace: dict | None = None, detail: dict | None = None, ai: bool = False) -> dict:
    return {"id": f"{source}:{key}", "source": source, "module": module, "module_name": MODULE_NAME[module], "title": title[:160], "reason": reason[:240],
            "status": status, "tone": tone, "due": due, "overdue": bool(overdue), "action_label": label, "action_route": route,
            "quick": quick or [], "inline": inline, "finding": finding, "thumb": thumb, "trace": trace, "detail": detail, "ai": ai,
            "ai_tag": AI_TAG.get(source) if ai else None}


def _cap(rows: list[dict], source: str, total: int | None, noun: str, route: str, module: str) -> list[dict]:
    """同一来源超过上限时，只留前几项并追加一条“另有 N 项”（指向该来源的完整页面，不吞掉数据）。"""
    total = len(rows) if total is None else total
    out = rows[:PER_SOURCE]
    if total > len(out):
        out.append(item(source + "_more", "more", module, f"另有 {total - len(out)} 项{noun}", "以上按紧急程度列出前几项，其余请到对应页面查看", "更多", tone="gray",
                        label="查看全部", route=route))
    return out


def _fmin(f: dict) -> dict:
    """候选隐患给 CandidateBox 用的字段（只带处理所需，不带台账内部字段）。"""
    b = f.get("body") or {}
    return {"id": f["id"], "title": f["title"], "level": f["level"], "level_name": f["level_name"], "assignee_id": f["assignee_id"],
            "ref_type": f["ref_type"], "ref_id": f["ref_id"], "body": {k: b.get(k) for k in ("category", "desc", "measure", "scene")}}


def _thumb(f: dict) -> int | None:
    return f["ref_id"] if f.get("ref_type") == "media" else None


def _module_of(agent: str) -> str:
    return {"safety": "safety", "quality": "quality"}.get(agent, "site")


# ============================================================================ 来源：候选隐患

def src_candidates(c: Ctx) -> list[dict]:
    """T04 的 AI 候选隐患：本单位安全员看本单位的、安全主管看全部、项目经理只看高风险；技术员、工程主管不能决定，不出条目。"""
    if c.role == "sub_safety":
        ids = role_views.scope_ids(c.conn, c.user) or [c.uid]
        rows = find_svc.list_for(c.conn, c.pid, agent="safety", candidates="only", assignee_ids=ids, limit=60)
    elif c.role == "safety_sup":
        rows = find_svc.list_for(c.conn, c.pid, agent="safety", candidates="only", limit=60)
    elif c.role == "manager":
        rows = [f for f in find_svc.list_for(c.conn, c.pid, agent="safety", candidates="only", limit=60) if f["level"] == "high"]
    else:
        return []
    out = []
    for f in rows:
        c._cand_ids.add(f["id"])
        src = "（扫码上报）" if (f["body"] or {}).get("source") == "扫码" else ""
        out.append(item("candidate", f["id"], "safety", f["title"], f"AI 在照片中识别出隐患{src}；确认并派单后才计入台账、通知整改人",
                        find_svc.CANDIDATE_NAME, tone="orange" if f["level"] != "high" else "red", label="确认处理", route=f"finding?id={f['id']}",
                        inline="candidate", finding=_fmin(f), thumb=_thumb(f), trace={"type": "finding", "id": f["id"]}, ai=True))
    return _cap(out, "candidate", len(rows), "待确认隐患", "safety", "safety")


# ============================================================================ 来源：隐患/质控/质量问题

def _verify_text(f: dict) -> str:
    v = f.get("verify") or {}
    return v.get("reason") or ""


def _rectify_item(c: Ctx, f: dict) -> dict:
    """派给本人/本单位的整改：待整改 → 就地拍整改照片；复核未通过 → 带上复核说明。"""
    rejected = f["status"] == "rejected"
    reason = (f"整改复核未通过：{_verify_text(f)}" if rejected and _verify_text(f) else f"{f['level_name']}风险隐患，请整改并拍整改照片")
    meas = (f["body"] or {}).get("measure")
    if meas and not rejected:
        reason += f"；措施：{meas}"
    return item("rectify", f["id"], "safety", f["title"], reason, f["status_name"], tone="red" if (f["overdue"] or f["level"] == "high") else "orange",
                due=f["due_date"], overdue=f["overdue"], label="拍整改照片", route=f"finding?id={f['id']}", inline="rectify", thumb=_thumb(f),
                finding={"id": f["id"]}, trace={"type": "finding", "id": f["id"]})


def src_my_findings(c: Ctx) -> list[dict]:
    """技术员：派给自己的整改与质控；分包安全员：本单位待整改（整改照片已提交、待港湾复核的不算我要办的）。"""
    if c.role == "tech":
        rows = find_svc.list_for(c.conn, c.pid, status="active", assignee_id=c.uid, limit=60)
    elif c.role == "sub_safety":
        ids = role_views.scope_ids(c.conn, c.user) or [c.uid]
        rows = find_svc.list_for(c.conn, c.pid, agent="safety", status="active", assignee_ids=ids, limit=60)
        rows = [f for f in rows if f["status"] in ("open", "rejected")]
    else:
        return []
    rows.sort(key=lambda f: (0 if f["overdue"] else 1, f["due_date"] or "9999", {"high": 0, "medium": 1, "low": 2}.get(f["level"], 3)))
    out = []
    for f in rows:
        if f["agent"] == "safety" and f["status"] in ("open", "rejected"):
            out.append(_rectify_item(c, f))
        elif f["kind"] == "qc_reminder":
            out.append(item("qc", f["id"], "quality", f["title"], "开工前质控点：请到场执行并勾选", f["status_name"], tone="red" if f["overdue"] else "blue",
                            due=f["due_date"], overdue=f["overdue"], label="去执行", route=f"finding?id={f['id']}", trace=None))
        else:
            out.append(item("my_finding", f["id"], _module_of(f["agent"]), f["title"], f"派给你的{f['agent_name']}事项（{f['level_name']}）", f["status_name"],
                            tone="red" if f["overdue"] else "orange" if f["level"] == "high" else "blue", due=f["due_date"], overdue=f["overdue"],
                            route=f"finding?id={f['id']}", thumb=_thumb(f), trace={"type": "finding", "id": f["id"]}))
    return _cap(out, "my_finding", len(out), "待办事项", "tasks" if c.role == "tech" else "ledger", "safety")


def _closing_quick(f_id: int) -> list[dict]:
    return [{"label": "确认闭环", "primary": True, "api": {"method": "POST", "url": f"/api/findings/{f_id}/status", "body": {"status": "resolved", "note": ""}}, "done": "已确认闭环"},
            {"label": "退回重改", "api": {"method": "POST", "url": f"/api/findings/{f_id}/status", "body": {"status": "open"}},
             "prompt": {"text": "退回原因（将通知责任人）：", "field": "note", "required": True}, "done": "已退回重改"}]


def _review_item(c: Ctx, f: dict) -> dict:
    v = f.get("verify") or {}
    ai = "已消除" if v.get("resolved") is True else "未消除" if v.get("resolved") is False else "待人工"
    return item("review", f["id"], "safety", f["title"], f"整改照片已提交，AI 复核：{ai}" + (f"（{v['reason']}）" if v.get("reason") else "") + "；需安全主管确认闭环",
                "整改待复核", tone="orange", label="看前后照片", route=f"finding?id={f['id']}", quick=_closing_quick(f["id"]) if R.can(c.role, "site_safety") else [],
                inline="review", finding={"id": f["id"]}, thumb=_thumb(f), trace={"type": "finding", "id": f["id"]},
                detail={"before": _thumb(f), "after": f.get("rectify_media_id"), "verify": v or None, "assignee": f.get("assignee")}, ai=True)


def src_safety_board(c: Ctx) -> list[dict]:
    """安全主管：整改待复核 + 超期督办 + 未指派的高风险隐患。"""
    if c.role != "safety_sup":
        return []
    rows = find_svc.list_for(c.conn, c.pid, agent="safety", status="active", limit=200)
    out, ids = [], set()
    for f in rows:
        if f["status"] == "rectifying":
            out.append(_review_item(c, f)); ids.add(f["id"])
    for f in sorted((x for x in rows if x["overdue"]), key=lambda x: x["due_date"] or ""):
        days = (c.today - date.fromisoformat(f["due_date"])).days
        quick = [{"label": "催办", "api": {"method": "POST", "url": f"/api/findings/{f['id']}/nudge", "body": {"text": ""}}, "done": "已催办，已通知对方"}] if f["assignee_id"] and R.can(c.role, "nudge") else []
        out.append(item("overdue", f["id"], "safety", f["title"], f"{f['assignee'] or '未指派'}已超期 {days} 天未整改（期限 {f['due_date']}）；可催办，或到详情改派",
                        f"超期 {days} 天", tone="red", due=f["due_date"], overdue=True, label="详情·改派", route=f"finding?id={f['id']}", quick=quick, thumb=_thumb(f),
                        trace={"type": "finding", "id": f["id"]})); ids.add(f["id"])
    for f in rows:
        if f["id"] not in ids and f["level"] == "high" and not f["assignee_id"] and f["status"] in ("open", "rejected"):
            out.append(item("unassigned", f["id"], "safety", f["title"], "高风险隐患还没有责任人，请派单", "未指派", tone="red", due=f["due_date"], label="去派单",
                            route=f"finding?id={f['id']}", thumb=_thumb(f), trace={"type": "finding", "id": f["id"]}))
    return _cap(out, "safety_board", len(out), "安全待办", "safety", "safety")


# ============================================================================ 来源：待决策（预警 + 项目经理的高风险隐患）与质量问题

def _alert_quick(c: Ctx, a_id: int) -> list[dict]:
    if not R.can(c.role, "progress_ops"):
        return []
    return [{"label": "确认属实", "primary": True, "api": {"method": "POST", "url": f"/api/alerts/{a_id}/feedback", "body": {"status": "confirmed", "note": ""}}, "done": "已确认属实"},
            {"label": "误报", "api": {"method": "POST", "url": f"/api/alerts/{a_id}/feedback", "body": {"status": "false_alarm"}},
             "prompt": {"text": "误报原因：", "field": "note", "required": True}, "done": "已标记误报"}]


def src_decisions(c: Ctx) -> list[dict]:
    """红/橙进度预警（工程主管、项目经理）；项目经理另含高风险/超期/待复核的安全与质量事项（与原“待我决策”同口径，候选由候选来源处理）。"""
    if c.role not in ("manager", "eng_sup"):
        return []
    out = []
    for q in brief_svc.decision_queue(c.conn, c.pid, role=c.role):
        if q["type"] == "alert":
            out.append(item("alert", q["id"], "progress", q["title"], q["detail"] or "进度预警，请核实并决定是否组织赶工", "红色预警" if q["level"] == "high" else "橙色预警",
                            tone="red" if q["level"] == "high" else "orange", label="查看处置", route=q["link"], quick=_alert_quick(c, q["id"]), inline="alert",
                            trace={"type": "alert", "id": q["id"]}, ai=True))
        elif q["type"] == "finding" and c.role == "manager":
            fid, agent = q["id"], q["agent_key"]
            quick = []
            if q["status"] == "rectifying" and R.can(c.role, "site_safety" if agent == "safety" else "site_quality"):
                quick = _closing_quick(fid)
            over = q["detail"].startswith("已超期")
            out.append(item("finding", fid, _module_of(agent), q["title"], q["detail"] + (f"；建议：{q['suggest']}" if q["suggest"] else ""), STATUS_BY.get(q["status"], q["status"]),
                            tone="red" if (q["level"] == "high" or over) else "orange", overdue=over, label="查看处置", route=q["link"], quick=quick,
                            inline="review" if quick else None, finding={"id": fid}, trace={"type": "finding", "id": fid}, ai=agent in ("safety", "quality") and q.get("kind") != "reported"))
    return _cap(out, "decision", len(out), "待决策事项", "progress?tab=alerts", "progress")


STATUS_BY = dict(find_svc.STATUS_NAME)


def src_quality(c: Ctx) -> list[dict]:
    """工程主管：未闭环的质量问题（质控提醒是给技术员的，不在此列）。"""
    if c.role != "eng_sup":
        return []
    rows = [f for f in find_svc.list_for(c.conn, c.pid, agent="quality", status="active", limit=100) if f["kind"] != "qc_reminder"]
    rows.sort(key=lambda f: (0 if f["overdue"] else 1, f["due_date"] or "9999"))
    out = [item("quality", f["id"], "quality", f["title"], f"{f['assignee'] or '未指派'}负责的质量问题（{f['level_name']}）", f["status_name"],
                tone="red" if f["overdue"] else "orange" if f["level"] == "high" else "blue", due=f["due_date"], overdue=f["overdue"],
                route=f"finding?id={f['id']}", trace={"type": "finding", "id": f["id"]}) for f in rows]
    return _cap(out, "quality", len(out), "质量问题", "quality", "quality")


# ============================================================================ 来源：日志预审 / 缺报 / 周确认

def _week_start(day: date) -> str:
    return (day - timedelta(days=day.weekday())).isoformat()


def src_log_review(c: Ctx) -> list[dict]:
    """工程主管：分包日志预审（只列红/橙与未预审，低风险合成一条“一键通过”）。"""
    if c.role != "eng_sup" or not R.can(c.role, "log_review"):
        return []
    rows = all_(c.conn, """SELECT l.id, l.log_date, l.author_id, l.dq_json, l.checks_json, u.name author, u.company FROM logs l JOIN users u ON u.id=l.author_id
                           WHERE l.project_id=? AND l.status='submitted' AND l.mode='ai' AND l.period='day' ORDER BY l.log_date DESC, l.id DESC LIMIT 80""", (c.pid,))
    rk = {"high": 0, "medium": 1, "none": 2}
    show, low_ids = [], []
    for l in rows:
        dq = loads(l["dq_json"])
        risk = dq["risk"] if dq else "none"
        if risk == "low":
            low_ids.append(l["id"]); continue
        flags = sum(1 for x in loads(l["checks_json"], []) if x["level"] in ("error", "warn"))
        show.append((rk.get(risk, 3), l, dq, risk, flags))
    show.sort(key=lambda x: x[0])
    out = []
    for _, l, dq, risk, flags in show:
        name = {"high": "高风险", "medium": "待核实", "none": "未预审"}[risk]
        out.append(item("log_review", l["id"], "site", f"{l['author']}（{l['company'] or '未标注单位'}）{l['log_date'][5:]} 日志", (dq["summary"] if dq else "尚无数据审核结论") + (f"；{flags} 处提示" if flags else ""),
                        name, tone="red" if risk == "high" else "orange" if risk == "medium" else "gray", label="去预审", route=f"log?id={l['id']}", ai=bool(dq)))
    out = _cap(out, "log_review", len(show), "份日志待预审", "logs", "site")
    if low_ids:
        out.append(item("log_low", "all", "site", f"低风险日志 {len(low_ids)} 份可一键通过", "数据审核 Agent 已逐份预审，这些日志没有发现问题", "低风险", tone="green",
                        label="一键通过", quick=[{"label": f"通过 {len(low_ids)} 份", "primary": True, "api": {"method": "POST", "url": "/api/logs/batch-approve", "body": {"ids": low_ids[:100]}},
                                                "confirm": f"通过 {len(low_ids)} 份低风险日志？", "done": "已通过低风险日志"}], route="logs", ai=True))
    return out


def src_log_missing(c: Ctx) -> list[dict]:
    """工程主管：今日没有现场记录的技术员、上周周确认未提交的技术员（带一键提醒；止于工程主管，不进项目经理）。"""
    if c.role != "eng_sup" or not R.can(c.role, "nudge"):
        return []
    from .site_agents import missing_logs
    cmap = {u["id"]: (u["company"] or "未标注单位") for u in c.users.values()}
    today_miss = missing_logs(c.conn, c.pid, c.iso)
    lws = (c.today - timedelta(days=c.today.weekday() + 7)).isoformat()
    unconf = all_(c.conn, """SELECT u.id, u.name FROM users u WHERE u.project_id=? AND u.role='tech' AND u.active=1 AND NOT EXISTS
                             (SELECT 1 FROM logs l WHERE l.author_id=u.id AND l.period='week' AND l.log_date=? AND l.status IN ('submitted','approved'))""", (c.pid, lws))

    def remind(uid: int, text: str) -> list[dict]:
        return [{"label": "提醒", "primary": True, "api": {"method": "POST", "url": f"/api/users/{uid}/nudge", "body": {"text": text}}, "done": "已发提醒"}]
    a = [item("log_missing", m["id"], "site", f"{m['name']}（{cmap.get(m['id'], '未标注单位')}）今日无现场记录", "今日没有随手记，也没有日志", "今日无记录", tone="gray", due=c.iso,
              label="提醒", quick=remind(m["id"], "今日暂无现场记录，请补充随手记"), route="logs") for m in today_miss]
    b = [item("week_missing", u["id"], "site", f"{u['name']}（{cmap.get(u['id'], '未标注单位')}）上周进度未确认", "上周进度确认还没有提交，进度回填 P6 与预警会缺这部分",
              "上周未确认", tone="orange", due=(date.fromisoformat(lws) + timedelta(days=6)).isoformat(), overdue=True, label="提醒",
              quick=remind(u["id"], "上周进度尚未确认，请尽快提交"), route="logs") for u in unconf]
    return _cap(b, "week_missing", len(b), "人上周进度未确认", "logs", "site") + _cap(a, "log_missing", len(a), "人今日无记录", "logs", "site")


def src_tech_week(c: Ctx) -> list[dict]:
    """技术员：上周周确认未提交、被港湾退回待重提。本周的进度确认就在首页“本周进度确认”卡上，不在此重复。"""
    if c.role != "tech":
        return []
    ws = _week_start(c.today)
    pws = (date.fromisoformat(ws) - timedelta(days=7)).isoformat()
    out = []
    prev = one(c.conn, "SELECT id, status FROM logs WHERE project_id=? AND author_id=? AND period='week' AND mode='ai' AND log_date=?", (c.pid, c.uid, pws))
    if prev and prev["status"] in ("draft", "returned"):
        out.append(item("week", "prev", "site", "上周进度确认", "上周进度还没有提交确认；提交后更新进度计划" if prev["status"] == "draft" else "被项目部退回，请按退回意见修改后重新提交",
                        "被退回" if prev["status"] == "returned" else "上周未确认", tone="red", due=(date.fromisoformat(pws) + timedelta(days=6)).isoformat(), overdue=True,
                        label="去确认", route=f"week?date={pws}"))
    cur = one(c.conn, "SELECT id, status, review_note FROM logs WHERE project_id=? AND author_id=? AND period='week' AND mode='ai' AND log_date=?", (c.pid, c.uid, ws))
    if cur and cur["status"] == "returned":
        out.append(item("week", "cur", "site", "本周进度确认被退回", f"项目部退回意见：{cur['review_note'] or '未写明'}；修改后重新提交", "被退回", tone="red",
                        due=(date.fromisoformat(ws) + timedelta(days=6)).isoformat(), label="去修改", route="week"))
    return out


# ============================================================================ 来源：进度侧（放行清单缺项、数据缺口、清单映射）

def src_gate(c: Ctx) -> list[dict]:
    """放行清单：未来 7 天将开工、条件未齐的作业（技术员只看自己负责范围；原先挂在 top:todo 的小卡从未渲染，现并入这里）。"""
    if c.role not in ("tech", "eng_sup", "manager"):
        return []
    from . import gate as gate_svc
    try:
        d = gate_svc.digest(c.conn, c.user, c.today)
    except PermissionError:
        return []
    out = []
    for i in d["items"]:
        dd = i["days_to_start"]
        when = "未排期" if dd is None else "今日开工" if dd == 0 else f"{dd} 天后开工" if dd > 0 else f"应开未开 {-dd} 天"
        due = (c.today + timedelta(days=dd)).isoformat() if dd is not None else None
        # 与放行清单页同一口径：只有受阻/系统核到确实缺才算“缺”，待落实写“待现场确认”（待落实不等于未做）
        gap = gate_svc.gap_text(i.get("short_labels") or [], i.get("short_n", 0), i.get("unknown_n", 0)) or "开工条件未齐"
        # 非关键线路且总浮时充足的作业，晚开一两天不进“超期/高风险”
        risky = gate_svc.late_is_risky(dd, bool(i["is_critical"]), i.get("total_float_d"))
        blocked = i["verdict"] == "blocked"
        status = "受阻" if blocked else "应开未开" if dd is not None and dd < 0 else "临近缺项" if i.get("short_n") else "待现场确认"
        out.append(item("gate", i["code"], "progress", f"{i['code']} {i['name']}" + ("（关键线路）" if i["is_critical"] else ""), f"{when}；{gap}", status,
                        tone="red" if blocked else "orange" if (risky or i.get("short_n")) else "blue", due=due, overdue=risky,
                        label="看放行条件", route=f"gate?open={i['code']}"))
    if d["count"] > len(out):
        out.append(item("gate_more", "more", "progress", f"另有 {d['count'] - len(out)} 项作业开工条件未齐", "按紧迫度列出前几项", "更多", tone="gray", label="查看全部", route="gate"))
    return out


def src_data_gap(c: Ctx) -> list[dict]:
    """T03 数据缺口：只给工程主管，“没报”不是“落后”；一键提醒责任技术员补报。"""
    if c.role != "eng_sup" or not p6.current_import(c.conn, c.pid):
        return []
    from . import progress as prog_svc
    rows = prog_svc.data_gaps(c.conn, c.pid, as_of=c.iso)
    out = []
    for g in rows:
        text = f"{g['code']} {g['name']} 已连续 {g['idle_days']} 天没有日报进度，请补记随手记或在本周确认中补上进度"
        quick = [{"label": "提醒补报", "primary": True, "api": [{"method": "POST", "url": f"/api/users/{o['id']}/nudge", "body": {"text": text}} for o in g["owners"]],
                  "done": f"已提醒 {len(g['owners'])} 人"}] if g["owners"] and R.can(c.role, "nudge") else []
        who = "、".join(o["name"] + (f"（{o['company']}）" if o["company"] else "") for o in g["owners"]) or "未按负责范围匹配到技术员，请人工联系"
        out.append(item("data_gap", g["code"], "progress", f"{g['code']} {g['name']}", f"已 {g['idle_days']} 天无进度；最后上报：{g['last_report'] or '数据日期后无上报'}；责任人：{who}。这是“没报”，不是“落后”",
                        "数据缺口", tone="orange", label="提醒补报", quick=quick, route="progress?tab=plan"))
    return _cap(out, "data_gap", len(rows), "处数据缺口", "progress?tab=plan", "progress")


def src_mapping(c: Ctx) -> list[dict]:
    """工程主管：AI 建议的清单映射待确认（涉及产值，项目经理不看）。"""
    if c.role != "eng_sup" or not R.can(c.role, "output_ops"):
        return []
    sug = one(c.conn, "SELECT COUNT(*) n FROM boq_map WHERE project_id=? AND status='suggested'", (c.pid,))["n"]
    if not sug:
        return []
    un = one(c.conn, """SELECT COUNT(DISTINCT lp.activity_code) n FROM log_progress lp WHERE lp.project_id=? AND lp.voided_at IS NULL AND NOT EXISTS
                        (SELECT 1 FROM boq_map m WHERE m.project_id=lp.project_id AND m.activity_code=lp.activity_code AND m.status='confirmed')""", (c.pid,))["n"]
    return [item("mapping", "all", "progress", f"清单映射待确认 {sug} 条", "AI 建议的 P6 作业与清单子目对应关系，确认后才计入内部产值统计（非计量认证）" + (f"；另有 {un} 个作业有进度但未映射" if un else ""),
                 "待确认", tone="blue", label="去确认", route="output", ai=True)]


# ============================================================================ 来源：质量侧（材料与砼、隐蔽验收）

def src_site_quality(c: Ctx) -> list[dict]:
    """材料与砼疑点、疑似缺验收资料：工程主管、项目经理；技术员只提示自己范围内待确认的票据与待补的验收记录。"""
    out = []
    try:
        from . import conceal as conceal_svc
        from . import tickets as tickets_svc
        if c.role in ("eng_sup", "manager"):
            r = tickets_svc.risks(c.conn, c.user) if c.feat("tickets") else {"items": []}
            pri = [i for i in r["items"] if i["level"] != "low"][:3] or [i for i in r["items"]][:1]
            for i in pri:
                out.append(item("ticket_risk", f"{i['kind']}:{i.get('ref_id', '')}:{len(out)}", "quality", i["title"], (i["detail"] or "系统记录疑点，须人工核实")[:140],
                                tickets_svc.KIND_NAME.get(i["kind"], "疑点"), tone="red" if i["level"] == "high" else "orange", label="查看", route="tickets?tab=alerts", ai=True))
            g = conceal_svc.gaps(c.conn, c.user) if c.feat("conceal") else {"gaps": []}
            if g["gaps"]:
                out.append(item("conceal_gap", "all", "quality", f"{len(g['gaps'])} 项已开工作业疑似缺验收资料",
                                "P6 状态与系统记录比对：" + "；".join(f"{x['part']} {x['template_name']}" for x in g["gaps"][:3]) + (" 等" if len(g["gaps"]) > 3 else ""),
                                "疑似缺资料", tone="orange", label="查看缺项", route="conceal?tab=gaps", ai=True))
        elif c.role == "tech":
            r = tickets_svc.risks(c.conn, c.user) if c.feat("tickets") else {"pending_tickets": 0}
            if r["pending_tickets"]:
                out.append(item("ticket_pending", "all", "quality", f"{r['pending_tickets']} 张票据待确认", "拍下的混凝土小票/进场单识别成草稿，确认后才计入累计", "待确认", tone="blue", label="去确认",
                                route="tickets", ai=True))
            l = conceal_svc.list_records(c.conn, c.user) if c.feat("conceal") else {"counts": {}}
            n = l["counts"].get("draft", 0) + l["counts"].get("rejected", 0)
            if n:
                out.append(item("conceal_todo", "all", "quality", f"{n} 份隐蔽验收记录待补", "草稿或被监理退回的验收记录，补齐后报验", "待补", tone="orange", label="去补齐", route="conceal"))
    except Exception:  # noqa: BLE001 — 材料/资料模块出问题不拖垮整张待办
        log.exception("待办来源失败：材料与资料")
    return out


# ============================================================================ 来源：报表、例会行动项、扫码待认领

def src_reports(c: Ctx) -> list[dict]:
    """周/月报草稿：项目经理审核发布；工程主管审阅修改（草稿已存在才出条目）。"""
    if not (R.can(c.role, "report_publish") or R.can(c.role, "report_gen")) or c.role not in ("manager", "eng_sup"):
        return []
    rows = all_(c.conn, "SELECT id, kind, period_start, period_end FROM reports WHERE project_id=? AND status='draft' AND narrative_json IS NOT NULL ORDER BY id DESC LIMIT 5", (c.pid,))
    return [item("report", r["id"], "report", f"{'周报' if r['kind'] == 'week' else '月报'} {r['period_start']}～{r['period_end']}",
                 "草稿已由报表 Agent 起草，数字经系统校验；请审核后发布" if c.role == "manager" else "草稿已起草，请审阅修改后交项目经理审核发布", "待审核", tone="blue",
                 label="去审核" if c.role == "manager" else "去审阅", route=f"report?id={r['id']}", ai=True) for r in rows]


def src_meetings(c: Ctx) -> list[dict]:
    """例会行动项：派给我、尚未完成的（就地标记完成）。"""
    if c.role in READONLY_ROLES:
        return []
    from . import cmd as cmd_svc
    try:
        rows = [i for i in cmd_svc.my_items(c.conn, c.user) if i["status"] != "done"]
    except PermissionError:
        return []
    out = []
    for i in rows:
        over = i["status"] == "overdue"
        out.append(item("meeting", i["id"], "site", i["text"], "例会行动项" + (f"；已逾期 {i['days_over']} 天" if over else ""), "已逾期" if over else "待办", tone="red" if over else "blue",
                        due=i["due_date"], overdue=over, label="标记完成", quick=[{"label": "标记完成", "primary": True, "api": {"method": "POST", "url": f"/api/meetings/items/{i['id']}/done", "body": {"done": True}},
                                                                             "done": "已标记完成"}]))
    return _cap(out, "meeting", len(out), "例会行动项", "meetings" if cmd_ok(c) else "", "site")


def cmd_ok(c: Ctx) -> bool:
    from . import cmd as cmd_svc
    return cmd_svc.is_commander(c.user)


def src_quick(c: Ctx) -> list[dict]:
    """扫码上报待认领（只留下没有对应候选隐患的上报——有候选的以候选条目为准，同一件事只一个入口）。"""
    from . import quick as quick_svc
    if c.role not in quick_svc.QR_ROLES:
        return []
    rows = quick_svc.list_submissions(c.conn, c.user, "new", limit=30)
    scan = {"pending": "智能体识别中", "hazard": "已识别出隐患", "clear": "未发现明显隐患", "failed": "识别暂不可用", "skipped": "未做识别"}
    out = []
    for s in rows:
        if any(f["candidate"] and f["id"] in c._cand_ids for f in s["findings"]):
            continue
        who = " · ".join(x for x in (s["team"], s["name"]) if x)
        out.append(item("quick", s["id"], "safety", f"扫码上报：{s['label']}（回执 {s['receipt']}）",
                        f"{scan.get(s['scan'], '')}" + (f"；说明：{s['note']}" if s["note"] else "") + (f"；上报人：{who}（自填）" if who else ""), "待认领", tone="blue", label="认领",
                        quick=[{"label": "认领", "primary": True, "api": {"method": "POST", "url": f"/api/quick/submissions/{s['id']}/claim"}, "done": "已认领"},
                               {"label": "标无效", "api": {"method": "POST", "url": f"/api/quick/submissions/{s['id']}/invalid"}, "confirm": "标为无效？", "done": "已标为无效"}],
                        route="qrcodes", thumb=(s["photos"][0]["id"] if s["photos"] else None)))
    return _cap(out, "quick", len(out), "条扫码上报", "qrcodes", "safety")


# ============================================================================ 汇总

SOURCES: dict[str, list] = {
    "tech": [src_my_findings, src_tech_week, src_gate, src_site_quality, src_meetings],
    "sub_safety": [src_candidates, src_my_findings, src_quick, src_meetings],
    "eng_sup": [src_decisions, src_quality, src_log_review, src_log_missing, src_data_gap, src_gate, src_mapping, src_site_quality, src_reports, src_meetings],
    "safety_sup": [src_candidates, src_safety_board, src_quick, src_meetings],
    "manager": [src_candidates, src_decisions, src_gate, src_site_quality, src_reports, src_quick, src_meetings],
}


# 来源函数 → 所属的增强能力开关；关闭后该来源不出条目（src_site_quality 同时含材料与资料，在函数内分别判断）
SOURCE_FEATURE = {"src_gate": "gate", "src_meetings": "cmd", "src_quick": "qr"}


def _sort_key(c: Ctx, order: dict[str, int]):
    def key(i: dict):
        return (0 if i["overdue"] else 1, i["due"] or c.iso, TONE_RANK.get(i["tone"], 5), order.get(i["source"].replace("_more", ""), 99), str(i["id"]))
    return key


def _scope_guard(c: Ctx, items: list[dict]) -> list[dict]:
    """项目经理待办的双保险：来源白名单之外，再按简报同一套规则丢弃越界文字（日志/缺报/数据审核/产值）。"""
    if c.role != "manager":
        return items
    return [i for i in items if i["source"] not in PM_FORBIDDEN and brief_svc.scope_ok(f"{i['title']} {i['reason']} {i['status']}")]


def _count(conn, sql: str, params=()) -> int:
    return int(one(conn, sql, params)["n"] or 0)


def _overview(c: Ctx, items: list[dict], urgent: int) -> list[dict]:
    q = lambda label, value, **kw: {"label": label, "value": value, **kw}  # noqa: E731
    pending = q("待处理", len(items), filter="all", tone="orange" if items else "")
    attn = q("超期/高风险", urgent, filter="urgent", tone="red" if urgent else "")
    conn, pid, iso = c.conn, c.pid, c.iso
    ws = _week_start(c.today)
    if c.role == "tech":
        n = _count(conn, "SELECT COUNT(*) n FROM notes WHERE project_id=? AND author_id=? AND note_date=?", (pid, c.uid, iso))
        wk = one(conn, "SELECT status FROM logs WHERE project_id=? AND author_id=? AND period='week' AND mode='ai' AND log_date=?", (pid, c.uid, ws))
        days = _count(conn, "SELECT COUNT(DISTINCT note_date) n FROM notes WHERE project_id=? AND author_id=? AND note_date BETWEEN ? AND ?", (pid, c.uid, ws, iso))
        done = bool(wk and wk["status"] in ("submitted", "approved"))
        return [q("今日随手记", n), pending, attn, q("本周确认", "已确认" if done else "未确认", sub=f"本周 {days} 天有记录", route="week", tone="green" if done else "")]
    if c.role == "sub_safety":
        ids = role_views.scope_ids(conn, c.user) or [c.uid]
        mk = ",".join("?" for _ in ids)
        photos = _count(conn, f"SELECT COUNT(*) n FROM media WHERE project_id=? AND purpose='safety' AND substr(uploaded_at,1,10)=? AND uploader_id IN ({mk})", (pid, iso, *ids))
        res = _count(conn, f"SELECT COUNT(*) n FROM findings WHERE project_id=? AND agent='safety' AND confirmed_at IS NOT NULL AND status='resolved' AND substr(resolved_at,1,10)>=? AND assignee_id IN ({mk})", (pid, ws, *ids))
        return [q("今日随手拍", photos, sub="张"), {**pending, "label": "待整改与确认"}, attn, q("本周已闭环", res, tone="green")]
    if c.role == "eng_sup":
        n = _count(conn, "SELECT COUNT(*) n FROM notes WHERE project_id=? AND note_date=?", (pid, iso))
        techs = _count(conn, "SELECT COUNT(*) n FROM users WHERE project_id=? AND role='tech' AND active=1", (pid,))
        conf = _count(conn, "SELECT COUNT(*) n FROM logs WHERE project_id=? AND period='week' AND log_date=? AND status IN ('submitted','approved')", (pid, ws))
        return [q("今日新增记录", n, sub="条随手记", route="logs"), pending, attn,
                q("本周确认进度", f"{conf}/{techs}" if techs else "—", sub="技术员已确认" if techs else "暂无技术员账号", route="logs")]
    new_hz = _count(conn, "SELECT COUNT(*) n FROM findings WHERE project_id=? AND agent='safety' AND confirmed_at IS NOT NULL AND substr(created_at,1,10)=?", (pid, iso))
    if c.role == "safety_sup":
        res = _count(conn, "SELECT COUNT(*) n FROM findings WHERE project_id=? AND agent='safety' AND confirmed_at IS NOT NULL AND status='resolved' AND substr(resolved_at,1,10)>=?", (pid, ws))
        return [q("今日新增隐患", new_hz), pending, attn, q("本周已闭环", res, tone="green")]
    # 项目经理：只有进度、质量、安全
    new_q = _count(conn, "SELECT COUNT(*) n FROM findings WHERE project_id=? AND agent='quality' AND kind<>'qc_reminder' AND confirmed_at IS NOT NULL AND substr(created_at,1,10)=?", (pid, iso))
    alerts = _count(conn, "SELECT COUNT(*) n FROM alerts WHERE project_id=? AND status='open' AND rule<>'stale' AND level IN ('red','orange')", (pid,))
    return [q("今日新增问题", new_hz + new_q, sub="隐患与质量问题"), {**pending, "label": "待我决策"}, attn, q("红橙进度预警", alerts, route="progress?tab=alerts", tone="red" if alerts else "")]


_ALERT_CODE = re.compile(r"\b[A-Z]{1,3}\d{3,5}\b")
AREA_ROUTE = {"进度": "progress?tab=alerts", "质量": "quality", "安全": "safety"}


def _attention(c: Ctx) -> dict:
    """需要关注 ≤3 条：取今日简报（只含进度、质量、安全，已按 scope_ok 过滤）；还没生成简报时给出生成入口。"""
    if c.role not in ("manager", "eng_sup", "safety_sup"):
        return {"enabled": False, "items": [], "missing": False, "headline": None, "at": None}
    b = brief_svc.latest(c.conn, c.pid, c.iso)
    if not b:
        return {"enabled": True, "items": [], "missing": True, "headline": None, "at": None}
    rows = [i for i in (b.get("items") or []) if i.get("area") in brief_svc.BRIEF_AREAS and brief_svc.scope_ok(f"{i.get('title')} {i.get('detail')} {i.get('action')}")]
    if c.role == "safety_sup":
        rows.sort(key=lambda i: 0 if i["area"] == "安全" else 1)
    out = []
    for i in rows[:3]:
        route = AREA_ROUTE.get(i["area"], "")
        m = _ALERT_CODE.search(f"{i.get('title', '')} {i.get('detail', '')}")
        if m and i["area"] == "进度":
            a = one(c.conn, "SELECT id FROM alerts WHERE project_id=? AND activity_code=? AND status='open' AND rule<>'stale' ORDER BY id DESC LIMIT 1", (c.pid, m.group(0)))
            if a:
                route = f"alert?id={a['id']}"
        out.append({"level": i.get("level"), "area": i["area"], "title": i.get("title"), "detail": i.get("detail"), "action": i.get("action"), "locate": route})
    return {"enabled": True, "items": out, "missing": False, "headline": b.get("headline") if brief_svc.scope_ok(b.get("headline") or "") else None, "at": b.get("created_at"),
            "basis": b.get("basis")}


def _did(c: Ctx) -> list[dict]:
    """智能体今日处理（只数真实调用）：并入需要关注区的一行，不再单独成块。"""
    if c.role not in ("manager", "eng_sup", "safety_sup"):
        return []
    from ..agents import AGENT_BY_KEY, KIND_TO_AGENT
    mine = {"safety_sup": {"safety"}, "eng_sup": {"scribe", "quality", "dq", "progress", "output", "report"}, "manager": PM_AGENTS}[c.role]
    did: dict[str, dict] = {}
    for r in all_(c.conn, "SELECT kind, COUNT(*) n, SUM(ok) ok FROM ai_runs WHERE project_id=? AND substr(created_at,1,10)=? GROUP BY kind", (c.pid, c.iso)):
        key = KIND_TO_AGENT.get(r["kind"])
        if not key or key not in mine:
            continue
        a = did.setdefault(key, {"key": key, "name": AGENT_BY_KEY[key]["name"].replace("Agent", ""), "did": brief_svc._DID.get(key, ""), "runs": 0, "ok": 0})
        a["runs"] += r["n"]
        a["ok"] += r["ok"] or 0
    return sorted(did.values(), key=lambda x: -x["ok"])


def _empty(c: Ctx) -> dict:
    """没有任何待办时的引导：空库给出下一步（带按钮），不是一片“暂无”。"""
    conn = c.conn
    techs = _count(conn, "SELECT COUNT(*) n FROM users WHERE project_id=? AND role='tech' AND active=1", (c.pid,))
    has_plan = bool(p6.current_import(conn, c.pid))
    if c.role == "tech":
        return {"title": "暂无待办", "hint": "可以先说一句、拍一张，记下今天的现场情况；每周确认一次进度即可。", "actions": [{"label": "记一条随手记", "focus": "note"}]}
    if c.role == "sub_safety":
        return {"title": "暂无待办", "hint": "现场巡查发现隐患，随手拍一张，AI 识别后在这里等你确认。", "actions": [{"label": "随手拍隐患", "focus": "snap"}] + ([{"label": "生成部位二维码", "route": "qrcodes"}] if c.feat("qr") else [])}
    if not has_plan and R.can(c.role, "progress_ops"):
        return {"title": "暂无待办：还没有 P6 计划", "hint": "导入 P6 导出的 .xer 后，才会有进度预警、放行清单和数据缺口。"
                + ("" if techs else "现场记录需要先有技术员账号，请系统管理员在“账号与权限”里新增。"), "actions": [{"label": "去导入 P6 计划", "route": "progress?tab=plan"}]}
    if not has_plan:
        return {"title": "暂无待办：项目还没有 P6 计划", "hint": "等项目部导入 P6 计划后，进度与安全质量的待办会出现在这里。", "actions": []}
    if not techs:
        return {"title": "暂无待办：还没有技术员账号", "hint": "现场记录来自分包技术员，请系统管理员在“账号与权限”里新增技术员账号。", "actions": []}
    return {"title": "暂无待办", "hint": "当前没有需要你办理的事项。", "actions": []}


def build(conn, user: dict, today: date | None = None) -> dict:
    c = Ctx(conn, user, today)
    base = {"role": c.role, "day": c.iso, "boundary": BOUNDARY, "modules": [{"key": "all", "name": "全部"}] + [{"key": k, "name": n} for k, n in MODULES]}
    if c.role in READONLY_ROLES:
        # 领导只读、系统管理员不参与业务决策：没有“要我办”的待办，首页保留各自的总览（见前端）
        return {**base, "readonly": True, "items": [], "total": 0, "tabs": {"all": 0, **{k: 0 for k, _ in MODULES}}, "today_due": 0, "overdue": 0, "overview": [],
                "attention": {"enabled": False, "items": [], "missing": False, "headline": None, "at": None}, "did": [], "empty": None}
    items: list[dict] = []
    order: dict[str, int] = {}
    for n, fn in enumerate(SOURCES.get(c.role, [])):
        feat = SOURCE_FEATURE.get(fn.__name__)
        if feat and not c.feat(feat):
            continue
        try:
            got = fn(c)
        except Exception:  # noqa: BLE001 — 一个来源出错只记录，不拖垮整张待办
            log.exception("待办来源失败：%s", fn.__name__)
            continue
        for g in got:
            order.setdefault(g["source"].replace("_more", ""), n)
        items += got
    items = _scope_guard(c, items)
    items.sort(key=_sort_key(c, order))
    total = len(items)
    items = items[:MAX_ITEMS]
    for n, i in enumerate(items, 1):
        i["no"] = n
    urgent = sum(1 for i in items if i["overdue"] or i["tone"] == "red")
    tabs = {"all": total, **{k: sum(1 for i in items if i["module"] == k) for k, _ in MODULES}}
    imp = p6.current_import(conn, c.pid) if c.role in ("manager", "eng_sup", "safety_sup") else None
    p6info = {"file": imp["file_name"], "data_date": imp["data_date"], "stale_days": (c.today - date.fromisoformat(imp["data_date"])).days} if imp else None
    return {**base, "readonly": False, "p6": p6info, "items": items, "total": total, "tabs": tabs, "today_due": sum(1 for i in items if i["due"] == c.iso), "overdue": sum(1 for i in items if i["overdue"]),
            "overview": _overview(c, items, urgent), "attention": _attention(c), "did": _did(c), "empty": None if items else _empty(c)}
