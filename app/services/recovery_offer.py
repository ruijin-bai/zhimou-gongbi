"""节点试算提交复盘。只取本人原案，事件按复盘版本追加，现场记录不写计划。"""
from datetime import date
from decimal import Decimal
import hashlib

from ..db import all_, audit, dumps, insert, loads, now_iso, one, tx
from . import node_advice, recovery_memory as memory, recovery_meeting


def plan_proof(conn, batch):
    """排程受全网制约，不能只核两段及目标。按批次逐行计算，不把整张网写入复盘。"""
    digest = hashlib.sha256()
    for sql in (
        """SELECT i.sha256,i.data_date,json_extract(p.config_json,'$.workdays_per_week') workdays
           FROM p6_imports i JOIN projects p ON p.id=i.project_id WHERE i.id=?""",
        "SELECT * FROM activities WHERE import_id=? ORDER BY id",
        "SELECT * FROM p6_act_ext WHERE import_id=? ORDER BY code",
        "SELECT * FROM relations WHERE import_id=? ORDER BY pred_code,succ_code,kind,lag_d",
        "SELECT * FROM p6_calendars WHERE import_id=? ORDER BY clndr_id",
    ):
        for r in conn.execute(sql, (batch,)):
            digest.update(dumps(r).encode())
        digest.update(b"|")
    return digest.hexdigest()


def _codes(p):
    return (p["focus_code"], p["option"]["source_code"], p["milestone_code"])


def _limits(p):
    option = p["option"]
    price = option.get("cost", {})
    errors = list(option["limits"])
    if not price.get("complete"):
        errors.append("报价或预算不完整，请按原案补齐后重算")
    if price.get("over"):
        errors.append("已超预算，不能安排借调")
    if not option["ok"] or option["blocked"]:
        errors.append(option["status"])
    if p["arrival"]["kind"] == "pending":
        errors.append("尚未确认到场假设")
    return errors


def revisable(conn,user,hid,ordinal):
    """只列本人尚未派发、同版同目标且两端一致的旧案。由提交人显式选择是否修订。"""
    memory._access(user,True)
    ref = node_advice.read_offer(conn,user,hid,ordinal) if 0 < hid < 2**63 else None
    if not ref or not ref["current"]:
        raise ValueError("原试算已变化，请返回节点重新核算")
    p = ref["proposal"]
    rows = all_(conn, """SELECT c.id,c.revision,t.summary_json FROM recovery_cases c
        JOIN recovery_trials t ON t.case_id=c.id JOIN ask_answer_basis b ON b.history_id=c.source_hid
        WHERE c.project_id=? AND c.batch=? AND c.created_by=? AND b.role=? AND c.source_hid<?
        AND c.archived_at IS NULL AND c.plan='transfer'
        AND NOT EXISTS (SELECT 1 FROM recovery_meeting_items m WHERE m.case_id=c.id)
        AND NOT EXISTS (SELECT 1 FROM recovery_experience e WHERE e.case_id=c.id)
        ORDER BY c.id DESC""", (user["project_id"],p["import_id"],user["id"],user["role"],hid))
    items = []
    for r in rows:
        old = loads(r["summary_json"])["transfer"]
        if _codes(p) == _codes(old["proposal"]):
            o = old["proposal"]["option"]
            items.append(dict(id=r["id"],revision=r["revision"],reference=old["reference"],version=old.get("version",1),
                label=f'{o["people"]}人{o["machines"]}台{o["days"]}日 · {o.get("cost_note","未报价")}'))
    return items


