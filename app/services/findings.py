"""各 Agent 的统一输出：发现（隐患、质控提醒、数据问题、产值偏差……）及其处置闭环。"""
from __future__ import annotations

from datetime import date, timedelta

from .. import roles as R
from ..agents import AGENT_BY_KEY
from ..db import all_, audit, dumps, insert, loads, now_iso, one, tx

LEVEL_RANK = {"high": 0, "medium": 1, "low": 2, "info": 3}
LEVEL_NAME = {"high": "高", "medium": "中", "low": "低", "info": "提示"}
STATUS_NAME = {"open": "待处理", "rectifying": "待复核", "resolved": "已闭环", "rejected": "复核未通过", "dismissed": "已忽略"}
CANDIDATE_NAME = "候选·待确认"

# “候选”= AI 识别出、尚无人确认的隐患（confirmed_at 为空且仍是 open）。候选不进台账统计、超期督办、闭环率、分包对比，也不通知整改人；
# 不采纳（dismissed）的候选 confirmed_at 也为空，同样不算已确认问题。凡是“台账口径”的查询一律加 CONFIRMED。
CONFIRMED = "confirmed_at IS NOT NULL"


def is_candidate(f: dict) -> bool:
    return f["confirmed_at"] is None and f["status"] == "open"


def create(conn, project_id: int, agent: str, kind: str, level: str, title: str, body: dict | None = None, *,
           ref_type: str | None = None, ref_id: int | None = None, activity_code: str | None = None,
           fingerprint: str | None = None, assignee_id: int | None = None, due_days: int | None = None,
           ai_run_id: int | None = None, candidate: bool = False, confirmed_by: int | None = None) -> int | None:
    """新建发现；同一指纹已存在则只更新内容（不重复派单）。返回新建 id，已存在返回 None。
    candidate=True：AI 识别的隐患先作“候选”，须人确认后才进入台账与整改流程；其余（人写的日志上报、质控提醒、数据审核）创建即视为已确认。"""
    now = now_iso()
    if fingerprint:
        ex = one(conn, "SELECT id, status FROM findings WHERE project_id=? AND fingerprint=?", (project_id, fingerprint))
        if ex:
            conn.execute("UPDATE findings SET title=?, body_json=?, level=?, updated_at=? WHERE id=?",
                         (title, dumps(body or {}), level, now, ex["id"]))
            return None
    due = (date.today() + timedelta(days=due_days)).isoformat() if due_days is not None else None
    return insert(conn, "findings", {
        "project_id": project_id, "agent": agent, "kind": kind, "level": level, "title": title[:200],
        "body_json": dumps(body or {}), "ref_type": ref_type, "ref_id": ref_id, "activity_code": activity_code,
        "fingerprint": fingerprint, "assignee_id": assignee_id, "due_date": due, "ai_run_id": ai_run_id,
        "created_at": now, "updated_at": now, "confirmed_at": None if candidate else now, "confirmed_by": None if candidate else confirmed_by,
    })


def view(f: dict, users: dict[int, str] | None = None) -> dict:
    users = users or {}
    cand = is_candidate(f)
    overdue = bool(not cand and f["due_date"] and f["status"] in ("open", "rejected") and f["due_date"] < date.today().isoformat())
    return {**{k: f[k] for k in ("id", "agent", "kind", "level", "title", "ref_type", "ref_id", "activity_code", "status",
                                 "assignee_id", "due_date", "created_at", "updated_at", "resolved_at", "feedback_note", "rectify_media_id",
                                 "confirmed_by", "confirmed_at")},
            "agent_name": AGENT_BY_KEY.get(f["agent"], {}).get("name", f["agent"]), "body": loads(f["body_json"], {}),
            "verify": loads(f["verify_json"]), "level_name": LEVEL_NAME[f["level"]], "status_name": status_label(f),
            "assignee": users.get(f["assignee_id"]), "overdue": overdue, "candidate": cand,
            "confirmed_by_name": users.get(f["confirmed_by"])}


