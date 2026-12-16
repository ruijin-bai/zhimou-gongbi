"""保节点的资源借调试算。历史配置只作为假设，不代表当前有余量。"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from math import ceil, floor
import re

from . import field_efficiency, node_field, p6ext, schedule
from .node_scenario import quantity

INTENT = re.compile(r"资源调[配动]|调配资源|人机调配|借调|调(?:入|出)段|从哪.{0,15}[调借]|"
                    r"(?:调|借)(?:多少|几|\s*\d+)\s*(?:个?人|台|个?工作日|天)|调人|调设备|调几台")
SHORT = re.compile(r"(?:那|如果|改成|改为|只|最多|再|借|调|用|天|个|工作日|呢|怎么样|可以吗|[0-9?？。，,\s])+")
_DONOR = re.compile(r"(?:从|调出段[为是]?)\s*([A-Za-z][A-Za-z0-9_.-]*\d)\b", re.ASCII)
_DAYS = re.compile(r"(?:借调|借|调|用|改为|改成)\s*(\d+)\s*(?:个?工作日|天)")
_NUM = r"(\d{1,7}(?:\.\d{1,3})?)"
_RATE = re.compile(r"(调入|调出)(?:段|后|段后)?(?:的)?(?:日产量?|工效|每天)\s*" + _NUM + r"\s*([a-zA-Z0-9²³㎡方米立平]*)")
_EXAMPLE = "请用同一计划单位说明调入段、调出段借调期间各自的总日产，以及人数、台数和工作日数。"


def parameters(q, old):
    """追问只继承同一情景。换人机时丢弃旧日产，避免把人数按比例换成产量。"""
    if not INTENT.search(q) and not (old is not None and SHORT.fullmatch(q)):
        return old
    compact = re.sub(r"\s+", "", q)
    src = _DONOR.search(q)
    side = re.search(r"从(左侧|右侧)", compact)
    if (re.search(r"从(?!哪|左侧|右侧)[^，。？]{1,20}[借调]", compact) and not src
            or len(_DONOR.findall(q)) > 1):
        return {"error": "请指定本批次的调出作业编号，或从候选段中选择。"}
    people = re.findall(r"(\d+)个?人", compact)
    machines = re.findall(r"(\d+)台", compact)
    days = _DAYS.findall(compact)
    rates = _RATE.findall(compact)
    if (any(len(x) > 1 for x in (people, machines, days)) or
            re.search(r"[-.]\d+(?:人|台|个?工作日|天)", compact) or
            len(rates) != len({r[0] for r in rates})):
        return {"error": "请一次试算一组非负整数人机及正整数工作日。"}
    p = {}
    if old and days and not (rates or people or machines or src or side):
        p = {k: v for k, v in old.items() if k != "error"}
    if src:
        p["source"] = src[1]
    if side:
        p["side"] = side[1]
    if days:
        p["days"] = int(days[0])
        if not 1 <= p["days"] <= 365:
            return {"error": "借调时间请填写 1 至 365 个工作日。"}
    if people or machines:
        p.update(people=int(people[0]) if people else 0, machines=int(machines[0]) if machines else 0)
        if not 0 < p["people"] + p["machines"] <= 100000:
            return {"error": "请核实人数和设备台数。"}
    if rates:
        if len(rates) != 2 or "people" not in p or "days" not in p or "最多" in compact:
            return {"error": _EXAMPLE}
        p["rates"] = {key: float(v) for key, v, u in rates}
        p["units"] = [p6ext.norm_unit(u) for _, _, u in rates if u]
    elif re.search(r"日产|工效\d|少调|少借|增加\d|减少\d|(?:调|借)[一二三四五六七八九十]+(?:人|台|天)", compact):
        return {"error": _EXAMPLE}
    p["cap"] = "最多" in compact or bool(p.get("cap"))
    return p


def _family(a):
    # 仅合并同一 WBS 下同工序、不同侧别或桩号的作业，不能靠计量单位相同跨工序借调。
    name = re.sub(r"(?:CH|K)\s*\d+\+\d+(?:\.\d+)?", "", a["name"], flags=re.I)
    name = re.sub(r"(?:left|right)[- ]hand side|[左右]侧|[\s\-–—]+", "", name, flags=re.I)
    return a["wbs_path"], name.casefold()


def _range(net, fw, c):
    start = fw[c][0]
    end = schedule._add(net, c, start, net["nodes"][c]["dur"])
    return ceil(start-1e-7), floor(end+1e-7)


def _common(net, fw, c, d, today):
    a, b = _range(net, fw, c)
    x, y = _range(net, fw, d)
    start = max(a, x, (today-net["as_of"]).days)
    days = []
    for k in range(start, min(b, y)):
        day = net["as_of"] + timedelta(days=k)
        if all(code not in net["cals"] or net["cals"][code].day_share(day) >= 1-1e-7 for code in (c, d)):
            days.append(k)
    return days


def _profiles(conn, net, acts, family, today, unit, p):
    """用同一分包、机型的两档核定配置对调。不同工种、可用台班另由现场核对。"""
    pid = net["import"]["project_id"]
    since = today - timedelta(days=27)
    windows = [(str(since), str(since+timedelta(days=13))), (str(today-timedelta(days=13)), str(today))]
    report, samples = field_efficiency.collect(conn, pid, windows)
    if report["batch"] != net["import"]["id"]:
        raise ValueError("计划已换版，请重新指定节点")
    groups = defaultdict(list)
    for (c, u), days in samples.items():
        if c not in acts or _family(acts[c]) != family or p6ext.norm_unit(u) != unit:
            continue
        for r in days:
            if (r["stopped"] or not r["staff"] or r["day"] < report["as_of"] or
                    r["machines"] and (len(r["classes"]) != 1 or not r["classes"][0])):
                continue
            if not r["trades"] or not all(name for name, count in r["trades"]):
                continue
            groups[r["team"], r["classes"], r["staff"], r["machines"], r["trades"]].append(r)
    profiles = []
    for (team, classes, staff, machines, trades), days in groups.items():
        if len({d["day"] for d in days}) < 2:
            continue
        low = float(min(r["qty"] for r in days))
        if low > 0:
            profiles.append(dict(team=team, classes=classes, people=staff, machines=machines,
                                 rate=low, n=len(days), trades=dict(trades)))
    pairs = []
    for high in profiles:
        for low in profiles:
            if high["team"] != low["team"] or high["classes"] != low["classes"] or high["rate"] <= low["rate"]:
                continue
            a, b = (high[k]-low[k] for k in ("people", "machines"))
            if min(a,b) < 0 or not a+b:
                continue
            if any(high["trades"].get(k,0) < count for k,count in low["trades"].items()):
                continue
            trades = "、".join(f'{k} {count-low["trades"].get(k,0)} 人' for k,count in high["trades"].items()
                              if count > low["trades"].get(k,0))
            if "people" in p and ((a > p["people"] or b > p["machines"]) if p.get("cap")
                                  else (a,b) != (p["people"],p["machines"])):
                continue
            equip = "、".join(high["classes"]) or "无机械"
            pairs.append(dict(people=a, machines=b, incoming=high["rate"], outgoing=low["rate"],
                              basis=f'近 28 天{high["team"]} · {equip}。{("借用"+trades+"。") if trades else ""}假设调前调出段 {high["people"]} 人 {high["machines"]} 台'
                                    f'（{high["n"]} 个样本），调入段 {low["people"]} 人 {low["machines"]} 台'
                                    f'（{low["n"]} 个样本）。对调两档配置，按各档核定日产低值复算。'))
    return sorted(pairs, key=lambda r: (r["machines"], r["people"], -r["incoming"]))


def _date(net, n):
    return schedule._date(net["as_of"], n)


def _project(net, fw):
    return _date(net, max(f for s, f in fw.values()))


def _diff(net, acts, before, after, target, donor):
    milestones, works = [], []
    for c, (s, f) in after.items():
        if c == target or c == donor or net["nodes"][c]["done"]:
            continue
        prev, now = _date(net, before[c][1]), _date(net, f)
        if now > prev:
            item = dict(code=c, name=node_field.title(acts[c]), before=prev, after=now)
            (milestones if acts[c]["is_milestone"] else works).append(item)
    return milestones, works


def _run(net, acts, before, target, due, c, donor, spec, n, volume):
    """共同出勤日按输入日产，其余工日按数量÷工期。两段同一轮重算，不能把收益相加。"""
    d, days = donor["code"], donor["offsets"]
    if n > len(days):
        return
    a, b = net["nodes"][c]["dur"], net["nodes"][d]["dur"]
    gain = n * (spec["incoming"] * a / volume - 1)
    loss = n * (1 - spec["outgoing"] * b / donor["qty"])
    # 调出段不因借调而凭空提速，调入段必须有净增产。
    if gain <= 0 or loss < -1e-7 or a-gain <= 0:
        return
    override = {c: a-gain, d: b+max(0,loss)}
    fw = schedule.forward(net, override)
    # FF / SF 约束可能改变开工日。调入段或调出段连最后一个完整借调日都排不下时拒绝。
    if any(fw[k][0] > days[0]+1e-7 or schedule._add(net,k,fw[k][0],override[k]) < days[n-1]+1-1e-7
           for k in (c,d)):
        return
    finish = _date(net, fw[target][1])
    project = _project(net, fw)
    blocked, works = _diff(net, acts, before, fw, target, d)
    status = ("其他里程碑推迟" if blocked else "全线推迟" if project > _project(net,before)
              else "目标仍晚" if finish > due else "节点按期")
    return dict(**spec, days=n, source_code=d, source=donor["name"], start=_date(net, days[0]), end=_date(net, days[n-1]),
                donor_before=_date(net, before[d][1]), donor_after=_date(net, fw[d][1]),
                receiver_before=_date(net, before[c][1]), receiver_after=_date(net, fw[c][1]),
                status=status, ok=status == "节点按期", finish=finish, project=project, blocked=blocked,
                works_count=len(works), works=sorted(works, key=lambda r:r["after"]))


def _check_retained_rate(net, acts, before, target, due, c, donor, r, volume, unit):
    """另测调出段保留产能。最多二分到十分位并实际重排核对，不将工期余量认作可调人员。"""
    if not r["ok"] or not (r["works_count"] or r["donor_after"] > r["donor_before"]):
        return
    d = donor["code"]
    ceiling = floor(10 * donor["qty"] / net["nodes"][d]["dur"] + 1e-8)
    left = floor(10*r["outgoing"]) + 1
    spec = {k:r[k] for k in ("people", "machines", "incoming", "basis")}

    def trial(k):
        return _run(net, acts, before, target, due, c, donor, dict(spec, outgoing=k/10), r["days"], volume)

    def held(x):
        return x and x["ok"] and not x["works_count"] and x["donor_after"] <= x["donor_before"]

    if left > ceiling or not held(trial(ceiling)):
        return
    right = ceiling
    while left < right:
        mid = (left + right)//2
        if held(trial(mid)):
            right = mid
        else:
            left = mid+1
    prior = trial(left-1)
    if not prior or held(prior):
        return
    n = prior["works_count"] + int(prior["donor_after"] > prior["donor_before"]) + len(prior["blocked"])
    text = f'如需同时守住其他作业完工日，调出段保留日产 {left/10:g} {unit} 时复算通过'
    if n:
        text += f'，降至 {(left-1)/10:g} {unit} 时仍有 {n} 项推迟'
    r["guard"] = dict(rate=left/10, lower=(left-1)/10, delayed=n, text=text+"。保留产能需另行确认。")


def compare(conn, net, acts, ext, states, today, target, due, c, calc, p, urgent):
    unit = quantity(ext.get(c, {}))[1]
    result = dict(sources=[], options=[], receiver=node_field.title(acts[c]), unit=unit, milestone_count=0,
                  note="以相同到场和交面条件下不借调为对照。取最早共同工作日，其余时间按计划量除以工期折算。人机余量、机型工种、转场耗时和开工条件须现场核实。")
    def done(summary):
        return dict(result, summary=summary)
    if p.get("error"):
        return done(p["error"])
    if calc["delayed"]["delta"] <= 0:
        return done("当前条件下目标已可按期，先保交接，暂不建议抽调其他段资源。")
    if net["cal_factor"] != 1:
        return done("没有逐日工作日历，无法确认两段共同施工窗口。")
    volume = quantity(ext.get(c, {}))[0]
    family = _family(acts[c])
    if not volume or not all(family):
        return done("请先核实调入段的计划数量、单位和工序，暂不能比选人机。")
    before = schedule.forward(net)
    result.update(milestone_count=sum(1 for k, a in acts.items() if a["is_milestone"] and k != target),
                  project=_project(net, before), finish=_date(net, before[target][1]))
    choices = []
    for d, task in net["nodes"].items():
        if d == c or task["milestone"] or task["started"] or task["dur"] <= 0 or _family(acts[d]) != family:
            continue
        if not task["p6_es"] or task["p6_es"] < today or not task["p6_ef"]:
            continue
        st = states.get(d, {})
        if st.get("pct") or any(g["qty"] > 0 for g in st.get("quantities", [])):
            continue
        if p.get("source") and d.casefold() != p["source"].casefold():
            continue
        name = node_field.title(acts[d])
        if p.get("side") and p["side"] not in name:
            continue
        qty, u, _ = quantity(ext.get(d, {}))
        if not qty or u != unit:
            continue
        days = _common(net, before, c, d, today)
        if days:
            choices.append(dict(code=d, name=name, qty=qty, offsets=days, days=len(days),
                                start=_date(net,days[0]), end=_date(net,days[-1])))
    choices.sort(key=lambda r:(-r["days"], r["code"]))
    result["sources"] = [{k:v for k,v in r.items() if k not in ("qty","offsets")} for r in choices]
    if not choices:
        return done("未找到符合条件的调出段。需同一分项、工序和计量单位，两段均待开工且有共同完整工作日。")
    if urgent:
        result["note"] = "先消除开工受阻或缺项。"+result["note"]
    first = choices[0]
    result["window"] = f'先核实{first["name"]}，{first["start"]} 至 {first["end"]} 有 {first["days"]} 个共同完整工作日。'
    if p.get("days") and p["days"] > first["days"]:
        return done("指定借调天数超过两段重叠窗口，请缩短借调时间。")
    if "rates" in p:
        if len(choices) > 1 and not p.get("source"):
            return done("有多个候选段，请先指定调出段，避免将同一组日产套用到不同施工段。")
        if any(u != unit for u in p["units"]):
            return done("输入日产与两段计划工程量单位不一致，请按计划单位重算。")
        specs = [dict(people=p["people"], machines=p["machines"], incoming=p["rates"]["调入"],
                      outgoing=p["rates"]["调出"], basis="人机和调后日产均按本轮假设，未认定为可用资源或实测产能。")]
    else:
        specs = _profiles(conn,net,acts,family,today,unit,p)
        if not specs:
            if calc.get("minimum") and calc["minimum"]["cut"]:
                n = p.get("days", min(7, first["days"]))
                need = volume / net["nodes"][c]["dur"] + volume * calc["minimum"]["cut"] / 100 / n
                result["window"] += (f'若借 {n} 个工作日，要达到单段缩短 {calc["minimum"]["cut"]}% 的效果，'
                                     f'调入段借调期日产需达到 {ceil(10*need)/10:g} {unit}。')
            return done("缺少匹配的两档核定人机与日产，无法确定能调多少人、多少台。请核实两段配置和调后日产，可按假设试算。")
    # 用最短有效借用期作比较。只在同一情景中比较单一调出段，不合并多份借用。
    rows = []
    trials = 0
    for src in choices:
        for spec in specs:
            attempts = [p["days"]] if p.get("days") else range(1, src["days"]+1)
            best = None
            for n in attempts:
                if trials >= 250:
                    result["partial"] = True
                    break
                trials += 1
                item = _run(net,acts,before,target,due,c,src,spec,n,volume)
                if not item:
                    continue
                if not best or item["ok"] or item["finish"] < best["finish"]:
                    best = item
                if item["ok"] or item["blocked"] or item["project"] > result["project"]:
                    break
            if best:
                rows.append(best)
            if result.get("partial"):
                break
        if result.get("partial"):
            break
    if result.get("partial"):
        result["note"] += "仅列前 250 次试算结果，请按调出段缩小范围。"
    if not rows:
        return done("未得到有效组合。调入段需增产，调出段不能因抽调提速，且两段须能覆盖整段借用期。")
    rows.sort(key=lambda r:(not r["ok"],len(r["blocked"]),r["project"],r["finish"] if not r["ok"] else "",
                            r["machines"]*r["days"],r["people"]*r["days"],r["days"],r["donor_after"]))
    result["options"] = rows[:3]
    r = rows[0]
    donor = next(item for item in choices if item["code"] == r["source_code"])
    _check_retained_rate(net, acts, before, target, due, c, donor, r, volume, unit)
    result.pop("window", None)
    head = f'从{r["source"]} 调 {r["people"]} 人、{r["machines"]} 台，借 {r["days"]} 个工作日'
    if not r["ok"]:
        return done(f'该假设下不建议借调。{head}，{r["status"]}。')
    return done(f'按假设，{head}可保节点。调出段及后续工序仍须核实交接。')


def describe(tr):
    lines = [tr["summary"], tr.get("window", "")]
    for r in tr["options"]:
        lines.append(f'{r["source"]} · {r["people"]} 人 {r["machines"]} 台 · {r["start"]} 至 {r["end"]} 共 {r["days"]} 个工作日。'
                     f'调入、调出段日产分别为 {r["incoming"]:g}、{r["outgoing"]:g} {tr["unit"]}。'
                     f'调入段 {r["receiver_before"]} → {r["receiver_after"]}，调出段 {r["donor_before"]} → {r["donor_after"]}。'
                     f'目标 {tr["finish"]} → {r["finish"]}，全线 {tr["project"]} → {r["project"]}。'
                     f'另有 {r["works_count"]} 项普通作业、{len(r["blocked"])} 个其他里程碑新增推迟。{r["status"]}。{r["basis"]}')
        lines.extend(f'{x["name"]} {x["before"]} → {x["after"]}' for x in r["blocked"]+r["works"][:3])
        if "guard" in r:
            lines.append(r["guard"]["text"])
    return "\n".join(filter(None, [*lines, tr["note"]]))
