"""按同一 P6 作业组织进度、安全和质量协同研判。模型只读，跟踪状态只认业务源。"""
from __future__ import annotations

import hashlib
import re
from datetime import date

from .. import roles as R
from ..ai import joint_review as ai
from ..db import all_, dumps, loads, now_iso, one
from . import brief, cmd, findings, p6, qa, recovery_review, review_tools

INTENT = re.compile(r"协同研判|联合研判|联合排查|多专业会诊|风险会诊|跨专业研判|拆解(?:处置|整改)?任务|今天(?:最)?(?:该|要)?先处理什么|处置优先级|多智能体(?:协作|分析|研判)")
FOLLOW = re.compile(r"谁负责|谁处理|派给谁|责任人|期限|怎么样了|进展如何|剩下|还剩|还有[哪几]|未闭环|已闭环|哪些完成|完成了几|有.*变化|复核了吗|跟踪进展|执行结果|哪.*节点|能否赶工|为什么不能赶工|先做什么|下一步|先处理哪")
REF = re.compile(r"(?<![A-Z0-9])([FW]\d{1,9})(?![A-Z0-9])", re.I)
MAX_ITEMS = 18
ACTIVE = {"open", "rejected", "rectifying", "confirmed"}
ALERT_STATUS = {"open": "待核实", "confirmed": "已确认，待跟踪", "closed": "已关闭", "false_alarm": "已判误报"}
LEVEL = {"red": "红色", "orange": "橙色", "yellow": "黄色", **findings.LEVEL_NAME}


def requested(text):
    if INTENT.search(text) or review_tools.requested(text):
        return True
    # 普通跨专业查数依旧走问答，出现明确的决策、排序或协调请求才拆分任务。
    domains = (r"安全|隐患|防护", r"质量|验收|质控", r"进度|滞后|工期|赶工|预警")
    return (sum(bool(re.search(p, text)) for p in domains) >= 2
            and bool(re.search(r"先做|先处理|先解决|怎么安排|怎么办|如何处理|怎么处理|怎么协调|优先|能否赶工|能不能赶工|处置顺序", text)))


def allowed(user):
    return user["role"] in cmd.COMMANDERS and all(qa.can_ask(user, k) for k in ai.LABEL)


def _check(user):
    if not allowed(user):
        raise PermissionError("协同处置仅对项目经理、工程主管和安全主管开放")


def _digest(data):
    return hashlib.sha256(dumps(data).encode("utf-8")).hexdigest()[:24]


def _priority(t):
    return (not t["active"], t["level"] not in ("high", "red"), not t["overdue"],
            {"safety": 0, "quality": 1, "progress": 2}[t["agent"]], t["due"] or "9999", t["ref"])


def _next(t):
    if not t["active"]:
        return "留存结论"
    if t["agent"] == "progress":
        return "请工程主管核实预警" if t["status"] == "open" else "跟踪偏差及节点变化"
    if t["status"] == "rectifying":
        return "核查整改证据，等待人工复核"
    if t["kind"] == "qc_reminder":
        return "核对开工前质控清单"
    if not t["owner"]:
        return "明确整改责任人和期限"
    if t["status"] == "rejected":
        return "退回后补充整改证据"
    if not t["due"]:
        return "补充整改期限"
    return "催办逾期整改" if t["overdue"] else "跟踪整改回报"


