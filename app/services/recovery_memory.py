"""赶工复盘。明确提交的措施与人工反馈归属项目，个人问答和备注不参与跨用户检索。"""
from collections import defaultdict
from datetime import date
import hashlib
import re

from ..db import all_, audit, dumps, insert, loads, now_iso, one, tx
from . import brief, p6

KINDS = {"reject": "经理否决方案", "effective": "现场核实有效", "ineffective": "现场核实未达预期",
         "missing": "资源未落实", "available": "资源已到位"}
REASONS = {"resource": "资源不足", "progress": "工期收益不足", "node": "节点不满足",
           "safety": "安全条件不足", "quality": "质量条件不足", "organization": "施工组织不适用"}
PLANS = {"transfer": "节点借调", "draft": "初稿", "revision": "修订稿", "A": "备选 A", "B": "备选 B"}
RESOURCE = {"missing", "available"}
OUTCOME = {"effective", "ineffective"}
LIMIT = 12
QUERY = re.compile(r"(?:请|帮我|查看|看看|查一下|回顾)*(?:项目赶工经验|赶工经验|项目复盘|赶工复盘|"
                   r"(?:项目)?经理否决过?哪些(?:赶工)?方案|哪些(?:赶工)?方案被(?:项目)?经理否决过?|"
                   r"哪些(?:赶工)?措施(?:实际|确实)?有效|哪些资源(?:经常|反复|总是)?(?:未落实|没落实|无法落实|没到位|不到位))"
                   r"(?:有哪些)?[？?。]*")
FOLLOW = re.compile(r"借鉴|吸取|用到.*经验|参考.*经验|历史经验|项目经验|上次否决|复盘依据|资源.*反复")


def conditions_version(conn, pid, *, include_day=True):
    """不转发原文，仅在现场依据改变后要求重新核对。"""
    from . import gate_evidence
    values = [date.today().isoformat()] if include_day else []
    # 文件恢复或损坏不会改动单据行。只复核现行计划的原件，不让旧快照替代本次检查。
    records = all_(conn, """SELECT r.* FROM conceal_records r JOIN p6_imports p
        ON p.project_id=r.project_id AND p.is_current=1 LEFT JOIN gate_plan_basis b
        ON b.project_id=r.project_id AND b.ref_id=r.id AND b.kind='conceal_records'
        WHERE r.project_id=? AND (b.import_id=p.id OR (b.import_id IS NULL AND
        (SELECT COUNT(*) FROM p6_imports WHERE project_id=r.project_id)=1)) ORDER BY r.id""", (pid,))
    for row in records:
        gate_evidence.inspect(conn, row)
    values.append([gate_evidence.inspection_basis(r) for r in records])
    for sql in (
        "SELECT * FROM gate_current_items WHERE project_id=? ORDER BY id",
        "SELECT * FROM gate_plan_basis WHERE project_id=? ORDER BY kind,ref_id",
        "SELECT id,activity_code,status,confirmed_at,level,title,handling_version FROM findings WHERE project_id=? AND confirmed_at IS NOT NULL ORDER BY id",
        "SELECT batch_id,scopes_json FROM gate_batch_assignment WHERE project_id=? ORDER BY batch_id",
        """SELECT DISTINCT company,wbs_scope FROM users WHERE project_id=? AND role='tech'
           AND active=1 AND trim(wbs_scope)!='' ORDER BY company,wbs_scope""",
        "SELECT id,import_id,activity_code,cond_key,state FROM gate_reviews WHERE project_id=? ORDER BY id",
        """SELECT s.* FROM material_batch_scope s JOIN material_batches b ON b.id=s.batch_id
           WHERE b.project_id=? ORDER BY b.id""",
        "SELECT id,retest_status,qty,report_no,batch_no,category,name,spec,supplier,reported_at FROM material_batches WHERE project_id=? ORDER BY id",
        "SELECT id,status,batch_id,part,updated_at,sha_json,confirmed_json,unit_company,unit_role,import_id FROM tickets WHERE project_id=? AND doc_kind='material_receipt' ORDER BY id",
        "SELECT id FROM retest_history WHERE project_id=? ORDER BY id",
        """SELECT l.id,l.status,l.submitted_at,l.log_date,l.version,b.import_id FROM logs l
           LEFT JOIN log_plan_basis b ON b.log_id=l.id WHERE l.project_id=? AND l.status IN ('approved','submitted') ORDER BY l.id""",
    ):
        values.append(all_(conn, sql, (pid,)))
    return hashlib.sha256(dumps(values).encode()).hexdigest()


