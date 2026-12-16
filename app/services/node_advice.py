"""项目经理问工笔保节点。只保存追问参数，每次从当前项目重读依据并试算。"""
import re
from datetime import date, timedelta

from ..db import all_, dumps, loads, one
from . import brief, logs, node_field, node_scenario, node_transfer, p6, p6ext, plan_insight, plan_trace
from .node_field import title

_INTENT = re.compile(r"保住|保得住|保不保|保得了|保节点|怎么保(?!养|管|修|存)|如何保(?!养|管|修|存)|能保|能不能保|守住|"
                     r"保[证障].{0,12}(节点|里程碑)|(?:里程碑|节点|护坡|边坡防护).{0,40}(?:抓什么|盯什么|抓哪|赶工|复算|晚到|按期|按时完成|如期|保\b)")
_FOLLOW = re.compile(r"(?:那|这个节点|该节点|再|呢|改成|改为|换成|如果|假如|若|设备|机械|晚到|晚|迟到|推迟|延后|延迟|"
                     r"天|到场|进场|工期|本段|压缩|缩短|分别|只|试试|能保住吗|还能保住吗|赶工|怎么保|按|最新|情况|实绩|"
                     r"进度|资源|重新|算|复算|试算|怎么样|和|或|与|及|对比|多少|人机|现场|开工条件|到位|了吗|如何|"
                     r"前段|上段|完成|做|累计|收工|今天|了|米|m|假设|怎么赶|(?:按时|准时|如期|正常)到?|[0-9%％，。、！？,?.\s])+")
_DATE = re.compile(r"(?<![+\d])(?:(20\d\d)[年./-])?(\d{1,2})[月./-](\d{1,2})[日号]?(?!\d|\s*[%％天米m])")
_AMOUNT = re.compile(r"(?:完成|做|累计)(?:了)?\s*(-?\d+(?:\.\d+)?)\s*(?:米|m)(?![³²\d/])", re.I)
_SLIP = re.compile(r"(?:晚到|晚|迟到|推迟|延后|延迟)\s*(\d+)\s*天")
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


def _match(rows, q):
    matched = []
    codes = []
    dates = _DATE.findall(q)
    for m in rows:
        name = title(m)
        aliases = {name, m["name"], name.removesuffix("节点"), name.removesuffix("完成")}
        if "边坡防护" in name or "护坡" in name:
            aliases.update(["边坡防护", "护坡"])
        if re.search(r"(?<![a-z0-9])" + re.escape(m["code"]) + r"(?![a-z0-9])", q, re.I):
            codes.append(m)
        elif any(len(s) >= 2 and s.lower() in q.lower() and not (s == "开工" and "开工条件" in q) for s in aliases):
            matched.append(m)
    matched = codes or matched
    if dates:
        return [m for m in matched or rows if m["date"] and any(
            (not y or y == m["date"][:4]) and f"{int(mo):02}-{int(d):02}" == m["date"][5:] for y, mo, d in dates)]
    if not matched and re.fullmatch(r"(?:工笔|请|帮我|看看|现在|该|怎么|如何|保住|守住|保|最近|下一个|下个|这个|"
                                    r"节点|里程碑|要|抓什么|[ ?？，,。])+", q):
        return rows[:1]
    return matched


def _previous(conn, user, previous, mode, key, agent):
    return one(conn, """SELECT n.* FROM ask_node_context n JOIN ask_context c USING(history_id)
              JOIN ask_history h ON h.id=n.history_id WHERE h.id=? AND h.project_id=? AND h.user_id=?
              AND h.mode=? AND h.agent=? AND c.base=? AND h.deleted_at IS NULL""",
               (previous, user["project_id"], user["id"], mode, key, agent or ""))


