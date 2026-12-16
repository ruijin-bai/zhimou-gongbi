"""项目经理问工笔保节点。保存追问参数与候选快照，每次从当前项目重读依据并试算。"""
import re
from datetime import date, timedelta

from ..db import all_, dumps, loads, one
from . import brief, logs, node_field, node_inputs, node_scenario, node_transfer, p6, p6ext, plan_insight, plan_trace
from .node_field import title

_INTENT = re.compile(r"保住|保得住|保不保|保得了|保节点|怎么保(?!养|管|修|存)|如何保(?!养|管|修|存)|能保|能不能保|守住|"
                     r"保[证障].{0,12}(节点|里程碑)|(?:里程碑|节点|护坡|边坡防护).{0,40}(?:抓什么|盯什么|抓哪|赶工|复算|晚到|按期|按时完成|如期|保\b)")
_FOLLOW = re.compile(r"(?:那|这个节点|该节点|再|呢|改成|改为|换成|如果|假如|若|设备|机械|晚到|晚|迟到|推迟|延后|延迟|"
                     r"天|到场|进场|工期|本段|压缩|缩短|分别|只|试试|能保住吗|还能保住吗|赶工|怎么保|按|最新|情况|实绩|"
                     r"进度|资源|重新|算|复算|试算|怎么样|和|或|与|及|对比|多少|人机|现场|开工条件|到位|了吗|如何|"
                     r"前段|上段|完成|做|累计|收工|今天|了|米|m|假设|怎么赶|(?:按时|准时|如期|正常)到?|[0-9%％，。、！？,?.\s])+")
_DATE = re.compile(r"(?<![+\d])(?:(20\d\d)[年./-])?(\d{1,2})[月./-](\d{1,2})[日号]?(?!\d|\s*[%％天米m])")
_AMOUNT = re.compile(r"(?:完成|做|累计)(?:了)?\s*(-?\d+(?:\.\d+)?)\s*(?:米|m)(?![³²\d/])", re.I)
_LOT = re.compile(r"(?:LOT|LPR)[\s_-]*(\d+)(?!\d)", re.I)


def _response(text, **data):
    return dict(answer=text, facts_count=0, plan=dict(need=["progress", "plan"], date_from=None, date_to=None),
                topics=["progress"], node_question=True, **data)


def _candidates(conn, imp, today):
    rows = all_(conn, """SELECT a.*, EXISTS(SELECT 1 FROM relations r WHERE r.import_id=a.import_id
                        AND r.succ_code=a.code) linked FROM activities a WHERE import_id=? AND is_milestone=1""",
                (imp["id"],))
    for a in rows:
        a["date"] = plan_trace._node(a)["date"]
    return sorted(rows, key=lambda a: (plan_insight.completed(a), not a["linked"], a["task_type"] != "TT_FinMile",
                                       not a["date"] or a["date"] < str(today), a["date"] or "9999", a["code"]))


def suggestion(conn, user, today):
    if user["role"] not in ("manager", "eng_sup"):
        return
    imp = p6.current_import(conn, user["project_id"])
    for m in _candidates(conn, imp, today) if imp else []:
        if m["linked"] and m["date"] and m["date"] >= str(today) and not plan_insight.completed(m):
            return f'{title(m)}节点怎么保住？', f'计划 {m["date"]}，核对交接、资源和赶工效果'


def _previous(conn, user, previous, mode, key, agent):
    return one(conn, """SELECT n.* FROM ask_node_context n JOIN ask_context c USING(history_id)
              JOIN ask_history h ON h.id=n.history_id WHERE h.id=? AND h.project_id=? AND h.user_id=?
              AND h.mode=? AND h.agent=? AND c.base=? AND h.deleted_at IS NULL""",
               (previous, user["project_id"], user["id"], mode, key, agent or ""))


def _date_change(label, before, after):
    if not (p6._d(before) and p6._d(after)):
        delta = "日期缺失，不能算差值"
    else:
        days = (date.fromisoformat(after) - date.fromisoformat(before)).days
        delta = f"推迟 {days} 天" if days > 0 else f"提前 {-days} 天" if days else "不变（0 天）"
    return f"{label} {before or '待核'} → {after or '待核'}，{delta}。"


