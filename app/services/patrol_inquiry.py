"""项目主动调查。一次调度共享一份三岗可见的证据，不以任何用户身份创建问答或工单。"""
from collections import defaultdict
from datetime import date, datetime, timedelta
from graphlib import CycleError, TopologicalSorter
import logging

from ..ai import patrol_inquiry as model, pool, request_budget
from ..ai.joint_review import LABEL
from ..db import all_, dumps, insert, loads, one, tx
from . import joint_review as review, logs, p6, progress, recovery_memory as memory, inquiry_tasks

LIMIT = 24
LEASE = timedelta(minutes=15)
DECISIONS = {"verify": "优先核实", "watch": "继续观察", "gap": "先补证"}
STANCE = {"check": "需核实", "watch": "观察", "gap": "依据不足"}
log = logging.getLogger(__name__)


def enabled(conn, pid):
    cfg = one(conn, "SELECT config_json FROM projects WHERE id=?", (pid,))
    return bool(cfg and loads(cfg["config_json"], {}).get("patrol_ai") is True)


def _facts(rows):
    return [{"编号": e["ref"], "日期": e["day"], "类型": e["label"], "同版": e["same_batch"],
             "否决原因": e["reason"], "资源": e["resource"], "未落实日期数": e.get("missing_days"),
             "原作业": [m["name"] for m in e["measures"]]} for e in rows]


def _snapshot(conn, pid, today, *, checked_on=None):
    imp = p6.current_import(conn, pid)
    if not imp or not imp.get("data_date") or imp["data_date"] > str(today):
        return None
    # 共享内容仅用三岗共同可见的字段。剔除原文、人员、私有问答及已撤回记录。
    activities = p6.current_activities(conn, pid)
    acts = {a["code"]: a for a in activities if memory._safe(a["name"]) and memory._safe(a["code"])}
    links = all_(conn, "SELECT pred_code,succ_code FROM relations WHERE import_id=? ORDER BY rowid", (imp["id"],))
    state = logs.progress_state(conn, pid, imp, before=str((checked_on or today)+timedelta(days=1)), current_batch=True)
    feedback = defaultdict(list)
    for item in memory.recall(conn, pid, imp["id"], {k: a["name"] for k, a in acts.items()}):
        for m in item["measures"]:
            feedback[m["activity_code"]].append(item)
    tasks = review._collect(conn, {"project_id": pid, "role": "manager"})
    issues = defaultdict(list)
    for t in sorted(tasks.values(), key=lambda t: t["ref"]):
        if t["active"] and t["key"].startswith("act:"):
            issues[t["key"][4:]].append(dict(ref=t["ref"], area=LABEL[t["agent"]], state=t["state"],
                                                  late=t["overdue"], version=t["review_version"]))
    rows, active = {}, []
    for code, a in acts.items():
        if a["is_milestone"]:
            continue
        s = state.get(code, {})
        pct = s.get("pct")
        if pct is None:
            pct, when, source = a["phys_pct"], imp["data_date"], "计划数据日"
        else:
            when = s["pct_date"]
            source = "核定进度" if s.get("pct_status") == "approved" else "自报进度"
        done = bool(a["act_finish"] or pct is not None and pct >= 100)
        rows[code] = dict(name=a["name"], date=when, pct=pct, source=source, done=done,
                          issues=issues[code], feedback=feedback[code])
        if not done:
            active.append(code)

    def rank(code):
        r, a = rows[code], acts[code]
        return (not bool(r["feedback"]), bool(r["issues"]), r["source"] == "计划数据日",
                not a["is_critical"], a.get("early_start") or "9999", code)

    active.sort(key=rank)
    selected = active[:LIMIT]
    if len(active) > LIMIT:
        # 固定前 16 项，另 8 个位置按天轮换，避免大计划尾部长期无法参与。
        rest = active[16:]
        selected = active[:16] + [rest[(today.toordinal()*8+i) % len(rest)] for i in range(8)]
    candidates = {}
    for i, code in enumerate(selected, 1):
        a, r = acts[code], rows[code]
        candidates[f"C{i}"] = {"作业": r["name"], "计划起止": [a["early_start"], a["early_finish"]],
                                "总浮时天": a["total_float_d"], "进度日期": r["date"], "截至": str(today),
                                "累计百分比": r["pct"], "进度来源": r["source"] if r["pct"] is not None else "未知",
                                "在办专业": [t["area"] for t in r["issues"][:6]],
                                "反馈": _facts(memory.sample(r["feedback"])[:5])}
    mapping = dict(zip(candidates, selected))
    by_code = {code: key for key, code in mapping.items()}
    for item in candidates.values():
        item["直接前置"] = []
        if item["进度来源"] == "计划数据日" and item["进度日期"] < str(today):
            item["累计百分比"] = None
            item["进度来源"] = "仅有较早计划快照，当前完成率未知"
    for edge in links:
        pred, succ = edge["pred_code"], edge["succ_code"]
        if succ in by_code and pred in by_code:
            candidates[by_code[succ]]["直接前置"].append(by_code[pred])
    signature = review._digest([model.VERSION, imp["id"], imp["data_date"], mapping, candidates,
                                rows, links,
                                [(k, a["name"], a["is_milestone"]) for k, a in acts.items()]])
    # 不因午夜仅刷新“截至”字段而付费。入选作业、前后关系和计划节点仍需核对。
    dates = [(k, a["early_start"], a["early_finish"], a["total_float_d"],
              bool(a["early_start"] and a["early_start"] <= str(today)),
              bool(a["early_finish"] and a["early_finish"] < str(today))) for k, a in acts.items()]
    facts_hash = review._digest([model.VERSION, imp["id"], imp["data_date"], mapping, rows, links, dates])
    return dict(batch=imp["id"], signature=signature, facts_hash=facts_hash, acts=acts, rows=rows, links=links, candidates=candidates,
                mapping=mapping, total=len(active), day=str(today))