def holds(conn, pid, measures):
    """只使用现行批次已登记的限制。未知项仍待人工核对，不视为具备条件。"""
    from . import gate
    acts = p6.current_activities(conn, pid)
    ctx = gate.Ctx(conn, pid, acts, date.today())
    codes = {m["activity_code"] for m in measures}
    chosen = [a for a in acts if a["code"] in codes]
    cats = gate.classify_all(conn, pid, chosen, allow_ai=False)
    result = []
    for a in chosen:
        code = a["code"]
        for r in gate.conditions(ctx, a, cats[code]["category"]):
            if r["effective"] == "unknown" and r.get("field_check") and r["auto_state"] == "ok" and not r["conflict"]:
                result.append(f"{code} {gate.gap_name(r['label'])}原单依据待核")
            elif r["effective"] == "blocked" or r["conflict"] or r.get("locked"):
                result.append(f"{code} {gate.gap_name(r['label'])}受阻或依据冲突")
        if code in ctx.open_issues:
            result.append(code + " 仍有在办安全或质量事项")
    return result


def _access(user, write=False):
    from .joint_review import _check
    _check(user)
    if write and user["role"] not in ("manager", "eng_sup"):
        raise PermissionError("复盘由项目经理或工程主管登记")


def _safe(text):
    return (brief.scope_ok(text) and brief.ask_scope_ok(text)
            and not re.search(r"日报|日志|填报率|周确认|https?://|[<>\r\n]", text, re.I))


def _case(conn, user, cid, revision):
    row = one(conn, "SELECT * FROM recovery_cases WHERE id=? AND project_id=? AND archived_at IS NULL",
              (cid, user["project_id"]))
    if not row or revision != row["revision"]:
        raise ValueError("复盘不存在或已变化，请刷新后再操作")
    if row["batch"] != (p6.current_import(conn, user["project_id"]) or {}).get("id"):
        raise ValueError("原计划已换版，复盘仅供查阅")
    return row


def _rows(conn, pid, cid=None):
    return all_(conn, """SELECT e.*,c.batch,c.measures_json,c.fingerprint FROM recovery_experience e
        JOIN recovery_cases c ON c.id=e.case_id WHERE c.project_id=? AND c.archived_at IS NULL
        AND e.revoked_at IS NULL AND (? IS NULL OR c.id=?) ORDER BY e.day DESC,e.id DESC""", (pid, cid, cid))


def share(conn, user, hid, plan):
    """从仍有效的本人会审中提取白名单字段，永不接受客户端自报的措施、收益和角色。"""
    from .joint_review import current
    _access(user, True)
    with tx(conn):
        trace = current(conn, user, hid).get("investigation") or {}
        proposal = trace.get("proposal") or {}
        if proposal.get("status") not in ("verify", "disputed") or plan not in PLANS:
            raise ValueError("请从仍有效且完成会审的记录选择方案")
        rounds = proposal["rounds"]
        options = (proposal.get("negotiation") or {}).get("options", {})
        sources = {**options, "draft": rounds[0]}
        if len(rounds) == 2:
            sources["revision"] = rounds[1]
        if plan not in sources:
            raise ValueError("原会审未提供所选方案")
        measures = [{k: m[k] for k in ("activity_code", "name", "cut", "action", "needs", "risk")}
                    for m in sources[plan]["trial"]["measures"]]
        if not measures or not _safe(dumps(measures)):
            raise ValueError("措施内容不适合在项目管理岗位间共享")
        source = sources[plan]
        trial = source["trial"]
        blocks = list(source.get("blocks", trial.get("feedback_checks", [])))
        if any((op.get("data") or {}).get("stance") != "verify" for op in source["reviews"].values()):
            blocks.append("专业意见尚有异议")
        summary = dict(project=trial["project"], targets=trial["targets"], blocks=blocks,
                       pick=(proposal.get("negotiation") or {}).get("pick"), provider=proposal["draft"]["provider"])
        basis = conditions_version(conn, user["project_id"])
        feedback = version(conn, user["project_id"])
        fingerprint = hashlib.sha256(dumps([sorted(measures, key=lambda x: x["activity_code"]), summary, basis, feedback]).encode()).hexdigest()
        pid, batch = user["project_id"], trace["batch"]
        old = one(conn, """SELECT id FROM recovery_cases WHERE project_id=? AND batch=? AND fingerprint=?
                  AND archived_at IS NULL""", (pid, batch, fingerprint))
        if old:
            return {"id": old["id"], "duplicate": True}
        cid = insert(conn, "recovery_cases", dict(project_id=pid, batch=batch, source_hid=hid, plan=plan,
                     measures_json=dumps(measures), fingerprint=fingerprint, created_by=user["id"], created_at=now_iso()))
        insert(conn, "recovery_trials", dict(case_id=cid, basis=basis, feedback=feedback, summary_json=dumps(summary)))
        audit(conn, user["id"], "recovery.share", f"case:{cid}", plan)
    return {"id": cid, "duplicate": False}


