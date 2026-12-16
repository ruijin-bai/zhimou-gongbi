"""个人关注明确绑定本人、岗位、智能体和原研判。备注只给本人看，不发给模型。"""
import re
import uuid

from ..db import all_, now_iso, one, tx
from . import brief, joint_review as review, p6
from .. import roles

QUERY = re.compile(r"(?:查看|看看|查一下|跟踪|对比|继续跟踪)?(?:我|我的|上次|之前|我上次)?(?:关注|记住)的(?:作业|工点|事项)(?:现在|最近)?(?:有(?:什么|哪些)变化|怎么样了|进展如何|有哪些|有什么进展|变化)?[？?。]*")
MAX_WATCHES = 12


def records(conn, user):
    return all_(conn, """SELECT w.history_id,w.note,w.revision,w.updated_at,j.subject_key,h.mode,h.agent,
        json_extract(j.snapshot_json,'$.original[0].plan_batch') AS plan_batch
        FROM joint_watch w JOIN joint_reviews j ON j.history_id=w.history_id
        JOIN ask_history h ON h.id=w.history_id JOIN ask_context c ON c.history_id=h.id
        LEFT JOIN custom_agents a ON h.mode='custom' AND CAST(a.id AS TEXT)=h.agent AND a.user_id=h.user_id
          AND a.project_id=h.project_id AND a.deleted_at IS NULL AND a.base=c.base
        WHERE h.project_id=? AND h.user_id=? AND w.role=? AND h.deleted_at IS NULL
          AND (h.mode='ask' OR a.id IS NOT NULL)
        ORDER BY w.updated_at DESC, w.history_id DESC LIMIT ?""",
        (user["project_id"], user["id"], user["role"], MAX_WATCHES))


def update(conn, user, hid, note, revision):
    review._check(user)
    with tx(conn):
        row = one(conn, """SELECT h.id FROM ask_history h
                JOIN joint_reviews j ON j.history_id=h.id WHERE h.id=? AND h.project_id=? AND h.user_id=?
                AND h.deleted_at IS NULL""", (hid, user["project_id"], user["id"]))
        if not row:
            raise ValueError("原研判已失效")
        saved = records(conn, user)
        existing = next((w for w in saved if w["history_id"] == hid), None)
        if (existing or {}).get("revision", "") != revision:
            raise ValueError("关注内容已变化，请刷新后再操作")
        if note is None:
            conn.execute("DELETE FROM joint_watch WHERE history_id=? AND role=?", (hid, user["role"]))
            return {"ok": True}
        current = review.current(conn, user, hid)
        if not existing and current.get("watched_from"):
            raise ValueError("已关注该作业，请从关注列表查看或取消原关注")
        if not existing and not current["can_watch"]:
            raise ValueError("请重新研判当前作业后关注")
        if not existing and len(saved) >= MAX_WATCHES:
            raise ValueError("已关注 12 项，请先取消不再跟踪的作业")
        if user["role"] in roles.PM_SCOPE and not brief.scope_ok(note):
            raise PermissionError("关注要点限进度、质量和安全")
        rev = uuid.uuid4().hex
        conn.execute("""INSERT INTO joint_watch(history_id,role,note,revision,updated_at) VALUES(?,?,?,?,?)
                     ON CONFLICT(history_id) DO UPDATE SET note=excluded.note,revision=excluded.revision,
                     updated_at=excluded.updated_at""", (hid, user["role"], note.strip(), rev, now_iso()))
    return {"ok": True, "revision": rev}


def summary(conn, user, mode=None, key=None):
    review._check(user)
    rows = records(conn, user)
    if mode is not None:
        rows = [w for w in rows if w["mode"] == mode and w["agent"] == key]
    if not rows:
        return []
    from ..db import loads
    anchors = {r["history_id"]: loads(r["snapshot_json"]) for r in all_(conn,
        "SELECT history_id,snapshot_json FROM joint_reviews WHERE history_id IN (" +
        ",".join("?" for _ in rows) + ")", (r["history_id"] for r in rows))}
    keep = {t["ref"] for d in anchors.values() for t in d["original"]}
    tasks = review._collect(conn, user, keep)
    batch = p6.current_import(conn, user["project_id"])
    output = []
    for row in rows:
        data = anchors.get(row["history_id"])
        if not data:
            continue
        v = review._current(data, tasks)
        same_plan = bool(batch and data["original"][0].get("plan_batch") == batch["id"])
        invalid = not same_plan or bool(v["missing"])
        title = v["subject"] if not invalid else "原作业需重新核实"
        msg = ("计划或出处变化，请重新选择作业" if invalid else
               f"原清单 {v['pending']} 项在办，{v['finished']} 项已处理，{v['changed']} 项变化，新增 {v['extra']} 项")
        output.append(dict(history_id=row["history_id"], subject=title, note=row["note"], summary=msg,
                           revision=row["revision"], invalid=invalid, pending=v["pending"], extra=v["extra"],
                           changed=v["changed"], finished=v["finished"]))
    return output


def answer(conn, user, mode, key):
    items = summary(conn, user, mode, key)
    lines = [f"当前智能体关注 {len(items)} 项，以关注时的研判清单为起点。"]
    for item in items:
        lines.append(item["subject"] + " · " + item["summary"])
    if not items:
        lines.append("在协同研判卡上选择“关注作业”，之后可跨会话核对变化。")
    return dict(answer="\n".join(lines), watches=items, refs=[], facts_count=len(items), action_target=None,
                plan=dict(need=[], keywords=[], activity_codes=[], date_from=None, date_to=None),
                scope="本人在当前项目、岗位及智能体下关注的研判", topics=[], provider="rule", degraded=False)
