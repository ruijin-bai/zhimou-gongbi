"""共享方案的行动项及执行凭证。只引用已确认例会事项，不代替审批或修改计划。"""
from collections import defaultdict

from ..db import all_, audit, dumps, insert, loads, now_iso, one, tx
from . import p6, recovery_memory as memory


def _tasks(conn, pid):
    # 仅返回带有明确复盘编号、同项目可办理的工程主管行动项。不给其他岗展示会议原文。
    return all_(conn, """SELECT i.id, i.meeting_id, i.text, i.owner_id, u.name, i.due_date FROM meeting_items i
           JOIN meetings m ON m.id=i.meeting_id AND m.project_id=i.project_id
           JOIN users u ON u.id=i.owner_id AND u.project_id=i.project_id
           WHERE i.project_id=? AND m.confirmed_at IS NOT NULL AND u.active=1 AND u.role='eng_sup'
           AND i.status='open' AND i.due_date IS NOT NULL AND i.finding_id IS NULL
           AND i.text LIKE '%复盘#%' AND NOT EXISTS (SELECT 1 FROM recovery_links WHERE item_id=i.id)
           ORDER BY i.id DESC""", (pid,))


def options(tasks, case, measures):
    import re
    return [dict(id=t["id"], owner=t["name"], due=t["due_date"], meeting=t["meeting_id"], text=t["text"])
            for t in tasks if re.findall(r"复盘#([0-9]+)", t["text"]) == [str(case)]
            and all(re.search(r"(?<![A-Za-z0-9_.-])"+re.escape(m["activity_code"])+r"(?![A-Za-z0-9_.-])",
                              t["text"]) for m in measures)]


def prepare_case(conn, user, cid, revision):
    """例会确认、选定时均在原事务中校验。拟稿成功不代表仍可确认。"""
    from . import recovery_offer
    memory._access(user, True)
    if user["role"] != "manager":
        raise PermissionError("仅经理可选定跟踪")
    pid = user["project_id"]
    row = memory._case(conn, user, cid, revision)
    if _read(conn, cid) or memory._rows(conn, pid, cid):
        raise ValueError("已选定或已有核实结果，请核对原方案")
    snap = one(conn, "SELECT * FROM recovery_trials WHERE case_id=?", (cid,))
    if not snap:
        raise ValueError("缺少原案依据")
    if row["plan"] == "transfer":
        view = recovery_offer.view(conn, user, row, loads(snap["summary_json"]), None)
        if "link" not in view["actions"]:
            raise ValueError(view["status"] or "请重新核实借调条件")
    elif (snap["basis"] != memory.conditions_version(conn,pid) or snap["feedback"] != memory.version(conn,pid)
          or loads(snap["summary_json"])["blocks"] or memory.holds(conn,pid,loads(row["measures_json"]))):
        raise ValueError("原方案依据变化或受阻，请补证后重评")
    return row


def _read(conn, cid):
    return one(conn, """SELECT l.*, i.meeting_id, i.status, i.owner_id AS current_owner, i.due_date AS current_due
         FROM recovery_links l JOIN recovery_cases c ON c.id=l.case_id
         JOIN meeting_items i ON i.id=l.item_id AND i.project_id=c.project_id
         JOIN meetings m ON m.id=i.meeting_id AND m.project_id=c.project_id AND m.confirmed_at IS NOT NULL
         WHERE l.case_id=?""", (cid,))


def view(conn, row, user, tasks, old):
    cid = row["id"]
    snap = one(conn, "SELECT * FROM recovery_trials WHERE case_id=?", (cid,))
    link = _read(conn, cid)
    from . import recovery_meeting
    reserved = recovery_meeting.bound(conn, cid)
    choices = []
    if link:
        link["mine"] = (user["role"] == "eng_sup" and link["owner_id"] == user["id"] == link["current_owner"]
                        and link["due"] == link["current_due"] and not old and link["status"] == "open")
    elif snap and user["role"] == "manager" and not old:
        choices = options(tasks, cid, loads(row["measures_json"]))
        if reserved is not None or row["plan"] == "transfer":
            choices = [t for t in choices if t["id"] == reserved]
    return dict(trial=loads(snap["summary_json"]) if snap else None, tracking=link, choices=choices,
                pending=bool(not link and reserved and reserved > 0 and one(conn,
                    "SELECT 1 FROM meeting_items WHERE id=? AND status='open'", (reserved,))))


