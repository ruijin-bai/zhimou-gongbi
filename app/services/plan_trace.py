"""从本批 P6 里程碑倒查前置作业。只判断关系可达性，不推算延期或更改计划。"""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import date, timedelta
from graphlib import CycleError, TopologicalSorter

from . import features, gate, p6, plan_insight as plan


def _node(a: dict) -> dict:
    start = a["task_type"] == "TT_Mile"
    return {"code": a["code"], "name": a["name"], "wbs_path": a["wbs_path"], "milestone": bool(a["is_milestone"]),
            "critical": bool(a["is_critical"]), "total_float_d": a["total_float_d"], "done": plan.completed(a),
            "start": a["early_start"], "finish": a["early_finish"], "act_start": a["act_start"], "act_finish": a["act_finish"],
            "date": (a["act_start"] or a["early_start"] or a["early_finish"]) if start else (a["act_finish"] or a["early_finish"])}


def _upstream(preds: dict, target: str) -> tuple[dict, list]:
    # 广度优先，每项只存到目标的一条最短示例链的下一跳；汇合、多重关系和循环均不重复计数。
    links = {target: None}
    queue = deque([target])
    graph = TopologicalSorter()
    while queue:
        code = queue.popleft()
        for rel in preds.get(code, ()):
            pred = rel["pred_code"]
            graph.add(code, pred)
            if pred not in links:
                links[pred] = {k: rel[k] for k in ("succ_code", "kind", "lag_d")}
                queue.append(pred)
    try:
        graph.prepare()
    except CycleError as exc:
        return links, exc.args[1]
    return links, []


def trace(conn, user: dict, import_id: int, code: str = "", days: int = 14) -> dict:
    pid = user["project_id"]
    imp = p6.current_import(conn, pid)
    if not imp or imp["id"] != import_id:
        raise ValueError("P6 计划批次已变化，请刷新计划体检")
    if days not in gate.DAYS_OPTIONS:
        raise ValueError("请选择 7、14 或 21 天")
    acts, rels, ext = plan._network(conn, imp)
    preds = defaultdict(list)
    for r in sorted(rels, key=lambda r: (r["pred_code"], r["kind"], r["lag_d"] or 0)):
        if r["pred_code"] in acts and r["succ_code"] in acts:
            preds[r["succ_code"]].append(r)
    today = date.today()
    now = today.isoformat()
    nodes = [_node(a) for a in acts.values() if a["is_milestone"]]
    nodes.sort(key=lambda m: (m["date"] or "9999", m["code"]))
    if code and (code not in acts or not acts[code]["is_milestone"]):
        raise LookupError("当前计划中未找到该里程碑")
    if not nodes:
        return {"none": True, "reason": "本批次未识别到里程碑，请核对 XER 的作业类型和导出范围。"}
    # 打开时优先看最近的未完、有紧前的完成里程碑，仍可手选起点或历史节点。
    def priority(m):
        return (m["done"], not preds.get(m["code"]), acts[m["code"]]["task_type"] != "TT_FinMile",
                not m["date"] or m["date"] < now, m["date"] or "9999")

    code = code or min(nodes, key=priority)["code"]
    links, cycle = _upstream(preds, code)
    flags = defaultdict(list)
    for check in plan._checks(imp, acts, rels, ext):
        for item in check["_items"]:
            if item["code"] in links:
                flags[item["code"]].append({"key": check["key"], "title": check["title"], "note": item.get("note", "")})
    through = (today + timedelta(days=days)).isoformat()
    dd = p6._d(imp["data_date"])
    warnings = []
    if not dd or dd > now:
        warnings.append("数据日期无效或晚于今天，请先核对批次。")
    elif (today - date.fromisoformat(dd)).days > 14:
        warnings.append("P6 数据日期距今超过 14 天，需核对最新进度。")
    if not any(a["act_start"] or a["act_finish"] for a in acts.values() if not a["is_milestone"]):
        warnings.append("本批普通作业无实际日期，不能据此判断现场滞后。")
    # 开工条件属于今天的现场核对，单独标日期。仅工程主管沿用原入口，不在此运行模型或派单。
    gates = {}
    show_gate = user["role"] == "eng_sup" and features.enabled(conn, pid, "gate")
    truncated = False
    if show_gate and not plan.completed(acts[code]) and len(links) > 1:
        live = gate.build_list(conn, user, days, today=today, allow_ai=False)
        truncated = live["truncated"]
        for item in live["items"]:
            if item["code"] in links and not item["started"]:
                gates[item["code"]] = {"blocked": item["blocked_n"], "missing": item["missing_n"],
                                       "unknown": item["unknown_n"], "labels": [gate.gap_name(s) for s in item["short_labels"]]}
    rows = []
    for c, edge in links.items():
        if c == code:
            continue
        a = acts[c]
        row = _node(a)
        # 已过计划开始日且没有实际日期的作业单列，避免整份旧基线被当成近期任务。
        active = not row["done"] and not row["milestone"]
        follow = active and bool(a["act_start"] or (a["early_start"] and now <= a["early_start"] <= through))
        past = active and not a["act_start"] and bool(a["early_start"] and a["early_start"] < now)
        rows.append({**row, "edge": edge, "follow": follow, "past": past, "checks": flags[c], "gate": gates.get(c)})
    rows.sort(key=lambda r: (r["done"], not r["follow"], not r["critical"], not r["checks"], r["start"] or "9999", r["code"]))
    if (p6.current_import(conn, pid) or {}).get("id") != import_id:
        raise ValueError("P6 计划批次已变化，请刷新计划体检")
    return {"import_id": import_id, "data_date": imp["data_date"], "today": today.isoformat(), "through": through,
            "nodes": nodes, "target": {**_node(acts[code]), "checks": flags[code]}, "rows": rows,
            "cycle": [_node(acts[c]) for c in cycle], "show_gate": show_gate, "gate_truncated": truncated, "warnings": warnings,
            "reason": "" if rows else ("该节点未读到紧前关系。请核对是否为起点或缺少关联。" if rels else "本批次没有可用的逻辑关系，无法倒查。")}
