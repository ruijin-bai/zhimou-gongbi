"""在内存中限定一个交接点的最早开工，分别复算目标节点和项目完工。"""
from datetime import date, timedelta
from graphlib import TopologicalSorter, CycleError
from math import ceil, isfinite

from . import p6ext, schedule


def quantity(ext):
    q, unit = p6ext.quantity_of(ext)
    rate, u = p6ext.parse_prod(ext.get("prod_text"))
    return (q if q and isfinite(q) and q > 0 and unit else None, unit,
            rate if rate and isfinite(rate) and rate > 0 and (not u or u == unit) else None)


def _handover(net, today, prev, ext, assumed):
    """按今天收工为界计算交面要求。只在紧前数量和计划工效同单位时折算。"""
    if not prev or net["nodes"][prev["code"]]["done"] or not prev["early_finish"]:
        return None
    c = prev["code"]
    total, unit, rate = quantity(ext.get(c, {}))
    if not total or not rate or not prev["early_start"] or not prev["early_start"] <= str(today) < prev["early_finish"]:
        return None
    start = (today - net["as_of"]).days + 1
    end = (date.fromisoformat(prev["early_finish"]) - net["as_of"]).days + 1
    cal = net["cals"].get(c)
    work = (cal.work_between(start + schedule.CAL_SHIFT, end + schedule.CAL_SHIFT)
            if cal else (end - start) / net["cal_factor"])
    if work <= 0:
        return None
    threshold = max(0, ceil((total - work * rate) * 10 - 1e-8) / 10)
    note = f'前段从明天到 {prev["early_finish"]} 还有 {work:g} 个工作日。按 {rate:g} {unit}/天，今天收工累计需达到 {threshold:g} {unit}。'
    result = dict(note=note, threshold=threshold, work=work, unit=unit, total=total)
    if assumed is not None:
        if unit != "m" or not 0 <= assumed <= total:
            return None
        left = total - assumed
        need = ceil(left * 10 / work) / 10
        finish = schedule._add(net, c, start, left / rate * net["cal_factor"])
        available = net["as_of"] + timedelta(days=ceil(finish - 1e-8))
        result.update(assumed=assumed, need=need, available=str(available))
        result["note"] += f"假设累计 {assumed:g} m，剩 {left:g} m，守原交面日需 {need:g} m/天。"
        result["note"] += f"若维持原工效并于完工次日交面，最早 {available} 可接续。"
    return result


