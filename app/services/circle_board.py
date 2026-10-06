"""现场圈的两类“发布”：港湾公告（含已读回执）与周五光荣榜（Agent 按真实数据评选）。

公告由港湾管理岗（项目经理、工程主管、安全主管）发布，可置顶，可限定全项目或某分包单位；
成员看到即记已读，发布者能看已读/未读名单。分包单位与领导只读。
光荣榜只表扬、不公开负面排名：数据不足不评选，不造数、不编名次；评选结果以动态形式进入现场圈。
分包单位只能看到本单位入选的奖项。
"""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime, timedelta

from .. import roles as R
from ..ai.client import AIError, call_json
from ..db import all_, audit, dumps, insert, loads, now_iso, one
from .role_views import NO_COMPANY

log = logging.getLogger(__name__)

NOTICE_ROLES = ("manager", "eng_sup", "safety_sup")
MAX_TITLE, MAX_BODY = 40, 500
HONOR_VERSION = "honor-v1-20261006"

# 评选门槛：数据达不到就不评，不凑数
MIN_STAR = 2        # 安全之星：本周随手拍上报并经安全Agent 识别的隐患 ≥ 2 处
MIN_RECTIFY = 2     # 整改标兵：本周闭环 ≥ 2 项
MIN_ZERO = 3        # 零超期：本单位本周处理整改 ≥ 3 项
MIN_DAILY_LOGS = 4  # 日志标兵（按日提交模式）：本周按时提交 ≥ 4 份且均为低风险


def can_publish(user: dict) -> bool:
    return user["role"] in NOTICE_ROLES


# ============================================================================ 公告

def companies(conn, project_id: int) -> list[str]:
    rows = all_(conn, "SELECT DISTINCT company FROM users WHERE project_id=? AND active=1 AND company<>'' AND role IN ('tech','sub_safety') ORDER BY company",
                (project_id,))
    return [r["company"] for r in rows]


def recipients(conn, n: dict) -> list[dict]:
    """应读人员：限定单位 → 该单位的分包人员；全项目 → 除系统管理员外的全部成员（含领导，只读）。"""
    if n["audience"] == "company":
        return all_(conn, "SELECT id, name, role, company FROM users WHERE project_id=? AND active=1 AND company=? AND role IN ('tech','sub_safety') ORDER BY id",
                    (n["project_id"], n["company"]))
    return all_(conn, "SELECT id, name, role, company FROM users WHERE project_id=? AND active=1 AND role<>'admin' ORDER BY id", (n["project_id"],))


def can_see_notice(user: dict, n: dict) -> bool:
    if n["project_id"] != user["project_id"] or n["status"] != "active":
        return False
    if n["audience"] == "all" or not R.is_sub(user["role"]):
        return True
    return (user.get("company") or "") == n["company"]


def publish(conn, user: dict, title: str, body: str, pinned: bool = False, audience: str = "all", company: str = "") -> dict:
    if not can_publish(user):
        raise PermissionError("只有港湾管理岗（项目经理、工程主管、安全主管）可以发布公告")
    title, body, company = (title or "").strip(), (body or "").strip(), (company or "").strip()
    if not title:
        raise ValueError("请写公告标题")
    if len(title) > MAX_TITLE:
        raise ValueError(f"标题最多 {MAX_TITLE} 字")
    if not body or len(body) > MAX_BODY:
        raise ValueError(f"公告内容不能为空且不超过 {MAX_BODY} 字")
    if audience not in ("all", "company"):
        raise ValueError("发布范围无效")
    if audience == "company":
        if company not in companies(conn, user["project_id"]):
            raise ValueError("请选择已有的分包单位")
    else:
        company = ""
    nid = insert(conn, "circle_notices", {"project_id": user["project_id"], "author_id": user["id"], "title": title, "body": body,
                                          "pinned": 1 if pinned else 0, "audience": audience, "company": company,
                                          "status": "active", "created_at": now_iso()})
    n = one(conn, "SELECT * FROM circle_notices WHERE id=?", (nid,))
    audit(conn, user["id"], "circle.notice.publish", f"notice:{nid}", f"{audience}:{company} {title}"[:100])
    for u in recipients(conn, n):
        if u["id"] != user["id"]:
            insert(conn, "notifications", {"project_id": user["project_id"], "user_id": u["id"], "alert_id": None, "title": f"公告：{title}",
                                           "body": body[:80], "channels_json": dumps({"inapp": "sent"}), "created_at": now_iso()})
    return n


