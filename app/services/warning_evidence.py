"""预警取证。识别、发信、反馈、履约分别取数。只在事前截面上计算影响。"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict, deque
from datetime import date, timedelta

from ..db import all_, audit, dumps, insert, loads, now_iso, one, tx
from . import p6, p6ext, progress, warning_interventions, warning_origin
from .. import trial_source


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def identities(acts, rels):
    """同码换部位、目标或逻辑不能直接拼接。早完工日允许随更新变化。"""
    return digest([sorted((a["code"], a.get("task_id"), a.get("name"), a.get("wbs_path"), a.get("task_type"),
                           a.get("target_finish"), a.get("pct_type")) for a in acts),
                   sorted((r["pred_code"], r["succ_code"], r["kind"], r["lag_d"]) for r in rels)])


def days(a, b):
    return (date.fromisoformat(a) - date.fromisoformat(b)).days


def finished(a):
    return a.get("act_finish") or a.get("status") == "已完成" or (a.get("phys_pct") or 0) >= 100


def assess(acts, rels, data_date, judge, th, observed, *, unavailable=(), tolerance=0):
    """按原计划的日期间隔传递红色作业的净滞后。仅对可核的零时距 FS 链判定。
    用已有 P6 起止间隔抵消等待，取汇合点最迟值。属于自然日条件推算，不代替 P6 重排。
    """
    by = {a["code"]: a for a in acts}
    incoming, successors = defaultdict(list), defaultdict(list)
    for r in rels:
        incoming[r["succ_code"]].append(r)
        successors[r["pred_code"]].append(r["succ_code"])
    degree = {c: len(incoming[c]) for c in by}
    queue = deque(c for c in by if not degree[c])
    rows, carry, witnesses = {}, {}, {}
    unavailable = set(unavailable)
    while queue:
        code = queue.popleft()
        a = by[code]
        for child in successors[code]:
            if child in degree:
                degree[child] -= 1
                if not degree[child]:
                    queue.append(child)
        obs = observed.get(code) or {}
        start, end, target = a.get("early_start"), a.get("early_finish"), a.get("target_finish")
        milestone = bool(a.get("is_milestone"))
        kind = "node" if milestone else "activity"
        pct, tf = obs.get("pct"), a.get("total_float_d")
        row = dict(kind=kind, code=code, name=a["name"], target=target, judge=judge, start=start, finish=end,
                   float_days=tf, base_pct=a.get("phys_pct"), pct=pct, pct_type=a.get("pct_type"),
                   log_ids=obs.get("log_ids", []), observed_on=obs.get("date"), reason="", predicted=None,
                   lead=None, slip=None, path=[], sources=[], projected=None)
        witnesses[code] = {pred for rel in incoming[code] for pred in witnesses[rel["pred_code"]]}
        if finished(a) or obs.get("done"):
            carry[code] = (0, [], [], [], "")
            if not finished(a):
                rows[code] = dict(row, reason="判定时已知结果")
            continue
        reason = ""
        if not start or not end or not target or end < start:
            reason = "计划起止或目标未核"
        elif judge < data_date:
            reason = "判定早于计划数据日"
        elif code in unavailable:
            reason = "日历或逻辑未核"
        elif a.get("act_start") and a["act_start"] > data_date:
            reason = "实际开工晚于数据日"
        elif target <= judge:
            reason = "判定已到目标日"
        elif end > target:
            reason = "计划已显示超期"
        active = bool(start and start <= judge)
        local = 0
        if not milestone and active and not reason:
            if obs.get("conflict"):
                reason = "同日完成率冲突"
            elif pct is None or row["base_pct"] is None or tf is None or not obs.get("date"):
                reason = "缺完成率或浮时"
            elif not 0 <= row["base_pct"] <= pct < 100 or not data_date <= obs["date"] <= judge:
                reason = "实绩时序或数值不可比"
            elif days(judge, obs["date"]) >= th["stale_days"]:
                reason = "实绩已过期"
            elif obs.get("invalid"):
                reason = "来源或进度类型不可比"
            else:
                witnesses[code].add(code)
                d, dd = date.fromisoformat(judge), date.fromisoformat(data_date)
                slip = progress.earned_schedule_slip(a, pct, d, dd)
                res = progress.assess(a, {"pct": pct, "reports": 1}, d, dd, th)
                row.update(slip=slip, predicted=bool(res and res["level"] == "red"),
                           projected=str(date.fromisoformat(end) + timedelta(days=max(0, slip))))
                local = max(0, slip) if row["predicted"] else 0
        if not milestone and active:
            row["reason"] = reason
            rows[code] = row
        shift, path, sources, links = local, [code], [code] if local else [], []
        network_error = reason
        for rel in incoming[code]:
            pred = rel["pred_code"]
            lag, prev, contributors, edges, error = carry[pred]
            if error:
                network_error = f"上游 {pred} · {error}" if not error.startswith("上游 ") else error
            if rel["kind"] != "FS" or rel.get("lag_d") != 0 or not start or not by[pred].get("early_finish"):
                network_error = "关系类型、时距或起止待复排"
                continue
            if finished(by[pred]) or (observed.get(pred) or {}).get("done"):
                continue
            gap = days(start, by[pred]["early_finish"])
            if gap < 0 or (not milestone and a.get("act_start")):
                network_error = "交接顺序待核"
            remain = max(0, lag - max(0, gap))
            if remain:
                sources.extend(contributors)
            if remain > shift:
                shift, path, links = remain, prev + [code], edges + [dict(pred=pred, succ=code, gap=gap, net=remain)]
        if milestone:
            if not incoming[code]:
                network_error = "无紧前依据"
            if not network_error and not witnesses[code]:
                network_error = "无有效上游观测"
            row["witnesses"] = sorted(witnesses[code])
            if not network_error:
                projected = str(date.fromisoformat(end) + timedelta(days=shift))
                row.update(predicted=days(projected, target) > tolerance, projected=projected, slip=shift)
            row.update(reason=network_error, path=path, links=links, sources=sorted(set(sources)))
            rows[code] = row
        carry[code] = shift, path, sources, links, network_error
    for code, n in degree.items():
        if n:
            a = by[code]
            rows[code] = dict(kind="node" if a["is_milestone"] else "activity", code=code, name=a["name"],
                              target=a.get("target_finish"), judge=judge, reason="回路或悬空关系", predicted=None,
                              log_ids=[], sources=[], path=[])
    return list(rows.values())


def conclude(row, actual, as_of, reason="", tol=0):
    """先锁定首个有效红色预警，否则取首个可判对照。后续结果只能改变核验列。"""
    r = dict(row, actual_finish=actual, outcome="unknown", lead=None, reason=reason or row["reason"])
    if not r["reason"]:
        if not actual:
            r["reason"] = "尚未到期" if as_of < r["target"] else "缺独立实际完工"
        elif not r["judge"] < actual <= as_of:
            r["reason"] = "完工不在独立后续窗口"
        elif r["predicted"] is None:
            r["reason"] = "没有有效判定"
        else:
            allowance = max(0, r["float_days"]) if r["kind"] == "activity" else 0
            delayed = days(actual, r["target"]) > allowance + tol
            r["outcome"] = ("TP" if delayed else "FP") if r["predicted"] else ("FN" if delayed else "TN")
            if r["predicted"]:
                r["lead"] = days(r["target"], r["judge"])
    return r


def summary(rows):
    def rate(k, n):
        return dict(k=k, n=n, rate=round(k/n, 4) if n >= 5 else None)
    result = {}
    for kind in ("activity", "node"):
        selected = [r for r in rows if r["kind"] == kind]
        c = Counter(r["outcome"] for r in selected)
        tp, fp, fn, tn = [c[x] for x in ("TP", "FP", "FN", "TN")]
        n = tp + fp + fn + tn
        result[kind] = dict(tp=tp, fp=fp, fn=fn, tn=tn, unknown=c["unknown"], samples=n,
                            precision=rate(tp, tp+fp), recall=rate(tp, tp+fn), accuracy=rate(tp+tn, n),
                            lead_days=[r["lead"] for r in selected if r["outcome"] == "TP"])
        if any("intervention" in r for r in selected):
            counts = Counter(r["intervention"] for r in selected)
            result[kind]["interventions"] = {k: counts[k] for k in ("executed", "adopted", "manual", "uncertain")}
    return result


def choose(rows):
    return next((r for r in rows if not r["reason"] and r["predicted"]),
                next((r for r in rows if not r["reason"]), rows[0]))


def upstream(rels, code):
    parents = defaultdict(list)
    for rel in rels:
        parents[rel["succ_code"]].append(rel["pred_code"])
    stack, seen = [code], {code}
    while stack:
        for pred in parents[stack.pop()]:
            if pred not in seen:
                stack.append(pred)
                seen.add(pred)
    return seen


def history(snaps, th, tol):
    """首期为固定回测基准，逐期模拟当时可见的完成率，不能认定当时已推送。"""
    base = snaps[0]
    projects = {(s.get("proj"), s.get("project_key")) for s in snaps}
    signatures = {(identities(s["acts"], s.get("rels", [])), s.get("calendar_key")) for s in snaps}
    unavailable = {c for s in snaps for c in s.get("unavailable", [])}
    problem = ""
    if len(projects) != 1 or not all(next(iter(projects))):
        problem = "项目不可比"
    elif any(s.get("derived") for s in snaps):
        problem = "反推或模拟更新"
    elif len(signatures) != 1 or any(len({a["code"] for a in s["acts"]}) != len(s["acts"]) for s in snaps):
        problem = "作业、逻辑或目标已变更"
    series = defaultdict(list)
    known = {}
    invalid = set()
    for s in snaps:
        observed = {}
        for a in s["acts"]:
            code = a["code"]
            if code in known and known[code] != a.get("act_finish"):
                invalid.add(code)
            if finished(a):
                known[code] = a.get("act_finish")
            if (a.get("act_finish") and (a["act_finish"] > s["data_date"] or (a.get("act_start") or "") > a["act_finish"])
                    or (a.get("act_start") or "") > s["data_date"]):
                invalid.add(code)
            observed[code] = dict(pct=a.get("phys_pct"), date=s["data_date"], done=bool(finished(a)))
        if s is base:
            continue
        for row in assess(base["acts"], base.get("rels", []), base["data_date"], s["data_date"], th, observed,
                          unavailable=unavailable, tolerance=tol):
            series[row["code"]].append(dict(row, version=base["sha12"], snapshot=s["sha12"]))
    rows = []
    for code, group in series.items():
        first = choose(group)
        involved = upstream(base.get("rels", []), code) if first["kind"]=="node" else {code}
        error = problem or ("结果时序冲突" if invalid.intersection(involved) else "")
        if unavailable.intersection(involved):
            error = "日历或逻辑未核"
        r = conclude(first, known.get(code), snaps[-1]["data_date"], error, tol)
        r.update(observations=group, outcome_version=snaps[-1]["sha12"])
        rows.append(r)
    return dict(mode="history", baseline=base["data_date"], summary=summary(rows), rows=rows,
                thresholds=th, tolerance_days=tol, rule="FS-1", sent=None)



def _network(conn, imp):
    meta = p6ext.review(conn, imp["id"])
    acts = all_(conn, "SELECT * FROM activities WHERE import_id=? ORDER BY code", (imp["id"],))
    for a in acts:
        a["pct_type"] = meta.get("pct_by_code", {}).get(a["code"], "")
    rels = all_(conn, "SELECT * FROM relations WHERE import_id=?", (imp["id"],))
    bad = set(meta.get("missing_calendars", []))
    if not meta.get("source_id") or meta.get("file_date") != imp["data_date"] or any(
            meta.get(k) for k in ("unknown_relations", "unresolved_relations", "duplicate_relations")):
        bad.update(a["code"] for a in acts)
    calendars = all_(conn, """SELECT a.code,a.cstr_type,a.cstr_date,a.cstr_type2,a.cstr_date2,c.day_hr,c.spec_json FROM p6_act_ext a
                        LEFT JOIN p6_calendars c ON c.import_id=a.import_id AND a.clndr_id=c.clndr_id
                        WHERE a.import_id=? ORDER BY a.code""", (imp["id"],))
    bad.update(v["code"] for v in calendars if v["cstr_type"] or v["cstr_type2"])
    signature = digest([imp["proj_name"], meta.get("source_id"), identities(acts, rels), calendars])
    return acts, rels, bad, signature


def _can_continue(conn, origins, previous):
    # 补标历史或旧件缺证时，只能在新的合规批次重新登记。原判定和原批准号留存。
    if not origins.trusted("target", previous):
        return False
    args = (origins.pid, previous["import_id"])
    periods = all_(conn, "SELECT * FROM p6_imports WHERE project_id=? AND id>=?", args)
    if not any(x["id"] == previous["import_id"] for x in periods):
        return False
    if any(not origins.valid("import", x) or synthetic(x) for x in periods):
        return False
    for check in all_(conn, "SELECT * FROM warning_checks WHERE project_id=? AND import_id>=?", args):
        if loads(check["evidence_json"]).get("target_id") == previous["id"] and not origins.trusted("check", check):
            return False
    return True


def freeze(conn, user, import_id, reference):
    """主管记录已经获批的外部目标文件编号，不在这里批准计划。"""
    from . import backtest
    pid = user["project_id"]
    trial_source.require_warning(conn, pid)
    with tx(conn):
        imp = p6.current_import(conn, pid)
        if not imp or imp["id"] != import_id or imp["data_date"] > str(date.today()):
            raise ValueError("计划已换版或数据日未到，请刷新")
        if not reference.strip() or len(reference) > 100:
            raise ValueError("请填写批准目标文件编号")
        if one(conn, "SELECT 1 FROM warning_targets WHERE project_id=? AND (import_id=? OR approval_ref=?)",
               (pid, import_id, reference.strip())):
            raise ValueError("该目标版本已登记")
        origins = warning_origin.Evidence(conn, pid)
        if not origins.valid("import", imp) or (not origins.sim and synthetic(imp)):
            raise ValueError("计划批次来源待核。请核对原件后重新导入，使用新批次登记后续目标。")
        threshold = {} if origins.sim else backtest.threshold_origin(conn, pid)
        if threshold.get("source") == "unknown":
            raise ValueError(threshold["reason"])
        signature = _network(conn, imp)[-1]
        previous = one(conn, "SELECT * FROM warning_targets WHERE project_id=? ORDER BY id DESC LIMIT 1", (pid,))
        if previous and _can_continue(conn, origins, previous):
            last = p6.selected_import(conn, pid, previous["import_id"])
            if signature == _network(conn, last)[-1]:
                raise ValueError("目标及逻辑未变，继续沿用已登记版本")
        target_id = insert(conn, "warning_targets", dict(project_id=pid, import_id=import_id, reviewer=user["id"],
                           approval_ref=reference.strip(), thresholds_json=dumps(progress.thresholds(conn, pid)), created_at=now_iso()))
        warning_origin.seal(conn, pid, "target", target_id, threshold=threshold)
        audit(conn, user["id"], "warning.target", f"target:{target_id}")
    return {"target_id": target_id}


def prepare(conn, pid, ev):
    """与该次预警同事务。签名相同的重复判定不会新增样本。"""
    if "thresholds" not in ev:
        return
    imp, judge = ev["import"], ev["as_of"]
    now = now_iso()
    if judge != now[:10]:
        return
    acts, rels, bad, network = _network(conn, imp)
    target = one(conn, "SELECT * FROM warning_targets WHERE project_id=? ORDER BY id DESC LIMIT 1", (pid,))
    if target:
        original = one(conn, "SELECT * FROM p6_imports WHERE id=?", (target["import_id"],))
        if network != _network(conn, original)[-1]:
            target = None
    from .logs import progress_state
    state = progress_state(conn, pid, imp, before=str(date.today()+timedelta(days=1)), current_batch=True)
    observed = {k: dict(pct=v["pct"], conflict=v.get("pct_conflict"), date=v["pct_date"], done=(v["pct"] or 0) >= 100,
                        log_ids=v["log_ids_approved"]+v["log_ids_self"]) for k,v in state.items()}
    checks = assess(acts, rels, imp["data_date"], judge, ev["thresholds"], observed, unavailable=bad)
    # 新的节点风险必须有独立首报，不能借用此前仅涉及上游作业的通知、签收或误报反馈。
    prior = {}
    for check in all_(conn,"SELECT evidence_json FROM warning_checks WHERE project_id=? AND import_id=? ORDER BY id",
                       (pid,imp["id"])):
        previous = loads(check["evidence_json"])
        if previous["target_id"] != (target and target["id"]):
            continue
        for r in previous["rows"]:
            if r["kind"]=="node" and r["predicted"] and not r["reason"]:
                prior.setdefault(r["code"], r["alerts"])
    first = set()
    for row in checks:
        if row["kind"]=="node" and row["predicted"] and not row["reason"] and row["code"] not in prior:
            first.add(row["path"][0])
    return checks, target, network, first, prior


def capture(conn, pid, ev, ids, prepared, actor=None, threshold=None):
    if not prepared:
        return
    imp, judge, now = ev["import"], ev["as_of"], now_iso()
    checks, target, network, _, prior = prepared
    logs = {l["id"]: l for l in all_(conn, """SELECT l.id,l.version,l.status,l.submitted_at,b.import_id FROM logs l
            JOIN log_plan_basis b ON b.log_id=l.id WHERE b.import_id=? AND l.project_id=?""", (imp["id"], pid))}
    notices = {r["activity_code"]: r["id"] for r in all_(conn, """SELECT id,activity_code FROM alerts WHERE project_id=?
               AND import_id=? AND as_of=? AND rule='behind' AND level='red'""", (pid, imp["id"], judge))
               if r["id"] in ids}
    active_logs = {r["code"]: r["log_ids"] for r in checks}
    for row in checks:
        if row["kind"] == "node":
            row["log_ids"] = sorted({i for k in row.get("witnesses", []) for i in active_logs.get(k, [])})
        sources = row["sources"] if row["kind"] == "node" else [row["code"]]
        row["alerts"] = [notices[k] for k in sources if k in notices]
        if row["kind"]=="node" and row["predicted"]:
            first = row["path"][0]
            row["alerts"] = prior.get(row["code"], [notices[first]] if first in notices else [])
        if row["predicted"] and not row["alerts"]:
            row["reason"] = "无对应红色作业预警"
        if target and ev["thresholds"] != loads(target["thresholds_json"]):
            row["reason"] = "阈值已变更"
        row["logs"] = [logs.get(i) for i in row["log_ids"]]
    payload = dict(target_id=target and target["id"], network=network, thresholds=ev["thresholds"],
                   data_date=imp["data_date"], version=imp["sha256"], rows=checks, rule="FS-1")
    cur = conn.execute("""INSERT OR IGNORE INTO warning_checks(project_id,import_id,judge_date,created_at,signature,evidence_json)
                    VALUES(?,?,?,?,?,?)""", (pid, imp["id"], judge, now, digest(payload), dumps(payload)))
    if cur.rowcount:
        warning_origin.seal(conn, pid, "check", cur.lastrowid, actor, threshold=threshold)
    # 只在本次触发的原单上标示条件推算。首次判定由 warning_checks 保留。
    for result in ev["results"]:
        code = result["activity"]["code"]
        if code not in notices:
            continue
        facts = result["facts"]
        facts["node_impacts"] = [{k:r.get(k) for k in ("code","name","projected","target","slip","path","predicted")}
                                 for r in checks if r["kind"]=="node" and code in r["sources"] and not r["reason"]]
        conn.execute("UPDATE alerts SET detail_json=? WHERE id=?", (dumps(facts), notices[code]))


def review(conn, user, check_id, kind, code, outcome_import, reason, reference):
    pid = user["project_id"]
    trial_source.require_warning(conn, pid)
    if reason not in ("verified", "changed", "intervention", "invalid") or not reference.strip() or len(reference)>160:
        raise ValueError("请填写独立完工、变更或干预的原件编号")
    with tx(conn):
        report = read(conn, pid)
        row = next((r for r in report["rows"] if r["check_id"] == check_id and r["kind"] == kind and r["code"] == code), None)
        if not row or row["review"] or report["current"] != outcome_import or not row["target_id"]:
            raise ValueError("样本或计划版本已变，请刷新")
        if row["source_issue"]:
            raise ValueError(row["source_issue"])
        if reason == "verified" and not row["can_verify"]:
            raise ValueError("缺少独立后续完工或样本不可比")
        rid = insert(conn, "warning_reviews", dict(project_id=pid, check_id=check_id, kind=kind, code=code,
                    outcome_import=outcome_import, reason=reason, reference=reference.strip(), reviewer=user["id"], created_at=now_iso()))
        warning_origin.seal(conn, pid, "review", rid)
        audit(conn, user["id"], "warning.review", f"review:{rid}", reason)
    return {"review_id":rid}


def contaminated(ledger, kind, index):
    seen, pending = set(), [(kind,index)]
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        if ledger.block.get(key) in ("historical","trial","mock","manual","simulation"):
            return True
        pending.extend(ledger.parents[key])
    return False


def synthetic(imp):
    return bool(re.search(r"反推|回放|模拟|仿真|(?:^|[-_ .])(?:backcast|replay|SIM)(?:[-_ .]|$)",
                          str(imp.get("file_name",""))+" "+str(imp.get("proj_name","")), re.I))


def read(conn, pid):
    from . import alert_tags
    from .metric_sources import Ledger
    ledger = Ledger(conn, pid)
    origins = ledger.warning_origins
    imports = {i["id"]:i for i in all_(conn, "SELECT * FROM p6_imports WHERE project_id=? ORDER BY id", (pid,))}
    current = next((i for i in imports.values() if i["is_current"]), {})
    targets = {t["id"]:t for t in all_(conn, "SELECT * FROM warning_targets WHERE project_id=? ORDER BY id", (pid,))}
    reviews = {(r["check_id"], r["kind"], r["code"]):r for r in all_(conn,
               "SELECT * FROM warning_reviews WHERE project_id=?", (pid,))}
    alerts = {r["id"]:r for r in all_(conn, """SELECT id,status,feedback_at,feedback_note,feedback_by,import_id,
              first_detected FROM alerts WHERE project_id=?""", (pid,))}
    unverified = set()
    for d in all_(conn,"SELECT * FROM alert_decisions WHERE project_id=? ORDER BY id",(pid,)):
        if d["alert_id"] in alerts:
            if not origins.valid("decision", d):
                unverified.add(d["alert_id"])
            alerts[d["alert_id"]].setdefault("decisions",[]).append(
                {k:d[k] for k in ("id", "alert_id","decision","note","decided_at")})
    replay = alert_tags.replay_ids(conn, list(alerts))
    notices = defaultdict(list)
    for n in all_(conn, """SELECT n.id,n.user_id,alert_id,n.created_at,read_at,channels_json,u.role FROM notifications n LEFT JOIN users u
                       ON n.user_id=u.id AND u.project_id=n.project_id WHERE n.project_id=? AND alert_id IS NOT NULL ORDER BY n.id""", (pid,)):
        if not origins.valid("notification", n) or (n["read_at"] and not origins.valid("receipt", n)):
            unverified.add(n["alert_id"])
        origins.receipt(n)
        n.pop("user_id")
        notices[n["alert_id"]].append(n)
    groups, bases, networks = defaultdict(list), {}, {}
    target_alerts = defaultdict(set)
    broken = set()
    invalid_checks = set()
    next_batch = dict(zip(imports, list(imports)[1:]))
    for check in all_(conn, "SELECT * FROM warning_checks WHERE project_id=? ORDER BY id", (pid,)):
        data = loads(check["evidence_json"])
        bases[check["id"]] = data
        if not origins.trusted("check", check):
            invalid_checks.add(check["id"])
        iid = check["import_id"]
        if digest(data) != check["signature"] or not warning_interventions.valid_check(
                check, data, imports.get(iid, {}), imports.get(next_batch.get(iid), {})):
            broken.add(check["id"])
        for r in data["rows"]:
            target = data["target_id"]
            target_alerts[target].update(r["alerts"])
            r.update(check_id=check["id"], target_id=target, import_id=check["import_id"], at=check["created_at"],
                     signature=check["signature"], thresholds=data["thresholds"], version=data["version"], data_date=data["data_date"])
            if not target and not r["reason"]:
                r["reason"] = "未事先登记批准目标"
            groups[(target or -check["import_id"], r["kind"], r["code"])].append(r)
    def network(i):
        if i not in networks:
            acts, _, bad, sig = _network(conn, imports[i])
            networks[i] = ({a["code"]:a for a in acts}, bad, sig)
        return networks[i]
    rows = []
    # 不能用重导的旧基准洗掉在册完工。先按项目、目标日期和作业码索引所有批次。
    known = {}
    for a in all_(conn, """SELECT a.import_id,a.code,a.target_finish FROM activities a
                     JOIN p6_imports i ON i.id=a.import_id WHERE i.project_id=?
                     AND (a.act_finish IS NOT NULL OR a.phys_pct>=100 OR a.status='已完成') ORDER BY a.import_id""",(pid,)):
        known.setdefault((a["code"],a["target_finish"]),a["import_id"])
    contaminated_imports = {i for i,imp in imports.items() if synthetic(imp)}
    invalid_imports = {i for i,imp in imports.items() if not origins.valid("import", imp)}
    invalid_targets = {tid for tid, t in targets.items()
                       if t["import_id"] not in imports or not origins.trusted("target", t)}
    interventions = warning_interventions.InterventionIndex(conn, pid, imports, network)
    for (_, kind, code), group in groups.items():
        r = choose(group)
        target = targets.get(r["target_id"])
        review_row = next((reviews[(x["check_id"],kind,code)] for x in group if (x["check_id"],kind,code) in reviews),None)
        last = current.get("id",0)
        error, actual = r["reason"], None
        if any(x["check_id"] in broken for x in group):
            error = "判定快照摘要、日期或批次时序不符"
        if review_row and review_row["check_id"] != r["check_id"]:
            error = "原核验与当前首判不一致"
        if target and known.get((code,r["target"]),last+1) <= r["import_id"]:
            error = "判定前已有完工记录"
        if target and any(i>=target["import_id"] for i in contaminated_imports):
            error = "计划含反推、模拟或回放来源"
        # 无预警对照也必须逐期取证，不能仅凭有关联的预警单判断来源。
        issue = ""
        if r["target_id"] and (not target or r["target_id"] in invalid_targets):
            issue = "目标或阈值来源待核"
        elif target and any(i >= target["import_id"] for i in invalid_imports):
            issue = "计划批次来源待核"
        elif any(x["check_id"] in invalid_checks for x in group):
            issue = "检测来源待核"
        elif review_row and (not origins.valid("review", review_row) or review_row["outcome_import"] not in imports):
            issue = "独立复核或完工版来源待核"
        elif any(i in unverified or not origins.alert_ok(ledger.rows["alert"].get(i))
                 or ledger.alert_basis(ledger.rows["alert"][i]) for x in group for i in x["alerts"]):
            issue = "预警、通知、判断或反馈来源待核"
        if issue:
            error = issue
        seen_logs = list(r["logs"])
        evidence = [dict(alerts[i], notifications=notices[i]) for i in r["alerts"] if i in alerts]
        if not error and (not seen_logs or any(not l or l["status"]!="approved" or not l["submitted_at"] or
                l["submitted_at"]>r["at"] or (ledger.rows["log"].get(l["id"]) or {}).get("version")!=l["version"] or
                (ledger.rows["log"].get(l["id"]) or {}).get("status")!="approved" or
                contaminated(ledger,"log",l["id"]) or (not ledger.sim and ledger.check("log",l["id"])[0]!="field") for l in seen_logs)):
            issue = error = "判定依据未核、已更正或来源不合格"
        if not error and (replay.intersection(r["alerts"]) or len(evidence)!=len(r["alerts"]) or
                          any(contaminated(ledger,"alert",i) for i in r["alerts"])):
            error = "回放或预警原单缺失"
        outcome_id = None
        earlier = {}
        if not error and target:
            downstream = upstream(all_(conn,"SELECT * FROM relations WHERE import_id=?",(r["import_id"],)),code) if kind=="node" else {code}
            for i, imp in imports.items():
                if i < target["import_id"]:
                    continue
                acts, bad, sig = network(i)
                if sig != bases[r["check_id"]]["network"] or code in bad:
                    error = "后续目标、日历或逻辑不可比"
                    break
                if any(k in earlier and earlier[k]!=acts[k]["act_finish"] for k in downstream):
                    error = "上游完工冲突"
                    break
                earlier.update({k:acts[k]["act_finish"] for k in downstream if finished(acts[k])})
                if i <= r["import_id"]:
                    continue
                a = acts[code]
                end = a.get("act_finish")
                if actual and actual!=end:
                    error = "后续完工记录冲突"
                    break
                if end:
                    if not (r["judge"] < end <= imp["data_date"] <= imp["imported_at"][:10] <= str(date.today())
                            and (a["act_start"] or "") <= end and imp["sha256"]!=r["version"]):
                        error = "完工时序或版本不可核"
                        break
                    actual, outcome_id = end, i
        if review_row and review_row["reason"]!="verified":
            error = {"changed":"批准变更","intervention":"措施干预","invalid":"证据无效"}[review_row["reason"]]
        linked = interventions.find(r, bases[r["check_id"]]["network"], actual, earlier,
                                    target_alerts[r["target_id"]]) if target else []
        status, exclusion = warning_interventions.state(linked, review_row)
        if exclusion and not error:
            error = exclusion
        ok = not error and bool(actual)
        result = conclude(r, actual, str(date.today()), "完工原件待复核" if ok and not review_row else error)
        result.update(source_issue=issue, review=review_row, can_verify=ok and not review_row, outcome_import=outcome_id, evidence=evidence,
                      reference=(target or {}).get("approval_ref"), observations=group, logs=seen_logs,
                      intervention=status, interventions=linked)
        rows.append(result)
    return dict(mode="online", simulation=ledger.sim, current=current.get("id"), data_date=current.get("data_date"),
                registered=any(t["import_id"]==current.get("id") for t in targets.values()),
                rows=rows, summary=summary(rows), rule="FS-1")


def export_csv(report, project_id):
    """从同一次 read 结果逐对象导出。多个措施和回执不会扩充样本。"""
    import csv
    import io
    from .metrics_export import _text

    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow("项目 数据范围 模式 类别 目标版本 编码 批次 计划版本 首判编号 判定摘要 判定时刻 目标日 作业浮时天 控制链 判定 "
                    "干预 归因 干预变更依据 实际完成日 后期批次 核验记录 核验结论 结果 待核原因 提前天数 来源核对".split())
    names = {"executed": "已登记执行", "adopted": "经理采纳", "manual": "人工登记干预",
             "uncertain": "归因待核", "none": "未见关联干预"}
    for r in report["rows"]:
        links = []
        for e in r["interventions"]:
            proof = (f"复盘#{e['case']} 行动项#{e['item']}" if e["source"] == "execute"
                     else f"预警#{e['alert']} 决定#{e['decision']}")
            if "actual_day" in e:
                proof += f" 实到 {e['actual_day'] or '待核'} 登记"
            links.append(f"批次#{e['batch']} {e['code']} {proof} {e['at'] or '时间待核'} {e['issue']}".strip())
        review = r["review"] or {}
        if review.get("reason") in ("intervention", "changed"):
            links.append(f"核验#{review['id']}")
        state = r["intervention"]
        row = [project_id, "仿真" if report["simulation"] else "项目登记，来源另核", "在线前瞻",
               "作业" if r["kind"] == "activity" else "节点", r.get("target_id"), r["code"], r["import_id"],
               r["version"], r["check_id"], r["signature"], r["at"], r["target"],
               r.get("float_days") if r["kind"] == "activity" else None, " → ".join(r.get("path", [])),
               {None:"不可判", True:"报", False:"未报"}[r["predicted"]],
               {"none":"无", "uncertain":"待核"}.get(state, "是"), names[state], " | ".join(links),
               r.get("actual_finish"), r.get("outcome_import"), review.get("id"), review.get("reason"),
               r["outcome"], r["reason"], r["lead"], r["source_issue"] or ("仿真演练" if report["simulation"] else "已留痕")]
        writer.writerow([_text(v) if isinstance(v, str) else v for v in row])
    return stream.getvalue().encode("utf-8-sig")
