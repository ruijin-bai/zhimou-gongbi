"""各 Agent 的统一输出：发现（隐患、质控提醒、数据问题、产值偏差……）及其处置闭环。"""
from __future__ import annotations

from datetime import date, timedelta

from .. import roles as R
from ..agents import AGENT_BY_KEY
from ..db import all_, audit, dumps, insert, loads, now_iso, one, tx

LEVEL_RANK = {"high": 0, "medium": 1, "low": 2, "info": 3}
LEVEL_NAME = {"high": "高", "medium": "中", "low": "低", "info": "提示"}
STATUS_NAME = {"open": "待处理", "rectifying": "待复核", "resolved": "已闭环", "rejected": "复核未通过", "dismissed": "已忽略"}


def create(conn, project_id: int, agent: str, kind: str, level: str, title: str, body: dict | None = None, *,
           ref_type: str | None = None, ref_id: int | None = None, activity_code: str | None = None,
           fingerprint: str | None = None, assignee_id: int | None = None, due_days: int | None = None,
           ai_run_id: int | None = None) -> int | None:
    """新建发现；同一指纹已存在则只更新内容（不重复派单）。返回新建 id，已存在返回 None。"""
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
        "created_at": now, "updated_at": now,
    })


def view(f: dict, users: dict[int, str] | None = None) -> dict:
    users = users or {}
    overdue = bool(f["due_date"] and f["status"] in ("open", "rejected") and f["due_date"] < date.today().isoformat())
    return {**{k: f[k] for k in ("id", "agent", "kind", "level", "title", "ref_type", "ref_id", "activity_code", "status",
                                 "assignee_id", "due_date", "created_at", "updated_at", "resolved_at", "feedback_note", "rectify_media_id")},
            "agent_name": AGENT_BY_KEY.get(f["agent"], {}).get("name", f["agent"]), "body": loads(f["body_json"], {}),
            "verify": loads(f["verify_json"]), "level_name": LEVEL_NAME[f["level"]], "status_name": STATUS_NAME[f["status"]],
            "assignee": users.get(f["assignee_id"]), "overdue": overdue}


def list_for(conn, project_id: int, *, agent: str | None = None, status: str | None = None, assignee_id: int | None = None,
             assignee_ids: list[int] | None = None, kinds: list[str] | None = None, limit: int = 300) -> list[dict]:
    q, p = "SELECT * FROM findings WHERE project_id=?", [project_id]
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
    rows = all_(conn, "SELECT agent, kind, status, level, COUNT(*) n FROM findings WHERE project_id=? GROUP BY agent, kind, status, level", (project_id,))
    out: dict = {}
    for r in rows:
        a = out.setdefault(r["agent"], {"total": 0, "open": 0, "resolved": 0, "dismissed": 0, "high_open": 0})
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