def _collect(conn, user, keep=()):
    """只关联台账已有的作业编码。未关联作业的隐患独立列出，不能按相似标题合并。"""
    _check(user)
    pid, today = user["project_id"], date.today().isoformat()
    imp = p6.current_import(conn, pid)
    keep_f = [int(k[1:]) for k in keep if k.startswith("F")]
    keep_w = [int(k[1:]) for k in keep if k.startswith("W")]
    tasks = {}
    rows = all_(conn, """SELECT f.*, u.name owner, a.name act_name FROM findings f
             LEFT JOIN users u ON u.id=f.assignee_id AND u.project_id=f.project_id
             LEFT JOIN gate_plan_basis b ON b.project_id=f.project_id AND b.kind='findings' AND b.ref_id=f.id
             LEFT JOIN activities a ON a.import_id=? AND a.code=f.activity_code
                   AND (b.import_id=a.import_id OR (b.import_id IS NULL AND
                       (SELECT COUNT(*) FROM p6_imports WHERE project_id=f.project_id)=1))
             WHERE f.project_id=? AND f.agent IN ('safety','quality') AND f.confirmed_at IS NOT NULL
             AND f.status!='dismissed' AND (f.status IN ('open','rectifying','rejected')
             OR f.id IN (SELECT value FROM json_each(?)))""", (imp["id"] if imp else None, pid, dumps(keep_f)))
    for row in rows:
        if user["role"] in R.PM_SCOPE and not brief.scope_ok(row["title"] + " " + (row["act_name"] or "")):
            continue
        ref, status = "F" + str(row["id"]), row["status"]
        due = row["due_date"]
        code = row["activity_code"] if row["act_name"] else None
        state = findings.status_label(row)
        if status == "open" and row["kind"] == "qc_reminder":
            state = "待完成质控检查"
        elif status == "open":
            state = "已派，待整改" if row["assignee_id"] else "待派单"
        tasks[ref] = dict(ref=ref, agent=row["agent"], kind=row["kind"], key="act:" + code if code else ref,
                          subject=row["act_name"] or row["title"], title=row["title"], level=row["level"],
                          status=status, state=state, due=due, owner=row["owner"], nodes=[],
                          overdue=bool(status in ("open", "rejected") and due and due < today),
                          origin=row["created_at"], revision=cmd.finding_revision(row))
    if imp:
        alerts = all_(conn, """SELECT w.* FROM alerts w JOIN activities a ON a.import_id=w.import_id AND a.code=w.activity_code
                WHERE w.project_id=? AND w.import_id=? AND w.rule!='stale'
                AND (w.status IN ('open','confirmed') OR w.id IN (SELECT value FROM json_each(?)))""",
                (pid, imp["id"], dumps(keep_w)))
        for row in alerts:
            if user["role"] in R.PM_SCOPE and not brief.scope_ok(row["title"] + " " + (row["activity_name"] or "")):
                continue
            ref = "W" + str(row["id"])
            detail = loads(row["detail_json"], {}) or {}
            nodes = [m["name"] for m in detail.get("milestones") or [] if m.get("name")]
            basis = [f"判定日 {row['as_of']}"]
            if detail.get("planned_pct") is not None:
                basis.append(f"计划 {detail['planned_pct']}%")
            if detail.get("actual_pct") is not None and detail.get("actual_source") in ("日报确认", "P6数据日期"):
                basis.append(f"{detail['actual_source']} {detail['actual_pct']}%" + (f"（{detail['pct_date']}）" if detail.get("pct_date") else ""))
            if detail.get("float_left_d") is not None:
                basis.append(f"剩余浮时 {detail['float_left_d']} 天")
            tasks[ref] = dict(ref=ref, agent="progress", kind=row["rule"], basis=" · ".join(basis),
                              key="act:" + row["activity_code"], subject=row["activity_name"],
                              title=row["title"], level=row["level"], status=row["status"], state=ALERT_STATUS[row["status"]],
                              due=None, owner=None, nodes=nodes[:3], overdue=False, origin=row["first_detected"],
                              revision=_digest([row[k] for k in ("import_id", "status", "as_of", "detail_json", "level", "title")]))
    nudged = {r["target"]: r for r in all_(conn, """SELECT a.target,MAX(a.id) AS last_id, MAX(a.created_at) AS last_at
            FROM audit a JOIN users u ON u.id=a.user_id WHERE u.project_id=? AND a.action='finding.nudge'
            GROUP BY a.target""", (pid,))}
    for t in tasks.values():
        t["active"] = t["status"] in ACTIVE
        last = nudged.get("finding:" + t["ref"][1:]) if t["ref"].startswith("F") else None
        t["nudged_at"] = last["last_at"] if last else None
        t["plan_batch"] = imp["id"] if t["key"].startswith("act:") else None
        t["review_version"] = _digest([t["revision"], last["last_id"] if last else None, t["key"], t["overdue"]])
        t["next"] = _next(t)
        t["level_name"] = LEVEL.get(t["level"], t["level"])
        t["action"] = None
        if cmd.is_commander(user) and t["agent"] != "progress" and t["status"] in ("open", "rejected"):
            t["action"] = ("nudge" if t["owner"] else "assign")
    return tasks


