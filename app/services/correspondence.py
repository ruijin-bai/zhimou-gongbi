"""收文办理记录。按原件追加每次决定，标题规则不产生任务，不替代 OA 发文。"""
from datetime import date

from ..db import all_, audit, dumps, insert, now_iso, one

ISSUERS = {"manager", "eng_sup"}
INTERNAL = ISSUERS | {"safety_sup"}


def handlers(conn, pid):
    return all_(conn, """SELECT id,name,role FROM users WHERE project_id=? AND active=1
                         AND role IN ('eng_sup','safety_sup') ORDER BY role,id""", (pid,))


def history(conn, pid):
    out = {}
    for x in all_(conn, """SELECT h.*,a.name actor,o.name owner FROM doc_followups h
                            LEFT JOIN users a ON h.actor_id=a.id AND a.project_id=h.project_id
                            LEFT JOIN users o ON h.owner_id=o.id AND o.project_id=h.project_id
                            WHERE h.project_id=? ORDER BY h.id DESC""", (pid,)):
        out.setdefault(x["doc_id"], []).append(x)
    return out


def pending(conn, user):
    if user["role"] not in ("eng_sup", "safety_sup"):
        return []
    return all_(conn, """SELECT h.*,d.title,d.code FROM doc_followups h JOIN doc_register d
                         ON d.id=h.doc_id AND d.project_id=h.project_id
                         WHERE h.project_id=? AND h.owner_id=? AND h.state='assigned'
                         AND NOT EXISTS (SELECT 1 FROM doc_followups v WHERE v.project_id=h.project_id
                         AND v.doc_id=h.doc_id AND v.version>h.version) ORDER BY h.due_date,h.id""",
                (user["project_id"], user["id"]))


def record(conn, user, doc_id, body):
    pid, uid, state = user["project_id"], user["id"], body.get("state")
    if user["role"] not in INTERNAL or (state != "reported" and user["role"] not in ISSUERS):
        raise PermissionError("当前岗位不能办理此项收文")
    doc = one(conn, "SELECT * FROM doc_register WHERE project_id=? AND id=? AND direction='in'", (pid, doc_id))
    if not doc:
        raise ValueError("找不到本项目收文，请核对原件")
    last = one(conn, "SELECT * FROM doc_followups WHERE project_id=? AND doc_id=? ORDER BY version DESC LIMIT 1", (pid, doc_id))
    version = last["version"] if last else 0
    if body.get("version") != version:
        raise LookupError("办理记录已更新，请重新打开原件核对")
    if state == "remind":
        if not last or last["state"] != "assigned" or last["owner_id"] == uid:
            raise ValueError("只可提醒正在办理的其他承办人")
        owner = last["owner_id"]
        if owner not in {o["id"] for o in handlers(conn, pid)}:
            raise ValueError("承办人已变化，请先核对交办对象")
        stamp = now_iso()
        link = dumps({"route": "reports", "params": {"tab": "letter", "reg": str(doc_id), "rev": str(version)}})
        sent = one(conn, """SELECT id FROM notifications WHERE project_id=? AND user_id=? AND title='收文催办'
                           AND link_json=? AND substr(created_at,1,10)=?""", (pid, owner, link, stamp[:10]))
        if not sent:
            insert(conn, "notifications", dict(project_id=pid, user_id=owner, title="收文催办",
                   body=f"文档 {doc['code']}，办理期限 {last['due_date']}。请核对交办要求后反馈。",
                   channels_json=dumps({"inapp":"sent"}), created_at=stamp, link_json=link))
            audit(conn, uid, "doc_register.remind", f"doc_register:{doc_id}", dumps({"version": version, "owner": owner}))
        return {"state": "assigned", "version": version, "repeated": bool(sent)}
    note = body.get("note")
    if not isinstance(note, str) or not 1 <= len(note.strip()) <= 500:
        raise ValueError("请填写办理要求、处理结果或归档依据，限 500 字")
    owner = due = notify = None
    issuer, task, result = uid, "", note.strip()
    if state == "assigned":
        owner = body.get("owner_id")
        if type(owner) is not int or owner not in {o["id"] for o in handlers(conn, pid)}:
            raise ValueError("请选择本项目在岗的工程或安全主管")
        try:
            due = date.fromisoformat(body.get("due_date"))
        except (ValueError, TypeError):
            raise ValueError("请选择办理期限") from None
        if due < date.today():
            raise ValueError("交办期限不能早于今天")
        due, task, result, notify = due.isoformat(), result, "", owner
    elif state == "reported":
        if not last or last["state"] != "assigned" or uid != last["owner_id"]:
            raise PermissionError("仅当前承办人可反馈一次，请核对最新交办")
        owner, issuer, task, due = uid, last["issuer_id"], last["task"], last["due_date"]
        notify = issuer
    elif state == "filed":
        if last and last["state"] != "assigned":
            raise ValueError("已有处理结论，如需补办请重新交办")
        notify = last["owner_id"] if last else None
    else:
        raise ValueError("办理动作无效")
    stamp = now_iso()
    insert(conn, "doc_followups", dict(project_id=pid, doc_id=doc_id, version=version + 1, state=state, actor_id=uid,
            issuer_id=issuer, owner_id=owner, task=task, due_date=due, result=result, created_at=stamp))
    audit(conn, uid, "doc_register." + state, f"doc_register:{doc_id}", dumps({"version": version + 1, "owner": owner}))
    recipients = {}
    if state == "assigned" and last and last["state"] == "assigned" and last["owner_id"] != owner:
        recipients[last["owner_id"]] = "收文已改派"
    recipients[notify] = {"assigned": "收文待办理", "reported": "收文已反馈", "filed": "收文已撤回归档"}[state]
    for who, title in recipients.items():
        if not who or who == uid:
            continue
        insert(conn, "notifications", dict(project_id=pid, user_id=who, title=title, body=f"文档 {doc['code']}，请查看原件的办理记录。",
               channels_json=dumps({"inapp": "sent"}), created_at=stamp,
               link_json=dumps({"route": "reports", "params": {"tab": "letter", "reg": str(doc_id), "rev": str(version+1)}})))
    return {"state": state, "version": version + 1}