def _revision(conn, pid, iid, target, old, question):
    """沿用两期对比的项目与作业身份检查。日期差本身不说明现场原因。"""
    diff = plan_insight.compare(conn, pid)
    if (diff.get("current") or {}).get("id") != iid:
        return _response("P6 已换版，请按当前计划重新指定节点。")
    if diff.get("none"):
        return _response(diff["reason"], comparison_batch=iid)
    code = target["code"]
    row = next((m for m in diff["milestones"] if m["code"] == code), None)
    pair = f'P6 #{diff["previous"]["id"]} → #{iid}'
    if not row:
        reason = ("同码作业身份变化" if any(x["code"] == code for x in diff["identity_changes"])
                  else "上一版无同一节点")
        return _response(f"{pair} · {code} {reason}，不可直接比较。请核对两期原单。", comparison_batch=iid)
    kind = "同日修订" if diff["same_date"] else "数据日期倒序，按导入顺序核对" if diff["date_reversed"] else "按导入顺序"
    lines = [f'{title(target)} · {pair}（{kind}）',
             _date_change("P6 目标", row["target_before"], row["target_after"]),
             _date_change("最早日期", row["early_before"], row["early_after"])]
    if row["basis"]:
        lines.append(row["basis"] + "。")
    lines.append("请核对紧前关系、进度与约束。仅凭日期差不能判定现场原因。")
    result = _response("\n".join(lines), comparison_batch=iid)
    result["facts_count"] = 2
    if old:
        # 延续原问题的试算参数，但本次没有重算，不能凭新回答编号发起借调。
        params = loads(old["params_json"], {})
        params.pop("offers", None)
        result["_node_context"] = (iid, code, old["focus_code"], old["slip_days"], dumps(params))
        result["_topic"] = f'{title(target)}节点\n追问：{question}'
    return result