def _notice(conn, user: dict, nid: int) -> dict:
    n = one(conn, "SELECT * FROM circle_notices WHERE id=? AND project_id=?", (nid, user["project_id"]))
    if not n or not can_see_notice(user, n):
        raise ValueError("公告不存在")
    return n


def mark_read(conn, user: dict, nid: int) -> dict:
    n = _notice(conn, user, nid)
    conn.execute("INSERT OR IGNORE INTO circle_notice_reads (notice_id, user_id, read_at) VALUES (?,?,?)", (nid, user["id"], now_iso()))
    return {"id": n["id"], "read": True}


def _can_manage(user: dict, n: dict) -> bool:
    return can_publish(user) and (n["author_id"] == user["id"] or user["role"] == "manager")


def reads(conn, user: dict, nid: int) -> dict:
    n = _notice(conn, user, nid)
    if not _can_manage(user, n):
        raise PermissionError("只有发布人或项目经理能看已读名单")
    got = {r["user_id"]: r["read_at"] for r in all_(conn, "SELECT user_id, read_at FROM circle_notice_reads WHERE notice_id=?", (nid,))}
    rec = [u for u in recipients(conn, n) if u["id"] != n["author_id"]]

    def row(u):
        return {"id": u["id"], "name": u["name"], "role_name": R.role_name(u["role"]), "company": u["company"] or "", "read_at": got.get(u["id"])}
    return {"id": nid, "read": [row(u) for u in rec if u["id"] in got], "unread": [row(u) for u in rec if u["id"] not in got], "total": len(rec)}


def set_pinned(conn, user: dict, nid: int, pinned: bool) -> dict:
    n = _notice(conn, user, nid)
    if not _can_manage(user, n):
        raise PermissionError("只有发布人或项目经理能置顶")
    conn.execute("UPDATE circle_notices SET pinned=? WHERE id=?", (1 if pinned else 0, nid))
    audit(conn, user["id"], "circle.notice.pin", f"notice:{nid}", "置顶" if pinned else "取消置顶")
    return {"id": nid, "pinned": bool(pinned)}


def withdraw(conn, user: dict, nid: int) -> dict:
    n = _notice(conn, user, nid)
    if not _can_manage(user, n):
        raise PermissionError("只有发布人或项目经理能撤回")
    conn.execute("UPDATE circle_notices SET status='withdrawn', pinned=0 WHERE id=?", (nid,))
    audit(conn, user["id"], "circle.notice.withdraw", f"notice:{nid}", n["title"][:60])
    return {"id": nid, "withdrawn": True}


def notice_view(conn, user: dict, n: dict) -> dict:
    me = one(conn, "SELECT read_at FROM circle_notice_reads WHERE notice_id=? AND user_id=?", (n["id"], user["id"]))
    out = {"id": n["id"], "title": n["title"], "body": n["body"], "pinned": bool(n["pinned"]), "audience": n["audience"],
           "company": n["company"], "scope_label": "全项目" if n["audience"] == "all" else n["company"] or NO_COMPANY,
           "read_me": bool(me), "can_manage": _can_manage(user, n), "stats": None}
    if out["can_manage"]:
        rec = [u["id"] for u in recipients(conn, n) if u["id"] != n["author_id"]]
        got = {r["user_id"] for r in all_(conn, "SELECT user_id FROM circle_notice_reads WHERE notice_id=?", (n["id"],))}
        out["stats"] = {"read": sum(1 for i in rec if i in got), "total": len(rec)}
    return out