def compare(conn, imp, today, trace, focus, ext, states, slip, cuts, prev=None, assumed=None,
            *, transfer=None, acts=None, urgent=None, arrival=None):
    """旧基线不能直接推到今天。仅在近期更新且有实绩时用现场状态重排。"""
    code, target = focus["code"], trace["target"]["code"]
    due = date.fromisoformat(trace["target"]["date"])
    dd = date.fromisoformat(imp["data_date"])
    recent = (today - dd).days <= 14 and any(
        a["act_start"] or a["act_finish"] or states.get(a["code"], {}).get("pct") is not None
        for a in trace["rows"] if not a["milestone"])
    origin = today if recent else dd
    net = schedule.build_network(conn, imp["project_id"], origin, field_state=states if recent else {})
    if not net or net["import"]["id"] != imp["id"]:
        raise ValueError("计划已换版，请重新选择节点")
    nodes = net["nodes"]
    graph = TopologicalSorter()
    for r in net["rels"]:
        if (r["pred_code"] not in nodes or r["succ_code"] not in nodes
                or r["kind"] not in ("FS", "SS", "FF", "SF")):
            return {"note": "存在无法解释的关系，请核对后再算。"}
        graph.add(r["succ_code"], r["pred_code"])
    try:
        graph.prepare()
    except CycleError:
        return {"note": "计划存在循环关系，先核对逻辑再复算。"}
    if any(not nodes[a["code"]]["done"] and not a["milestone"] and
           (nodes[a["code"]]["dur"] <= 0 or not a["start"] or not a["finish"]) for a in trace["rows"]):
        return {"note": "前置作业的日期或工期不全，无法可靠复算。"}
    task = nodes[code]
    if task["started"] or not task["p6_es"]:
        return {"note": "请核实本段剩余工期，已开工作业不套用设备晚到的开工假设。"}
    for c, st in (states.items() if recent else ()):
        if c in nodes and st.get("pct") == 100 and not nodes[c]["act_finish"]:
            nodes[c]["act_finish"] = date.fromisoformat(st["pct_date"])
    qty, unit, rate = quantity(ext.get(code, {}))
    def trial(pct):
        dur = task["dur"] * (1 - pct / 100)
        fw = schedule.forward(net, {code: dur})
        finish = schedule._date(origin, fw[target][1])
        work = dur / net["cal_factor"]
        demand = ceil(qty * 10 / work) / 10 if qty else None
        return dict(cut=pct, finish=finish, delta=round(fw[target][1] - (due-origin).days, 4),
                    project=schedule._date(origin, max(f for _, f in fw.values())),
                    start=schedule._date(origin, fw[code][0]), work=round(work, 2),
                    demand=f"{demand:g} {unit}/天" if demand else "待核量")
    base = trial(0)
    handover = _handover(net, today, prev, ext, assumed)
    if assumed is not None and not handover:
        return {"note": "请核对前段计划总量、单位、交面日期和累计米数，暂不套用该假设。"}
    ready = task["p6_es"] + timedelta(days=slip)
    task["p6_es"] = max(ready, date.fromisoformat(handover["available"])) if assumed is not None else ready
    delayed = trial(0)
    options = [trial(p) for p in sorted(cuts)]
    for item in options:
        item["gain"] = delayed["delta"] - item["delta"]
    # 逐档验证，不假定单段缩短一定能等量传递到里程碑。
    tested = {r["cut"]: r for r in [delayed, *options]}
    minimum = None
    for pct in range(max(30, *cuts) + 1):
        item = tested.get(pct) or trial(pct)
        if item["delta"] <= 0:
            minimum = item
            break
    if delayed["delta"] <= 0:
        action = "按该假设无需压缩本段，先守住交接和正常日产。"
    elif minimum:
        action = f"按整数档试算，本段至少缩短 {minimum['cut']}% 才能保住节点"
        if qty:
            action += f"，需达到 {minimum['demand']}"
        action += "。先核实班组、设备与供料能力。"
    else:
        action = f"单压本段至 {max(30, *cuts)}% 仍保不住，优先提前交接并核查其他紧前线路。"
    basis = ("按现有进度重排，含自报数据时仍需核实。" if recent else
             "仅按原计划试算，其他作业按计划推进，未将缺失实绩当成滞后。")
    basis += "采用 P6 工作日历。" if net["cals"] else "无 P6 日历，按项目每周工作天数近似折算。"
    basis += "日期按整日显示，偏差按未取整排程核对。"
    if qty:
        basis += f"按本段全量 {qty:g} {unit} 除以有效工作日，日产向上取至一位小数。"
    if rate and unit:
        basis += f"P6 计划工效 {rate:g} {unit}/天。"
    result = dict(base=base, delayed=delayed, options=options, minimum=minimum, action=action, note=basis,
                  slip=slip, ready=ready.isoformat(), handover=handover, recent=recent)
    from . import node_inputs
    result["arrival"] = dict(arrival or {"kind":"late" if slip else "on_time", "offset":slip})
    result["arrival_text"] = node_inputs.arrival_text(result["arrival"], focus["start"])
    if result["arrival"]["kind"] == "pending":
        result["action"] = "仅列原计划基准，待设备到场条件确认后再判断。"
        result.update(minimum=None, options=[])
    if transfer is not None:
        from . import node_transfer
        result["transfer"] = node_transfer.compare(conn, net, acts, ext, states, today, target, str(due), code,
                                                   result, transfer, urgent)
    return result