def _groups(tasks):
    groups = {}
    for t in sorted(tasks.values(), key=_priority):
        if t["active"]:
            groups.setdefault(t["key"], []).append(t)
    return groups


def _headline(items):
    first = items[0]
    areas = list(dict.fromkeys(ai.LABEL[t["agent"]] for t in items))
    return dict(subject=first["subject"], ref=first["ref"], count=len(items), areas=areas,
                urgent=sum(t["overdue"] or t["level"] in ("red", "high") for t in items),
                reason="、".join(areas) + f"共 {len(items)} 项待处理，建议先{first['next']}")


def _ranked(groups):
    def weight(items):
        h = _headline(items)
        return (-bool(h["urgent"]), -len(h["areas"]), -h["urgent"], _priority(items[0]))
    return sorted(groups.values(), key=weight)


def _select(question, groups):
    # 明确编号优先。指定不存在的对象或多作业重名时，不代选其他作业。
    refs = {s.upper() for s in REF.findall(question)}
    codes = {s.upper() for s in re.findall(r"(?<![a-zA-Z0-9])([A-Za-z][A-Za-z0-9_-]*\d+)(?![a-zA-Z0-9])", question)} - refs - {"P6"}
    parts = set(qa.PART.findall(question))
    if not (refs or codes or parts):
        rest = INTENT.sub("", review_tools.DEEP.sub("", question))
        if re.fullmatch(r"(?:请|帮我|项目|全场|全项目|今天|当前|一下|现在|的|风险|重点|事项|任务|[，。？！\s,?])*", rest):
            if review_tools.requested(question) and not INTENT.search(question):
                return list(groups.values())
            return _ranked(groups)[:1]
        named = [items for items in groups.values() if items[0]["subject"] in question]
        # 无法定位用户所指作业时，请其点选，不把全项目最高风险当作该工点事实。
        return named
    selected = []
    for key, items in groups.items():
        if refs and not refs.issubset({t["ref"] for t in items}):
            continue
        if codes and codes != {key.removeprefix("act:").upper()}:
            continue
        if parts and not parts.issubset(set(qa.PART.findall(items[0]["subject"]))):
            continue
        selected.append(items)
    exact = [items for items in selected if items[0]["subject"] in question]
    return exact or selected


def _decision(rows, missing, extra):
    live = [t for t in rows if t["active"]]
    if not live:
        return "原记录已变更，需重新核实，不能据此判定闭环。" if missing or extra else "本轮跟踪事项均已处理，未据此认定作业具备放行条件。"
    areas = {t["agent"] for t in live}
    if "progress" in areas and areas.intersection({"safety", "quality"}):
        return "先核查未闭环的" + "、".join(ai.LABEL[k] for k in ("safety", "quality") if k in areas) + "事项，同时核实进度偏差。条件核清前不建议直接赶工。"
    return f"优先{live[0]['next']} [{live[0]['ref']}]。"


def _view(items, specialists, missing=(), extra=0):
    active = [t for t in items if t["active"]]
    areas = {t["agent"] for t in items}
    checks = {ref: check for r in specialists for ref, check in r["checks"].items()}
    for t in items:
        t["check"] = checks.get(t["ref"], "") if t["active"] and not t.get("changed") else ""
    sources = [t["ref"] for t in items if t["active"] and t["agent"] != "progress"]
    for t in items:
        t["cross_checks"] = sources if t["agent"] == "progress" and t["active"] else []
    return dict(tasks=items, specialists=[{k: v for k, v in r.items() if k != "checks"} for r in specialists],
                pending=len(active), finished=len(items)-len(active), missing=list(missing), extra=extra,
                gaps=[ai.LABEL[k] for k in ai.LABEL if k not in areas], decision=_decision(items, missing, extra),
                complete=not (active or missing or extra), checked_at=now_iso())


def sample(items, limit):
    """每个命中的专业至少带回首要事项，避免一种风险挤掉其他专业。"""
    first = {}
    for item in items:
        first.setdefault(item["agent"], item)
    return sorted([*first.values(), *(t for t in items if t not in first.values())][:limit], key=_priority)


