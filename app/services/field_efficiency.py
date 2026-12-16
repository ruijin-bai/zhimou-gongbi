"""现场人机与产出核对。只读有效实绩，未将周量摊回每天，也不估算班组工时。"""
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from math import isfinite

from ..db import all_, loads, one
from . import p6, progress, slow_diag


def periods(today, current=False):
    start = today - timedelta(days=today.weekday() + (0 if current else 7))
    end = today if current else start + timedelta(days=6)
    return [(str(start - timedelta(days=i)), str(end - timedelta(days=i))) for i in (7, 0)]


def _num(x):
    return type(x) in (float, int) and isfinite(x) and 0 <= x <= 1e12


def submitted_unit(r):
    """提交版本可早于审核版本。缺提交凭据的存量单不得借用账号现单位。"""
    if r.get("unit_source") == "主管核正" and r.get("status") == "approved":
        return (r.get("unit_company") or "").strip()
    version = r.get("unit_version")
    if (r.get("unit_role") != "tech" or not r.get("unit_source") or not r.get("submitted_at")
            or not isinstance(version, int) or not 0 < version <= r["version"]):
        return ""
    return (r.get("unit_company") or "").strip()


def progress_units(conn, pid, start, end):
    """仅提取现行批次有效进度。空单位随记录保留，遇到混报不能据此判定唯一单位。"""
    imp = p6.current_import(conn, pid)
    observations = defaultdict(list)
    if not imp:
        return observations
    single = not one(conn, "SELECT 1 FROM p6_imports WHERE project_id=? LIMIT 1 OFFSET 1", (pid,))
    for r in all_(conn, """SELECT DISTINCT p.activity_code, p.log_date, l.id, l.submitted_at, l.version, l.status,
              l.unit_role,l.unit_source,l.unit_version,l.unit_company
          FROM log_progress p JOIN logs l ON l.id=p.log_id AND p.project_id=l.project_id
          LEFT JOIN log_plan_basis b ON b.log_id=l.id
          WHERE p.project_id=? AND p.voided_at IS NULL AND l.mode='ai' AND l.status IN ('submitted','approved')
          AND (p.qty IS NOT NULL OR p.pct IS NOT NULL) AND p.log_date BETWEEN ? AND ?
          AND l.log_date<=p.log_date AND p.log_date=COALESCE(l.period_end,l.log_date)
          AND l.submitted_at>=? AND (b.import_id=? OR (b.import_id IS NULL AND ?))""",
          (pid, start, end, imp["imported_at"], imp["id"], single)):
        observations[r["activity_code"]].append((r["log_date"], r["submitted_at"], submitted_unit(r)))
    return observations


def alert_units(conn, pid, alerts, observed):
    """按预警首判时可见的作业样本关联原单位。多家参与时只列有本预警主送原单的相关单位。"""
    addressed = defaultdict(set)
    for x in all_(conn, """SELECT company,src_id FROM sub_letters WHERE project_id=? AND src_type='alert'
             AND area='progress' AND issued_at IS NOT NULL""", (pid,)):
        addressed[x["src_id"]].add(x["company"])
    result = {}
    for alert in alerts:
        first = alert["first_detected"]
        cutoff = min(first[:10], alert["as_of"][:10] or first[:10])
        teams = {team for day, submitted, team in observed.get(alert["activity_code"], ())
                 if day <= cutoff and submitted <= first}
        result[alert["id"]] = teams if len(teams) == 1 and "" not in teams else teams & addressed[alert["id"]]
    return result


def _day(r, code, unit):
    data = loads(r["content_json"], {}) or {}
    detail = data.get("progress") or []
    if any(w.get("activity_code") != code for k in ("works", "progress", "issues") for w in data.get(k) or []):
        return "多作业或归属不清"
    if not detail or any((w.get("unit") or "").strip() != unit or not _num(w.get("qty")) for w in detail):
        return "日量或单位待核"
    labor, equipment = data.get("labor"), data.get("machinery")
    staff = slow_diag.resource_count(labor)
    machines = slow_diag.resource_count(equipment)
    if staff is None or machines is None or staff > 100000 or machines > 100000:
        return "人机未核清或沿用昨日"
    classes = tuple(sorted({x.get("name", "").strip() for x in equipment if int(float(x["count"]))}))
    trades = Counter()
    for x in labor:
        if int(float(x["count"])):
            trades[str(x.get("trade") or x.get("name") or "").strip()] += int(float(x["count"]))
    return dict(day=r["log_date"], id=r["id"], staff=staff, machines=machines, classes=classes, trades=tuple(sorted(trades.items())),
                qty=sum(Decimal(str(w["qty"])) for w in detail),
                stopped=any(x.get("status") in ("故障", "停机", "维修", "闲置") for x in equipment))


