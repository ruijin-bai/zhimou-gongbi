"""只读研判。工具从业务源取证，自主拟案只接收已校验的作业及压缩比例。"""
from __future__ import annotations

from datetime import date, timedelta
from graphlib import CycleError, TopologicalSorter
import hashlib
import logging
import re
import sqlite3

from .. import roles
from ..ai import joint_review as ai
from ..db import all_, dumps, loads, one
from . import brief, conceal, findings, logs, p6, progress, qa, recovery_memory, recovery_review, schedule

log = logging.getLogger("zhimou.review")
DEEP = re.compile(r"深度研判|深入研判|综合决策|交叉(?:验证|核对|核查)|多专业复核|查证后|对比方案|能否赶工|能不能赶工|可以赶工吗|剩余工期.{0,12}(?:缩短|压缩|减少)|(?:压缩|缩短)剩余工期|赶工.{0,8}(?:影响|测算|复算)")
RATIO = re.compile(r"(?:剩余工期(?:分别|如果|若)?(?:缩短|减少|压缩)|(?:缩短|压缩)剩余工期)\s*(\d{1,2})\s*[%％](?:\s*(?:和|或|、|与|及)\s*(\d{1,2})\s*[%％])?")
NAMES = {"baseline": "核对现行 P6", "actual": "核对完成率与预警", "path": "追溯下游节点",
         "forecast": "核对节点预测", "remedy": "核查整改与复核", "inspection": "查隐蔽验收台账", "scenario": "复算剩余工期",
         "bottleneck": "追查工期收益受限原因", "experience": "回查同作业已闭环记录"}
AREAS = {"baseline": "progress", "actual": "progress", "path": "progress", "forecast": "progress",
         "scenario": "progress", "bottleneck": "progress", "inspection": "quality", "remedy": "joint", "experience": "joint"}


def requested(text):
    return bool(DEEP.search(text)) or recovery_review.requested(text)


def reductions(question):
    text = re.sub(r"\s+", "", question)
    matches = list(RATIO.finditer(text))
    if len(matches) != 1 or re.search(r"不要|不做|无需|取消|不想|禁止|不必", text):
        return []
    values = [int(v) for v in matches[0].groups() if v]
    if (any(n <= 0 or n >= 100 for n in values)
            or len(set(values)) != len(values) or len(re.findall("[%％]", text)) != len(values)):
        return []
    return values


def repeat_query(ref, cuts):
    suffix = "，剩余工期缩短" + "和".join(f"{n}%" for n in cuts) if cuts else ""
    return "深度研判 " + ref + suffix


def clarify_scenario(conn, user, previous_id, mode, key, agent, question):
    """省略目标的追问只继承已核对的作业和指标，不继承旧测算结果。"""
    from . import joint_review
    match = re.fullmatch(r"(?:那|再|如果|假如)?(?:改成|换成|改为|换为|缩短|压缩|试试|按)?\s*"
                         r"(\d{1,2}\s*[%％](?:\s*(?:和|或|、|与|及)\s*\d{1,2}\s*[%％])?)"
                         r"(?:来算|复算|再算一次|呢|怎么样|会怎样)?[？?。！!]*", question)
    compare = re.fullmatch(r"(?:那|如果|若)?(?:想|要|希望)?(?:让|使)?(?:整个)?项目(?:整体)?(?:提前|提前完工|工期缩短)"
                           r"[，, ]*(?:还|更)?(?:应|该|应该|可以)?(?:优先)?(?:核查|核实|考虑|压缩|调整|查)"
                           r"(?:哪些|哪个|哪项|哪些其他|哪个其他)作业[？?。，, ]*(?:请)?(?:用试算验证|对比一下|比较一下)?[。？?]*", question)
    if not match and not compare:
        return None
    link = joint_review.previous(conn, user, previous_id, mode, key, agent)
    if not link:
        return None
    old = joint_review.current(conn, user, link["history_id"])
    trace = old.get("investigation")
    if not trace:
        return None
    if trace.get("stale"):
        raise ValueError("原研判依据已变化，请重新指定当前作业和缩短比例")
    if not trace.get("scenarios"):
        return None
    if compare:
        return repeat_query(trace["code"], [s["cut"] for s in trace["scenarios"]]) + "。" + question, link["subject_key"]
    normalized = "剩余工期缩短" + match[1]
    cuts = reductions(normalized)
    if not cuts:
        raise ValueError("请提供一到两个不同的缩短比例，范围为 1% 至 99%")
    return repeat_query(trace["code"], cuts), link["subject_key"]