def _progress(r):
    if r["pct"] is None:
        return "完成率未知，不能按零计算"
    return f"{r['date']} {r['source']} {r['pct']:g}%"


def _investigate(snapshot, code, tools):
    r, acts, links = snapshot["rows"][code], snapshot["acts"], snapshot["links"]
    result = {}
    for tool in tools:
        if tool == "history":
            lines = [memory.describe(e) for e in memory.sample(r["feedback"])]
            result[tool] = "。".join(lines) or "无匹配反馈，不能据此认定资源到位。"
        elif tool == "progress":
            a = acts[code]
            result[tool] = f"计划 {a['early_start'] or '未知'} 至 {a['early_finish'] or '未知'}。{_progress(r)}。新旧日期需区分。"
        elif tool == "issues":
            texts = [f"{t['ref']} {t['area']} · {t['state']}" for t in r["issues"]]
            result[tool] = f"同作业在办 {len(texts)} 项。" + "、".join(texts[:8]) + "未登记不代表没有风险。"
        elif tool == "path":
            graph = TopologicalSorter()
            for edge in links:
                graph.add(edge["succ_code"], edge["pred_code"])
            try:
                graph.prepare()
            except CycleError:
                result[tool] = "计划逻辑存在环路，暂停推断下游影响。"
                continue
            visible = [v for v in links if v["pred_code"] in acts and v["succ_code"] in acts]
            following = [acts[v["succ_code"]]["name"] for v in visible if v["pred_code"] == code]
            previous = [v["pred_code"] for v in visible if v["succ_code"] == code]
            prior = [acts[k]["name"] + (" " + _progress(snapshot["rows"][k]) if k in snapshot["rows"] else "")
                     for k in previous[:5]]
            nodes = progress.downstream_milestones(code, visible, acts, 5)
            result[tool] = ("前置作业 " + ("、".join(prior) or "未查到") + "。紧后作业 " +
                            ("、".join(following[:5]) or "未查到") + "。下游里程碑 " +
                            ("、".join(m["name"] for m in nodes[:5]) or "未查到") + "。依赖关系不代表已延期。")
    return result


