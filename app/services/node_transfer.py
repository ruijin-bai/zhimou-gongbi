"""保节点的资源借调试算。历史配置只作为假设，不代表当前有余量。"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from math import ceil, floor
import re

from . import field_efficiency, node_field, p6ext, schedule
from .node_scenario import quantity

INTENT = re.compile(r"资源调[配动]|调配资源|安排资源|人机调配|借调|调(?:入|出)段|从哪.{0,15}[调借]|调出|借人机?|借设备|"
                    r"(?:调|借)(?:多少|几|\s*\d+)\s*(?:个?人|名工人|台|个?工作日|天|日)|调人|调设备|调几台|借期")
SHORT = re.compile(r"(?:那|如果|改成|改为|只|最多|再|借|调|用|天|日|个|工作日|呢|怎么样|可以吗|[0-9?？。，,\s])+")
_DONOR = re.compile(r"(?:从|调出(?:段|作业|方|来源)?(?:改为|改成|换成|为|是)?|由)\s*([A-Za-z][A-Za-z0-9_.-]*\d)(?![a-zA-Z0-9])")
_SIDE = re.compile(r"(?:从|调出段(?:改为|为|是)?)\s*([左右]侧)(?:护坡|边坡防护)?")
_DAYS = re.compile(r"(?:借调?|调|借期|借用期?|调配|改为|改成|换成|用|只看|就借)(?:期|天数)?(?:改为|改成|为|到|是)?(\d+)(?:个?工作日|天|日)")
_NUM = r"(\d{1,7}(?:\.\d{1,3})?)"
_SET = r"(?:改[为成到]|换成|变[为成]|调整[到为]|调至|调整至|仍[为是]|还是|保持|降[至为到]|升[至为到]|增加到|减[至到]|提高到|只剩|按|是|为|到|=|:)?"
_RATE = re.compile(r"(调入|调出)(?:段|面|后|段后)?(?:的)?(?:总?日产量?|工效|每天)?" + _SET + _NUM + r"(?![\d.人台天])((?:(?!调入|调出|其他|其余|能否|可以|是否|仍然|不变|借|呢|吗|和调)[a-zA-Z0-9²³㎡/^一-鿿])*)")
COST = re.compile(r"预算|费用|单价|转场费|每人每天|每台每天|价格|报价|人工费|设备费|每人每日|每台每日")
CANCEL = re.compile(r"(?:不再?|先不|暂不|取消|放弃|撤销|停止|不用|别)(?:借调?|调人机|调配资源)|按原人机|不调了|借调(?:方案)?(?:取消|撤销|作废|不算|终止)|不需要借|无需借")
CHANGE = re.compile(r"(?:抽|少调|少借|撤掉|少用|撤去|减少|还回|归还|退回|增加|多借|多调)(?:走|回|掉|出)?(\d+)(台|人|名工人)|还回设备|归还设备")
PATCH = re.compile(r"\d+\s*(?:个?人|名工人|名工|台|个工作日)|人数|台数|日产|产能|借期|机具不变|只剩|改借|只看\d+天")
CURRENCY = r"(人民币|美元|奈拉|元|CNY|USD|NGN)"
PRICE = r"([0-9]{1,10}(?:[.][0-9]{1,2})?)"
PRICE_EXAMPLE = "请只补充有变化的费用及币种，缺价不补零。"
_LABELS = {"limit": r"预算(?:上限|缩减到|缩到|只有|不超过|最多|加到|提到|提至|上调到|增至|提高至|缩至)?",
           "labor": r"每人每天|人工单价|人工费|每人每日|人日单价", "machine": r"每台每天|设备单价|设备费|每台每日|台日单价", "move": r"转场费"}
_IGNORE_COST = re.compile(r"(?:不看|不计|不算|忽略|不考虑|先不核)(?:价格|费用|报价|成本|预算)|仅?只看(?:工期|进度)")
_CLEAR = re.compile(r"(?:取消|删除|清空|撤销|去掉|清除|重置)(预算|价格|费用|报价|单价|转场费)")
_KEEP = re.compile(r"(?:预算|费用|报价|单价|转场费|价格)(?:都|仍)?(?:不变|照旧|沿用|保持不变|同前|不动)|(?:沿用|保留)(?:原|原来|之前)?(?:预算|报价|单价|价格)")


def subject(q):
    """调出来源只限定候选作业，不能被识别为目标里程碑。"""
    return _SIDE.sub("", _DONOR.sub("", q))


def _cost_params(q, p):
    rate = dict(p.get("cost", {}))
    p.pop("skip_price", None)
    if _IGNORE_COST.search(q):
        p["skip_price"] = True
    for k in _CLEAR.findall(q):
        if k == "预算":
            rate.pop("limit", None)
        elif k == "转场费":
            rate.pop("move", None)
        else:
            rate = {k:v for k,v in rate.items() if k in ("limit", "currency")}
    s = _KEEP.sub("", _CLEAR.sub("", _IGNORE_COST.sub("", q)))
    if "预算" in s and re.search("一半|减半", s):
        if "limit" not in rate or re.search("预算[^,。]*[0-9]", s):
            return "缺少唯一的原预算或新上限。" + PRICE_EXAMPLE
        rate["limit"] = str(Decimal(rate["limit"]) / 2)
        s = re.sub(r"预算[^,。]*?(?:一半|减半)", "", s)
    s = re.sub(PRICE + CURRENCY + "预算", r"预算\1\2", s)
    if re.search(CURRENCY+r"(?:/|每|一天|一台|一个|一人|一小时)", s):
        return "请按借期总预算、一次转场总价、每人每天和每台每天的口径报价，不混用时间单位。"
    count = 0
    for key, label in _LABELS.items():
        hits = re.findall("(?:" + label + ")" + _SET + PRICE + CURRENCY, s, re.I)
        if not hits:
            if re.search(label, s) and not re.search(r"预算(?:内|够|是否|能否|超|还|吗|呢)", s):
                return "未能确认新的报价或预算。" + PRICE_EXAMPLE
            continue
        value, unit = hits[0]
        unit = {"人民币":"CNY", "元":"CNY", "美元":"USD", "奈拉":"NGN"}.get(unit, unit.upper())
        if len(hits) > 1 or rate.get("currency", unit) != unit:
            return "包含重复报价或币种不一致，未合计。" + PRICE_EXAMPLE
        rate.update(currency=unit)
        rate[key] = value
        count += 1
    if count != len(re.findall(PRICE + CURRENCY, s, re.I)):
        return "有未能对应的价格。" + PRICE_EXAMPLE
    if rate.keys()-{"currency"}:
        p["cost"] = rate
    else:
        p.pop("cost", None)
    return None


def _priced(item, rate):
    terms = {"labor": ("人工", item["people"]*item["days"]), "machine": ("设备", item["machines"]*item["days"]),
             "move": ("转场", 1)}
    missing = [name for key, (name,n) in terms.items() if n and key not in rate]
    subtotal = sum((Decimal(rate[k])*n for k, (_,n) in terms.items() if n and k in rate), Decimal(0))
    unit = rate["currency"]
    expr = " + ".join(f'{name} {n}×{rate[k]}' for k,(name,n) in terms.items() if n and k in rate)
    text = f"{expr} = {subtotal} {unit}" if expr else "尚无已知费用"
    over = "limit" in rate and subtotal > Decimal(rate["limit"])
    if "limit" in rate:
        text += f'，预算 {rate["limit"]} {unit}'
    if missing:
        text += "，待核" + "、".join(missing) + "费用"
    if over:
        text += "。已知费用已超预算"
    elif "limit" not in rate or missing:
        text += "。不能判定预算是否满足"
    else:
        text += "。所列三项未超预算"
    item["cost"] = dict(**rate, subtotal=str(subtotal), missing=missing,
                        over=over, complete=not missing and "limit" in rate)
    if over:
        item["cost"]["over_by"] = str(subtotal - Decimal(rate["limit"]))
    item["cost_note"] = text + "。仅计借调期增量假设，不含窝工、机会损失等其他费用。"
    if over or missing or "limit" not in rate:
        item.update(ok=False, status=item["status"] + ("，超预算" if over else "，费用待核"))


def known(p):
    fields = [f"{p[k]}{unit}" for k,unit in [("people","人"),("machines","台"),("days","个工作日")] if k in p]
    if p.get("source"):
        fields.insert(0,"调出 "+p["source"])
    r = p.get("cost", {})
    fields += [f"{name}{r[k]} {r['currency']}" for k,name in
               [("limit","预算"),("labor","每人每天"),("machine","每台每天"),("move","转场费")] if k in r]
    return "已知假设为" + "、".join(fields) + "。" if fields else ""


def parameters(q, old):
    """只覆盖已明确变更的字段。当前投入变化使两面产能依据失效，支持逐条补齐。"""
    from copy import deepcopy
    compact = re.sub(r"\s+", "", q)
    compact = re.sub(r"预算(?!不变)(?:上调至|加至|提升至|增加至|调整到|调整为)", "预算", compact)
    p = deepcopy(old or {})
    p.pop("error", None)
    p.pop("changed_source", None)
    def error(msg):
        return {**p, "error": msg}
    src = _DONOR.findall(q)
    side = _SIDE.findall(q)
    if (len(src)>1 or len(side)>1 or
            re.search(r"从(?!哪|左侧|右侧)[^,。?]{1,20}[借调]", compact) and not src):
        return error("请指定本批次的调出作业编号，或从候选段中选择。")
    if src or side:
        key, value = ("source", src[0]) if src else ("side", side[0])
        if (p.get("source") or p.get("side")) and value.casefold() != p.get(key,"").casefold():
            p = {"changed_source": True}
        p[key] = value
    people = re.findall(r"(\d+)(?:个?人|名工人|名工)", compact)
    machines = re.findall(r"(\d+)台", compact)
    days = _DAYS.findall(compact)
    if not days and old is not None and SHORT.fullmatch(compact):
        days = re.findall(r"(\d+)(?:个?工作日|天|日)", compact)
    rates = _RATE.findall(compact)
    if re.search(r"(?:人数|台数)(?:改为|改成|换成|调整为|减至|降为|为|只剩)?\d+(?![\d人台名])", compact):
        return error("请确认变更后的人数或台数，例如 3 人或 2 台。")
    if (any(len(x)>1 for x in (people, machines, days)) or len(rates)!=len({r[0] for r in rates})
            or re.search(r"[-.]\d+(?:个?人|台|名工|个?工作日|天)|(?:调入|调出)[^,。]{0,8}[-+]\d",compact)):
        return error("请一次试算一组非负整数人机、两段非负日产及正整数工作日。")
    if re.search(r"(?:借调?|借期|调|改成|改为)[^,。?]{0,5}\d+(?:个?工作日|天|日)(?:半|多|左右|至|或)|(?:借调?|借期)(?:半天|几天|\d+[-至到~]\d+天)", compact):
        return error("借期不唯一或不是整数，请确认 1 至 365 个工作日。")
    if days:
        if not 1 <= int(days[0]) <= 365:
            return error("借调时间请填写 1 至 365 个工作日。")
        p["days"] = int(days[0])
    elif re.search(r"(?:借调?|调|借用|借期)(?:改为|改成)?[-+]?\d+(?:[.]\d+)?(?:周|月|小时|个?自然日|个?星期)", compact):
        return error("借期单位不明确，请确认 1 至 365 个工作日。")
    old_counts = (p.get("people"),p.get("machines"))
    relative = CHANGE.search(compact)
    if relative:
        if not relative[1]:
            for k in ("rates","rate_units","units","machines"):
                p.pop(k,None)
            p["confirm_rates"] = True
            return error("原人机和日产假设失效。请确认剩余设备台数及两段新日产。")
        k = "machines" if relative[2]=="台" else "people"
        if k not in p:
            return error("原人机和日产假设失效。请确认剩余配置及两段新日产。")
        amount = p[k] + (1 if relative[0].startswith(("增加","多")) else -1)*int(relative[1])
        if amount < 0:
            return error("调整量超过原投入，请确认剩余人机。")
        if k == "people":
            people = [str(amount)]
        else:
            machines = [str(amount)]
    if people or machines:
        for k, values in [("people",people),("machines",machines)]:
            if values:
                p[k] = int(values[0])
        if not 0 < p.get("people",0) + p.get("machines",0) <= 100000:
            return error("请核实人数和设备台数。")
        p["cap"] = "最多" in compact
        if (p.get("people"),p.get("machines")) != old_counts:
            for k in ("rates","units","rate_units"):
                p.pop(k,None)
            if old_counts != (None,None) or old and old.get("cost"):
                p["confirm_rates"] = True
    price_change = COST.search(compact) or _IGNORE_COST.search(compact)
    if price_change:
        reason = _cost_params(compact, p)
        if reason:
            p["price_error"] = reason
        elif re.search(r"恢复|取消|清空|撤销|\d+(?:元|美元|人民币|奈拉|CNY|USD|NGN)", compact, re.I):
            p.pop("price_error", None)
    elif p.get("skip_price"):
        p.pop("skip_price")
    if re.search(r"(?:产能|日产|工效)(?:还|暂时|仍然|暂|均)?(?:不明|未知|未定|待核|不确定|没定|变了|有变化|待确认)", compact):
        for k in ("rates","units","rate_units"):
            p.pop(k,None)
        p["confirm_rates"] = True
    if rates:
        for k,v,u in rates:
            p.setdefault("rates", {})[k] = float(v)
            if u:
                p.setdefault("rate_units", {})[k] = p6ext.norm_unit(re.sub(r"(?:/|每)(?:天|日|d|day)$", "", u, flags=re.I))
            else:
                p.get("rate_units",{}).pop(k,None)
        p["units"] = list(p.get("rate_units",{}).values())
    elif re.search(r"(?:日产|工效)(?:调整|改|变|为|降|升|仍为|到|[-+\d])",compact):
        return error("请确认调入及调出段各自的日产和单位。")
    if p.get("rates") or p.get("confirm_rates"):
        missing = [name for k,name in (("people","人数"),("machines","设备台数"),("days","借用工作日")) if k not in p]
        missing.extend(k+"段日产" for k in ("调入","调出") if k not in p.get("rates",{}))
        if missing:
            return error(("原人机和日产假设失效。" if p.get("confirm_rates") else "")+"请补充"+"、".join(missing)+"，再联动复算。")
        if p.get("cap"):
            return error("请确认具体人机数，投入上限不能直接作为日产依据。")
        p.pop("confirm_rates",None)
    if p.get("price_error") and not p.get("skip_price"):
        return error(p["price_error"])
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
            if (not r["team"] or r["batch"] != report["batch"] or not report["as_of"]
                    or r["stopped"] or not r["staff"] or r["day"] < report["as_of"] or
                    r["machines"] and (len(r["classes"]) != 1 or not r["classes"][0])):
                continue
            if not r["trades"] or not all(name for name, count in r["trades"]):
                continue
            # 同档实绩须来自同一段。同一天、不同段的投入不拼成一个班组样本。
            groups[r["team"], c, r["classes"], r["staff"], r["machines"], r["trades"]].append(r)
    profiles = []
    for (team, code, classes, staff, machines, trades), days in groups.items():
        if len({d["day"] for d in days}) < 2:
            continue
        low = float(min(r["qty"] for r in days))
        if low > 0:
            profiles.append(dict(team=team, code=code, classes=classes, people=staff, machines=machines,
                                 rate=low, n=len(days), trades=dict(trades), days=sorted(d["day"] for d in days)))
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
            if any(k in p and (n > p[k] if p.get("cap") else n != p[k])
                   for k,n in (("people",a),("machines",b))):
                continue
            equip = "、".join(high["classes"]) or "无机械"
            pairs.append(dict(people=a, machines=b, incoming=high["rate"], outgoing=low["rate"],
                              sample_team=high["team"], sample_batch=report["batch"],
                              samples=[dict(code=r["code"], days=r["days"], rate=r["rate"]) for r in (high,low)],
                              basis=f'近 28 天{high["team"]} · {equip}。仅作历史参照，调出段实际单位及可借余量待核。{("借用"+trades+"。") if trades else ""}假设调前调出段 {high["people"]} 人 {high["machines"]} 台'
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
        if f > before[c][1] + 1e-7:
            item = dict(code=c, name=node_field.title(acts[c]), before=prev, after=now, loss=round(f-before[c][1], 4))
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
    delta = fw[target][1] - (date.fromisoformat(due)-net["as_of"]).days
    line_loss = max(f for _, f in fw.values()) - max(f for _, f in before.values())
    status = ("其他里程碑推迟" if blocked else "全线推迟" if line_loss > 1e-7
              else "目标仍晚" if delta > 1e-7 else "节点按期")
    return dict(**spec, days=n, delta=round(delta, 4), donor_loss=round(fw[d][1]-before[d][1], 4),
                line_change=round(line_loss, 4), source_code=d, source=donor["name"], start=_date(net, days[0]), end=_date(net, days[n-1]),
                donor_before=_date(net, before[d][1]), donor_after=_date(net, fw[d][1]),
                receiver_before=_date(net, before[c][1]), receiver_after=_date(net, fw[c][1]),
                status=status, ok=status == "节点按期", finish=finish, project=project, blocked=blocked,
                works_count=len(works), works=sorted(works, key=lambda r:r["after"]))


def _check_retained_rate(net, acts, before, target, due, c, donor, r, volume, unit):
    """另测调出段保留产能。最多二分到十分位并实际重排核对，不将工期余量认作可调人员。"""
    if not r["ok"] or not (r["works_count"] or r["donor_loss"] > 0):
        return
    d = donor["code"]
    ceiling = floor(10 * donor["qty"] / net["nodes"][d]["dur"] + 1e-8)
    left = floor(10*r["outgoing"]) + 1
    spec = {k:r[k] for k in ("people", "machines", "incoming", "basis")}

    def trial(k):
        return _run(net, acts, before, target, due, c, donor, dict(spec, outgoing=k/10), r["days"], volume)

    def held(x):
        return x and x["ok"] and not x["works_count"] and x["donor_loss"] <= 0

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
    n = prior["works_count"] + int(prior["donor_loss"] > 0) + len(prior["blocked"])
    text = f'如需同时守住其他作业完工日，调出段保留日产 {left/10:g} {unit} 时复算通过'
    if n:
        text += f'，降至 {(left-1)/10:g} {unit} 时仍有 {n} 项推迟'
    r["guard"] = dict(rate=left/10, lower=(left-1)/10, delayed=n, text=text+"。保留产能需另行确认。")


def compare(conn, net, acts, ext, states, today, target, due, c, calc, p, urgent):
    unit = quantity(ext.get(c, {}))[1]
    result = dict(sources=[], options=[], receiver=node_field.title(acts[c]), unit=unit, milestone_count=0,
                  note="以相同到场和交面条件下不借调为对照。取最早共同工作日，其余时间按计划量除以工期折算。人机余量、机型工种、转场耗时和开工条件须现场核实。")
    def done(summary):
        pending = known(p) if not result["options"] else ""
        inputs = {k:p[k] for k in ("people","machines","days","rates","cost","skip_price") if k in p}
        if p.get("source"):
            inputs["source_code"] = p["source"]
        elif result["options"] and p.get("rates"):
            inputs["source_code"] = result["options"][0]["source_code"]
        if p.get("changed_source"):
            summary = "已更换调出段，未沿用原段人机、产能和报价。" + summary
        return dict(result, summary=summary + pending, inputs=inputs)
    if calc["arrival"]["kind"] == "pending":
        return done("到场日期未定，暂不计算借调。" + calc["arrival"]["reason"])
    if p.get("error") and not p.get("confirm_rates"):
        return done(p["error"])
    if p.get("cost") and not p.get("skip_price"):
        result["note"] += "取得人机与日产依据后再核实单价和费用范围。"
    if calc["delayed"]["delta"] <= 0:
        return done("按本轮条件试算，目标可按期。先核实交接，暂不建议抽调其他段资源。")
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
    if p.get("error"):
        return done(p["error"])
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
    if p.get("skip_price"):
        result["note"] += "本轮只比较工期，保留原报价参数，未判断费用可行性。"
        for item in rows:
            item.update(ok=False, status=item["status"]+"，仅核工期")
    elif p.get("cost"):
        for item in rows:
            _priced(item, p["cost"])
    result["note"] += "日期按整日显示，是否推迟按取整前的排程判断。末次借用收工后还回，次日起恢复原计划日产，未计转场耗时。"
    from . import recovery_memory
    codes = {c, *(item["source_code"] for item in rows)}
    holds = recovery_memory.holds(conn, net["import"]["project_id"], [{"activity_code": k} for k in codes])
    for item in rows:
        item["return_on"] = (date.fromisoformat(item["end"])+timedelta(days=1)).isoformat()
        item["limits"] = list(urgent or []) + [
            ("调出段 " if reason.startswith(item["source_code"]+" ") else "调入段 ")+reason
            for reason in holds if reason.startswith((c+" ", item["source_code"]+" "))]
        if item["limits"]:
            item["ok"] = False
            item["status"] += "，仅供试算"
    rows.sort(key=lambda r:(not r["ok"],bool(r["limits"]),len(r["blocked"]),r["project"],r["finish"] if not r["ok"] else "",
                            r["machines"]*r["days"],r["people"]*r["days"],r["days"],r["donor_after"]))
    result["options"] = rows[:3]
    r = rows[0]
    donor = next(item for item in choices if item["code"] == r["source_code"])
    _check_retained_rate(net, acts, before, target, due, c, donor, r, volume, unit)
    result.pop("window", None)
    head = f'从{r["source"]} 调 {r["people"]} 人、{r["machines"]} 台，借 {r["days"]} 个工作日'
    if r["limits"]:
        return done("、".join(r["limits"])+"。开工条件未满足，仅作数学试算，不建议借调。"+head+"，"+r["status"]+"。")
    if p.get("skip_price"):
        return done(f"只比较工期。{head}，{r['status']}。")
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
        lines.append(f'节点偏差 {r["delta"]:+g} 天，调出段推迟 {r["donor_loss"]:g} 天。{r["return_on"]} 起归还。')
        if r["limits"]:
            lines.append("未消除的限制 · " + "、".join(r["limits"]))
        if "cost_note" in r:
            lines.append(r["cost_note"])
        if "guard" in r:
            lines.append(r["guard"]["text"])
    return "\n".join(filter(None, [*lines, tr["note"]]))