def list_cases(conn, user, before=0):
    _access(user)
    pid = user["project_id"]
    batch = (p6.current_import(conn, pid) or {}).get("id")
    cases = all_(conn, """SELECT id,project_id,batch,plan,measures_json,created_at,created_by,revision FROM recovery_cases
                 WHERE project_id=? AND archived_at IS NULL AND (?=0 OR id<?) ORDER BY id DESC LIMIT 21""",
                 (pid, before, before))
    from . import recovery_tracking, recovery_offer
    items = []
    stable = conditions_version(conn,pid,include_day=False) if any(c["plan"]=="transfer" for c in cases) else None
    proof = recovery_offer.plan_proof(conn,batch) if batch and any(
        c["plan"]=="transfer" and c["batch"]==batch for c in cases) else None
    tasks = recovery_tracking._tasks(conn, pid) if user["role"] == "manager" else []
    basis, feedback = (conditions_version(conn,pid), version(conn,pid)) if cases else ("", "")
    current_measures = [m for row in cases[:20] if batch == row["batch"] for m in loads(row["measures_json"])]
    restrictions = holds(conn,pid,current_measures) if current_measures else []
    for row in cases[:20]:
        old = batch != row["batch"]
        action = recovery_tracking.view(conn, row, user, tasks, old)
        snap = one(conn, "SELECT basis,feedback FROM recovery_trials WHERE case_id=?", (row["id"],))
        codes = {m["activity_code"] for m in loads(row["measures_json"])}
        action["current_holds"] = [] if old else [s for s in restrictions if any(s.startswith(code+" ") for code in codes)]
        action["changed"] = bool(snap and not old and (snap["basis"] != basis or snap["feedback"] != feedback))
        action["cancelled"] = bool(one(conn, "SELECT 1 FROM recovery_events WHERE case_id=? AND action='cancel'", (row["id"],)))
        if row["plan"] == "transfer":
            action["transfer"] = recovery_offer.view(conn,user,row,action["trial"],action["tracking"],old=old,
                                                    holds=action["current_holds"],condition=stable,proof=proof)
            action["trial"] = {k:v for k,v in action["trial"].items() if k not in {"transfer","proof"}}
            action["changed"] = False
            if "link" not in action["transfer"]["actions"]:
                action["choices"] = []
        if action["changed"] or action["current_holds"] or action["cancelled"]:
            action["choices"] = []
        events = [dict(id=e["id"], kind=e["kind"], day=e["day"], code=e["code"], resource=e["resource"],
                       evidence=e["evidence"], reason=REASONS.get(e["reason"], ""), role=e["actor_role"],
                       can_revoke=not old and not (action.get("transfer") or {}).get("closed") and (user["role"] == "manager" or (user["role"] == "eng_sup" and user["id"] == e["actor"])))
                  for e in _rows(conn, pid, row["id"])]
        items.append(dict(id=row["id"], revision=row["revision"], label=PLANS[row["plan"]], batch=row["batch"],
                          previous=old, readonly=old, created_at=row["created_at"],
                          measures=loads(row["measures_json"]), entries=events,
                          **action, can_archive=not old and not action["pending"] and not action["cancelled"] and not action["tracking"] and not events and (user["role"] == "manager" or (
                              user["role"] == "eng_sup" and user["id"] == row["created_by"]))))
    return {"items": items, "today": str(date.today()), "more": len(cases) > 20, "reasons": REASONS, "kinds": KINDS}