def submit(conn, user, body):
    memory._access(user, True)
    pid = user["project_id"]
    fields = {k: getattr(body, k).strip() for k in ("trade","machine","source","evidence")}
    if any(len(x) < 2 or not memory._safe(x) for x in fields.values()):
        raise ValueError("请填写可共享的工种、机况、调出来源与依据")
    with tx(conn):
        ref = node_advice.read_offer(conn, user, body.history_id, body.ordinal)
        if not ref or not ref["current"]:
            raise ValueError("原试算无权读取或已变化，请按当前计划重新核算")
        p = ref["proposal"]
        option = p["option"]
        batch = p["import_id"]
        key = "offer:" + ref["reference"]
        if (body.case_id is None) != (body.revision is None):
            raise ValueError("修订须同时指定原复盘号和记录版本")
        prior = one(conn, """SELECT c.id,c.archived_at,v.summary_json,v.version FROM recovery_offer_versions v
                     JOIN recovery_cases c ON c.id=v.case_id WHERE c.project_id=? AND v.reference=?""",
                    (pid,ref["reference"]))
        if prior:
            original = loads(prior["summary_json"])["transfer"]
            if (prior["archived_at"] or any(original[k] != v for k,v in fields.items())
                    or (prior["id"] if prior["version"] > 1 else None) != body.case_id):
                raise ValueError("同一原案已提交，请在原复盘补证或重新试算")
            return dict(id=prior["id"], duplicate=True)
        into, donor, milestone = _codes(p)
        name = next(e["name"] for e in p["evidence"] if e["code"] == into)
        needs = f'{option["people"]}人、{option["machines"]}台设备，借{option["days"]}个工作日'
        measures = [dict(activity_code=into,name=name,cut=0,action=f"从 {donor} 调入，核实日产及交接",
                         needs=needs,risk="先查到场及开工条件，不代表放行"),
                    dict(activity_code=donor,name=option["source"],cut=0,action=f"向 {into} 调出，核对后续工序",
                         needs=needs,risk=f'调出段延后 {option["donor_loss"]} 天，拟 {option["return_on"]} 归还')]
        if not memory._safe(dumps(measures)):
            raise ValueError("原措施含不适合共享的内容，请核实")
        transfer = dict(**fields, reference=ref["reference"], proposal=p, version=1)
        summary = dict(provider="program", pick=None, blocks=_limits(p), transfer=transfer,
                       project=dict(base=p["baseline"]["project"], after=option["project"]),
                       targets=[dict(code=milestone, after=option["finish"])],
                       proof=plan_proof(conn,batch))
        at = now_iso()
        basis,feedback = memory.conditions_version(conn,pid,include_day=False), memory.version(conn,pid)
        if body.case_id is not None:
            cid = body.case_id
            original = next((r for r in revisable(conn,user,body.history_id,body.ordinal)
                             if r["id"]==cid and r["revision"]==body.revision),None)
            if not original:
                raise ValueError("复盘已变化、已拟办或非本人同案，请刷新后核对")
            transfer["version"] = original["version"] + 1
            revision = body.revision + 1
            conn.execute("""UPDATE recovery_cases SET source_hid=?,fingerprint=?,measures_json=?,revision=?
                            WHERE id=?""",(body.history_id,key,dumps(measures),revision,cid))
            conn.execute("UPDATE recovery_trials SET summary_json=?,basis=?,feedback=? WHERE case_id=?",
                         (dumps(summary),basis,feedback,cid))
        else:
            revision = 1
            cid = insert(conn,"recovery_cases",dict(project_id=pid,batch=batch,source_hid=body.history_id,
                         plan="transfer",fingerprint=key,measures_json=dumps(measures),created_by=user["id"],created_at=at))
            insert(conn,"recovery_trials",dict(case_id=cid,summary_json=dumps(summary),basis=basis,feedback=feedback))
        insert(conn,"recovery_offer_versions",dict(case_id=cid,version=transfer["version"],reference=ref["reference"],
               revision=revision,created_at=at,summary_json=dumps(summary)))
        audit(conn,user["id"],"recovery.offer",f"case:{cid}",key)
    return dict(id=cid, duplicate=False)


def history(conn,cid):
    return [dict(**loads(r["data_json"]), action=r["action"], revision=r["revision"],
                 day=r["created_at"][:10], at=r["created_at"]) for r in all_(conn,
            "SELECT * FROM recovery_events WHERE case_id=? ORDER BY revision", (cid,))]


def event(conn,user,row,data,label,**extra):
    who = one(conn,"SELECT name FROM users WHERE id=?", (user["id"],))
    insert(conn,"recovery_events",dict(case_id=row["id"],revision=row["revision"]+1,
           action=data.action,actor=user["id"],created_at=now_iso(),
           data_json=dumps(dict(actor=who["name"], role=user["role"], evidence=data.evidence.strip(),
                                label=label, **extra))))


def finish(conn,user,iid,at):
    # 仅结束核实事项，不表示现场措施有效。
    if conn.execute("""UPDATE meeting_items SET status='done',done_by=?,done_at=?,revision=revision+1
            WHERE id=? AND project_id=? AND status='open'""", (user["id"],at,iid,user["project_id"])).rowcount != 1:
        raise ValueError("原核实事项已发生变化")