def _signature(values):
    return hashlib.sha256(dumps(values).encode()).hexdigest()[:24]


def stamp(conn, user, key, used):
    """证据发生变化时整份综合建议失效。核对时不再调模型、重做模拟或写入业务表。"""
    pid = user["project_id"]
    current = p6.current_import(conn, pid)
    code = key.removeprefix("act:") if key.startswith("act:") else None
    values = [date.today().isoformat(), user["role"], current and (current["id"], current["data_date"])]
    if current and code:
        bid = current["id"]
        if "path" in used:
            values.append(all_(conn, """SELECT pred_code,succ_code,kind,lag_d FROM relations
                          WHERE import_id=? ORDER BY rowid""", (bid,)))
        if "proposal" in used:
            values.append(recovery_memory.conditions_version(conn, pid))
            feedback_version = recovery_memory.version(conn, pid)
            if feedback_version:
                values.append(("recovery_feedback", feedback_version))
            values.append(all_(conn, """SELECT id,activity_code,status,confirmed_at,due_date,level,agent,title
                         FROM findings WHERE project_id=? AND confirmed_at IS NOT NULL AND activity_code IS NOT NULL
                         AND status IN ('open','rejected','rectifying') ORDER BY id""", (pid,)))
            values.append(all_(conn, """SELECT id,activity_code,status,as_of,level,title,detail_json
                         FROM alerts WHERE project_id=? AND import_id=? AND status IN ('open','confirmed')
                         ORDER BY id""", (pid, bid)))
        network = "scenario" in used or "proposal" in used
        if network:
            calendars = all_(conn, "SELECT * FROM p6_calendars WHERE import_id=? ORDER BY clndr_id", (bid,))
            if calendars:
                values.extend((calendars, all_(conn, "SELECT code,clndr_id FROM p6_act_ext WHERE import_id=? ORDER BY code", (bid,))))
            values.append(all_(conn, """SELECT code,name,phys_pct,act_start,act_finish,orig_dur_d,remain_dur_d,
                           early_start,early_finish,is_milestone,task_type
                           FROM activities WHERE import_id=? ORDER BY code""", (bid,)))
            values.append(one(conn, "SELECT json_extract(config_json,'$.workdays_per_week') w FROM projects WHERE id=?", (pid,)))
        if "actual" in used or network:
            values.append(all_(conn, """SELECT lp.id,lp.activity_code,lp.log_date,lp.pct,l.status,l.submitted_at,b.import_id FROM log_progress lp
                JOIN logs l ON l.id=lp.log_id AND l.project_id=lp.project_id LEFT JOIN log_plan_basis b ON b.log_id=l.id WHERE lp.project_id=?
                AND lp.voided_at IS NULL AND l.status IN ('submitted','approved') AND lp.log_date>=?
                AND (? OR lp.activity_code=?) ORDER BY lp.id""", (pid, current["data_date"], int(network), code)))
        if "forecast" in used:
            values.append(one(conn, "SELECT id,created_at FROM forecasts WHERE project_id=? ORDER BY id DESC LIMIT 1", (pid,)))
        if "inspection" in used:
            values.append(all_(conn, """SELECT id,status,inspection_date,result_at,created_by,missing_json,part,revision FROM conceal_records
                         WHERE project_id=? AND activity_code=? ORDER BY id""", (pid, code)))
        if "experience" in used:
            values.append(_previous_cases(conn, user, current, code))
        values.append(one(conn, "SELECT name,phys_pct,act_finish,remain_dur_d,total_float_d FROM activities WHERE import_id=? AND code=?", (bid, code)))
    return _signature(values)


def _baseline(ctx):
    a, imp = ctx["act"], ctx["imp"]
    if not a or not imp.get("data_date"):
        return "gap", "未定位到现行计划和数据日期。"
    parts = [f"现行批次 {imp['id']} · 数据日期 {imp['data_date']}"]
    if a.get("total_float_d") is not None:
        parts.append(f"总浮时 {a['total_float_d']:g} 天")
    if a.get("phys_pct") is not None:
        parts.append(f"数据日完成率 {a['phys_pct']:g}%")
    return "ok", " · ".join(parts)