def track(conn, user, cid, data):
    memory._access(user, True)
    pid = user["project_id"]
    evidence = data.evidence.strip()
    if not 4 <= len(evidence) <= 180 or not memory._safe(evidence):
        raise ValueError("请输入可供项目复核的依据或凭证编号")
    with tx(conn):
        row = memory._case(conn, user, cid, data.revision)
        if (p6.current_import(conn, pid) or {}).get("id") != row["batch"]:
            raise ValueError("原方案已换版，请重新研判")
        measures = loads(row["measures_json"])
        link = _read(conn, cid)
        from . import recovery_offer, recovery_meeting
        at = now_iso()
        reserved = recovery_meeting.bound(conn, cid)
        if reserved == -1 or (link and reserved and link["item_id"] != reserved):
            raise ValueError("例会原件不符，请核对原单")
        if data.action == "cancel":
            if user["role"] != "manager" or link or not reserved:
                raise PermissionError("仅经理可撤销待选事项")
            if data.item_id not in (None,reserved):
                raise ValueError("待选原行动项编号不一致")
            recovery_offer.finish(conn, user, reserved, at)
            recovery_offer.event(conn, user, row, data, "经理撤销待选，未执行")
        elif data.action == "link":
            prepare_case(conn, user, cid, data.revision)
            if (reserved or row["plan"] == "transfer") and data.item_id != reserved:
                raise ValueError("请选择本复盘确认的原行动项")
            if user["role"] != "manager":
                raise PermissionError("仅项目经理可选定跟踪事项")
            match = next((t for t in options(_tasks(conn, pid), cid, measures) if t["id"] == data.item_id), None)
            if link or not match or memory._rows(conn, pid, cid):
                raise ValueError("须选择本案未办理的原行动项，已有反馈请先重新研判")
            item = one(conn, "SELECT owner_id FROM meeting_items WHERE id=?", (data.item_id,))
            insert(conn, "recovery_links", dict(case_id=cid, item_id=data.item_id, owner_id=item["owner_id"],
                   owner=match["owner"], due=match["due"], linked_at=at, actor=user["id"], decision=evidence))
        elif row["plan"] == "transfer":
            recovery_offer.act(conn, user, row, link, data, at)
        elif data.action in ("ack", "execute"):
            if (not link or user["role"] != "eng_sup" or user["id"] != link["owner_id"]
                    or user["id"] != link["current_owner"]):
                raise PermissionError("只能由原行动项的责任工程主管登记")
            if data.item_id is not None and data.item_id != link["item_id"]:
                raise ValueError("原行动项编号不一致，请刷新核对")
            if link["status"] != "open" or link["current_due"] != link["due"]:
                raise ValueError("行动项已关闭或期限已变，请核对原单")
            if data.action == "ack":
                if link["ack_at"]:
                    raise ValueError("原行动项已签收")
                conn.execute("UPDATE recovery_links SET ack_at=?,ack=? WHERE case_id=?", (at, evidence, cid))
            else:
                if not link["ack_at"] or link["executed_at"]:
                    raise ValueError("请核对签收及执行状态")
                if memory.holds(conn, pid, measures):
                    raise ValueError("开工条件或安全质量事项未解决，请复核")
                if any(e["kind"] == "missing" for e in memory.recall(conn, pid, row["batch"],
                       {m["activity_code"]:m["name"] for m in measures}) if e["same_batch"]):
                    raise ValueError("资源未落实，请先补证")
                conn.execute("UPDATE recovery_links SET executed_at=?,execution=? WHERE case_id=?", (at, evidence, cid))
        else:
            raise ValueError("不支持的动作")
        conn.execute("UPDATE recovery_cases SET revision=revision+1 WHERE id=?", (cid,))
        audit(conn, user["id"], "recovery."+data.action, f"case:{cid}", str(link["item_id"] if link else data.item_id or reserved or ""))
    return {"revision": data.revision+1}


