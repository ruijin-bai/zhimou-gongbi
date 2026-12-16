"""按用户给定的限额与单价比较历史整日配置。只算单作业直接费，不做网络重排。"""
from collections import defaultdict
from decimal import Decimal, ROUND_CEILING
import re
from statistics import median

EXAMPLE = "资源比选 A1010，目标100米，限5天，每天最多10人2台，人工100元/人天，机械500元/台天，预算5000元"
NUMBER = r"\d{1,10}(?:\.\d{1,2})?"
UNIT = r"[^,，。；;？?\s]{1,12}"
FORM = re.compile(
    rf"资源比选\s+(?P<code>[\w.-]+)[，,]\s*目标(?P<qty>\d{{1,10}}(?:\.\d{{1,6}})?)(?P<unit>{UNIT})[，,]\s*"
    r"限(?P<days>\d{1,2})天[，,]\s*每天最多(?P<people>\d{1,5})人(?P<machines>\d{1,5})台[，,]\s*"
    rf"人工(?P<labor>{NUMBER})(?P<currency>元|USD|NGN|CNY)/人天[，,]\s*机械(?P<machine>{NUMBER})(?P=currency)/台天"
    rf"(?:[，,]\s*预算(?P<budget>{NUMBER})(?P=currency))?[？?。]?")


def parse(text):
    text = text.strip().rstrip("。?？")
    conservative = text.endswith("，按样本低值")
    m = FORM.fullmatch(text.removesuffix("，按样本低值"))
    if not m:
        return None
    x = {**m.groupdict(), "conservative": conservative}
    for key in ("days", "people", "machines"):
        x[key] = int(x[key])
    if not 1 <= x["days"] <= 60 or not x["people"] or not Decimal(x["qty"]):
        return None
    if not Decimal(x["labor"]) or (x["machines"] and not Decimal(x["machine"])):
        return None
    return x


def _profiles(samples, p):
    groups = defaultdict(list)
    for d in samples:
        if not d["stopped"] and (not d["machines"] or (len(d["classes"]) == 1 and d["classes"][0])):
            groups[d["team"], d["classes"], d["staff"], d["machines"]].append(d)
    profiles = []
    for (team, classes, people, machines), rows in groups.items():
        if not people:
            continue
        output = (min if p["conservative"] else median)(r["qty"] for r in rows)
        if output <= 0:
            continue
        profiles.append(dict(team=team, equipment="、".join(classes) or "无机械", people=people, machines=machines,
                             daily=output, floor=min(r["qty"] for r in rows), count=len(rows),
                             refs=sorted({i for r in rows for i in r["sources"]}),
                             cost=people * Decimal(p["labor"]) + machines * Decimal(p["machine"])))
    return profiles


def _ceil(a, b):
    return int((a / b).to_integral_value(rounding=ROUND_CEILING))


def compare(samples, p, *, stress=True):
    """穷举同一分包同一机型的单配置及双配置组合。固定第一种天数后第二种只需最小补足天数。"""
    target, limit = Decimal(p["qty"]), p["days"]
    profiles = _profiles(samples, p)
    viable = [x for x in profiles if x["people"] <= p["people"] and x["machines"] <= p["machines"]]
    result = dict(params=p, profiles=len(profiles), eligible=len(viable), alternatives=[], loss=None, status="ok")
    if not viable:
        result.update(status="cap" if profiles else "data")
        if profiles:
            best = min(profiles, key=lambda x: (max(0, x["machines"]-p["machines"]), max(0, x["people"]-p["people"]), -x["daily"]))
            result["minimum"] = dict(people=best["people"], machines=best["machines"], team=best["team"])
        return result
    fastest = max(x["daily"] for x in viable)
    result.update(min_days=_ceil(target, fastest), capacity=float(fastest * limit))
    if fastest * limit < target:
        result.update(status="deadline", shortfall=float(target - fastest * limit))
        return result
    budget = Decimal(p["budget"]) if p["budget"] is not None else None
    best = {}
    cheapest = None
    compatible = defaultdict(list)
    for profile in viable:
        compatible[profile["team"], profile["equipment"]].append(profile)
    for a in viable:
        peers = compatible[a["team"], a["equipment"]]
        for b in peers[peers.index(a):]:
            for n in range(1, min(limit, _ceil(target, a["daily"])) + 1):
                m = max(0, _ceil(target - n * a["daily"], b["daily"]))
                if m + n > limit or (a is b and m) or (a is not b and not m):
                    continue
                cost = n * a["cost"] + m * b["cost"]
                cheapest = cost if cheapest is None else min(cheapest, cost)
                if budget is not None and cost > budget:
                    continue
                peak = max(a["machines"], b["machines"])
                keys = {"直接费最低": (cost, n + m, peak), "用时最短": (n + m, cost, peak),
                        "设备峰值最低": (peak, cost, n + m)}
                for label, key in keys.items():
                    if label not in best or key < best[label][0]:
                        best[label] = key, (a, n, b, m, cost)
    if not best:
        result.update(status="budget", required=str(cheapest), gap=str(cheapest - budget))
        return result
    for label, (_, config) in best.items():
        a, n, b, m, cost = config
        match = next((item for item in result["alternatives"] if item[0] == config), None)
        if match:
            match[1]["labels"].append(label)
            continue
        parts = [(a, n)] + ([(b, m)] if m else [])
        staff = sum(x["people"] * k for x, k in parts)
        machines = sum(x["machines"] * k for x, k in parts)
        plan = dict(labels=[label], team=a["team"], equipment=a["equipment"], days=n + m, cost=str(cost),
                    labor_cost=str(staff * Decimal(p["labor"])), machine_cost=str(machines * Decimal(p["machine"])),
                    people_days=staff, machine_days=machines,
                    volume=float(sum(x["daily"] * k for x, k in parts)),
                    low=float(sum(x["floor"] * k for x, k in parts)),
                    steps=[dict(days=k, people=x["people"], machines=x["machines"], rate=float(x["daily"]),
                                days_seen=x["count"], refs=x["refs"]) for x, k in parts])
        result["alternatives"].append((config, plan))
    result["alternatives"] = [x[1] for x in result["alternatives"]]
    if stress and p["machines"]:
        # 在原费用和工期限制下重新求解，避免只从推荐配置中减一台。
        reduced = dict(p, machines=p["machines"] - 1)
        other = compare(samples, reduced, stress=False)
        result["loss"] = dict(status=other["status"], min_days=other.get("min_days"),
                              cost=other["alternatives"][0]["cost"] if other["alternatives"] else None)
    return result