def _actual(ctx):
    a, imp, code = ctx["act"], ctx["imp"], ctx["code"]
    if not a or not imp.get("data_date"):
        return "gap", "缺少现行计划日期，无法核对进度。"
    st = logs.progress_state(ctx["conn"], ctx["pid"], imp, before=(date.today()+timedelta(days=1)).isoformat(), current_batch=True).get(code) or {}
    pct = st.get("pct")
    when = st.get("pct_date")
    ctx["pct"] = pct
    if pct is None or not when:
        return "gap", "没有可比的累计完成率，不将缺项当作零进度。"
    text = f"进度记录 {when} 累计完成 {pct:g}%"
    issues, changes, aligned = [], [], []
    for t in ctx["items"]:
        if t["agent"] != "progress":
            continue
        w = one(ctx["conn"], """SELECT as_of,detail_json FROM alerts
                 WHERE id=? AND project_id=? AND import_id=? AND activity_code=?""",
                (int(t["ref"][1:]), ctx["pid"], imp["id"], code))
        d = loads(w["detail_json"], {}) if w else {}
        if d.get("actual_source") != "日报确认" or d.get("actual_pct") is None:
            continue
        if d.get("pct_date") != when:
            changes.append(f"{t['ref']} 依据日期不同，需重核")
        elif round(pct, 1) != round(float(d["actual_pct"]), 1):
            issues.append(f"{t['ref']} 同日采用 {d['actual_pct']}%，与当前记录不一致")
        else:
            aligned.append(f"{t['ref']} 同日数值一致")
    state = "conflict" if issues else "gap" if changes or not aligned else "ok"
    return state, "。".join([text, *(issues+changes+aligned or ["没有同口径的预警快照可比"])]) + "。"


def _path(ctx):
    imp, conn = ctx["imp"], ctx["conn"]
    if not ctx["act"]:
        return "gap", "作业不在现行计划中。"
    rels = all_(conn, "SELECT pred_code,succ_code FROM relations WHERE import_id=?", (imp["id"],))
    acts = {a["code"]: a for a in p6.current_activities(conn, ctx["pid"])}
    graph = TopologicalSorter()
    for r in rels:
        if r["pred_code"] in acts and r["succ_code"] in acts:
            graph.add(r["succ_code"], r["pred_code"])
    try:
        graph.prepare()
    except CycleError:
        ctx["cycle"] = True
        return "conflict", "现行 P6 逻辑关系存在循环，暂停工期复算。"
    nodes = progress.downstream_milestones(ctx["code"], rels, acts, 5)[:5]
    ctx["nodes"] = nodes
    if not nodes:
        return "gap", "未查到下游里程碑，不能推断对完工无影响。"
    return "ok", "下游依赖有 " + "、".join(n["name"] for n in nodes) + "。依赖关系不代表已延期。"


def _forecast(ctx):
    data = schedule.latest_forecast(ctx["conn"], ctx["pid"])
    if not data or not data.get("as_of") or data["as_of"] != date.today().isoformat():
        return "gap", "未查到现行批次当日预测，暂不判定里程碑延期。"
    names = {n["code"] for n in ctx["nodes"]}
    found = [m for m in data.get("milestones", []) if m["code"] in names and m.get("p50") and m.get("p6_date")]
    if not found:
        return "gap", "当日预测未覆盖这些下游节点。"
    ctx["forecast_id"] = data["forecast_id"]
    parts = [f"{m['name']} 计划 {m['p6_date']}，预测中位日期 {m['p50']}" for m in found]
    if len(found) < len(names):
        parts.append("其余节点缺少可比预测")
    return "gap" if len(found) < len(names) else "ok", "。".join(parts) + "。仅为预测。"


def _remedy(ctx):
    pending = [t for t in ctx["items"] if t["agent"] in ("safety", "quality")]
    if not pending:
        return "gap", "本作业没有关联在办整改单，仍需现场核查。"
    lines, conflict = [], False
    for t in pending:
        row = one(ctx["conn"], """SELECT * FROM findings WHERE project_id=? AND id=? AND agent=?
            AND confirmed_at IS NOT NULL AND status!='dismissed'""", (ctx["pid"], int(t["ref"][1:]), t["agent"]))
        if not row or row["status"] != t["status"] or (ctx["code"] and row["activity_code"] != ctx["code"]):
            conflict = True
            lines.append(t["ref"] + " 已变更，需重新核查")
            continue
        history = findings.rectification_times(ctx["conn"], row)
        detail = t["ref"] + " " + t["state"]
        if history and history["returns"]:
            detail += f"，曾退回 {history['returns']} 次"
        if row["status"] == "rectifying" and not row["rectify_media_id"]:
            detail += "，未关联整改照片"
        lines.append(detail)
    return "conflict" if conflict else "hold", "。".join(lines) + "。不能据此放行。"