def run(conn, user, question, style="", *, target=None, prior_id=None):
    groups = _groups(_collect(conn, user))
    matched = ([groups[target]] if target in groups else []) if target else _select(question, groups)
    deep = review_tools.requested(question)
    proposing = recovery_review.requested(question)
    investigation = None
    if prior_id:
        old = current(conn, user, prior_id)
        prior = (old.get("investigation") or {}).get("proposal") or {}
        if (not proposing or len(matched) != 1 or prior.get("status") not in ("verify", "disputed")
                or not prior.get("rounds") or (prior.get("negotiation") or {}).get("options")):
            raise ValueError("原会审已失效、未完成或已比较过备选，请重新拟案")
        row = one(conn, """SELECT j.snapshot_json,h.question FROM joint_reviews j
                     JOIN ask_history h ON h.id=j.history_id WHERE j.history_id=? AND j.subject_key=?
                     AND h.user_id=? AND h.project_id=? AND h.deleted_at IS NULL""",
                  (prior_id, target, user["id"], user["project_id"]))
        if not row:
            raise ValueError("请重新打开本人有效的会审记录")
        investigation = loads(row["snapshot_json"])["investigation"]
        if investigation.get("source_history_id"):
            raise ValueError("此记录已续议过，请重新拟案")
        investigation["source_history_id"] = prior_id
        investigation["objective"] = investigation.get("objective") or row["question"]
    base = dict(question=question, agent=None, scope="同一作业的当前进度预警、已确认安全和质量事项",
                plan={"need": [], "keywords": [], "activity_codes": [], "date_from": None, "date_to": None},
                refs=[], facts_count=0, topics=[], action_target=None, degraded=False, joint=True)
    if len(matched) != 1:
        candidates = {v[0]["key"]: v for v in matched} if matched else groups
        choices = [_headline(group) for group in _ranked(candidates)[:5]]
        if deep:
            cuts = review_tools.reductions(question)
            for choice in choices:
                choice["query"] = (recovery_review.query(choice["ref"]) if proposing
                                   else review_tools.repeat_query(choice["ref"], cuts))
        message = "该范围对应多个作业，请选择其中一项研判。" if matched else "未定位到对应的在办事项。请核对编号或从项目在办清单另选一项。"
        if not choices:
            message = "当前没有可研判的在办记录。这不能代替现场核查。"
        return {**base, "answer": message, "choices": choices}
    chosen = matched[0]
    items = sample(chosen, MAX_ITEMS)
    if deep and not investigation:
        investigation = review_tools.investigate(conn, user, question, items)
    if proposing:
        investigation.setdefault("objective", question)
        # 规划期间其他作业也可能新增风险。使用取证开始后重查的台账，保存时再验签。
        groups = _groups(_collect(conn, user))
        specialists = recovery_review.deliberate(conn, user, question, items, groups, investigation)
    elif deep:
        specialists = review_tools.advise(user, question, items, investigation)
    else:
        specialists = ai.consult(items, user, question)
    view = _view(items, specialists, extra=len(chosen)-len(items))
    subject = items[0]["subject"]
    view["subject"] = subject
    view["changed"] = 0
    degraded = investigation["degraded"] if deep else any(r["provider"] == "rule" for r in specialists)
    if deep and not view["extra"]:
        view["decision"] = investigation["decision"]
    refs = [t["ref"] for t in items]
    lines = [subject + " · " + view["decision"]]
    if view["extra"]:
        lines.append(f"另有 {view['extra']} 项未展开，不能按本页判定全部处理完成。")
    if view["gaps"]:
        lines.append("、".join(view["gaps"]) + "未检出同作业在办记录，不能据此排除风险。")
    if degraded and not proposing:
        lines.append("部分专业模型未完成，已按规则列明核查重点。")
    if "只说结论" not in style:
        for t in items:
            who = (t["owner"] or "未指定") + " · " + (t["due"] or "期限待定") if t["agent"] != "progress" else t["state"]
            lines.append(f"{ai.LABEL[t['agent']]} · {t['title']} · {who} · {t['next']} [{t['ref']}]")
    snapshot = {"key": items[0]["key"], "subject": subject, "original": items, "specialists": specialists,
                "role": user["role"]}
    if deep:
        snapshot["investigation"] = investigation
        if not view["extra"]:
            lines.extend([investigation["confidence"], *(s["label"] + " · " + s["detail"] for s in investigation["steps"])])
            if proposing:
                lines.extend(recovery_review.lines(investigation)[1:])
    return {**base, "answer": "\n".join(lines), "refs": refs, "topics": [r["agent"] for r in specialists],
            "facts_count": len(items), "review": view, "degraded": degraded, "_snapshot": snapshot}