def _observation(row):
    return dict(progress=_progress(row), done=row["done"], issues=[
        f"{t['ref']} {t['state']}" + (" 逾期" if t["late"] else "") for t in row["issues"]],
        feedback=[f"{e['ref']} {e['day']} {e['resource']} {e['label']}" for e in row["feedback"]])


def _track(conn, pid, snapshot, stamp, new=None):
    batch = snapshot["batch"]
    records = {e["code"]: e for e in all_(conn, "SELECT * FROM agent_observations WHERE project_id=? AND batch=?", (pid, batch))}
    if new:
        records.setdefault(new[0], {})
    for code, rec in records.items():
        r = snapshot["rows"].get(code)
        if not r or rec and rec["name"] != r["name"]:
            continue
        history = loads(rec["history_json"]) if rec else []
        after = _observation(r)
        if not history or history[-1]["facts"] != after:
            history.append(dict(at=stamp, facts=after))
            if len(history) > 12:
                history = history[:1]+history[-11:]
        iid = new[1] if new and new[0] == code else rec["inquiry_id"]
        conn.execute("""INSERT INTO agent_observations(project_id,batch,code,name,inquiry_id,last_checked,history_json)
                     VALUES (?,?,?,?,?,?,?) ON CONFLICT(project_id,batch,code) DO UPDATE SET
                     last_checked=excluded.last_checked,history_json=excluded.history_json,inquiry_id=excluded.inquiry_id""",
                     (pid, batch, code, r["name"], iid, stamp, dumps(history)))


def _latest(conn, pid):
    return one(conn, "SELECT * FROM agent_inquiries WHERE project_id=? ORDER BY id DESC LIMIT 1", (pid,))


def _continue(conn, pid, snapshot, day, required):
    # 选题、专业取证期间人员可继续填报。依据变了就停止后续请求，不等到保存时才作废。
    current = _snapshot(conn, pid, day) if enabled(conn, pid) else None
    if not current or current["signature"] != snapshot["signature"]:
        raise ValueError("调查依据已变")
    if pool.current_provider() != "mock" and request_budget.status(conn, pid)["patrol_remaining"] < required:
        raise ValueError("本轮剩余额度不足")