def _inspection(ctx):
    records = conceal.list_records(ctx["conn"], ctx["user"], activity=ctx["code"])["records"]
    records = [r for r in records if conceal._basis(ctx["conn"], dict(r, project_id=ctx["user"]["project_id"]))[1]
               and conceal.part_matches(ctx["act"], r)]
    if not records:
        return "gap", "同作业未查到隐蔽验收记录，需先核实该工序是否适用。"
    pending = sum(r["status"] != "passed" or not r["complete"] for r in records)
    sample = "、".join(f"验收#{r['id']} {r['status_name']}" for r in records[:4])
    return ("hold" if pending else "ok"), f"按作业编码匹配 {len(records)} 份，未通过、资料不全或待确认 {pending} 份。{sample}。不代替整体验收。"


def _previous_cases(conn, user, imp, code):
    rows = all_(conn, """SELECT id,agent,kind,title,created_at,resolved_at FROM findings WHERE project_id=?
        AND activity_code=? AND agent IN ('safety','quality') AND status='resolved'
        AND confirmed_at IS NOT NULL AND resolved_at IS NOT NULL AND created_at>=?
        ORDER BY resolved_at DESC,id DESC LIMIT 30""", (user["project_id"], code, imp["imported_at"]))
    return [r for r in rows if user["role"] not in roles.PM_SCOPE or brief.scope_ok(r["title"])]


def _experience(ctx):
    cases = _previous_cases(ctx["conn"], ctx["user"], ctx["imp"], ctx["code"])
    if not cases:
        return "gap", "本次计划导入后，未查到同作业已闭环样本。"
    kinds = {(t["agent"], t["kind"]) for t in ctx["items"]}
    similar = [r for r in cases if (r["agent"], r["kind"]) in kinds]
    refs = "、".join(f"F{r['id']}（{r['resolved_at'][:10]}）" for r in (similar or cases)[:3])
    return "ok", (f"现行计划导入后，同作业最近 {len(cases)} 条闭环记录中，{len(similar)} 条专业和类型相同。"
                  f"可参考 {refs}。类型相同不代表同一问题复发。")


def _scenario(ctx):
    if not ctx["cuts"]:
        return "gap", "请明确本作业剩余工期缩短比例，例如“剩余工期缩短 10%”。只接受一组或两组明确比例。"
    if ctx.get("conflict") or ctx.get("cycle"):
        return "hold", "证据存在冲突，暂不输出赶工试算。"
    a = ctx["act"]
    if (not a or a["is_milestone"] or a["act_finish"] or (ctx.get("pct") is None)
            or ctx["pct"] >= 100 or not ctx.get("nodes") or not (a["remain_dur_d"] or a["orig_dur_d"])):
        return "gap", "需核实作业是否未完成、进度实绩、工期和下游依赖，暂不试算。"
    if any(ctx["state"].get(t) != "ok" for t in ("baseline", "path", "actual")):
        return "hold", "计划与进度依据尚未核清，暂不试算。"
    lines, rows = [], []
    for n in ctx["cuts"]:
        sim = schedule.what_if(ctx["conn"], ctx["pid"], [{"activity_code": ctx["code"], "duration_factor": 1-n/100}])
        if sim["import_id"] != ctx["imp"]["id"]:
            return "conflict", "计算期间计划已换版，请重新研判。"
        finish = sim["project_finish"]
        targets = [m for m in sim["targets"] if m["code"] in {x["code"] for x in ctx["nodes"]}]
        if not targets:
            return "gap", "复算未取得可比较的下游节点。"
        rows.append(dict(cut=n, base=finish["base"], after=finish["after"], gain=finish["gain_days"],
                         targets=[dict(name=t["name"], gain=t["gain_days"]) for t in targets]))
        lines.append(f"缩短 {n}% 时，" + (f"项目预计提前 {finish['gain_days']:g} 天" if finish["gain_days"] else "项目完工未提前"))
    if len(rows) == 2:
        less, more = sorted(rows, key=lambda x: x["cut"])
        delta = round(more["gain"] - less["gain"], 1)
        lines.append(f"从 {less['cut']}% 增至 {more['cut']}%，" +
                     (f"项目可再提前 {delta:g} 天" if delta > 0 else "项目完工没有额外收益"))
    ctx["scenarios"] = rows
    return "ok", "。".join(lines) + "。按相同逻辑及日历独立复算，未核实资源，不直接调整计划。"