def changes(conn, pid, start, end):
    """按事件发生日重建当期原单。当前批次只决定能否继续办理，不决定历史归属。"""
    batch = (p6.current_import(conn, pid) or {}).get("id")
    rows = all_(conn, """SELECT c.id,c.batch,c.plan,c.measures_json,i.meeting_id,i.status AS item_status,i.done_at,
                   l.item_id,l.due,l.linked_at,l.ack_at,l.executed_at,
                   t.summary_json FROM recovery_cases c JOIN recovery_links l ON c.id=l.case_id
                   JOIN recovery_trials t ON c.id=t.case_id
                   JOIN p6_imports p ON p.id=c.batch AND p.project_id=c.project_id
                   JOIN meeting_items i ON i.id=l.item_id AND i.project_id=c.project_id
                   JOIN meetings m ON m.id=i.meeting_id AND m.project_id=c.project_id AND m.confirmed_at IS NOT NULL
                   WHERE c.project_id=? AND c.archived_at IS NULL AND substr(l.linked_at,1,10)<=?
                   ORDER BY c.id DESC""", (pid, end))
    feedback = defaultdict(list)
    # 反馈按核实日，撤销按撤销日。撤销后不得把原结论继续列为有效，也不删除已发稿。
    for e in all_(conn, """SELECT e.id,e.case_id,e.day,e.kind,e.code,e.revoked_at
                  FROM recovery_experience e JOIN recovery_cases c ON c.id=e.case_id
                  JOIN recovery_links l ON l.case_id=c.id
                  WHERE c.project_id=? AND e.created_at>=l.linked_at AND e.day>=substr(l.linked_at,1,10)
                  AND (e.day BETWEEN ? AND ? OR substr(e.revoked_at,1,10) BETWEEN ? AND ?)
                  ORDER BY e.id""", (pid, start, end, start, end)):
        feedback[e["case_id"]].append(e)
    result = []
    for row in rows:
        names = {m["activity_code"]: m.get("name") or "原作业名称待核" for m in loads(row["measures_json"])}
        from . import recovery_offer
        trial = loads(row["summary_json"])
        detail, extra = recovery_offer.period(conn,row["id"],trial,start,end)
        events = []
        for field, kind, label in (("linked_at","link","选定跟踪"), ("ack_at","ack","责任人签收"),
                                   ("executed_at","execute","已登记执行，效果另核")):
            if field == "executed_at" and detail:
                continue
            if row[field] and start <= row[field][:10] <= end:
                events.append(dict(day=row[field][:10], kind=kind, label=label))
        events.extend(extra)
        for e in feedback[row["id"]]:
            code = e["code"]
            if code not in names:
                continue
            ref = dict(feedback=e["id"], code=code, short_name=names[code])
            title = f'E{e["id"]} {names[code]}'
            if start <= e["day"] <= end:
                state = "反馈已撤销" if e["revoked_at"] else memory.KINDS[e["kind"]]
                events.append(dict(day=e["day"], kind=e["kind"], label=f"{title} {state}",
                                   revoked=bool(e["revoked_at"]), **ref))
            if e["revoked_at"] and start <= e["revoked_at"][:10] <= end:
                events.append(dict(day=e["revoked_at"][:10], kind="revoke", label=f"撤销 {title} 反馈", **ref))
        # 借调未完结时即使整周无新登记，仍标出原案并提示核实，不把上期动作重复计数。
        if detail and row["done_at"] and row["done_at"][:10] > end:
            row["item_status"] = "open"
        if detail and not events and row["batch"] == batch and row["item_status"] == "open":
            from datetime import date
            cutoff = min(end,str(date.today()))
            if cutoff >= start:
                past = [e for e in recovery_offer.history(conn,row["id"]) if e["day"] <= cutoff]
                latest = past[-1]["label"] if past else "已选定，待核实"
                events.append(dict(day=cutoff,kind="carry",label="本期无新登记，上次状态 · "+latest))
        if events:
            events.sort(key=lambda e: e["day"])
            old = row["batch"] != batch
            prefix = f"原批次 #{row['batch']}" + ("（已换版，只读）" if old else "")
            result.append(dict(case=row["id"], batch=row["batch"], meeting=row["meeting_id"], item=row["item_id"],
                               previous=old, readonly=old, item_status=row["item_status"],
                               due=row["due"], day=events[-1]["day"], events=events,
                               activities=[dict(code=c, name=n, short_name=n) for c,n in names.items()],
                               expected=trial["project"]["after"], label=memory.PLANS[row["plan"]],
                               status=prefix + " · " + detail + "、".join(f"{e['day']} {e['label']}" for e in events)))
    return sorted(result, key=lambda r: r["day"], reverse=True)