def try_ask(conn, user, q, agent, previous, mode, key):
    if (user["role"] not in ("manager", "eng_sup") or agent not in (None, "", "analyst", "progress")
            or not brief.ask_scope_ok(q)):
        return
    moving = bool(node_transfer.INTENT.search(q))
    follow = _FOLLOW.fullmatch(q) or moving or node_transfer.SHORT.fullmatch(q)
    old = _previous(conn, user, previous, mode, key, agent) if previous and follow else None
    if not old and not moving and (not _INTENT.search(q) or not re.search(r"节点|里程碑|护坡|边坡防护|合龙|完工|通车|MIL-?\d+|[A-Z]\d{3,}|[月年]|20\d\d-|slope protection", q, re.I)):
        return
    if not old and moving and not re.search(r"节点|里程碑|护坡|边坡防护|MIL-?\d+|资源调配|从哪.{0,15}[调借]", q, re.I):
        return
    pid = user["project_id"]
    imp = p6.current_import(conn, pid)
    if not imp:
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
    if old and moving and (re.search(r"里程碑|节点|MIL-?\d+|边坡防护|护坡", q, re.I) and
                           not re.search(r"这个节点|该节点|其他节点|其它节点|别的节点|本节点", q)):
        old = None
    selected = [r for r in rows if r["code"] == old["milestone_code"]] if old else _match(rows, q)
    if len(selected) != 1:
        choices = [dict(subject=f'{title(m)} · {m["date"] or "待核日期"}', ref=m["code"],
                        milestone_code=m["code"]) for m in (selected or rows)[:5]]
        return _response("请指定一个本批次的里程碑，可按名称、编号或计划日期提问。" if rows else "本批次未识别到里程碑。",
                         choices=choices, transfer_question=moving)
    target = selected[0]
    if plan_insight.completed(target):
        return _response(f'{title(target)}在 P6 中已完成，请核对实际交接日期，无需再压缩工期。')
    if not p6._d(target["date"]) or not p6._d(imp["data_date"]) or imp["data_date"] > str(today):
        return _response("计划日期缺失或数据日期无效，请核对 P6 版本后再算。")
    prior = loads(old["params_json"], {}) if old else {}
    days = _SLIP.findall(q)
    if re.search(r"(?:设备|机械)(?:按时|准时|如期|正常)(?:到|进场)", q):
        days.append("0")
    cuts = [int(s) for s in re.findall(r"(\d+)\s*[%％]", q)]
    if (len(days) > 1 or days and int(days[0]) > 365 or len(cuts) > 2 or any(not 0 < n < 100 for n in cuts)
            or re.search(r"(?:[-.]\d+|\d+\.\d+)\s*[%％天]", q)
            or not days and re.search(r"晚到|迟到|推迟|延后|延迟|晚.{1,4}天", q)
            or not moving and not cuts and re.search(r"压缩|缩短|改成|改为|换成", q) and not days
            and not (prior.get("transfer") is not None and "天" in q)):
        return _response("请给一个设备晚到天数（0 至 365 的整数），或一至两个工期缩短比例（1% 至 99% 的整数）。")
    transfer = prior.get("transfer")
    if transfer is not None and (prior.get("day") != str(today) or "最新" in q):
        transfer = {}
    if moving or transfer is not None and node_transfer.SHORT.fullmatch(q) and not days:
        transfer = node_transfer.parameters(q, transfer)
    amounts = _AMOUNT.findall(q)
    if len(amounts) > 1 or not amounts and re.search(r"(?:完成|累计|做了).{0,5}\d+\s*(?:米|m|%|％)", q):
        return _response("请只给出前段今天收工时的假设累计米数。")
    assumed = float(amounts[0]) if amounts else prior.get("assumed") if prior.get("day") == str(today) and "最新" not in q else None
    if assumed is not None and not 0 <= assumed <= 1e12:
        return _response("请核对前段累计米数。")
    slip = int(days[0]) if days else old["slip_days"] if old else 3
    cuts = sorted(set(cuts)) if cuts else prior.get("cuts", [10, 20])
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
    result = _compose(conn, imp, today, trace, focus, acts, states, slip, cuts, assumed, transfer)
    if old:
        result["_topic"] = f'{title(target)}节点\n追问：{q}'
    return result


def _compose(conn, imp, today, trace, focus, acts, states, slip, cuts, assumed, transfer):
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
                                 transfer=transfer, acts=acts, urgent=urgent)
    if assumed is not None and not calc.get("handover"):
        return _response(calc["note"])
    heading = f'{title(target)} · 目标 {target["date"]}'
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
    block = dict(heading=heading, lead=lead, basis=basis, evidence=evidence, gates=gates,
                 path="".join(path), links=links, calc=calc, import_id=iid, milestone_code=target["code"], focus_code=code)
    lines = [heading, lead, basis, *(f'{e["name"]} · {e["progress"]} · {e["resource"]}' for e in evidence),
             f"开工条件 · {gates}"]
    if "delayed" in calc:
        arrival = f"较计划晚到 {slip} 天" if slip else "按时到场"
        lines.extend([f'假设设备{arrival}，{calc["ready"]} 到位。按约束复算本段 {calc["delayed"]["start"]} 开工。', calc["action"]])
        for label, r in [("原条件", calc["base"]), ("不赶工", calc["delayed"]),
                         *((f'缩短 {o["cut"]}%', o) for o in calc["options"])]:
            lines.append(f'{label} · 节点 {r["finish"]} · 需 {r["demand"]} · 全线 {r["project"]}')
    lines.extend([calc["note"], links, block["path"]])
    if calc.get("transfer"):
        lines.insert(1, node_transfer.describe(calc["transfer"]))
    result = _response("\n".join(lines), node=block)
    result["facts_count"] = len(rows) + 1
    result["_node_context"] = (iid, target["code"], code, slip,
                               dumps(dict(cuts=cuts, assumed=assumed, day=str(today), transfer=transfer)))
    return result