def _alternatives(ctx):
    """仅从同一版计划提出只读对照。恢复原作业，每个候选单独使用原问题中最大的缩短比例。"""
    net = schedule.build_network(ctx["conn"], ctx["pid"], date.today())
    if not net or net["import"]["id"] != ctx["imp"]["id"]:
        raise ValueError("计划版本变化")
    nodes, code = net["nodes"], ctx["code"]
    base = schedule.forward(net)
    last = max(end for _, end in base.values())
    # 沿后续工序查找汇合点。例如桩基与预制梁之间隔着承台和墩身，不能只查直接后继。
    downstream = {}
    for r in net["rels"]:
        if r["pred_code"] in nodes and r["succ_code"] in nodes:
            downstream.setdefault(r["pred_code"], []).append(r["succ_code"])
    route, queue = {code}, [code]
    while queue:
        for other in downstream.get(queue.pop(), ()):
            if other not in route:
                route.add(other)
                queue.append(other)
    parallel = {r["pred_code"] for r in net["rels"] if r["succ_code"] != code and r["succ_code"] in route
                and r["pred_code"] not in route}
    candidates = {}
    for k in sorted(nodes, key=lambda item: (-base[item][1], item)):
        n = nodes[k]
        if k == code or n["done"] or n["milestone"] or n["dur"] <= 0:
            continue
        if ctx["user"]["role"] in roles.PM_SCOPE and not brief.scope_ok(n["name"]):
            continue
        if base[k][1] == last:
            relation = "原方案全网最晚完成"
        elif k in parallel:
            relation = "并入目标作业的下游线路"
        else:
            continue
        candidates["compare" + str(len(candidates)+1)] = dict(code=k, name=n["name"], relation=relation)
        if len(candidates) == 4:
            break
    return candidates


def _compare(ctx, tool):
    item = ctx["alternatives"][tool]
    cut = max(ctx["cuts"])
    result = schedule.what_if(ctx["conn"], ctx["pid"],
                              [{"activity_code": item["code"], "duration_factor": 1-cut/100}])
    finish = result["project_finish"]
    if result["import_id"] != ctx["imp"]["id"] or finish["base"] != ctx["scenarios"][0]["base"]:
        return "conflict", "计划或完工基准变化，对照结果不再适用。"
    ctx["comparisons"][tool] = dict(name=item["name"], cut=cut, base=finish["base"],
                                    after=finish["after"], gain=finish["gain_days"])
    return "ok", (f"独立假设，原作业保持不变。仅将{item['name']}的剩余工期缩短 {cut}%，"
                  f"项目预计完工日 {finish['after']}，相对原方案提前 {finish['gain_days']:g} 天。"
                  "未核实资源与现场条件，不能叠加。")


def _reconsider(ctx, question, steps):
    fallback = ["bottleneck"] if any(not s["gain"] for s in ctx["scenarios"]) else []
    options = {k: NAMES[k] for k in fallback}
    try:
        ctx["alternatives"] = _alternatives(ctx)
    except (ValueError, KeyError, TypeError, ArithmeticError, sqlite3.Error, RuntimeError):
        log.exception("未取得同版计划的对照作业")
        return dict(provider="rule", run_id=None, selected=fallback, options=options, unavailable=True)
    for k, a in ctx["alternatives"].items():
        options[k] = f"保持原作业不变，单独试算{a['name']}剩余工期缩短 {max(ctx['cuts'])}%（{a['relation']}）"
    if not options:
        return None
    evidence = {s["label"]: s["detail"] for s in steps}
    return ai.next_checks(ctx["user"], question, evidence, options, fallback)