def record(conn, user, cid, data):
    _access(user, True)
    kind, code, reason = data.kind, data.code.strip(), data.reason
    resource, evidence = data.resource.strip(), data.evidence.strip()
    if kind == "reject" and user["role"] != "manager":
        raise PermissionError("只有项目经理可以登记否决")
    if kind not in KINDS or not 4 <= len(evidence) <= 180 or not _safe(evidence):
        raise ValueError("请选择反馈类型，填写项目可见的核实依据或原因，不含个人信息和范围外内容")
    try:
        day = date.fromisoformat(data.day)
    except ValueError:
        raise ValueError("请填写核实日期") from None
    if day.isoformat() != data.day or day > date.today():
        raise ValueError("核实日期格式有误或晚于今天")
    with tx(conn):
        row = _case(conn, user, cid, data.revision)
        measures = {m["activity_code"]: m for m in loads(row["measures_json"])}
        active = _rows(conn, user["project_id"], cid)
        from . import recovery_offer, recovery_tracking, recovery_meeting
        link = recovery_tracking._read(conn,cid)
        if row["plan"] == "transfer":
            recovery_offer.check_feedback(conn,user,row,link,data)
        elif not link and recovery_meeting.bound(conn,cid):
            raise ValueError("请先核对已确认的例会行动项")
        if link:
            if kind == "reject":
                raise ValueError("该方案已选定跟踪，请核对原行动项")
            if data.day < link["linked_at"][:10]:
                raise ValueError("核实日期不得早于选定跟踪日期")
            if kind in OUTCOME and (not link["executed_at"] or data.day < link["executed_at"][:10]):
                raise ValueError("请先登记执行依据，效果核实不得早于执行")
        if kind == "reject":
            if code or resource or reason not in REASONS:
                raise ValueError("否决针对整套方案，请选择否决原因")
            if any(e["kind"] == "reject" or e["kind"] in OUTCOME for e in active):
                raise ValueError("该方案已有否决或实施效果记录，请先核对")
        else:
            if reason or code not in measures:
                raise ValueError("请指定原方案内的作业")
            if kind in OUTCOME:
                if resource or any(e["kind"] == "reject" for e in active):
                    raise ValueError("不能为被否决的方案登记实施效果")
                if any(e["kind"] in OUTCOME and e["code"] == code and e["day"] == data.day for e in active):
                    raise ValueError("同一措施在该日已有核实结果，请核对原记录")
            if kind in RESOURCE:
                if not re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9-]{2,24}", resource) or not _safe(resource):
                    raise ValueError("请填写原措施中的具体资源名称")
                m = measures[code]
                if resource not in m["needs"] and resource not in m["action"]:
                    raise ValueError("资源名称须来自该措施的资源假设或施工安排")
                for e in _rows(conn, user["project_id"]):
                    if (e["batch"] == row["batch"] and e["kind"] in RESOURCE and e["day"] == data.day and e["resource"] == resource
                            and e["code"] == code and any(x["activity_code"] == code and x["name"] == m["name"]
                                                        for x in loads(e["measures_json"]))):
                        raise ValueError("同一作业、资源、日期已有核实记录，请核对原记录")
        eid = insert(conn, "recovery_experience", dict(case_id=cid, actor=user["id"], actor_role=user["role"],
                     kind=kind, day=data.day, code=code, reason=reason, resource=resource,
                     evidence=evidence, created_at=now_iso()))
        conn.execute("UPDATE recovery_cases SET revision=revision+1 WHERE id=?", (cid,))
        audit(conn, user["id"], "recovery.feedback", f"experience:{eid}", f"case:{cid}/{kind}")
    return {"id": eid, "revision": data.revision + 1}