def status_label(f: dict) -> str:
    """状态中文名：候选显示“候选·待确认”；未经确认就被不采纳的显示“不采纳”。"""
    if is_candidate(f):
        return CANDIDATE_NAME
    if f["status"] == "dismissed" and f["confirmed_at"] is None:
        return "不采纳"
    return STATUS_NAME[f["status"]]


def list_for(conn, project_id: int, *, agent: str | None = None, status: str | None = None, assignee_id: int | None = None,
             assignee_ids: list[int] | None = None, kinds: list[str] | None = None, limit: int = 300,
             candidates: str = "exclude") -> list[dict]:
    """candidates：exclude（默认，只含已确认，台账口径）/ only（只含待确认候选）/ all。"""
    q, p = "SELECT * FROM findings WHERE project_id=?", [project_id]
    if candidates == "only":
        q += " AND confirmed_at IS NULL AND status='open'"
    elif candidates != "all":
        q += f" AND {CONFIRMED}"
    if agent:
        q += " AND agent=?"
        p.append(agent)
    if status == "active":
        q += " AND status IN ('open','rectifying','rejected')"
    elif status:
        q += " AND status=?"
        p.append(status)
    if assignee_id:
        q += " AND assignee_id=?"
        p.append(assignee_id)
    if assignee_ids is not None:
        q += f" AND assignee_id IN ({','.join('?' for _ in assignee_ids) or 'NULL'})"
        p.extend(assignee_ids)
    if kinds:
        q += f" AND kind IN ({','.join('?' for _ in kinds)})"
        p.extend(kinds)
    q += " ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'rejected' THEN 1 WHEN 'rectifying' THEN 2 ELSE 3 END," \
         " CASE level WHEN 'high' THEN 0 WHEN 'medium' THEN 1 WHEN 'low' THEN 2 ELSE 3 END, id DESC LIMIT ?"
    p.append(limit)
    users = {u["id"]: u["name"] for u in all_(conn, "SELECT id, name FROM users WHERE project_id=?", (project_id,))}
    return [view(f, users) for f in all_(conn, q, p)]


def set_status(conn, finding_id: int, user: dict, status: str, note: str = "") -> dict:
    if status not in ("open", "resolved", "dismissed"):
        raise ValueError("状态无效")
    f = one(conn, "SELECT * FROM findings WHERE id=? AND project_id=?", (finding_id, user["project_id"]))
    if not f:
        raise ValueError("记录不存在")
    if is_candidate(f):  # 候选只能“确认”或“不采纳”，不能直接闭环/重开
        if status != "dismissed":
            raise ValueError("这是 AI 候选隐患，请先确认并派单，或写明原因不采纳")
        try:
            return dismiss_candidate(conn, finding_id, user, note)
        except PermissionError as exc:  # 本接口一贯以 400 返回权限不足
            raise ValueError(str(exc)) from None
    if status == "resolved" and f["agent"] == "safety" and f["rectify_media_id"]:
        r = one(conn, "SELECT uploader_id FROM media WHERE id=?", (f["rectify_media_id"],))
        if r and r["uploader_id"] == user["id"]:
            raise ValueError("整改提交人不能闭环自己提交的整改，请由安全主管或其他人员确认")
    if R.is_sub(user["role"]):
        from .role_views import in_scope
        if not in_scope(conn, user, f["assignee_id"]):
            raise ValueError("只能处理派给本单位的事项")
        if status != "resolved" or f["agent"] == "safety":
            raise ValueError("分包单位只能提交整改，闭环、忽略或重新打开由港湾对应岗位确认")
    else:
        # 港湾侧：安全事项由安全主管（或项目经理）确认，质量/数据事项由工程主管（或项目经理）确认
        cap = "site_safety" if f["agent"] == "safety" else "site_quality"
        if not R.can(user["role"], cap) and not (status == "resolved" and f["assignee_id"] == user["id"] and f["agent"] != "safety"):
            raise ValueError("该事项应由" + ("安全主管" if cap == "site_safety" else "工程主管") + "确认")
    if status == "dismissed" and not note.strip():
        raise ValueError("忽略/误报需写明原因，用于改进 Agent")
    now = now_iso()
    with tx(conn):
        conn.execute("""UPDATE findings SET status=?, feedback_by=?, feedback_note=?, feedback_at=?, updated_at=?,
                        resolved_at=CASE WHEN ?='resolved' THEN ? ELSE resolved_at END WHERE id=?""",
                     (status, user["id"], note.strip()[:500], now, now, status, now, finding_id))
        audit(conn, user["id"], f"finding.{status}", f"finding:{finding_id}", note[:200])
    return view(one(conn, "SELECT * FROM findings WHERE id=?", (finding_id,)))