def _bottleneck(ctx):
    """使用与试算相同的网络再排一次。只解释可由零时距完成—开始关系直接核实的汇合点。"""
    scenario = max((r for r in ctx["scenarios"] if not r["gain"]), key=lambda r: r["cut"])
    code = ctx["code"]
    net = schedule.build_network(ctx["conn"], ctx["pid"], date.today())
    if not net or net["import"]["id"] != ctx["imp"]["id"]:
        return "conflict", "计划已换版，不能引用旧试算。"
    nodes = net["nodes"]
    before = schedule.forward(net)
    after = schedule.forward(net, {code: nodes[code]["dur"] * (1 - scenario["cut"]/100)})
    gain = round(before[code][1] - after[code][1], 1)
    last = max(v[1] for v in after.values())
    final = [nodes[k]["name"] for k, v in after.items() if v[1] == last and not nodes[k]["done"]]
    text = [f"缩短 {scenario['cut']}% 时，本作业预计提前 {gain:g} 天" if gain > 0
            else f"缩短 {scenario['cut']}% 时，本作业预计完成日期未变"]
    joins = {}
    for r in net["rels"]:
        if r["kind"] == "FS" and not r["lag_d"] and r["pred_code"] in nodes and r["succ_code"] in nodes:
            joins.setdefault(r["succ_code"], []).append(r["pred_code"])
    for k, preds in joins.items():
        if nodes[k]["started"] or after[k][0] != before[k][0]:
            continue
        faster = [p for p in preds if after[p][1] < before[p][1]]
        fixed = [p for p in preds if after[p][1] == before[p][1] and after[p][1] >= before[faster[0]][1]] if faster else []
        if fixed:
            other = max(fixed, key=lambda p: after[p][1])
            text.append(f"{nodes[k]['name']}还需等待{nodes[other]['name']}，预计开工时间未变")
            break
    if final:
        text.append("试算后全网最晚完成的作业为" + "、".join(final[:3]))
    if scenario["base"] == scenario["after"]:
        text.append(f"项目预计完工日期仍为 {scenario['base']}")
    return "ok", "。".join(text) + "。"


_REGISTRY = {"baseline": _baseline, "actual": _actual, "path": _path, "forecast": _forecast,
             "remedy": _remedy, "inspection": _inspection, "scenario": _scenario, "bottleneck": _bottleneck, "experience": _experience}


def _choice(user, items, question):
    proposing = recovery_review.requested(question)
    areas = {t["agent"] for t in items}
    linked = items[0]["key"].startswith("act:")
    tools = {"remedy": NAMES["remedy"]}
    required = ["remedy"] if areas - {"progress"} or "赶工" in question or proposing else []
    if linked:
        tools.update({k: NAMES[k] for k in ("baseline", "actual", "path", "experience")})
        required += ["baseline", "actual"]
        if re.search("历史|以往|类似|复发|过去|经验|之前|曾经", question) or any(t["status"] == "rejected" for t in items):
            required.append("experience")
        if proposing or "progress" in areas or re.search("节点|里程碑|赶工|工期|影响|关键路径", question):
            required.append("path")
        if qa.can_ask(user, "records"):
            tools["inspection"] = NAMES["inspection"]
            if proposing or "quality" in areas or "验收" in question:
                required.append("inspection")
        if not proposing and re.search("缩短|压缩|试算|复算|测算|对比方案", question):
            tools["scenario"] = NAMES["scenario"]
            if "path" not in required:
                required.append("path")
            required.append("scenario")
    proposed, trace = ai.plan(user, question, tools, required, items)
    trace.update(required=required, selected=proposed, options=tools)
    # 强制先核查前置条件，工具顺序和分支可以变化，但模型不能跳过必查步骤。
    order = list(dict.fromkeys(proposed + required))
    if "scenario" in order:
        order.remove("scenario")
        order.append("scenario")
    return order, trace


def _origin(stage):
    return {"rule": "规则回退", "mock": "离线模拟"}.get(stage["provider"], "模型")