def try_ask(conn, user, q, agent, previous, mode, key):
    if (user["role"] not in ("manager", "eng_sup") or agent not in (None, "", "analyst", "progress")
            or not brief.ask_scope_ok(q)):
        return
    q = node_inputs.normalize(q)
    old = _previous(conn, user, previous, mode, key, agent) if previous else None
    fresh = node_inputs.reset(q)
    cancel = bool(node_transfer.CANCEL.search(q))
    discussion = bool(re.search(r"施工顺序|改顺序|等.{0,8}借|下次例会|谁去核实", q))
    moving = bool(node_transfer.INTENT.search(q) or old and (
        node_transfer.COST.search(q) or node_transfer.CHANGE.search(q) or node_transfer.PATCH.search(q)))
    revision = bool((old or re.search(r"节点|里程碑|[a-z]\d+", q, re.I)) and
                    re.search(r"上一[版批期]|上版|两[版期]|前后两批|同日修订|最早日期|(?:节点|里程碑).{0,6}(?:为什么|为何).{0,4}(?:变|改)|(?:节点|里程碑).{0,8}(?:改|变).{0,5}原因", q))
    intent = bool(revision or _INTENT.search(q) or re.search(r"拖期|会推迟|还能按期|工期要|先处理|按期完成|怎么安排资源|怎么保|节点风险|优先保|先保|先抓|更紧急", q))
    timing = bool(node_inputs.ARRIVAL.search(q))
    subject = _LOT.sub("", node_transfer.subject(q))
    explicit_short = old and (re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]*[0-9][?呢]*", q.strip()) or
                               re.fullmatch(r"[一-龥]{2,24}(?:呢|[?])+", q.strip()))
    if not (intent or moving or timing or old and (node_inputs.switched(subject) or discussion or cancel or fresh or explicit_short or _FOLLOW.fullmatch(q)
            or node_transfer.SHORT.fullmatch(q) or re.search(r"再算|重新算|改问|换个问题|改成保|改为|换到|换成|改看|改保|改查|那边|节点呢|还是", q))):
        return
    if not old and not (moving or intent or discussion or re.search(r"里程碑|节点|[a-z]\d+|设备|机具|机械", q, re.I)
                        or timing and len(q) > 6):
        return
    pid = user["project_id"]
    imp = p6.current_import(conn, pid)
    if not imp:
        if not (intent or moving or discussion):
            return
        return _response("本项目尚未接入 P6 计划，无法核实交接关系和节点日期。")
    if old and old["import_id"] != imp["id"]:
        return _response("P6 已换版，请按当前计划重新指定节点。")
    requested = set(_LOT.findall(q))
    if requested:
        proj = one(conn, "SELECT name,code FROM projects WHERE id=?", (pid,))
        lots = set(_LOT.findall(imp["proj_name"] or "") or _LOT.findall(f'{proj["code"]} {proj["name"]}'))
        if len(requested) != 1 or lots != requested:
            return _response("提问中的标段与当前计划无法唯一对应，请核对项目和 P6 批次。")
    today = date.today()
    rows = _candidates(conn, imp, today)
    # 单价、日产和工期比例中的小数不作为日期筛选。
    dates = _DATE.findall(re.sub(r"\d+\.\d+\s*(?=元|人民币|美元|奈拉|CNY|USD|NGN|米|m|方|吨|天|%)", "", subject, flags=re.I))
    selected, named = node_inputs.targets(rows, subject, dates, old, node_inputs.switched(subject))
    if explicit_short and not named and len(selected) == 1 and selected[0]["code"] == old["milestone_code"] and not (
            moving or intent or timing or fresh or cancel or discussion or
            node_inputs.switched(subject) or _FOLLOW.fullmatch(q) or node_transfer.SHORT.fullmatch(q)):
        return
    if not old and not selected and not (revision or discussion or re.search(r"节点|里程碑|资源调配|借调|怎么保|从哪.{0,15}[调借]",q)):
        return
    if len(selected) != 1 or not named and (not old or selected[0]["code"] != old["milestone_code"]):
        choices = [dict(subject=f'{title(m)} · {m["date"] or "待核日期"}', ref=m["code"],
                        milestone_code=m["code"]) for m in (selected or rows)[:5]]
        text = "请指定一个本批次的里程碑，明确目标前不沿用旧条件。" if rows else "本批次未识别到里程碑。"
        if choices:
            text += "候选为" + "、".join(f'{v["ref"]} {v["subject"]}' for v in choices) + "。"
        if revision:
            for choice in choices:
                choice["continuation"] = "这个节点与上一版相比，目标和最早日期各变了几天？"
        elif discussion:
            text += "先核设备到场、交面与可调余量。未选定节点前，不能判断等待或借调的影响，也不能改施工顺序。"
            for choice in choices:
                # 编号由按钮单独提供，避免接口的作业简称替换造成同名循环。
                if not named and len(q)<240:
                    choice["continuation"] = q
        return _response(text, choices=choices, transfer_question=moving)
    target = selected[0]
    switched = bool(old and target["code"] != old["milestone_code"])
    if switched or fresh:
        old = None
    if revision:
        return _revision(conn, pid, imp["id"], target, old, q)
    if plan_insight.completed(target):
        return _response(f'{title(target)}在 P6 中已完成，请核对实际交接日期，无需再压缩工期。')
    if not p6._d(target["date"]) or not p6._d(imp["data_date"]) or imp["data_date"] > str(today):
        return _response("计划日期缺失或数据日期无效，请核对 P6 版本后再算。")
    prior = loads(old["params_json"], {}) if old else {}
    expired = bool(prior and (prior.get("day") != str(today) or "最新" in q or "arrival" not in prior))
    if expired:
        prior = {"transfer":{} if prior.get("transfer") is not None else None}
    arrival_query = q
    if old and prior.get("transfer") is None and re.fullmatch(r"(?:那|只|如果|改成|改为|换成|调整为)*\d+天[呢?。]*", q.strip()):
        if (prior.get("arrival") or {}).get("kind") in ("early", "late"):
            direction = "提前" if prior["arrival"]["kind"] == "early" else "晚到"
            arrival_query = "设备" + direction + re.search(r"\d+天", q)[0]
        else:
            arrival_query = "设备到场日期未知"
    arrival = node_inputs.arrival(arrival_query, prior.get("arrival"))
    cuts = [int(s) for s in re.findall(r"(\d+)\s*%", q)]
    if len(cuts) > 2 or any(not 0 < n < 100 for n in cuts) or re.search(r"[-.]\d+\s*%",q):
        return _response("请给出一至两个工期缩短比例（1% 至 99% 的整数）。")
    transfer = prior.get("transfer")
    if cancel:
        transfer = None
    elif moving or transfer is not None and (node_transfer.SHORT.fullmatch(q) or transfer.get("error")):
        side = node_transfer._SIDE.search(q)
        if side and transfer and transfer.get("source"):
            # 本批只有一个对应侧别且编码与原案一致才复用该调出段。
            donors = [a for a in plan_insight._acts(conn, imp["id"]).values() if side[1] in title(a)
                      and not a["is_milestone"]]
            if len(donors) == 1 and donors[0]["code"].casefold() == transfer["source"].casefold():
                q = node_transfer._SIDE.sub("从 "+donors[0]["code"]+" ", q)
        transfer = node_transfer.parameters(q, transfer)
    elif discussion and transfer is None:
        transfer = {}
    amounts = _AMOUNT.findall(q)
    if len(amounts) > 1 or not amounts and re.search(r"(?:累计|做了).{0,5}\d+\s*(?:米|m|%|％)", q):
        return _response("请只给出前段今天收工时的假设累计米数。")
    assumed = float(amounts[0]) if amounts else prior.get("assumed")
    if assumed is not None and not 0 <= assumed <= 1e12:
        return _response("请核对前段累计米数。")
    slip = max(0, arrival.get("offset") or 0)
    cuts = sorted(set(cuts)) if cuts else prior.get("cuts", [10, 20])
    messages = []
    if switched:
        messages.append("已切换目标，原到场、借调和报价条件已清空。")
    elif fresh or expired:
        messages.append("已重置原试算条件，按当前计划重新核对。")
    if cancel:
        messages.append("已取消借调和对应费用假设。")

    trace = plan_trace.trace(conn, user, imp["id"], target["code"])
    if not trace["rows"] or trace["cycle"]:
        return _response(trace["reason"] or "节点前置关系存在循环，请先核对逻辑。")
    states = logs.progress_state(conn, pid, imp, before=str(today + timedelta(days=1)), current_batch=True)
    acts = plan_insight._acts(conn, imp["id"])
    def pending(a):
        st = states.get(a["code"], {})
        return not (a["milestone"] or a["done"] or a["act_start"] or acts[a["code"]].get("phys_pct")
                    or st.get("pct") or any(g["qty"] > 0 for g in st.get("quantities", [])))
    possible = [r for r in trace["rows"] if pending(r) and r["start"] and r["start"] >= str(today)]
    if old:
        possible = [r for r in possible if r["code"] == old["focus_code"]]
    if not possible:
        return _response("原交接段已开工、已过计划开工日或无可用后续段。请按最新实绩核对剩余工期，未沿用晚到假设。" if old else
                         "该节点没有可明确定位的待开工段，请先核对在施作业的进度和剩余工期。")
    focus = min(possible, key=lambda r: (r["start"], not r["critical"], r["code"]))
    result = _compose(conn, imp, today, trace, focus, acts, states, slip, cuts, assumed, transfer,
                      arrival, discussion, messages)
    if old:
        result["_topic"] = f'{title(target)}节点\n追问：{q}'
    return result