def revoke(conn, user, cid, eid, revision):
    _access(user, True)
    with tx(conn):
        row = _case(conn, user, cid, revision)
        if row["plan"] == "transfer" and one(conn, """SELECT 1 FROM recovery_links l JOIN meeting_items i
              ON l.item_id=i.id WHERE l.case_id=? AND i.status='done'""",(cid,)):
            raise ValueError("核实事项已办结，原反馈只读")
        entry = one(conn, "SELECT actor FROM recovery_experience WHERE case_id=? AND id=? AND revoked_at IS NULL", (cid, eid))
        if not entry:
            raise ValueError("该条反馈不存在或已撤回")
        if user["role"] != "manager" and entry["actor"] != user["id"]:
            raise PermissionError("仅本人或项目经理可撤回")
        conn.execute("UPDATE recovery_experience SET revoked_at=? WHERE id=?", (now_iso(), eid))
        conn.execute("UPDATE recovery_cases SET revision=revision+1 WHERE id=?", (cid,))
        audit(conn, user["id"], "recovery.revoke", f"experience:{eid}", f"case:{cid}")
    return {"ok": True, "revision": revision + 1}


def archive(conn, user, cid, revision):
    _access(user, True)
    with tx(conn):
        row = _case(conn, user, cid, revision)
        if row["created_by"] != user["id"] and user["role"] != "manager":
            raise PermissionError("仅提交人或项目经理可撤下")
        if one(conn, "SELECT 1 FROM recovery_meeting_items r JOIN meeting_items i ON r.item_id=i.id WHERE r.case_id=?",(cid,)):
            raise ValueError("已有例会原件，请保留复盘备查")
        if one(conn, "SELECT 1 FROM recovery_links WHERE case_id=?", (cid,)):
            raise ValueError("已有跟踪记录，不能撤下")
        if _rows(conn, user["project_id"], cid):
            raise ValueError("请先核对并撤回已有反馈")
        conn.execute("UPDATE recovery_cases SET archived_at=? WHERE id=?", (now_iso(), cid))
        audit(conn, user["id"], "recovery.archive", f"case:{cid}")
    return {"ok": True}


def version(conn, pid):
    """新增和撤回都会更新版本。仅分享方案不改变已用于判断的事实。"""
    row = one(conn, """SELECT MAX(e.id) last,COUNT(e.revoked_at) revoked FROM recovery_experience e
             JOIN recovery_cases c ON c.id=e.case_id WHERE c.project_id=?""", (pid,))
    return f"{row['last']}.{row['revoked']}" if row["last"] else ""


def recall(conn, pid, batch, names):
    """同一项目，作业编码和名称同时匹配。整案否决绝不拆成单项否决。"""
    results, previous = [], set()
    missing_days = defaultdict(set)
    for e in _rows(conn, pid):
        measures = [m for m in loads(e["measures_json"]) if not e["code"] or m["activity_code"] == e["code"]]
        if not measures or any(names.get(m["activity_code"]) != m["name"] for m in measures):
            continue
        kind = e["kind"]
        family = (("resource", e["code"], e["resource"], e["batch"]) if kind in RESOURCE
                  else ("result", e["case_id"], e["code"]))
        if kind == "missing":
            missing_days[family].add(e["day"])
        if family in previous:
            continue
        previous.add(family)
        results.append(dict(_batch=e["batch"], ref=f"E{e['id']}", case=e["case_id"], day=e["day"], kind=kind, label=KINDS[kind],
                            actor="项目经理" if e["actor_role"] == "manager" else "工程主管",
                            same_batch=batch == e["batch"], reason=REASONS.get(e["reason"], ""),
                            resource=e["resource"], measures=measures))
    for item in results:
        if item["kind"] in RESOURCE:
            days = missing_days["resource", item["measures"][0]["activity_code"], item["resource"], item.pop("_batch")]
            item["missing_days"] = len(days)
            item["last_missing"] = max(days, default=None)
        item.pop("_batch", None)
    return results


def sample(records):
    """优先保留各类最新记录，再按核实日期补齐。"""
    latest = {}
    for entry in records:
        latest.setdefault(entry["kind"], entry)
    return [*latest.values(), *(e for e in records if e is not latest[e["kind"]])][:LIMIT]


def describe(e):
    who = f"{e['ref']} · 复盘 #{e['case']} · {e['day']} · {e['actor']}"
    if e["kind"] == "reject":
        text = "否决整案（" + e["reason"] + "）"
    elif e["kind"] in RESOURCE:
        text = e["resource"] + ("最近未落实" if e["kind"] == "missing" else "最近已到位")
        if e["missing_days"]:
            text += f"，曾有 {e['missing_days']} 个日期未落实"
    else:
        text = e["label"]
    scope = "、".join(f"{m['name']}拟缩短 {m['cut']}%" for m in e["measures"])
    return f"{who} · {text} · 原方案{scope}" + ("（跨版，仅供参考）" if not e["same_batch"] else "")