def collect(conn, pid, windows, *, include_previous=False):
    """按同一作业、原单位、分包、自然周归组。每份日报的人机数最多使用一次。"""
    start, end = windows[0][0], windows[-1][1]
    imp = p6.current_import(conn, pid)
    single = not one(conn, "SELECT 1 FROM p6_imports WHERE project_id=? LIMIT 1 OFFSET 1", (pid,))

    def same_plan(row):
        # 旧记录仅在单计划、提交时间可核对时兼容。秒级时间无法证明同码日志属于哪个修订版。
        return (row["submitted_at"] or "") >= imp["imported_at"] and (
            row["batch"] == imp["id"] or (row["batch"] is None and single))

    acts = {a["code"]: a for a in p6.current_activities(conn, pid) if not a["is_milestone"]}
    records = all_(conn, """SELECT p.activity_code code,p.unit,p.qty,p.pct,p.log_date stamp,l.id,
           l.log_date,l.period_end,l.period,l.status,l.author_id,l.unit_company,l.unit_owner,l.unit_role,l.unit_source,
           l.unit_version,l.submitted_at,l.version,b.import_id batch
           FROM log_progress p JOIN logs l ON l.id=p.log_id AND l.project_id=p.project_id
           LEFT JOIN log_plan_basis b ON b.log_id=l.id
           WHERE p.project_id=? AND p.voided_at IS NULL AND l.mode='ai'
           AND l.status IN ('approved','submitted') AND p.log_date BETWEEN ? AND ?
           ORDER BY p.log_date,l.id,p.id""", (pid, start, end))
    from .xlsx_evidence import pending_inputs
    pending = pending_inputs(conn, pid, start, end)
    daily = defaultdict(list)
    for r in all_(conn, """SELECT l.id,l.log_date,l.author_id,l.content_json,l.submitted_at,l.version,l.status,b.import_id batch,
            l.unit_company,l.unit_owner,l.unit_role,l.unit_source,l.unit_version
            FROM logs l LEFT JOIN log_plan_basis b ON b.log_id=l.id
            WHERE l.project_id=? AND l.mode='ai' AND l.period='day' AND l.status IN ('submitted','approved')
            AND l.log_date BETWEEN ? AND ? ORDER BY l.log_date,l.id""", (pid, start, end)):
        daily[r["author_id"]].append(r)
    groups, skipped = {}, Counter()
    percentages = defaultdict(set)
    for r in records:
        code = r["code"]
        if code not in acts:
            skipped["作业不在现行计划"] += 1
            continue
        if not same_plan(r):
            skipped["提交时计划批次待核"] += 1
            continue
        ix = next((i for i, (s, e) in enumerate(windows) if s <= r["stamp"] <= e), None)
        if ix is None:
            continue
        lo, hi = r["log_date"], r["period_end"] or r["log_date"]
        if lo < windows[ix][0] or not lo <= r["stamp"] <= hi or r["stamp"] != hi or hi > windows[ix][1]:
            skipped["跨期或未完周期"] += 1
            continue
        if r["status"] == "approved" and _num(r["pct"]) and r["pct"] <= 100:
            percentages[code, r["stamp"]].add(r["pct"])
        company = submitted_unit(r)
        unit = (r["unit"] or "").strip()
        if not unit or not _num(r["qty"]):
            skipped["工程量或单位待核"] += 1
            continue
        key = (company, code, unit, ix, 0 if company else r["author_id"])
        groups.setdefault(key, []).append(r)

    # 人机按分包和日期去重。同一分包在同一作业上有多个填报人时，不能认定投入互相独立。
    data, samples = {}, defaultdict(list)
    for (company, code, unit, ix, author), group in groups.items():
        refs, seen, days, reasons = set(), set(), [], set()
        versions = {}
        approved, reported = Decimal(0), Decimal(0)
        if not company:
            reasons.add("分包归属待核")
        # 同一份日报可以有同一作业的多段原行。先核同一日志合计，人机只核一次。
        # 同日不同填报人仍须分别识别，不在此合并。
        by_log = {}
        for row in group:
            item = by_log.setdefault(row["id"], {**row, "qty": Decimal(0)})
            item["qty"] += Decimal(str(row["qty"]))
        for r in by_log.values():
            refs.add(r["id"])
            versions[r["id"]] = r["version"]
            if r["status"] == "submitted":
                reported += r["qty"]
                reasons.add("含自报量")
            else:
                approved += r["qty"]
            # 同一账号转岗后可以同日另建新单。日报仅对自己核人机，周单仅取该建单身份的日单。
            subset = [d for d in daily[r["author_id"]] if
                      (d["id"] == r["id"] if r["period"] == "day" else
                       r["log_date"] <= d["log_date"] <= (r["period_end"] or r["log_date"])
                       and d["unit_owner"] == r["unit_owner"] and d["unit_role"] == r["unit_role"])]
            if not subset:
                reasons.add("无同源日明细")
                continue
            observed = []
            for day in subset:
                source = loads(day["content_json"], {}) or {}
                if r["period"] == "week" and not any(w.get("activity_code") == code for k in ("works", "progress")
                                                      for w in source.get(k) or []):
                    continue
                if not company or submitted_unit(day) != company:
                    reasons.add("日明细单位归属待核")
                    continue
                if not same_plan(day) or day["submitted_at"] > r["submitted_at"]:
                    reasons.add("日明细版本待核")
                    continue
                refs.add(day["id"])
                versions[day["id"]] = day["version"]
                if day["log_date"] in seen:
                    reasons.add("同日重复或多人合报")
                seen.add(day["log_date"])
                item = "分段余量待核，人机归属不清" if day["id"] in pending else _day(day, code, unit)
                if isinstance(item, str):
                    reasons.add(item)
                else:
                    observed.append(item)
            if not observed or sum(x["qty"] for x in observed) != r["qty"]:
                reasons.add("日量不能对回核定量")
            days.extend(observed)
        if not days or not sum(d["staff"] for d in days):
            reasons.add("无有效人日")
        last = group[-1]["stamp"]
        pct_values = {r["pct"] for r in group if r["stamp"] == last and r["status"] == "approved" and _num(r["pct"]) and r["pct"] <= 100}
        conflict = len(percentages[code, last]) > 1
        pct = next(iter(pct_values)) if company and len(pct_values) == 1 and not conflict else None
        act = acts[code]
        plan = None
        if imp.get("data_date") and imp["data_date"] <= last and act.get("phys_pct") is not None:
            plan = progress.planned_pct(act, date.fromisoformat(last), date.fromisoformat(imp["data_date"]))
        key = (company, code, unit, author)
        staff = sum(d["staff"] for d in days) if not reasons else None
        machines = sum(d["machines"] for d in days) if not reasons else None
        if not reasons:
            samples[code, unit].extend(dict(d, team=company, batch=imp["id"], sources=sorted(refs)) for d in days)
        data.setdefault(key, [None, None])[ix] = dict(
            date=last, approved=float(approved) if any(r["status"] == "approved" for r in group) else None,
            reported=float(reported) if any(r["status"] == "submitted" for r in group) else None,
            rate=round(float(approved / staff), 6) if staff else None,
            people=staff, machines=machines, days=len(days) if not reasons else None, refs=sorted(refs),
            reasons=sorted(reasons), pct=pct, plan=round(plan, 2) if plan is not None else None, conflict=conflict,
            versions=versions,
            daily=[dict(id=d["id"], day=d["day"], qty=float(d["qty"]), people=d["staff"], machines=d["machines"])
                   for d in days] if not reasons else [],
            gap=round(pct-plan, 2) if pct is not None and plan is not None else None)
    rows = []
    for (team, code, unit, author), (old, cur) in data.items():
        if not cur:
            if not include_previous:
                continue
            cur = dict(date=None, approved=None, reported=None, rate=None, people=None, machines=None,
                       days=None, refs=[], versions={}, daily=[], reasons=["本期无同口径数量，不能按零计算"],
                       pct=None, plan=None, conflict=False, gap=None)
        flags = []
        if cur["conflict"]:
            flags.append("同日完成率冲突")
        if cur["pct"] is not None and cur["plan"] is not None and cur["pct"] < cur["plan"]:
            flags.append("完成率低于计划")
        if old and old["pct"] is not None and cur["pct"] is not None:
            if cur["pct"] < old["pct"]:
                flags.append("完成率回调")
            elif cur["approved"] and cur["pct"] == old["pct"]:
                flags.append("有核定量但完成率持平")
        if old and old["gap"] is not None and cur["gap"] is not None and cur["gap"] < min(0, old["gap"]):
            flags.append("较前期落后幅度扩大")
        if old and old["rate"] is not None and cur["rate"] is not None:
            if cur["rate"] < old["rate"] and cur["people"] > old["people"]:
                flags.append("增投人日但单位产出下降")
            elif cur["rate"] < old["rate"]:
                flags.append("单位产出下降")
        a = acts[code]
        rows.append(dict(team=team or "分包待核", code=code, unit=unit, name=a["name"], section=a["wbs_path"],
                         old=old, now=cur, flags=flags, peers=0, lowest=False, most=False))
    peers = defaultdict(list)
    for row in rows:
        if row["now"]["rate"] is not None:
            peers[row["code"], row["unit"]].append(row)
    for group in peers.values():
        if len(group) < 2:
            continue
        low = min(x["now"]["rate"] for x in group)
        high = max(x["now"]["people"] for x in group)
        for row in group:
            row.update(peers=len(group), lowest=row["now"]["rate"] == low, most=row["now"]["people"] == high)
    rows.sort(key=lambda x: (not (x["most"] and x["lowest"]), -len(x["flags"]), x["code"], x["unit"], x["team"]))
    return dict(rows=rows, windows=windows, skipped=dict(skipped), batch=(imp or {}).get("id"),
                as_of=(imp or {}).get("data_date")), samples


def report(conn, user, current=False):
    """只读重算，不调用模型。经理仅看进度事实，不接收记录缺口或催报。"""
    if user["role"] not in ("eng_sup", "manager"):
        raise PermissionError("仅工程主管和项目经理可核对现场工效")
    conn.execute("SAVEPOINT field_report")
    try:
        data, _ = collect(conn, user["project_id"], periods(date.today(), current), include_previous=True)
    finally:
        conn.execute("RELEASE field_report")
    if user["role"] == "manager":
        data.pop("skipped", None)
    data.update(mode="compare", total=len(data["rows"]), source="现行计划 · 现场实绩")
    return data