def _compose(conn, imp, today, trace, focus, acts, states, slip, cuts, assumed, transfer,
             arrival, discussion, messages):
    target, code, iid = trace["target"], focus["code"], imp["id"]
    ext = p6ext.ext_map(conn, iid)
    rows = {a["code"]: a for a in trace["rows"]}
    inputs = all_(conn, """SELECT pred_code,kind,lag_d FROM relations WHERE import_id=? AND succ_code=?
                      ORDER BY pred_code""", (iid, code))
    handoffs = [acts[r["pred_code"]] for r in inputs if r["kind"] == "FS" and r["pred_code"] in acts]
    handoffs.sort(key=lambda a: a["early_finish"] or "", reverse=True)
    prev = handoffs[0] if handoffs else None
    parts = ([prev] if prev else []) + [acts[code]]
    resources = node_field.resources(conn, imp, today, {a["code"] for a in parts})
    evidence = []
    for a in parts:
        c = a["code"]
        evidence.append(dict(code=c, name=title(a), progress=node_field.progress(a, states.get(c, {}), ext.get(c, {}), imp["data_date"]),
                             resource=resources.get(c, "近 14 天未核实本段独立人机投入")))
    gates, urgent = node_field.conditions(conn, imp, today, acts, acts[code], states)
    path = [title(focus)]
    hop = code
    while hop != target["code"]:
        edge = rows[hop]["edge"]
        hop = edge["succ_code"]
        path.append(f' —{edge["kind"]} {edge["lag_d"] or 0:+g}天→ {title(acts[hop])}')
    direct = [title(acts[c]) for c, r in rows.items() if r["edge"]["succ_code"] == target["code"]]
    prior = prev if len(handoffs) == 1 and not any(r["lag_d"] for r in inputs if r["kind"] == "FS") else None
    calc = node_scenario.compare(conn, imp, today, trace, focus, ext, states, slip, cuts, prior, assumed,
                                 transfer=transfer, acts=acts, urgent=urgent, arrival=arrival)
    if assumed is not None and not calc.get("handover"):
        return _response(calc["note"])
    milestone = acts[target["code"]]
    start = milestone["task_type"] == "TT_Mile"
    goal = milestone["target_start" if start else "target_finish"]
    early = milestone["early_start" if start else "early_finish"]
    heading = f'{title(target)} · P6 目标 {goal or "待核"}'
    gap = (date.fromisoformat(target["date"]) - date.fromisoformat(goal)).days if goal else None
    if goal != target["date"] or early != target["date"]:
        heading += f' · 最早日期 {early or "待核"}（试算偏差按 {target["date"]}）'
        if gap is None:
            messages.insert(0, "目标日期缺失，试算只能对照当前节点日期，不能判断原目标是否按期。")
        elif gap:
            messages.insert(0, f"试算基准比 P6 目标{'晚' if gap > 0 else '早'} {abs(gap)} 天，赶工建议按试算基准判断。")
    # 手机下滚至单段建议时标题可能已离屏，明确所保日期，避免把满足试算日误读成达标。
    if gap != 0 and calc.get("delayed") and arrival["kind"] != "pending":
        offset = round(calc["delayed"]["delta"] + gap, 4) if goal else None
        if offset is not None and offset > 0:
            calc["action"] = (f"不赶工预计比 P6 目标 {goal} 晚 {offset:g} 天。"
                              "先核对紧前线路与交面，再按原目标复核赶工幅度。")
        else:
            calc["action"] = f'只按试算日 {target["date"]} 判断。' + calc["action"]
    lead = f'先核实{title(prev)} 能否交面，' if prev else "先核实开工条件，"
    lead += f'再确认{title(focus)} 能否在 {focus["start"]} 开工。'
    if calc.get("handover"):
        lead += calc["handover"]["note"]
    if urgent:
        lead = "优先处理" + "、".join(urgent[:2]) + "。" + lead
    basis = f'{imp["proj_name"]} · P6 数据日期 {imp["data_date"]} · 现场核对截至 {today}'
    if (today - date.fromisoformat(imp["data_date"])).days > 14:
        basis += "。计划数据已超过 14 天，当前能否兑现仍需现场确认。"
    links = "节点直接紧前为" + "、".join(direct) + "。本次沿最近待开工段试算，其他线路须同步核实。"
    if len(handoffs) > 1:
        links += "本段另需交面 " + "、".join(title(a) for a in handoffs[1:]) + "。"
    if discussion and calc.get("delayed"):
        r = calc["delayed"]
        delta = r["delta"]
        status = f"仍晚 {delta:g} 天" if delta > 0 else "按期"
        if arrival["kind"] == "pending":
            messages.append("等待影响待核。设备到场日期未明确，先查交面及可用资源。")
        else:
            messages.append(f"等待 · 不借调预计节点 {r['finish']}，{status}，全线 {r['project']}。")
        tr = calc.get("transfer")
        if tr and tr["options"]:
            opt = tr["options"][0]
            messages.append(f"借调 · 节点 {opt['finish']}，全线 {opt['project']}，调出段推迟 {opt['donor_loss']:g} 天。{opt['status']}。")
        elif tr:
            messages.append("借调 · 暂无可直接采用的组合，先核对共同工作日、两段日产和费用。")
        messages.extend([
            "改施工顺序 · 先查下列紧前关系、可独立交面的区段和验收条件。未取得调整后的逻辑及批准依据，不计算改序收益。",
            "今天由工程主管核对交面、设备进场凭据和可并行作业，调入调出两队报余量、试段日产及转场费用，安全质量岗位核对隔离与验收。",
            "下次例会核对执行记录、实际日产、两端交接日与费用，再按同一目标重排。节点守住、其他节点未新增推迟且费用满足已核预算后，再判断有效。签收不能证明执行。"])
    block = dict(notes=messages, heading=heading, lead=lead, basis=basis, evidence=evidence, gates=gates,
                 target_gap=gap, trial_date=target["date"], p6_target=goal,
                 path="".join(path), links=links, calc=calc, import_id=iid, milestone_code=target["code"], focus_code=code)
    lines = [heading, *messages, lead, basis, *(f'{e["name"]} · {e["progress"]} · {e["resource"]}' for e in evidence),
             f"开工条件 · {gates}"]
    if "delayed" in calc:
        lines.extend([f'{calc["arrival_text"]}按约束复算本段 {calc["delayed"]["start"]} 开工。', calc["action"]])
        comparisons = [("原条件", calc["base"])]
        if arrival["kind"] != "pending":
            comparisons.append(("不赶工", calc["delayed"]))
            comparisons.extend((f'缩短 {o["cut"]}%', o) for o in calc["options"])
        for label, r in comparisons:
            offset = round(r["delta"] + gap, 4) if gap else None
            detail = f" · 较 P6 目标{offset:+g}天" if offset is not None else ""
            lines.append(f'{label} · 节点 {r["finish"]}{detail} · 需 {r["demand"]} · 全线 {r["project"]}')
    lines.extend([calc["note"], links, block["path"]])
    if calc.get("transfer"):
        options = calc["transfer"]["options"]
        if options and transfer is not None and transfer.get("rates"):
            transfer["source"] = options[0]["source_code"]
        lines.insert(1+len(messages), node_transfer.describe(calc["transfer"]))
    result = _response("\n".join(lines), node=block)
    result["facts_count"] = len(rows) + 1
    result["_node_context"] = (iid, target["code"], code, slip,
                               dumps(dict(cuts=cuts, assumed=assumed, day=str(today), transfer=transfer,
                                          arrival=arrival, offers=_offers(block))))
    return result