def run(conn, pid, stamp):
    """模型执行期间不占 SQLite 写锁。手动和定时巡查共用领取记录。"""
    with tx(conn):
        if not enabled(conn, pid):
            return
        started = datetime.fromisoformat(stamp)
        snapshot = _snapshot(conn, pid, started.date())
        if not snapshot:
            return
        _track(conn, pid, snapshot, stamp)
        inquiry_tasks.sync(conn, pid, snapshot)
        prior = _latest(conn, pid)
        if prior:
            age = started - datetime.fromisoformat(prior["started"])
            if prior["status"] == "running" and timedelta(0) <= age < LEASE:
                return
            if prior["status"] == "running":
                conn.execute("UPDATE agent_inquiries SET status='failed' WHERE id=?", (prior["id"],))
        allowance = request_budget.status(conn, pid)["patrol_remaining"]
        offline = pool.current_provider() == "mock"
        job = inquiry_tasks.claim(conn, pid, snapshot, stamp) if offline or allowance else None
        if not job:
            if prior and prior["status"] in ("ready", "none") and (
                    prior["signature"] == snapshot["signature"] or prior["facts_hash"] == snapshot["facts_hash"]):
                conn.execute("UPDATE agent_inquiries SET checked_at=?,signature=?,facts_hash=? WHERE id=?",
                             (stamp, snapshot["signature"], snapshot["facts_hash"], prior["id"]))
                return
            if prior and prior["signature"] == snapshot["signature"] and prior["status"] in ("failed", "running"):
                return
            blocked = not offline and snapshot["candidates"] and allowance < 5
            if blocked and prior and prior["status"] == "budget" and prior["signature"] == snapshot["signature"]:
                conn.execute("UPDATE agent_inquiries SET checked_at=? WHERE id=?", (stamp, prior["id"]))
                return
            iid = insert(conn, "agent_inquiries", dict(project_id=pid, batch=snapshot["batch"], started=stamp,
                         signature=snapshot["signature"], facts_hash=snapshot["facts_hash"],
                         status="budget" if blocked else "running"))
            if blocked:
                return
    if job:
        inquiry_tasks.reassess(conn, pid, job)
        return
    result = {"total": snapshot["total"], "sample": len(snapshot["candidates"])}
    code = None
    status = "none"
    try:
        if snapshot["candidates"]:
            choice = model.discover(pid, snapshot["candidates"])
            result["choice"] = choice
            plan = choice["data"]
            if plan["target"] != "none":
                _continue(conn, pid, snapshot, started.date(), 4)
                code = snapshot["mapping"][plan["target"]]
                item = snapshot["rows"][code]
                evidence = _investigate(snapshot, code, plan["tools"])
                arrivals = [e["resource"] for e in item["feedback"]
                            if e["same_batch"] and e["ref"] in plan["refs"] and e["kind"] == "available"]
                candidate = snapshot["candidates"][plan["target"]]
                parents = [snapshot["candidates"][k] for k in candidate["直接前置"]] if "path" in evidence else []
                topic = {"作业": item["name"], "调查问题": plan["question"], "引用": plan["refs"], "到位反馈": arrivals,
                         "进度来源": candidate["进度来源"],
                         "前置": [{k: v[k] for k in ("作业", "进度来源")} for v in parents]}
                reviews = model.consult(pid, topic, evidence)
                _continue(conn, pid, snapshot, started.date(), 1)
                merge = model.merge(pid, topic, evidence, reviews)
                result.update(code=code, subject=item["name"], evidence=evidence, reviews=reviews, merge=merge,
                              issues=len(item["issues"]))
                status = "ready"
    except Exception as exc:
        # 不能让外部服务失败覆盖已提交的常规巡查、部分专业意见不能当作完整会审。
        log.warning("项目 %s 主动调查 #%s 未完成 (%s)", pid, iid, type(exc).__name__)
        status = "failed"
    with tx(conn):
        record = _latest(conn, pid)
        if record["id"] != iid or record["status"] != "running":
            return
        current = _snapshot(conn, pid, started.date()) if enabled(conn, pid) else None
        if not current or current["signature"] != snapshot["signature"]:
            status = "stale"
        if status == "ready":
            _track(conn, pid, current, stamp, (code, iid))
            inquiry_tasks.create(conn, pid, current, iid, result, stamp)
        conn.execute("UPDATE agent_inquiries SET status=?,result_json=? WHERE id=?",
                     (status, dumps(result) if status in ("ready", "none") else "{}", iid))


def _followups(conn, pid, snapshot):
    out = []
    for record in all_(conn, """SELECT * FROM agent_observations WHERE project_id=? AND batch=?
                              ORDER BY inquiry_id DESC""", (pid, snapshot["batch"])):
        row = snapshot["rows"].get(record["code"])
        if not row or row["name"] != record["name"]:
            continue
        history = loads(record["history_json"])
        last = history[-1]
        if last["facts"] != _observation(row):
            out.append(dict(name=row["name"], code=record["code"], note="依据已变，等待巡查", history=[]))
            continue
        changes = []
        if len(history) > 1:
            before, after = history[-2]["facts"], last["facts"]
            if before["progress"] != after["progress"]:
                changes.append(before["progress"] + " → " + after["progress"])
            if before["issues"] != after["issues"]:
                changes.append(f"在办 {len(before['issues'])} → {len(after['issues'])} 项，状态需核对")
            if before["feedback"] != after["feedback"]:
                added = [s for s in after["feedback"] if s not in before["feedback"]]
                changes.append("反馈变化 · " + ("、".join(added[:3]) or "有原记录撤回或不再适用"))
        note = "。".join(changes) or "首次纳入跟踪，待后续对照"
        if row["done"]:
            note += "。进度记录显示完工，仍需人工确认"
        out.append(dict(name=row["name"], code=record["code"], note=note, checked_at=record["last_checked"],
                        changed_at=last["at"], history=history, inquiry=record["inquiry_id"]))
    return out