def stats(conn, project_id: int) -> dict:
    """各 Agent 的事项统计。待确认候选单列 candidate，不进 total/open/high_open；被不采纳的候选计入 dismissed（作为 AI 误报反馈）。"""
    rows = all_(conn, """SELECT agent, kind, status, level, (confirmed_at IS NULL AND status='open') cand, COUNT(*) n FROM findings
                         WHERE project_id=? GROUP BY agent, kind, status, level, cand""", (project_id,))
    out: dict = {}
    for r in rows:
        a = out.setdefault(r["agent"], {"total": 0, "open": 0, "resolved": 0, "dismissed": 0, "high_open": 0, "candidate": 0})
        if r["cand"]:
            a["candidate"] += r["n"]
            continue
        a["total"] += r["n"]
        if r["status"] in ("open", "rectifying", "rejected"):
            a["open"] += r["n"]
            if r["level"] == "high":
                a["high_open"] += r["n"]
        elif r["status"] == "resolved":
            a["resolved"] += r["n"]
        elif r["status"] == "dismissed":
            a["dismissed"] += r["n"]
    return out


# ----------------------------------------------------------------------------- 候选隐患：确认 / 不采纳

def can_decide(conn, user: dict, f: dict) -> bool:
    """能对候选做决定的人：港湾安全主管（及项目经理、管理员，沿用 site_safety）；分包安全员只限本单位范围内的候选。技术员、工程主管、领导不能。"""
    if R.can(user["role"], "site_safety"):
        return True
    if user["role"] == "sub_safety":
        from .role_views import in_scope
        return in_scope(conn, user, f["assignee_id"])
    return False


def _candidate_of(conn, finding_id: int, user: dict) -> dict:
    f = one(conn, "SELECT * FROM findings WHERE id=? AND project_id=?", (finding_id, user["project_id"]))
    if not f:
        raise ValueError("记录不存在")
    if not is_candidate(f):
        raise ValueError("这条隐患已处理过，不是待确认的候选")
    if not can_decide(conn, user, f):
        raise PermissionError("只有本单位安全员或安全主管可以确认候选隐患")
    return f


EDIT_FIELDS = ("level", "category", "desc", "measure")