def _conflict(conn,row,p):
    # 不让不同问答编号绕开同一作业在同一时间段内已派发的原事项。
    for r in all_(conn, """SELECT c.id,t.summary_json FROM recovery_cases c JOIN recovery_trials t ON t.case_id=c.id
            JOIN recovery_meeting_items b ON b.case_id=c.id JOIN meeting_items i ON i.id=b.item_id
            WHERE c.project_id=? AND c.batch=? AND c.plan='transfer' AND c.id<>? AND i.status='open'""",
            (row["project_id"], row["batch"], row["id"])):
        other = loads(r["summary_json"])["transfer"]["proposal"]
        a,b = p["option"],other["option"]
        if set(_codes(p)[:2]) & set(_codes(other)[:2]) and a["start"] <= b["end"] and b["start"] <= a["end"]:
            return f'复盘#{r["id"]}已占用同段核实窗口，请核对原事项'


def _compare(e,p):
    o = p["option"]
    issues = []
    for k,name in (("people","人数"),("machines","设备台数"),("incoming","调入日产"),("outgoing","调出日产")):
        if e[k] < o[k]:
            issues.append(name + f'少 {o[k]-e[k]:g}' + (p["unit"]+"/天" if k in ("incoming","outgoing") else ""))
    if e["actual_day"] > o["start"]:
        issues.append("实到晚于拟借首日")
    if e["amount"] is None:
        issues.append("费用待核")
    elif Decimal(str(e["amount"])) > Decimal(o["cost"]["limit"]):
        issues.append("实际费用超过预算")
    return issues


def _status(events, link, results, p, closed):
    if any(r["kind"]=="reject" for r in results):
        return "经理已否决，保留原假设"
    if closed and not link:
        return "已撤销待选事项，未执行"
    parts = []
    actual = events.get("execute")
    if actual:
        parts.append("已登记执行")
        parts.extend(_compare(actual,p))
        if "returned" in events:
            parts.append("已归还 " + events["returned"]["actual_day"])
        elif "unreturned" in events:
            parts.append("未归还")
        else:
            parts.append("归还待核")
        outcome = next((r for r in results if r["kind"] in memory.OUTCOME),None)
        parts.append(memory.KINDS[outcome["kind"]] if outcome else "效果待核")
    elif "absent" in events:
        parts.append("资源未落实，未执行")
    elif link:
        parts.append("已签收，未登记执行" if link["ack_at"] else "经理已选定，待责任主管签收")
    if closed:
        parts.append("已复评，核实事项办结")
    elif actual or "absent" in events:
        parts.append("经理需对照两端交接、费用及原目标复评")
    return "。".join(parts)