def _source(step):
    return "离线模拟" if step["provider"] == "mock" else "模型"


def read(conn, user):
    review._check(user)
    pid = user["project_id"]
    if not enabled(conn, pid):
        return None
    row = _latest(conn, pid)
    if not row:
        return dict(status="waiting", summary="主动调查已启用，等待巡查", tracking=[])
    # 48 小时周期跨日不应仅因轮换名单而隐藏昨日意见。按原巡查日还原名单，
    # 仍读取截至今天的新进度和当前台账；发生实质变化时立即隐藏旧调查。
    from .agent_patrol import GRACE, settings
    started = datetime.fromisoformat(row["checked_at"] or row["started"])
    now = datetime.now().astimezone()
    age = now-started
    snapshot = _snapshot(conn, pid, started.date(), checked_on=now.date())
    if not snapshot:
        return dict(status="waiting", summary="现行计划或数据日期不可用，未启动主动调查", tracking=[])
    status = row["status"]
    expires = timedelta(hours=settings(conn, pid)["hours"] or 24) + GRACE
    if row["signature"] != snapshot["signature"] or not timedelta(0) <= age <= expires:
        status = "stale"
    elif status == "running" and age >= LEASE:
        status = "failed"
    messages = {"running": "后台正在调查", "failed": "主动调查未完成，保留常规巡查结果",
                "budget": "本轮未启动新会审，剩余额度不足 5 次。常规巡查和任务跟踪继续运行",
                "stale": "依据已变化，原调查意见已隐藏，等待重新巡查",
                "none": "本轮未提出新调查，不能据此排除风险"}
    results = dict(status=status, id=row["id"], at=row["started"], summary=messages.get(status, ""),
                   tracking=_followups(conn, pid, snapshot))
    if status not in ("ready", "none"):
        return results
    data = loads(row["result_json"])
    results.update(sample=data["sample"], total=data["total"])
    if data.get("choice"):
        results["source"] = _source(data["choice"])
    if status == "none":
        return results
    plan, merge = data["choice"]["data"], data["merge"]["data"]
    summary = f"{data['subject']} · {DECISIONS[merge['decision']]} · {LABEL[merge['priority']]}优先"
    evidence = [dict(tool=key, label=model.TOOLS[key], text=value)
                for key, value in data["evidence"].items()]
    reviews = [dict(area=LABEL[k], source=_source(r), stance=STANCE[r["data"]["stance"]],
                    question=r["data"]["question"], basis=[model.TOOLS.get(v, "复盘 " + v) for v in r["data"]["basis"]],
                    run_id=r["run_id"]) for k, r in data["reviews"].items()]
    results.update(summary=summary, code=data["code"], subject=data["subject"], issues=data["issues"],
                   question=plan["question"], refs=plan["refs"], evidence=evidence, reviews=reviews,
                   next=merge["question"], source_merge=_source(data["merge"]), merge_id=data["merge"]["run_id"],
                   choice_id=data["choice"]["run_id"])
    return results


def lines(info):
    if not info:
        return []
    source = info.get("source", "")
    out = [f"主动调查 · {source} {info['summary']}"]
    if "sample" in info:
        out.append(f"本轮查看 {info['sample']} / {info['total']} 项未完作业。")
    if info["status"] == "ready":
        out.append(f"调查假设 · {info['question']} 同作业在办 {info['issues']} 项。")
        if info["refs"]:
            out.append("选题引用 · " + "、".join(info["refs"]))
        out.extend(t["label"] + " · " + t["text"] for t in info["evidence"])
        out.extend(f"{r['area']} · {r['source']} · {r['stance']} · {r['question']}" for r in info["reviews"])
        out.append("会审建议 · " + info["next"])
    for entry in info["tracking"][:8]:
        out.append(f"持续跟踪 · {entry['name']} · {entry['note']}")
    out.append("仅为待核线索，未自动派单、放行或修改计划。变化不证明措施与进度之间存在因果关系。")
    return out
