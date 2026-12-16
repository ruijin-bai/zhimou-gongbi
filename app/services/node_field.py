"""节点问答的现场依据。仅对明确归属到作业的实绩与当日投入作陈述。"""
import re
from collections import defaultdict
from datetime import timedelta

from ..db import all_, loads
from . import act_names, features, gate, slow_diag
from .node_scenario import quantity


def title(a):
    name = a["name"].strip()
    if name.lower() == "slope protection completion":
        return "边坡防护完成"
    side = re.fullmatch(r"(Slope Protection|Slope Drain|Kerb|Earth Shoulder)\s*-\s*(Right|Left)-Hand Side\s*-\s*(CH.+)", name, re.I)
    if side:
        work = {"slope protection": "护坡", "slope drain": "边坡排水", "kerb": "路缘石", "earth shoulder": "土路肩"}
        return ("右侧" if side[2].lower() == "right" else "左侧") + work[side[1].lower()] + " " + side[3]
    if name.lower() == "concrete-filled geotextile mattress":
        return "模袋混凝土"
    return act_names.label(a["code"], name).removesuffix(act_names.MISSING_TAG)


def progress(a, st, ext, dd):
    facts = []
    if a["act_finish"]:
        facts.append(f'P6 实际完成 {a["act_finish"]}')
    elif st.get("pct") is not None:
        source = "港湾核定" if st["pct_status"] == "approved" else "分包自报"
        facts.append(f'{st["pct_date"]} {source}累计 {st["pct"]:g}%')
    elif a["act_start"] or a.get("phys_pct"):
        facts.append(f'P6 截至 {dd} 已开工' + (f'，完成 {a["phys_pct"]:g}%' if a.get("phys_pct") else ""))
    for group in st.get("quantities", []):
        for label, key in (("核定", "qty_approved"), ("自报", "qty_self")):
            if group[key] is not None:
                facts.append(f'数据日期以来{label} {group[key]:g} {group["unit"] or "单位待核"}')
    q, u, rate = quantity(ext)
    text = "，".join(facts) or "进度待现场核实"
    if q:
        text += f"。计划 {q:g} {u}" + (f"，{rate:g} {u}/天" if rate else "")
    return text


def resources(conn, imp, today, codes):
    daily = defaultdict(list)
    start = max(str(today - timedelta(days=13)), imp["data_date"])
    rows = all_(conn, """SELECT log_date,status,content_json FROM logs WHERE project_id=? AND mode='ai'
                 AND (EXISTS (SELECT 1 FROM log_plan_basis b JOIN p6_imports i ON i.id=b.import_id
                                 WHERE b.log_id=logs.id AND i.project_id=logs.project_id AND i.is_current=1)
                       OR (NOT EXISTS (SELECT 1 FROM log_plan_basis b WHERE b.log_id=logs.id)
                           AND (SELECT COUNT(*) FROM p6_imports i WHERE i.project_id=logs.project_id)<=1))
                         AND period='day' AND status IN ('approved','submitted') AND submitted_at>=?
                 AND log_date BETWEEN ? AND ? ORDER BY log_date DESC,id DESC""",
                (imp["project_id"], imp["imported_at"], start, str(today)))
    for r in rows:
        body = loads(r["content_json"], {}) or {}
        tasks = {w.get("activity_code") for key in ("works", "progress", "issues") for w in body.get(key) or []}
        for c in tasks.intersection(codes):
            daily[c, r["log_date"]].append((body if tasks == {c} else {}, r["status"]))
    out = {}
    for (c, day), items in daily.items():
        if c in out or len(items) != 1:
            continue
        body, status = items[0]
        people = slow_diag.resource_count(body.get("labor"))
        machines = slow_diag.resource_count(body.get("machinery"))
        values = []
        if people is not None:
            values.append(f"{people} 人")
        if machines is not None:
            values.append(f"{machines} 台")
            if any(re.search("停机|故障|维修|闲置", str(x.get("status"))) for x in body["machinery"]):
                values.append("含非运行设备")
        if values:
            source = "港湾核定" if status == "approved" else "分包自报"
            out[c] = f"{day} {source} " + "、".join(values)
    return out


_LABELS = dict(drawing="图纸会审", scheme="方案审批", disclosure="技术安全交底", resources="人机到位",
               material="材料到场及复试", prev_done="前道验收", qc_points="开工前质控点")


def conditions(conn, imp, today, acts, focus, states):
    pid = imp["project_id"]
    if not features.enabled(conn, pid, "gate"):
        return "开工条件模块未启用，请现场确认。", []
    ctx = gate.Ctx(conn, pid, list(acts.values()), today)
    ctx.logmax = {c: st["pct"] for c, st in states.items() if st.get("pct") is not None and st.get("pct_status") == "approved"}
    cat = gate.classify_all(conn, pid, [focus], allow_ai=False)[focus["code"]]["category"]
    buckets = defaultdict(list)
    for r in gate.conditions(ctx, focus, cat):
        status = r["effective"]
        if r["conflict"]:
            status = "conflict"
        elif (r["manual"] and (r["manual"]["at"] or "") < imp["imported_at"]
              or r["key"] == "prev_done" and r["source"] == "auto" and status == "missing"):
            status = "unknown"
        label = _LABELS.get(r["key"], gate.gap_name(r["label"]))
        if status not in ("ready", "na"):
            owner = " · ".join(filter(None, [(r["owner"] or {}).get("name"), r["due_date"]]))
            if owner:
                label += f"（{owner}）"
        buckets[status].append(label)
    pieces, urgent = [], []
    for key, label in (("blocked", "受阻"), ("conflict", "结论冲突"), ("missing", "缺项"), ("unknown", "待核")):
        if buckets[key]:
            pieces.append(label + " " + "、".join(buckets[key]))
            if key != "unknown":
                urgent.extend(buckets[key])
    return "。".join(pieces) or "清单已具备或不适用，开工前由现场复核。", urgent
