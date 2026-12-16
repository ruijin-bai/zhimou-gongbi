"""项目复盘转例会。拟稿不落库，经理确认后一次写入原会议、事项与待选关系。"""
import re
from datetime import date

from ..db import all_, audit, dumps, event, insert, loads, now_iso, one, tx
from . import cmd, recovery_memory, recovery_tracking


def bound(conn, cid):
    """无预留时返回 None，已预留但原件不一致时返回 -1，绝不回退到文字匹配。"""
    row = one(conn, """SELECT r.item_id, i.id matched FROM recovery_meeting_items r
        LEFT JOIN recovery_cases c ON c.id=r.case_id AND c.project_id=r.project_id AND c.batch=r.batch
        LEFT JOIN meetings m ON m.id=r.meeting_id AND m.project_id=c.project_id AND m.confirmed_at=r.confirmed_at
        LEFT JOIN meeting_items i ON i.id=r.item_id AND i.meeting_id=m.id AND i.project_id=r.project_id
             AND i.owner_id=r.owner_id AND i.due_date=r.due_date AND i.text=r.text AND i.finding_id IS NULL
        WHERE r.case_id=?""", (cid,))
    if not row:
        return None
    return row["item_id"] if row["matched"] else -1


def transfer_status(conn, pid, link, closed):
    """核实状态沿用原复盘判据，不把签收或会议办结当成已经执行。"""
    from . import recovery_offer
    cid = link["id"]
    trial = one(conn, "SELECT summary_json FROM recovery_trials WHERE case_id=?", (cid,))
    if not trial or bound(conn, cid) == -1:
        return "请核对原复盘和例会凭据"
    proposal = loads(trial["summary_json"])["transfer"]["proposal"]
    events = {e["action"]: e for e in recovery_offer.history(conn, cid)}
    return recovery_offer._status(events, link, recovery_memory._rows(conn, pid, cid), proposal, closed)


def protect_reference(conn, pid, text):
    """普通例会不可冒用带原案关系的复盘号。保留历史会审的手工建项能力。"""
    for code in set(re.findall(r"复盘\s*[#＃]\s*([0-9]+)", text)):
        if one(conn, """SELECT 1 FROM recovery_cases c
                LEFT JOIN recovery_meeting_items r ON r.case_id=c.id
                WHERE c.project_id=? AND c.id=? AND (c.plan='transfer' OR r.case_id IS NOT NULL)""",
               (pid, code)):
            raise ValueError("该复盘须在原方案核对行动项，不能通过普通例会重复派发")


def _prepare(conn, user, cid, revision=None):
    cmd.require_commander(user)
    if user["role"] != "manager":
        raise PermissionError("仅项目经理可从复盘确认例会行动项")
    if not 0 < cid < 2**63:
        raise ValueError("复盘编号无效")
    pid = user["project_id"]
    if revision is None:
        case = one(conn, "SELECT revision FROM recovery_cases WHERE id=? AND project_id=?", (cid, pid))
        if not case:
            raise ValueError("复盘不存在，请核对原方案")
        revision = case["revision"]
    row = recovery_tracking.prepare_case(conn, user, cid, revision)
    if bound(conn, cid) is not None:
        raise ValueError("本次复盘已确认过例会行动项，请返回复盘核对原件")
    measures = loads(row["measures_json"])
    if row["plan"] == "transfer":
        into, source = measures
        detail = (f"调入 {into['activity_code']} {into['name']}，调出 {source['activity_code']} {source['name']}。"
                  "核对两段人机、日产、交面及归还条件")
    else:
        if recovery_tracking.options(recovery_tracking._tasks(conn, pid), cid, measures):
            raise ValueError("已有可选行动项，请刷新复盘并核对")
        detail = "、".join(f"{m['activity_code']} {m['name']}（{m['action']}）" for m in measures)
    text = f"复盘#{cid} · 仅核实，不批准施工。{detail}"
    if not recovery_memory._safe(text) or re.findall(r"复盘#([0-9]+)", text) != [str(cid)]:
        raise ValueError("待核措施含无法共享的内容或其他复盘编号，请核对原案")
    return row, text


def preview(conn, user, cid):
    row, text = _prepare(conn, user, cid)
    owners = all_(conn, """SELECT id,name FROM users WHERE project_id=? AND active=1 AND role='eng_sup'
                           ORDER BY id""", (user["project_id"],))
    return dict(revision=row["revision"], title=f"复盘#{cid} 核实例会", text=text, raw=text, owners=owners)


def confirm(conn, user, cid, body):
    pid = user["project_id"]
    with tx(conn):
        row, text = _prepare(conn, user, cid, body.revision)
        owner = one(conn, """SELECT id,name,role FROM users WHERE project_id=? AND id=? AND active=1 AND role='eng_sup'""",
                    (pid, body.owner_id))
        if not owner:
            raise ValueError("请重新选择本项目在岗的工程主管")
        today = date.today().isoformat()
        due = cmd._iso(body.due_date)
        if not due or due != body.due_date or due < today:
            raise ValueError("行动项期限必须是今天或之后的有效日期")
        title, note = body.title.strip(), body.note.strip()
        if not title or len(note) < 4 or not all(recovery_memory._safe(t) for t in (title, note)):
            raise ValueError("请填写会议标题和至少四字的单行会议内容，仅限可共享的核实信息")
        if any(n != str(cid) for n in re.findall(r"复盘\s*[#＃]\s*([0-9]+)", title + " " + note)):
            raise ValueError("会议内容中含有其他复盘号，请核实本次会议对应的原案")
        at = now_iso()
        meeting = dict(project_id=pid, title=title, meeting_date=today, source_text=note,
                       summary_json=dumps({"topics": [dict(topic=f"复盘#{cid} 待核措施", conclusion=note)]}),
                       created_by=user["id"], created_at=at, confirmed_at=at)
        mid = insert(conn, "meetings", meeting)
        iid = cmd._insert_item(conn, user, meeting, mid, 0, text, owner, "", "港湾", due, None, recovery_case=cid)
        insert(conn, "recovery_meeting_items", dict(case_id=cid, item_id=iid, meeting_id=mid, project_id=pid,
               batch=row["batch"], owner_id=owner["id"], due_date=due, text=text, confirmed_at=at))
        conn.execute("UPDATE recovery_cases SET revision=revision+1 WHERE id=?", (cid,))
        audit(conn, user["id"], "recovery.meeting", f"case:{cid}", dumps(dict(meeting=mid, item=iid, revision=body.revision)))
        event(conn, "meeting.item", project_id=pid, user_id=user["id"], ref_id=iid, data={"meeting_id": mid, "case": cid})
    return dict(case_id=cid, meeting_id=mid, item_id=iid, revision=body.revision+1)