def investigate(conn, user, question, items):
    """逐步扩展取证清单。模型调用不持有数据库写锁。"""
    order, planner = _choice(user, items, question)
    key = items[0]["key"]
    pid = user["project_id"]
    imp = p6.current_import(conn, pid)
    code = key[4:] if key.startswith("act:") else None
    act = one(conn, "SELECT * FROM activities WHERE import_id=? AND code=?", (imp["id"], code)) if code and imp else None
    if code and (not imp or items[0].get("plan_batch") != imp["id"]):
        raise ValueError("研判期间计划已换版，请重新选择作业")
    ctx = dict(pid=pid, user=user, conn=conn, imp=imp, act=act, code=code, items=items,
               cuts=reductions(question), state={}, comparisons={}, alternatives={})
    check = order + (["forecast"] if "path" in order else [])
    if recovery_review.requested(question):
        check.append("proposal")
    signature = stamp(conn, user, key, check)
    steps = []
    followup = None
    while order:
        name = order.pop(0)
        compare = name in ctx["alternatives"]
        if followup and name in followup["selected"]:
            reason = _origin(followup) + "追加核查"
        elif name == "forecast":
            reason = "规则追加，发现下游节点"
        elif name not in planner["selected"]:
            reason = "程序补齐必查项"
        else:
            reason = _origin(planner) + ("选中，亦属必查" if name in planner["required"] else "选中可选项")
        try:
            status, text = _compare(ctx, name) if compare else _REGISTRY[name](ctx)
        except (ValueError, TypeError, KeyError, ArithmeticError, sqlite3.Error, RuntimeError):
            log.exception("研判工具不可用 %s", name)
            status, text = "error", "本项核查未完成，请人工核对原始记录。"
        if user["role"] in roles.PM_SCOPE and not brief.scope_ok(text):
            status, text = "gap", "本项资料超出当前岗位范围。"
            ctx["comparisons"].pop(name, None)
            if name == "scenario":
                ctx.pop("scenarios", None)
        ctx["state"][name] = status
        if status == "conflict":
            ctx["conflict"] = True
        if name == "path" and status == "ok" and ctx.get("nodes"):
            order.insert(0, "forecast")
        source = "同版 P6 独立复算" if compare else {"actual": "进度记录及预警快照", "remedy": "整改台账", "inspection": "隐蔽验收记录",
                  "forecast": "节点预测", "path": "P6 逻辑关系", "baseline": "P6 作业", "scenario": "工期网络复算",
                  "bottleneck": "两次网络排程对比", "experience": "已确认闭环台账"}[name]
        if name == "forecast" and ctx.get("forecast_id"):
            source += " #" + str(ctx["forecast_id"])
        label = "对照 · " + ctx["alternatives"][name]["name"] if compare else NAMES[name]
        steps.append(dict(tool=name, label=label, area="progress" if compare else AREAS[name], status=status,
                          detail=text, source=source, reason=reason))
        if name == "scenario" and status == "ok" and ctx.get("scenarios"):
            followup = _reconsider(ctx, question, steps)
            if followup:
                order.extend(followup["selected"])
    return dict(planner=planner, followup=followup, comparisons=ctx["comparisons"],
                steps=steps, scenarios=ctx.get("scenarios", []), cuts=ctx["cuts"], signature=signature,
                checked=check, role=user["role"], code=code)


def advise(user, question, items, run):
    # 各专业仅收到本专业的工具结果。跨专业冲突留给最后的联合核查。
    evidence = {k: [s["detail"] for s in run["steps"] if s["area"] == k] for k in ai.LABEL}
    enriched = [dict(t, evidence=evidence[t["agent"]]) for t in items]
    specialists = ai.consult(enriched, user, question)
    statuses = {s["status"] for s in run["steps"]}
    focus = {}
    if run["scenarios"] and "conflict" not in statuses:
        focus["scenario"] = "核实原作业的压缩条件与工期收益"
        if any(s["tool"] == "bottleneck" and s["status"] == "ok" for s in run["steps"]):
            focus["bottleneck"] = "核实下游汇合约束和并行线路"
        for k, row in run["comparisons"].items():
            focus[k] = f"核实{row['name']}的资源和可压缩空间（独立对照，预计提前 {row['gain']:g} 天）"
    work, merge = ai.coordinate(user, question, items,
                                 {r["agent"]: r["checks"] for r in specialists},
                                 {s["tool"]: s["detail"] for s in run["steps"]}, focus)
    run.update(work=work, merge=merge)
    degraded = any(t and t["provider"] == "rule" for t in [*specialists, run["planner"], run["followup"], merge])
    run["degraded"] = degraded or "error" in statuses
    labels = [label for state, label in (("conflict", "证据冲突"), ("error", "工具核查未完成"),
              ("gap", "依据有缺口"), ("hold", "前置条件待核实")) if state in statuses]
    run["confidence"] = " · ".join(labels) or "本轮依据已核对"
    if degraded:
        run["confidence"] += " · 部分采用规则复核"
    run["holds"] = [t["ref"] for t in items if t["agent"] != "progress"]
    if "conflict" in statuses:
        decision = "先核实冲突依据，暂不采用赶工试算。"
    elif run["holds"]:
        decision = "先核查 " + "、".join(run["holds"]) + " 的整改或验收条件，未复核前不建议直接赶工。"
    elif "hold" in statuses:
        decision = "先补核未满足的前置条件，暂不据此安排赶工。"
    else:
        decision = "先核实进度偏差，未发现关联整改单不能代替现场核查。"
    if "conflict" not in statuses:
        decision += f"优先核对 {work['first']}。"
        if work["parallel"]:
            decision += "可同步核实 " + "、".join(work["parallel"]) + "。"
    if focus:
        if not any(s["gain"] for s in run["scenarios"]):
            decision += "仅压缩本作业未使项目完工提前，建议先核对其他线路。"
        if len(focus) > 1:
            decision += _origin(merge) + "建议优先" + focus[work["focus"]] + "。"
        decision += "测算只反映工期变化，不代表已获放行或资源到位。"
    run["decision"] = decision
    return specialists