def view(conn,user,row,summary,link,*,old=False,holds=None,condition=None,proof=None):
    cid,pid = row["id"],row["project_id"]
    t = {"version":1, **summary["transfer"]}
    p = t["proposal"]
    o = p["option"]
    logs = history(conn,cid)
    versions = all_(conn,"SELECT * FROM recovery_offer_versions WHERE case_id=? ORDER BY version",(cid,))
    previous = [dict(revision=v["revision"], at=v["created_at"], **{"version":v["version"], **loads(v["summary_json"])["transfer"]})
                for v in versions[:-1]]
    # 旧版质疑、核实仍可查，换报价或改人机后不得作为新版核实依据。
    intact = bool(versions and versions[-1]["version"] == t["version"]
                  and versions[-1]["reference"] == t["reference"])
    events = {e["action"]:e for e in logs if intact and e["revision"] > versions[-1]["revision"]}
    results = memory._rows(conn,pid,cid)
    bound = recovery_meeting.bound(conn,cid)
    pending = bool(not link and bound and bound > 0 and "cancel" not in events)
    closed = bool("cancel" in events or link and link["status"] != "open")
    manager = user["role"]=="manager"
    engineer = user["role"]=="eng_sup"
    actions = []
    blocks = list(summary["blocks"])
    verified = events.get("verify")
    if old:
        blocks.append("已换版，只读")
    elif not closed and "execute" not in events and "absent" not in events:
        measures = loads(row["measures_json"])
        blocks.extend(holds if holds is not None else memory.holds(conn,pid,measures))
        if summary.get("proof") != (proof or plan_proof(conn,row["batch"])):
            blocks.append("原作业、计划或交接逻辑有变化，须重算")
        if not verified or verified["revision"] < events.get("challenge",{}).get("revision",0):
            blocks.append("待工程主管核实余量、报价及两端交面依据")
        elif verified["people"] < o["people"] or verified["machines"] < o["machines"]:
            blocks.append("来源不能满足原人机假设，请补证或重算")
        elif verified["condition"] != (condition or memory.conditions_version(conn,pid,include_day=False)):
            blocks.append("现场条件已变化，请工程主管重新核实")
        elif verified["feedback"] != memory.version(conn,pid):
            blocks.append("复盘依据已变化，请工程主管重新核实")
        missing = memory.recall(conn,pid,row["batch"],{m["activity_code"]:m["name"] for m in measures})
        if any(r["kind"]=="missing" and r["same_batch"] for r in missing):
            blocks.append("同段仍有未落实资源，请先查原反馈")
        if not link and str(date.today()) > o["start"]:
            blocks.append("拟借首日已过，须按实况重算")
        if other := _conflict(conn,row,p):
            blocks.append(other)
    if not intact:
        blocks.append("原报价版本缺失或不符，请核对原案")
    elif bound == -1 or link and bound != link["item_id"]:
        blocks.append("例会原件不符，请核对")
    elif not old and not closed:
        if not link and not results:
            if manager:
                actions.extend(["cancel"] if pending else ["challenge","reject"])
                if not blocks:
                    actions.append("link")
            if engineer:
                actions.append("verify")
        elif link:
            owner = engineer and user["id"] == link["owner_id"] == link["current_owner"] and link["due"] == link["current_due"]
            if owner:
                if not link["ack_at"]:
                    actions.append("ack")
                elif "execute" not in events and "absent" not in events:
                    actions.append("absent")
                    if blocks:
                        actions.append("verify")
                    else:
                        actions.append("execute")
                elif "execute" in events:
                    if "returned" not in events:
                        actions.append("returned")
                        if "unreturned" not in events:
                            actions.append("unreturned")
                    if not results:
                        actions.append("ineffective")
                        if not _compare(events["execute"],p):
                            actions.append("effective")
            if manager and ("execute" in events or "absent" in events):
                if not logs or logs[-1]["action"] != "review" or logs[-1]["revision"] < row["revision"]:
                    actions.append("review")
    status = _status(events,link,results,p,closed)
    if not status:
        status = "。".join(blocks) or ("例会已确认，待经理选定" if pending else "已补证，可拟例会核实，不授权施工")
    return dict(**t,previous=previous,history=[{k:v for k,v in e.items() if k not in ("condition","feedback")} for e in logs],
                blocks=blocks,actions=actions,pending=pending,closed=closed,status=status)


def _day(s, minimum, maximum):
    try:
        day = date.fromisoformat(s)
    except ValueError:
        raise ValueError("请填写实际日期") from None
    if str(day) != s or day > date.today() or not minimum <= s <= maximum:
        raise ValueError("实际日期不能在未来、早于前一环节或超出原借调窗口")
    return s