def _current(data, tasks):
    original = {t["ref"]: t for t in data["original"]}
    items, missing = [], []
    for ref, before in original.items():
        source = tasks.get(ref)
        if (not source or source["origin"] != before["origin"] or source["key"] != data["key"]
                or source["agent"] != before["agent"]
                or before.get("plan_batch") and before["plan_batch"] != source["plan_batch"]):
            missing.append(ref)
            continue
        t = dict(source)
        t["changed"] = any(t[k] != before[k] for k in ("review_version", "state", "owner"))
        if t["changed"]:
            t["previous"] = " · ".join(filter(None, (before["state"], before["owner"], before["due"])))
        items.append(t)
    extra = sum(t["active"] and t["key"] == data["key"] and t["ref"] not in original for t in tasks.values())
    view = _view(sorted(items, key=_priority), data["specialists"], missing, extra)
    return {**view, "subject": data["subject"], "changed": sum(t["changed"] for t in items)}


def record(conn, user, hid, snapshot):
    # 模型运行期间可能已派单或更新计划。写入跟踪起点前再次取证，旧建议不作为当前操作依据。
    conn.execute("INSERT INTO joint_reviews(history_id,subject_key,snapshot_json) VALUES(?,?,?)",
                 (hid, snapshot["key"], dumps(snapshot)))
    return current(conn, user, hid)


def previous(conn, user, previous_id, mode, key, agent):
    if not previous_id or not allowed(user):
        return None
    return one(conn, """SELECT j.history_id,j.subject_key FROM ask_history h
            JOIN ask_context c ON c.history_id=h.id
            LEFT JOIN joint_followups f ON f.history_id=h.id
            JOIN joint_reviews j ON j.history_id=coalesce(f.review_id,h.id)
            JOIN ask_history original ON original.id=j.history_id
            WHERE h.id=? AND h.user_id=? AND h.project_id=? AND h.mode=? AND h.agent=?
            AND c.base=? AND h.deleted_at IS NULL AND original.deleted_at IS NULL""",
            (previous_id, user["id"], user["project_id"], mode, key, agent or ""))