def confirm_candidate(conn, finding_id: int, user: dict, *, assignee_id: int | None = None, due_date: str | None = None,
                      edits: dict | None = None) -> dict:
    """确认并派单：一次操作完成确认 + 指派 + 期限；edits 不为空即“修改后确认”（可改等级/类别/描述/措施，AI 原值留在 body.ai_original）。
    确认后与原来 AI 直接派单的隐患完全一样进入台账与整改流程；责任人不是确认人时才发派单通知。"""
    from . import role_views
    from ..ai.safety_agent import DUE
    f = _candidate_of(conn, finding_id, user)
    edits = {k: v for k, v in (edits or {}).items() if k in EDIT_FIELDS and v not in (None, "")}
    body = loads(f["body_json"], {}) or {}
    level, title = f["level"], f["title"]
    if edits:
        if "level" in edits and edits["level"] not in ("high", "medium", "low"):
            raise ValueError("风险等级无效")
        body.setdefault("ai_original", {"level": f["level"], "title": f["title"], **{k: body.get(k) for k in ("category", "desc", "measure")}})
        for k in ("category", "desc", "measure"):
            if k in edits:
                body[k] = str(edits[k]).strip()[:200]
        level = edits.get("level", level)
        if "category" in edits or "desc" in edits:
            title = f"{body.get('category') or '隐患'}：{body.get('desc') or ''}"[:200]
    target_id = assignee_id or f["assignee_id"]
    if assignee_id:
        t = one(conn, "SELECT * FROM users WHERE id=? AND project_id=? AND active=1", (assignee_id, user["project_id"]))
        if not t or t["role"] in ("admin", "leader"):
            raise ValueError("责任人无效")
        if R.is_sub(user["role"]) and not role_views.in_scope(conn, user, t["id"]):
            raise ValueError("只能派给本单位人员")
    if due_date:
        try:
            due = date.fromisoformat(due_date[:10]).isoformat()
        except ValueError:
            raise ValueError("期限格式不对") from None
        if due < date.today().isoformat():
            raise ValueError("期限不能早于今天")
    else:  # 默认从确认当天起算，不因候选放置的时间被缩短
        due = (date.today() + timedelta(days=DUE.get(level, 2))).isoformat()
    now = now_iso()
    with tx(conn):
        conn.execute("""UPDATE findings SET confirmed_by=?, confirmed_at=?, assignee_id=?, due_date=?, level=?, title=?, body_json=?, updated_at=? WHERE id=?""",
                     (user["id"], now, target_id, due, level, title, dumps(body), now, finding_id))
        audit(conn, user["id"], "finding.confirm_edit" if edits else "finding.confirm", f"finding:{finding_id}",
              f"-> user:{target_id} due:{due}" + (f" 修改:{','.join(edits)}" if edits else ""))
        if target_id and target_id != user["id"]:
            role_views._notify(conn, user["project_id"], target_id, f"新派单：{title[:40]}",
                               f"{user['name']}（{R.role_name(user['role'])}）确认并派给了你，期限 {due}。", role_views.finding_link(finding_id))
    users = {u["id"]: u["name"] for u in all_(conn, "SELECT id, name FROM users WHERE project_id=?", (user["project_id"],))}
    return view(one(conn, "SELECT * FROM findings WHERE id=?", (finding_id,)), users)


def dismiss_candidate(conn, finding_id: int, user: dict, reason: str) -> dict:
    """不采纳：必须写原因（记入 feedback_note，用于改进 Agent）。状态记为 dismissed，confirmed_at 仍为空，不算已确认问题。"""
    _candidate_of(conn, finding_id, user)
    if not (reason or "").strip():
        raise ValueError("不采纳需写明原因，用于改进 Agent")
    now = now_iso()
    with tx(conn):
        conn.execute("UPDATE findings SET status='dismissed', feedback_by=?, feedback_note=?, feedback_at=?, updated_at=? WHERE id=?",
                     (user["id"], reason.strip()[:500], now, now, finding_id))
        audit(conn, user["id"], "finding.dismissed", f"finding:{finding_id}", reason.strip()[:200])
    return view(one(conn, "SELECT * FROM findings WHERE id=?", (finding_id,)))


def candidate_count(conn, project_id: int, user: dict | None = None) -> int:
    """待确认候选数。分包安全员只数本单位范围；港湾有 site_safety 权限的岗位数全项目；其他岗位为 0。"""
    if user is not None and not R.can(user["role"], "site_safety"):
        if user["role"] != "sub_safety":
            return 0
        from .role_views import scope_ids
        ids = scope_ids(conn, user) or [user["id"]]
        return one(conn, f"SELECT COUNT(*) n FROM findings WHERE project_id=? AND confirmed_at IS NULL AND status='open' AND assignee_id IN ({','.join('?' for _ in ids)})",
                   (project_id, *ids))["n"]
    return one(conn, "SELECT COUNT(*) n FROM findings WHERE project_id=? AND confirmed_at IS NULL AND status='open'", (project_id,))["n"]