def act(conn,user,row,link,data,at):
    cid = row["id"]
    summary = loads(one(conn,"SELECT summary_json FROM recovery_trials WHERE case_id=?",(cid,))["summary_json"])
    t = view(conn,user,row,summary,link)
    action = data.action
    if action in ("effective","ineffective","reject") or action not in t["actions"]:
        if action == "review" and user["role"] != "manager" or action in (
                "verify","execute","absent","ack","returned","unreturned") and (
                user["role"] != "eng_sup" or link and user["id"] != link["owner_id"]):
            raise PermissionError("该动作仅限原责任岗位")
        raise ValueError("当前不能办理此动作，请刷新复核。" + "。".join(t["blocks"]))
    if data.item_id != (link["item_id"] if link else None):
        raise ValueError("原行动项不一致")
    o = t["proposal"]["option"]
    extra = {}
    if action in ("verify","execute") and (data.people is None or data.machines is None):
        raise ValueError("请核实实际人数和设备台数")
    if action == "challenge":
        label = "经理质疑，须重新补证"
    elif action == "verify":
        label = f"主管核实可调 {data.people} 人 {data.machines} 台"
        if data.people < o["people"] or data.machines < o["machines"]:
            label += "，来源不足"
        extra = dict(people=data.people,machines=data.machines,
                     condition=memory.conditions_version(conn,user["project_id"],include_day=False),
                     feedback=memory.version(conn,user["project_id"]))
    elif action == "ack":
        label = "责任人签收，未执行"
        conn.execute("UPDATE recovery_links SET ack_at=?,ack=? WHERE case_id=?", (at,data.evidence.strip(),cid))
    elif action == "absent":
        label = "资源未落实，未执行，待经理复评"
    elif action == "execute":
        day = _day(data.day,max(o["start"],link["ack_at"][:10]),o["end"])
        if not data.people + data.machines or data.incoming is None or data.outgoing is None:
            raise ValueError("请核对实到人机与两端实际日产，未到场请登记未落实")
        extra = dict(people=data.people,machines=data.machines,incoming=data.incoming,
                     outgoing=data.outgoing,amount=data.amount,actual_day=day)
        fee = "费用待核" if data.amount is None else f'实计 {data.amount} {o["cost"]["currency"]}'
        label = (f'{day} 实到 {data.people} 人 {data.machines} 台，调入、调出日产分别为 '
                 f'{data.incoming:g}、{data.outgoing:g} {t["proposal"]["unit"]}，{fee}，效果另核')
        conn.execute("UPDATE recovery_links SET executed_at=?,execution=? WHERE case_id=?", (at,data.evidence.strip(),cid))
    elif action == "unreturned":
        label = "未归还，核查调出段影响"
    elif action == "returned":
        actual = next(e["actual_day"] for e in t["history"] if e["action"]=="execute")
        day = _day(data.day,actual,str(date.today()))
        extra = dict(actual_day=day)
        label = f'{day} 已归还' + ("，晚于拟归还日" if day > o["return_on"] else "")
    elif action == "review":
        events = {e["action"] for e in t["history"]}
        final = "absent" in events or ("returned" in events and memory._rows(conn,user["project_id"],cid))
        label = "经理复评 · " + t["status"].split("。经理需")[0]
        label += "。核实办结，实际收益另核" if final else "。继续跟踪归还及效果"
        if final:
            finish(conn,user,link["item_id"],at)
    else:
        raise ValueError("不支持的动作")
    event(conn,user,row,data,label,**extra)


def check_feedback(conn,user,row,link,data):
    summary = loads(one(conn,"SELECT summary_json FROM recovery_trials WHERE case_id=?", (row["id"],))["summary_json"])
    t = view(conn,user,row,summary,link)
    if data.kind not in {"reject","effective","ineffective"} or data.kind not in t["actions"]:
        raise ValueError("该方案当前不允许此反馈，请核对原责任人、执行及复评状态")
    if data.day < row["created_at"][:10]:
        raise ValueError("不能早于提交日期")
    if data.kind in memory.OUTCOME and data.code.strip() != t["proposal"]["focus_code"]:
        raise ValueError("请针对调入作业核实，并核对调出段影响")


def period(conn,cid,summary,start,end):
    """仅给周报、例会提供核对所需的结构化事实，排除人名、凭证和问答原文。"""
    if "transfer" not in summary:
        return "", []
    t = summary["transfer"]
    p = t["proposal"]
    o = p["option"]
    label = (f'{p["milestone_code"]} 试算 {t["reference"]} · {o["source_code"]} 调至 {p["focus_code"]}，'
             f'拟 {o["people"]}人{o["machines"]}台{o["days"]}个工作日，{o["start"]} 至 {o["end"]}，'
             f'拟 {o["return_on"]} 归还，调出段预计延后 {o["donor_loss"]:g} 天，'
             f'试算 {o["cost"]["subtotal"]} / 预算 {o["cost"]["limit"]} {o["cost"]["currency"]}')
    facts = [e for e in history(conn,cid) if e["day"] <= end]
    # 跨期复评仍能看见当时的实到和支出，不把前期执行计作新事件。
    prior = next((e for e in facts if e["action"]=="execute" and e["day"] < start),None)
    if prior:
        label += " · 前期登记 " + prior["label"]
    events = [dict(day=e["day"],kind=e["action"],label=e["label"].removeprefix(e["day"]+" "),revision=e["revision"])
              for e in facts if start <= e["day"] and e["action"] in
              ("execute","unreturned","returned","absent","review")]
    return label + " · ", events