def follow(conn, user, previous_id, mode, key, agent, question):
    """沿同一用户、专业和研判记录重查台账，不把历史回答作为执行凭证。"""
    evidence = re.search(r"收益|依据|可信|冲突|缺口|哪些工具|核查过程|试算结果|复算结果|没提前|没有提前|为什么.*提前|哪个方案|两种方案|哪种方案|哪个更好|哪种更好|瓶颈|卡在哪", question)
    attribution = re.search(r"自主判断|自主决策|自主选择|预设规则|哪些.*规则|模型做了什么|决策来源|谁决定的", question)
    proposal_question = recovery_review.QUESTION.search(question)
    if not (FOLLOW.search(question) or evidence or attribution or proposal_question):
        return None
    link = previous(conn, user, previous_id, mode, key, agent)
    if not link:
        return None
    view = current(conn, user, link["history_id"])
    tasks = view["tasks"]
    deep = view.get("investigation")
    if deep and (evidence or attribution or (proposal_question and (deep.get("proposal") or deep.get("stale")))):
        if deep.get("stale"):
            lines = ["原研判依据已变化，请重新研判后再比较方案。"]
        elif deep.get("proposal"):
            lines = [view["subject"] + " · 赶工会审", *recovery_review.follow(deep, question, bool(attribution))]
        elif attribution:
            lines = [view["subject"] + " · 研判分工", *review_tools.explain(deep, view["specialists"])]
        else:
            focus = {"scenario", "bottleneck"} if re.search("方案|更好|瓶颈|提前|复算|试算|收益|卡在哪", question) else None
            lines = [view["subject"] + " · " + deep["confidence"]]
            lines += [s["label"] + " · " + s["detail"] for s in deep["steps"]
                      if not focus or s["tool"] in focus or s["tool"].startswith("compare")]
            if len(lines) == 1:
                lines.append("上次没有工期试算，请明确剩余工期缩短比例后重新研判。")
        return dict(answer="\n".join(lines), refs=[], facts_count=0 if deep.get("stale") else len(lines)-1,
                    plan=dict(need=[], keywords=[], activity_codes=[], date_from=None, date_to=None),
                    scope="本次研判已复核的工具结果", tracking_id=link["history_id"], action_target=None,
                    degraded=bool(deep.get("degraded") or deep.get("stale")))
    if re.search("哪些完成|已闭环|哪些已处理", question):
        tasks = [t for t in tasks if not t["active"]]
    elif re.search("还剩|剩下|未闭环|还没|还有[哪几]|待处理", question):
        tasks = [t for t in tasks if t["active"]]
    if "节点" in question:
        tasks = [t for t in tasks if t["agent"] == "progress"]
    elif re.search("谁|责任人|期限", question):
        tasks = [t for t in tasks if t["agent"] != "progress"]
    if "安全" in question or "质量" in question:
        tasks = [t for t in tasks if ai.LABEL[t["agent"]] in question]
    lines = [f"{view['subject']} · 跟踪清单中 {view['pending']} 项待处理，{view['finished']} 项已处理。"]
    if view["missing"] or view["extra"]:
        lines.append("有新增事项或原出处发生变更，请重新研判，不能据此判定全部闭环。")
    if re.search("下一步|先做|先处理|赶工", question):
        lines.append(view["decision"])
    if not tasks:
        lines.append("本次清单中没有符合该条件的记录。")
    for t in tasks:
        details = [ai.LABEL[t["agent"]], t["title"], t["state"]]
        if t["agent"] != "progress":
            details.extend([t["owner"] or "责任人未指定", t["due"] or "期限待定"])
        elif t["nodes"]:
            details.append("下游节点 " + "、".join(t["nodes"]) + "，仅表示存在依赖")
        if t["active"]:
            details.append(t["next"])
        lines.append(" · ".join(details) + " [" + t["ref"] + "]")
    return dict(answer="\n".join(lines), refs=[t["ref"] for t in tasks], facts_count=len(tasks),
                plan={"need": [], "keywords": [], "date_from": None, "date_to": None, "activity_codes": []},
                scope="本次协同研判的跟踪清单", tracking_id=link["history_id"], action_target=None, degraded=False)


def current(conn, user, hid):
    from . import review_memory
    _check(user)
    row = one(conn, """SELECT j.snapshot_json,h.mode,h.agent FROM joint_reviews j JOIN ask_history h ON h.id=j.history_id
                 JOIN ask_context c ON c.history_id=h.id
                 WHERE h.project_id=? AND h.user_id=? AND h.id=? AND h.deleted_at IS NULL
                 AND (h.mode='ask' OR EXISTS (SELECT 1 FROM custom_agents a WHERE CAST(a.id AS TEXT)=h.agent
                   AND a.user_id=h.user_id AND a.project_id=h.project_id AND a.deleted_at IS NULL AND a.base=c.base))""",
              (user["project_id"], user["id"], hid))
    if not row:
        raise ValueError("研判记录不存在或已经删除")
    data = loads(row["snapshot_json"])
    if data.get("role", user["role"]) != user["role"]:
        raise PermissionError("岗位已变化，请以当前岗位重新研判")
    view = _current(data, _collect(conn, user, [t["ref"] for t in data["original"]]))
    batch = data["original"][0].get("plan_batch")
    view["watch"] = None
    if batch:
        for watch in review_memory.records(conn, user):
            if watch["history_id"] == hid:
                view["watch"] = {k: watch[k] for k in ("note", "revision", "updated_at")}
                break
            if (watch["subject_key"] == data["key"] and watch["plan_batch"] == batch and
                    watch["mode"] == row["mode"] and watch["agent"] == row["agent"]):
                view["watched_from"] = watch["history_id"]
                break
    view["can_watch"] = bool(data["key"].startswith("act:") and batch and not view.get("watched_from")
                             and not (view["missing"] or view["changed"] or view["extra"]))
    active = next((t["ref"] for t in view["tasks"] if t["active"] and t.get("plan_batch")), None)
    if active:
        view["proposal_query"] = recovery_review.query(active)
    if data.get("investigation"):
        view["investigation"] = review_tools.show(conn, user, data, view)
        if view["investigation"].get("stale"):
            view["can_watch"] = False
    return view