def context(entries):
    """只给模型结构化反馈和关联措施，排除账号、个人问答、备注和证明材料原文。"""
    return [{"编号": e["ref"], "核实日期": e["day"], "类型": e["label"], "来源岗位": e["actor"],
             "同版": e["same_batch"], "整案否决原因": e["reason"], "资源": e["resource"],
             "未落实日期数": e.get("missing_days"), "上次未落实": e.get("last_missing"),
             "原措施": [{k: m[k] for k in ("activity_code", "name", "cut", "action", "needs")} for m in e["measures"]]}
            for e in entries]


def compare_draft(entry, measures):
    """对照可验证字段，不根据起草人声称的用途推断实际采纳。"""
    rows = {m["activity_code"]: m for m in measures}
    original = entry["measures"]
    if entry["kind"] == "reject":
        cuts = {m["activity_code"]: m["cut"] for m in original}
        if rows.keys() != cuts.keys():
            return "与被否整案的作业组合不同"
        changes = [f"{m['name']} {cuts[k]}% → {m['cut']}%" for k, m in rows.items() if cuts[k] != m["cut"]]
        return "作业组合相同，" + ("、".join(changes) if changes else "缩短比例也相同")
    old = original[0]
    row = rows.get(old["activity_code"])
    if not row:
        return "初稿未列入该作业"
    if entry["kind"] in RESOURCE:
        name = entry["resource"]
        return ("初稿仍提到" if any(name in row[k] for k in ("needs", "action")) else "初稿未明确提到") + name
    return f"同一作业，原拟缩短 {old['cut']}%，本次拟缩短 {row['cut']}%。实施条件需另核"


def cautions(entries, measures):
    """同版同组合、或仍依赖上次未落实资源，仅提示复核；效果记录不折算成天数。"""
    selected = {m["activity_code"]: m for m in measures}
    cuts = {k: m["cut"] for k, m in selected.items()}
    result = []
    for e in entries:
        if not e["same_batch"]:
            continue
        m = e["measures"][0]
        row = selected.get(m["activity_code"])
        if e["kind"] == "reject" and cuts == {r["activity_code"]: r["cut"] for r in e["measures"]}:
            result.append(e["ref"] + " 与经理否决过的整案作业及比例一致，需复核调整依据")
        elif e["kind"] == "missing" and row and any(e["resource"] in row[k] for k in ("needs", "action")):
            result.append(f"{e['ref']} {m['name']}仍需{e['resource']}，上次未落实，需重新确认")
        elif e["kind"] == "ineffective" and row and m["action"] == row["action"] and row["cut"] == m["cut"]:
            result.append(f"{e['ref']} {m['name']}同措施及比例未达预期，需复核条件变化")
    return result


def answer(conn, user, question):
    _access(user)
    pid = user["project_id"]
    imp = p6.current_import(conn, pid)
    names = {a["code"]: a["name"] for a in p6.current_activities(conn, pid)} if imp else {}
    entries = recall(conn, pid, (imp or {}).get("id"), names)
    kind = "reject" if "否决" in question else "effective" if "有效" in question else None
    minimum = 2 if re.search(r"经常|反复|总是", question) else 1
    match = [e for e in entries if (not kind or kind == e["kind"]) and
             ("资源" not in question or e["kind"] in RESOURCE and e["missing_days"] >= minimum)]
    lines = [f"当前作业匹配 {len(match)} 组人工反馈。"]
    if "资源" in question:
        lines.append(f"同一作业、相同资源名称至少 {minimum} 个核实日期未落实，列出最近状态。")
    for entry in sample(match):
        lines.append(describe(entry))
        if entry["kind"] in OUTCOME:
            lines.append("原措施 · " + entry["measures"][0]["action"])
    if len(match) > LIMIT:
        lines.append(f"仅列 {LIMIT} 组，可到项目复盘查看原记录。")
    lines.append("仅供复核，不据此认定本次条件已具备或折算工期。")
    return dict(answer="\n".join(lines), refs=[], facts_count=len(match), action_target=None,
                plan=dict(need=[], keywords=[], activity_codes=[], date_from=None, date_to=None),
                scope="本项目已登记的赶工复盘", topics=["progress"], provider="rule", degraded=False)