# ============================================================================ 动态流接入（feed.py 调用）

def notice_raws(conn, user: dict, before: str | None, limit: int, mine: bool) -> tuple[list[dict], list[dict]]:
    """返回 (按时间的公告动态, 置顶公告)。置顶公告只在第一页顶部出现，不在翻页流中重复。"""
    q = "SELECT * FROM circle_notices WHERE project_id=? AND status='active'"
    p: list = [user["project_id"]]
    if R.is_sub(user["role"]):
        q += " AND (audience='all' OR company=?)"
        p.append(user.get("company") or "")
    if mine:
        q += " AND author_id=?"
        p.append(user["id"])
    else:
        q += " AND pinned=0"
    if before:
        q += " AND created_at<?"
        p.append(before)
    rows = all_(conn, q + " ORDER BY created_at DESC LIMIT ?", p + [limit])
    pinned: list[dict] = []
    if not before and not mine:
        pq = "SELECT * FROM circle_notices WHERE project_id=? AND status='active' AND pinned=1"
        pp: list = [user["project_id"]]
        if R.is_sub(user["role"]):
            pq += " AND (audience='all' OR company=?)"
            pp.append(user.get("company") or "")
        pinned = all_(conn, pq + " ORDER BY created_at DESC LIMIT 5", pp)

    def raw(n, pin):
        return {"key": f"notice:{n['id']}", "kind": "notice", "author_id": n["author_id"], "time": n["created_at"], "notice": n, "pinned": pin}
    return [raw(n, False) for n in rows], [raw(n, True) for n in pinned]


def honor_raws(conn, user: dict, before: str | None, limit: int) -> list[dict]:
    q, p = "SELECT * FROM circle_honors WHERE project_id=?", [user["project_id"]]
    if before:
        q += " AND created_at<?"
        p.append(before)
    out = []
    for h in all_(conn, q + " ORDER BY created_at DESC LIMIT ?", p + [limit]):
        if visible_awards(user, h):
            out.append({"key": f"honor:{h['id']}", "kind": "honor", "author_id": None, "time": h["created_at"], "honor": h})
    return out


def visible_awards(user: dict, h: dict) -> list[dict]:
    """分包单位只看到本单位入选的奖项（且只含本单位入选人）；港湾、领导看全部。"""
    awards = loads(h["awards_json"], [])
    if not R.is_sub(user["role"]):
        return awards
    mine = user.get("company") or ""
    out = []
    for a in awards:
        ws = [w for w in a["winners"] if mine and w.get("company") == mine]
        if ws:
            out.append({**a, "winners": ws})
    return out


def can_see_honor(conn, user: dict, hid: int) -> bool:
    h = one(conn, "SELECT * FROM circle_honors WHERE id=? AND project_id=?", (hid, user["project_id"]))
    return bool(h and visible_awards(user, h))


def can_see_notice_id(conn, user: dict, nid: int) -> int | None:
    """动态键校验用：公告可见则返回发布人 id，否则抛出“动态不存在”。"""
    n = one(conn, "SELECT * FROM circle_notices WHERE id=? AND project_id=?", (nid, user["project_id"]))
    if not n or not can_see_notice(user, n):
        raise ValueError("动态不存在")
    return n["author_id"]


def honor_view(user: dict, h: dict) -> dict:
    return {"id": h["id"], "week_start": h["week_start"], "week_end": h["week_end"], "lead": h["text"], "awards": visible_awards(user, h),
            "basis": "依据本周真实的隐患整改、日志提交与数据审核记录评选；只表扬，不公开排名通报。"}


# ============================================================================ 光荣榜

def week_range(today: date) -> tuple[str, str]:
    mon = today - timedelta(days=today.weekday())
    return mon.isoformat(), min(today, mon + timedelta(days=6)).isoformat()