def radar(conn, user):
    """打开工作台或智能体页时只读扫描。不做模型推理、不派单、不发通知。"""
    from . import agent_patrol, review_memory, patrol_inquiry
    _check(user)
    rows = all_(conn, """SELECT j.history_id, j.snapshot_json FROM joint_reviews j JOIN ask_history h ON h.id=j.history_id
          JOIN ask_context c ON c.history_id=h.id
          WHERE h.project_id=? AND h.user_id=? AND h.deleted_at IS NULL
            AND (h.mode='ask' OR EXISTS (SELECT 1 FROM custom_agents a WHERE CAST(a.id AS TEXT)=h.agent
               AND a.user_id=h.user_id AND a.project_id=h.project_id AND a.deleted_at IS NULL AND a.base=c.base))
          ORDER BY h.id DESC LIMIT 30""",
                (user["project_id"], user["id"]))
    recent = {}
    for row in rows:
        data = loads(row["snapshot_json"])
        if data.get("role", user["role"]) != user["role"]:
            continue
        recent.setdefault(data["key"], (row["history_id"], data))
    keep = {t["ref"] for _, data in recent.values() for t in data["original"]}
    patrol = agent_patrol.read(conn, user)
    tasks = _collect(conn, user, keep.union(patrol["marks"]))
    groups = _groups(tasks)
    tracked = []
    for key, (hid, data) in recent.items():
        view = _current(data, tasks)
        tracked.append(dict(history_id=hid, subject=view["subject"], changed=view["changed"], missing=len(view["missing"]),
                            extra=view["extra"], pending=view["pending"], finished=view["finished"], complete=view["complete"]))
    ranked = _ranked(groups)
    hot = [_headline(items) for items in ranked if items[0]["key"] not in recent and
           (len({t["agent"] for t in items}) > 1 or _headline(items)["urgent"])]
    tracked.sort(key=lambda x: (x["complete"], not (x["changed"] or x["extra"] or x["missing"])))
    report = agent_patrol.present(patrol, tasks, groups)
    from datetime import timedelta
    from . import recovery_tracking
    updates = recovery_tracking.changes(conn, user["project_id"], str(date.today()-timedelta(days=6)), str(date.today()))
    return {"recovery_changes": updates, "hot": hot[:3], "tracked": tracked[:5], "checked_at": now_iso(),
            "inquiry": patrol_inquiry.read(conn, user),
            "watches": review_memory.summary(conn, user),
            "patrol": {"status": report["status"], "scanned_at": report["scanned_at"],
                       "hours": report["hours"], "scheduler": report["scheduler"], "next_at": report["next_at"],
                       "summary": agent_patrol.summary(report), "change_count": report["change_count"],
                       "latest": next(iter(report["changes"]), None)}}


def verify_action(conn, user, hid, ref, version, action=None):
    cmd.require_commander(user)
    task = next((t for t in current(conn, user, hid)["tasks"] if t["ref"] == ref), None)
    if not task or not task["action"] or task["review_version"] != version or (action and action != task["action"]):
        raise ValueError("研判事项已变更或不可执行，请刷新后重新核对")
    return task


def preview(conn, user, hid, ref, version):
    """直接使用已核实的编号和动作，避免把明确选择再交给语言模型猜一次。"""
    task = verify_action(conn, user, hid, ref, version)
    text = ("派单 " if task["action"] == "assign" else "催办 ") + ref
    raw = dict(action=task["action"], object=ref, assignee="", due_date="", due_hint="", note="")
    card = cmd.build_card(conn, user, raw, text, date.today())
    if not card["finding"] or card["finding"]["revision"] != task["revision"]:
        raise ValueError("整改单已变更，请刷新后重新核对")
    return {"text": text, "card": {**card, "review_id": hid, "review_version": version}}