def _offers(block):
    """保存当轮显示的每个候选，供原提问人按原号核对。失败的试算也保留限制。"""
    calc = block["calc"]
    tr = calc.get("transfer") or {}
    return [dict(import_id=block["import_id"], milestone_code=block["milestone_code"],
                 focus_code=block["focus_code"], heading=block["heading"], gates=block["gates"],
                 evidence=block["evidence"], arrival=calc["arrival"], handover=calc["handover"],
                 unit=tr["unit"], baseline=calc["delayed"], inputs=tr["inputs"], option=row)
            for row in tr.get("options", [])]


def read_offer(conn, user, history_id, ordinal):
    """服务内只读入口。按当前登录项目、账号和岗位取原案并重算，不创建事项或写问答。"""
    if (user["role"] not in ("manager", "eng_sup") or type(history_id) is not int or history_id < 1
            or type(ordinal) is not int or ordinal < 1):
        return None
    row = one(conn, """SELECT h.mode,h.agent,c.base,n.import_id,n.params_json
                     FROM ask_history h JOIN ask_answer_basis b ON b.history_id=h.id
                     JOIN ask_context c ON c.history_id=h.id JOIN ask_node_context n ON n.history_id=h.id
                     WHERE h.id=? AND h.project_id=? AND h.user_id=? AND b.role=? AND h.deleted_at IS NULL""",
              (history_id,user["project_id"],user["id"],user["role"]))
    if not row:
        return None
    params = loads(row["params_json"], {})
    offers = params.get("offers", [])
    if ordinal > len(offers):
        return None
    original = offers[ordinal-1]
    imp = p6.current_import(conn, user["project_id"])
    current = False
    if imp and imp["id"] == row["import_id"] and params["day"] == str(date.today()):
        answer = try_ask(conn, user, "再算", row["base"], history_id, row["mode"], row["agent"])
        now = _offers(answer["node"]) if answer and answer.get("node") else []
        current = len(now) >= ordinal and now[ordinal-1] == original
    return dict(reference=f"{history_id}/{ordinal}", current=current, proposal=original)