def _dt(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(s) if s else None
    except ValueError:
        return None


def _fmt_span(hours: float) -> str:
    if hours < 1:
        return f"{max(1, round(hours * 60))} 分钟"
    if hours < 48:
        return f"{hours:.1f} 小时".replace(".0 ", " ")
    return f"{hours / 24:.1f} 天".replace(".0 ", " ")


def _people(conn, project_id: int) -> dict[int, dict]:
    return {u["id"]: u for u in all_(conn, "SELECT id, name, role, company FROM users WHERE project_id=? AND active=1", (project_id,))}


def _winner(u: dict, detail: str) -> dict:
    return {"user_id": u["id"], "name": u["name"], "company": u["company"] or "", "detail": detail}


def _overdue_people(conn, project_id: int, today: str) -> set[int]:
    return {r["assignee_id"] for r in all_(conn, """SELECT DISTINCT assignee_id FROM findings WHERE project_id=? AND agent IN ('safety','quality')
        AND kind<>'qc_reminder' AND status IN ('open','rejected') AND due_date IS NOT NULL AND due_date<? AND assignee_id IS NOT NULL""", (project_id, today))}


def compute_awards(conn, project_id: int, today: date | None = None) -> dict:
    """按本周（周一到今天）的真实记录评选。每项奖都有门槛，达不到就不出现。"""
    today = today or date.today()
    start, end = week_range(today)
    t = today.isoformat()
    people = _people(conn, project_id)
    sub_ids = {i for i, u in people.items() if u["role"] in ("tech", "sub_safety")}
    overdue = _overdue_people(conn, project_id, t)
    awards: list[dict] = []

    # 1) 安全之星：随手拍上报并被安全Agent 识别的隐患最多者（本人名下没有超期未整改）
    cnt: dict[int, int] = defaultdict(int)
    for r in all_(conn, """SELECT m.uploader_id uid FROM findings f JOIN media m ON m.id=f.ref_id WHERE f.project_id=? AND f.agent='safety'
                           AND f.kind='hazard' AND f.ref_type='media' AND substr(f.created_at,1,10) BETWEEN ? AND ?""", (project_id, start, end)):
        cnt[r["uid"]] += 1
    cands = {i: n for i, n in cnt.items() if n >= MIN_STAR and i in people and i not in overdue}
    if cands:
        top = max(cands.values())
        ws = [_winner(people[i], f"随手拍上报 {n} 处隐患，经安全Agent 识别确认") for i, n in cands.items() if n == top][:3]
        awards.append({"key": "safety_star", "title": "本周安全之星", "icon": "🌟", "winners": ws,
                       "basis": f"本周随手拍上报并被识别的隐患不少于 {MIN_STAR} 处，且名下没有超期未整改"})

    # 2) 整改标兵：本周闭环的安全隐患，平均闭环用时最短者
    spans: dict[int, list[float]] = defaultdict(list)
    for f in all_(conn, """SELECT f.created_at, f.resolved_at, COALESCE(rm.uploader_id, f.assignee_id) uid FROM findings f
                           LEFT JOIN media rm ON rm.id=f.rectify_media_id WHERE f.project_id=? AND f.agent='safety' AND f.status='resolved'
                           AND f.resolved_at IS NOT NULL AND substr(f.resolved_at,1,10) BETWEEN ? AND ?""", (project_id, start, end)):
        a, b = _dt(f["created_at"]), _dt(f["resolved_at"])
        if a and b and f["uid"]:
            spans[f["uid"]].append(max(0.0, (b - a).total_seconds() / 3600))
    cands2 = {i: (sum(v) / len(v), len(v)) for i, v in spans.items() if len(v) >= MIN_RECTIFY and i in people and i not in overdue}
    if cands2:
        best = min(a for a, _ in cands2.values())
        ws = [_winner(people[i], f"本周整改闭环 {n} 项，平均 {_fmt_span(a)} 闭环") for i, (a, n) in cands2.items() if abs(a - best) <= 1 / 60][:3]
        awards.append({"key": "rectify_pace", "title": "整改标兵", "icon": "🏅", "winners": ws,
                       "basis": f"本周闭环不少于 {MIN_RECTIFY} 项，按平均闭环用时评选，且名下没有超期未整改"})

    # 3) 零超期：分包单位本周处理的整改不少于 3 项且无一超期
    by_co: dict[str, dict] = {}
    for f in all_(conn, """SELECT assignee_id, status, due_date, resolved_at FROM findings WHERE project_id=? AND agent IN ('safety','quality')
                           AND kind<>'qc_reminder' AND assignee_id IS NOT NULL AND due_date IS NOT NULL
                           AND ((status='resolved' AND substr(resolved_at,1,10) BETWEEN ? AND ?) OR (status IN ('open','rejected') AND due_date<?))""",
                      (project_id, start, end, t)):
        u = people.get(f["assignee_id"])
        if not u or u["id"] not in sub_ids or not u["company"]:
            continue
        c = by_co.setdefault(u["company"], {"n": 0, "late": 0})
        c["n"] += 1
        if f["status"] == "resolved":
            if (f["resolved_at"] or "")[:10] > f["due_date"]:
                c["late"] += 1
        elif f["due_date"] < t:
            c["late"] += 1
    ws = [{"user_id": None, "name": co, "company": co, "detail": f"本周处理整改 {c['n']} 项，无一超期"}
          for co, c in by_co.items() if c["n"] >= MIN_ZERO and c["late"] == 0]
    if ws:
        awards.append({"key": "zero_overdue", "title": "零超期单位", "icon": "✅", "winners": ws[:3],
                       "basis": f"本周处理整改不少于 {MIN_ZERO} 项，全部按期且当前没有超期未整改"})

    # 4) 日志标兵：按时提交且数据审核低风险
    winners = []
    weekly_from = (date.fromisoformat(start) - timedelta(days=7)).isoformat()
    for u in people.values():
        if u["role"] != "tech":
            continue
        wk = one(conn, """SELECT * FROM logs WHERE project_id=? AND author_id=? AND mode='ai' AND period='week' AND status IN ('submitted','approved')
                          AND submitted_at IS NOT NULL AND period_end BETWEEN ? AND ? AND dq_json IS NOT NULL ORDER BY period_end DESC LIMIT 1""",
                 (project_id, u["id"], weekly_from, end))
        if wk:
            dq = loads(wk["dq_json"], {}) or {}
            due = (date.fromisoformat(wk["period_end"]) + timedelta(days=1)).isoformat()
            if dq.get("risk") == "low" and (dq.get("score") or 0) >= 90 and wk["submitted_at"][:10] <= due:
                winners.append(_winner(u, f"周进度确认按时提交，数据审核低风险（评分 {dq['score']}）"))
                continue
        days = all_(conn, """SELECT log_date, submitted_at, dq_json FROM logs WHERE project_id=? AND author_id=? AND mode='ai' AND period='day'
                             AND status IN ('submitted','approved') AND submitted_at IS NOT NULL AND log_date BETWEEN ? AND ? AND dq_json IS NOT NULL""",
                    (project_id, u["id"], start, end))
        good = [d for d in days if (loads(d["dq_json"], {}) or {}).get("risk") == "low"
                and d["submitted_at"][:10] <= (date.fromisoformat(d["log_date"]) + timedelta(days=1)).isoformat()]
        if len(good) >= MIN_DAILY_LOGS and len(good) == len(days):
            winners.append(_winner(u, f"本周 {len(good)} 份日志按时提交，数据审核均为低风险"))
    if winners:
        awards.append({"key": "log_star", "title": "日志标兵", "icon": "📝", "winners": winners[:3],
                       "basis": "日志/周确认按时提交、数据审核Agent 评为低风险"})
    return {"week_start": start, "week_end": end, "awards": awards}


def _lead_template(start: str, end: str) -> str:
    return f"本周（{start[5:]}～{end[5:]}）光荣榜出炉！按本周真实的整改、日志记录评选，感谢大家把现场管得稳稳当当。"


def _lead_norm(data, allowed_digits: set[str]) -> dict:
    import re
    text = str((data or {}).get("text") or "").strip() if isinstance(data, dict) else ""
    if not text or len(text) > 120:
        raise ValueError("缺少text或过长")
    bad = [d for d in re.findall(r"\d+", text) if d not in allowed_digits]
    if bad:
        raise ValueError(f"出现依据之外的数字：{bad[:3]}")
    return {"text": text}


def generate_honor(conn, project_id: int, user: dict | None, today: date | None = None, force: bool = False) -> dict:
    """生成本周光荣榜动态。每周每项目一条（幂等）；force 才重新评选并覆盖当周内容。

    返回 {"created": bool, "id": int|None, "reason": str}。无人达标时不生成。
    """
    import re
    today = today or date.today()
    start, end = week_range(today)
    ex = one(conn, "SELECT * FROM circle_honors WHERE project_id=? AND week_start=?", (project_id, start))
    if ex and not force:
        return {"created": False, "id": ex["id"], "reason": "本周光荣榜已发布"}
    res = compute_awards(conn, project_id, today)
    if not res["awards"]:
        return {"created": False, "id": ex["id"] if ex else None, "reason": "本周数据还不足以评选（不造数、不凑名次）"}
    brief = [{"title": a["title"], "winners": [{"name": w["name"], "detail": w["detail"]} for w in a["winners"]]} for a in res["awards"]]
    allowed = set(re.findall(r"\d+", f"{dumps(brief)} {start} {end}"))
    tpl = _lead_template(start, end)
    run_id, source, lead = None, "rule", tpl
    try:
        r = call_json("feed.honor", system=("你是现场圈Agent，为施工项目的周五光荣榜写一句开场祝贺语（40字内）。"
                                            "只表扬、不点名批评、不比较名次；不得出现【光荣榜数据】之外的数字；不写人名。只输出JSON：{\"text\":\"\"}"),
                      user=f"评选周期：{start}～{end}\n【光荣榜数据】{dumps(brief)}", prompt_version=HONOR_VERSION,
                      mock=lambda: {"text": tpl}, validate=lambda d: _lead_norm(d, allowed), project_id=project_id,
                      user_id=user["id"] if user else None, max_tokens=300, temperature=0.4, input_meta={"awards": len(brief)})
        lead, run_id, source = r.data["text"], r.run_id, "ai"
    except AIError as exc:
        log.warning("光荣榜开场语生成失败，使用模板：%s", exc)
    vals = {"awards_json": dumps(res["awards"]), "text": lead, "ai_run_id": run_id, "source": source}
    if ex:
        conn.execute("UPDATE circle_honors SET awards_json=?, text=?, ai_run_id=?, source=? WHERE id=?",
                     (vals["awards_json"], lead, run_id, source, ex["id"]))
        hid = ex["id"]
    else:
        hid = insert(conn, "circle_honors", {"project_id": project_id, "week_start": start, "week_end": end, **vals,
                                             "created_by": user["id"] if user else None, "created_at": now_iso()})
    audit(conn, user["id"] if user else None, "circle.honor", f"honor:{hid}", f"{start}~{end} {len(res['awards'])}项")
    return {"created": True, "id": hid, "reason": ""}


_auto_tried: dict[int, float] = {}


def maybe_auto_honor(conn, project_id: int, today: date | None = None) -> dict | None:
    """周五（含周末补评）第一次有人打开现场圈时自动评选；本周已评过则不动，数据不足时每 10 分钟最多再看一次。"""
    import time
    today = today or date.today()
    if today.weekday() < 4:
        return None
    start, _ = week_range(today)
    if one(conn, "SELECT 1 x FROM circle_honors WHERE project_id=? AND week_start=?", (project_id, start)):
        return None
    if time.monotonic() - _auto_tried.get(project_id, -1e9) < 600:
        return None
    _auto_tried[project_id] = time.monotonic()
    res = generate_honor(conn, project_id, None, today)
    return res if res["created"] else None