def explain(run, specialists):
    """按实际采用的分支回答来源追问。历史版本未留存候选项时不反推。"""
    plan, merge, work = run["planner"], run["merge"], run["work"]
    lines = []
    if "selected" in plan:
        required = plan["required"]
        extras = [NAMES[k] for k in plan["selected"] if k not in required]
        added = [NAMES[k] for k in required if k not in plan["selected"]]
        lines.append(f"规划由{_origin(plan)}完成。{len(required)} 项属于程序必查，"
                     + ("另选了" + "、".join(extras) if extras else "未另选工具") + "。")
        if added:
            lines.append("程序补齐了" + "、".join(added) + "。")
    else:
        lines.append("旧记录未保存完整候选项，无法还原模型与程序各自的选择。")
    if any(s["tool"] == "forecast" for s in run["steps"]):
        lines.append("发现下游节点后，程序自动查询当日预测。")
    follow = run.get("followup")
    if follow:
        labels = {s["tool"]: s["label"] for s in run["steps"]}
        picked = "、".join(labels[k] for k in follow["selected"])
        lines.append(f"试算后由{_origin(follow)}决定" + ("追加" + picked if picked else "不追加核查") + "。")
    for p in specialists:
        match = ""
        if p["provider"] not in ("rule", "mock") and "matches_default" in p:
            match = "，与规则默认项相同" if p["matches_default"] else "，与规则默认项不同"
        lines.append(ai.LABEL[p["agent"]] + "核查建议由" + _origin(p) + "选取" + match + "。")
    if merge.get("first_options") == [work["first"]]:
        lines.append(f"首项只有 {work['first']} 符合优先级规则，未发生多选一。")
    if len(merge.get("focus_options", {})) > 1:
        lines.append(_origin(merge) + "建议优先" + merge["focus_options"][work["focus"]] + "。")
    if run.get("scenarios"):
        lines.append("原作业和缩短比例由提问确定。对照候选与比例由程序限定，日期和提前天数由排程工具计算。")
    lines.append("权限、证据冲突和放行限制由程序校验。研判不执行派单、改计划或放行。")
    return lines


def show(conn, user, data, view):
    run = data["investigation"]
    cuts = run.get("cuts", [s["cut"] for s in run["scenarios"]])
    active = next((t["ref"] for t in view["tasks"] if t["active"]), None)
    if active:
        view["repeat_query"] = recovery_review.query(active) if run.get("proposal") else repeat_query(active, cuts)
    if (view["missing"] or view["changed"] or view["extra"] or run["role"] != user["role"]
            or stamp(conn, user, data["key"], run["checked"]) != run["signature"]):
        for t in view["tasks"]:
            t["check"] = ""
        return {"stale": True, "confidence": "依据变化或未覆盖全部事项，请重新核查"}
    view["decision"] = run["decision"]
    proposal = run.get("proposal") or {}
    if proposal.get("experience") and proposal["rounds"]:
        first = proposal["rounds"][0]["trial"]["measures"]
        for item in proposal["experience"]["items"]:
            item["comparison"] = recovery_memory.compare_draft(item, first)
    return {k: v for k, v in run.items() if k not in ("signature", "checked", "role")}
