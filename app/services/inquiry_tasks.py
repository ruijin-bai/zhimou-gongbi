"""从主动会审生成项目调查任务。专业证据、替代建议和人工结束跟踪分开存放。"""
from datetime import datetime, timedelta
import logging
import re

from ..ai import patrol_inquiry as model
from ..ai.joint_review import LABEL
from ..db import all_, audit, dumps, insert, loads, now_iso, one, tx
from . import joint_review as review, recovery_memory

log = logging.getLogger(__name__)
ROLES = {"manager": "项目经理", "eng_sup": "工程主管", "safety_sup": "安全主管"}
OUTCOMES = {"verified": "已核实，条件满足", "gap": "仍缺依据", "ineffective": "原措施未达预期"}
WRITES = {"manager": set(LABEL), "eng_sup": {"progress", "quality"}, "safety_sup": {"safety"}}
TITLES = {"waiting": "等待现场反馈", "gap": "待补证", "review": "待复评", "running": "复评中",
          "suggest": "替代建议待核实", "failed": "复评未完成", "check": "依据已变，待巡查",
          "close": "待确认结束", "closed": "已结束跟踪", "hold": "在办事项待核实"}


def _basis(snap, code):
    """同作业和直接前置的实质变化才要求重新核实。"""
    parents = sorted(v["pred_code"] for v in snap["links"] if v["succ_code"] == code)
    return review._digest([(key, a["early_start"], a["early_finish"], snap["rows"].get(key))
                           for key in (code, *parents) if (a := snap["acts"].get(key))])


def _tasks(conn, pid, snap, include_closed=False):
    if not snap:
        return []
    rows = all_(conn, """SELECT * FROM inquiry_tasks WHERE project_id=? AND batch=?
                AND (closed_at IS NULL OR ?) ORDER BY closed_at IS NOT NULL,id DESC""",
                (pid, snap["batch"], include_closed))
    return [t for t in rows if snap["rows"].get(t["code"], {}).get("name") == t["name"]]


def _plan(result, basis):
    priority = result["merge"]["data"]["priority"]
    order = sorted(LABEL, key=lambda k: k != priority)
    return dict(basis=basis, question=result["choice"]["data"]["question"], first=priority,
                source="离线模拟" if result["choice"]["provider"] == "mock" else "模型",
                checks={k: result["reviews"][k]["data"]["question"] for k in order})


def create(conn, pid, snap, iid, result, stamp):
    code = result["code"]
    basis = _basis(snap, code)
    prior = one(conn, """SELECT * FROM inquiry_tasks WHERE project_id=? AND batch=? AND code=? AND name=?
                ORDER BY id DESC LIMIT 1""", (pid, snap["batch"], code, result["subject"]))
    if prior and not prior["closed_at"]:
        if prior["inquiry_id"] < iid:
            conn.execute("""UPDATE inquiry_tasks SET inquiry_id=?,plan_json=?,revision=revision+1
                            WHERE id=?""", (iid, dumps(_plan(result, basis)), prior["id"]))
        return
    if prior and prior["basis"] == basis:
        return
    insert(conn, "inquiry_tasks", dict(project_id=pid, batch=snap["batch"], code=code, name=result["subject"],
           inquiry_id=iid, plan_json=dumps(_plan(result, basis)), basis=basis, created_at=stamp))


def sync(conn, pid, snap):
    # 首次升级复用已有且同版的有效会审，不借用户身份重做提问。
    for t in _tasks(conn, pid, snap):
        basis = _basis(snap, t["code"])
        if basis != t["basis"]:
            conn.execute("UPDATE inquiry_tasks SET basis=?,revision=revision+1 WHERE id=?", (basis, t["id"]))
    previous = one(conn, """SELECT id,started,result_json FROM agent_inquiries WHERE project_id=? AND batch=?
                   AND signature=? AND status='ready' ORDER BY id DESC LIMIT 1""", (pid, snap["batch"], snap["signature"]))
    if previous:
        create(conn, pid, snap, previous["id"], loads(previous["result_json"]), previous["started"])


def _events(conn, task):
    return all_(conn, "SELECT * FROM inquiry_evidence WHERE task_id=? ORDER BY id DESC", (task["id"],))


def _state(conn, t, snap):
    row = snap["rows"][t["code"]]
    events, latest = _events(conn, t), {}
    for e in events:
        if e["basis"] == t["basis"] and e["area"] in LABEL:
            latest.setdefault(e["area"], e)
    # 同一专业尝试多种安排时，保留本轮核实前已失败的方法，避免来回推荐。
    failures, seen = [], set()
    for e in events:
        key = (e["area"], e["measure"])
        if (e["basis"] == t["basis"] and e["area"] in latest and e["outcome"] == "ineffective"
                and latest[e["area"]]["outcome"] == "ineffective" and key not in seen):
            failures.append(e)
            seen.add(key)
    # 同版原方案有明确实施失败记录时复用该措施，不要求再录一次。
    previous = [e for e in row["feedback"] if e["kind"] == "ineffective" and e["same_batch"]]
    if latest.get("progress", {}).get("outcome") == "verified":
        previous = []
    sig = review._digest([t["basis"], sorted((e["area"], e["measure"]) for e in failures), [e["ref"] for e in previous]])
    result = one(conn, "SELECT * FROM inquiry_reassessments WHERE task_id=? AND signature=?", (t["id"], sig))
    if t["closed_at"]:
        state = "closed"
    elif t["basis"] != _basis(snap, t["code"]):
        state = "check"
    elif failures or previous:
        state = result["status"] if result else "review"
        if state == "running" and datetime.now().astimezone()-datetime.fromisoformat(result["created_at"]) > timedelta(minutes=15):
            state = "failed"
    elif any(e["outcome"] == "gap" for e in latest.values()):
        state = "gap"
    elif len(latest) == len(LABEL):
        state = "hold" if row["issues"] else "close"
    else:
        state = "waiting"
    return dict(state=state, signature=sig, events=events, latest=latest, failed=failures, previous=previous,
                result=loads(result["result_json"]) if result and state in ("suggest", "gap") else {})


def _public(conn, t, snap, user):
    s = _state(conn, t, snap)
    state = s["state"]
    plan = loads(t["plan_json"])
    if state == "check" or plan.get("basis") != t["basis"]:
        plan = dict(first="", source="历史", question="原依据已变化，请按最新记录重新核实。",
                    checks={"progress": "当前进度和资源依据是否一致？", "safety": "相关安全问题是否已复核？",
                            "quality": "对应工序是否有最新质量核查依据？"})
    choice = s["result"].get("data") or {}
    checks = []
    for k, question in plan["checks"].items():
        event = s["latest"].get(k)
        checks.append(dict(area=k, label=LABEL[k], question=question, priority=k == plan["first"],
                           status=OUTCOMES[event["outcome"]] if event and state != "check" else "待核实",
                           verified=bool(event and event["outcome"] == "verified" and state != "check"),
                           writable=k in WRITES[user["role"]] and state not in ("check", "closed")))
    # _tasks 已核对项目、批次、作业编码和名称。只复用当前会审快照中明确关联的在办原单。
    refs = [dict(id=int(x["ref"][1:]), area=x["area"], state=x["state"])
            for x in snap["rows"][t["code"]]["issues"] if re.fullmatch(r"F[1-9]\d*", x["ref"])]
    return dict(id=t["id"], revision=t["revision"], code=t["code"], name=t["name"], inquiry=t["inquiry_id"],
                findings=refs if state not in ("check", "closed") else [],
                created=t["created_at"], source=plan["source"], state=state, title=TITLES[state], question=plan["question"],
                checks=checks, can_close=state == "close" and user["role"] == "manager",
                previous=[e["ref"] for e in s["previous"]] if state != "check" else [],
                alternative=dict(proposal=choice["proposal"], verify=choice["verify"],
                                 label=model.MEASURES.get(choice["strategy"], "先补证"),
                                 source="离线模拟" if s["result"]["provider"] == "mock" else "模型",
                                 run_id=s["result"]["run_id"]) if choice else None,
                events=[dict(role=ROLES[e["role"]], area=LABEL.get(e["area"], "结束跟踪"),
                             outcome=OUTCOMES.get(e["outcome"], "经理确认"), evidence=e["evidence"],
                             at=e["created_at"], measure=model.MEASURES.get(e["measure"], ""),
                             historical=e["basis"] != t["basis"] or state == "check") for e in s["events"]])


def pending_checks(conn, user):
    """同一作业调查按本岗合并。只读现有核查，不触发调查、同步或模型复评。"""
    from . import patrol_inquiry
    pid = user["project_id"]
    if user["role"] not in ROLES or not one(conn, "SELECT 1 FROM inquiry_tasks WHERE project_id=? AND closed_at IS NULL LIMIT 1", (pid,)):
        return []
    snap = patrol_inquiry._snapshot(conn, pid, datetime.now().date())
    out = []
    for t in _tasks(conn, pid, snap):
        public = _public(conn, t, snap, user)
        if public["state"] == "check":
            if user["role"] == "eng_sup":
                out.append((public, []))
            continue
        if user["role"] == "manager":
            if public["can_close"]:
                out.append((public, []))
            continue
        needed = [c for c in public["checks"] if c["writable"] and not c["verified"] and
                  (c["status"] in ("待核实", OUTCOMES["gap"]) or public["state"] == "suggest")]
        if needed:
            out.append((public, needed))
    return out


def list_tasks(conn, user):
    from . import patrol_inquiry
    review._check(user)
    pid = user["project_id"]
    snap = patrol_inquiry._snapshot(conn, pid, datetime.now().date())
    items = [_public(conn, t, snap, user) for t in _tasks(conn, pid, snap, True)]
    return dict(items=items, outcomes=OUTCOMES, measures=model.MEASURES, enabled=patrol_inquiry.enabled(conn, pid))


def feedback(conn, user, tid, data):
    from . import patrol_inquiry
    review._check(user)
    pid, role = user["project_id"], user["role"]
    text = data.evidence.strip()
    if (len(text) < 4 or not recovery_memory._safe(text) or re.search(r"@|1\d{10}", text)):
        raise ValueError("请填写三岗可见的核实依据或凭证编号，不含个人信息")
    with tx(conn):
        snap = patrol_inquiry._snapshot(conn, pid, datetime.now().date())
        t = next((v for v in _tasks(conn, pid, snap) if v["id"] == tid), None)
        if not t or t["revision"] != data.revision or t["basis"] != _basis(snap, t["code"]):
            raise ValueError("任务或现场依据已变化，请刷新或重新巡查")
        current = _state(conn, t, snap)
        if data.outcome == "close":
            if role != "manager":
                raise PermissionError("只有项目经理可以结束跟踪")
            if data.area or data.measure or current["state"] != "close":
                raise ValueError("须逐项核实，且同作业无在办事项，才能人工结束跟踪")
        else:
            if data.area not in WRITES[role]:
                raise PermissionError("当前岗位不能登记此专业的核查结果")
            if data.outcome not in OUTCOMES or (data.measure not in model.MEASURES
                    if data.outcome == "ineffective" else bool(data.measure)):
                raise ValueError("请核对反馈类型，未达预期时必须指定原措施")
            last = current["latest"].get(data.area)
            if last and (last["outcome"], last["measure"], last["evidence"]) == (data.outcome, data.measure, text):
                raise ValueError("该条反馈已登记，无需重复提交")
        stamp = now_iso()
        eid = insert(conn, "inquiry_evidence", dict(task_id=tid, actor=user["id"], role=role, area=data.area,
                     outcome=data.outcome, measure=data.measure, evidence=text, basis=t["basis"], created_at=stamp))
        conn.execute("UPDATE inquiry_tasks SET revision=revision+1,closed_at=? WHERE id=?",
                     (stamp if data.outcome == "close" else None, tid))
        audit(conn, user["id"], "inquiry."+data.outcome, f"task:{tid}", f"evidence:{eid}")
    return {"ok": True, "revision": data.revision+1}


def claim(conn, pid, snap, stamp):
    """一个巡查周期优先复评一项。相同结构化输入只领取一次，补写文字不触发重算。"""
    tasks = _tasks(conn, pid, snap)
    pending = []
    for t in reversed(tasks):
        s = _state(conn, t, snap)
        if s["state"] == "running":
            return {"busy": True}
        if s["state"] == "review":
            pending.append((t, s))
    if not pending:
        return None
    t, s = pending[0]
    excluded = {e["measure"] for e in s["failed"]}
    measures = [model.MEASURES[k] for k in sorted(excluded)]
    measures.extend(e["measures"][0]["action"] for e in s["previous"])
    for e in s["previous"]:
        excluded.update(model.mentioned_methods(e["measures"][0]["action"]))
    from .patrol_inquiry import _progress
    row = snap["rows"][t["code"]]
    facts = {"作业": t["name"], "当前进度": _progress(row), "在办专业": [v["area"] for v in row["issues"][:6]],
             "未达预期的安排": measures[:6], "需复评专业": sorted({LABEL[e["area"]] for e in s["failed"]}),
             "尚未落实资源": [e["resource"] for e in row["feedback"] if e["kind"] == "missing" and e["same_batch"]][:6]}
    insert(conn, "inquiry_reassessments", dict(task_id=t["id"], signature=s["signature"],
           status="running", created_at=stamp))
    return dict(tid=t["id"], basis=t["basis"], signature=s["signature"], facts=facts, excluded=excluded)


def reassess(conn, pid, job):
    from . import patrol_inquiry
    if job.get("busy"):
        return
    try:
        result = model.reassess(pid, job["facts"], job["excluded"])
        status = "gap" if result["data"]["strategy"] == "gap" else "suggest"
    except Exception as exc:
        log.warning("调查任务 #%s 复评未完成 (%s)", job["tid"], type(exc).__name__)
        result, status = {}, "failed"
    with tx(conn):
        snap = patrol_inquiry._snapshot(conn, pid, datetime.now().date()) if patrol_inquiry.enabled(conn, pid) else None
        t = next((t for t in _tasks(conn, pid, snap) if t["id"] == job["tid"]), None)
        if (not t or job["basis"] != _basis(snap, t["code"])
                or _state(conn, t, snap)["signature"] != job["signature"]):
            result, status = {}, "failed"
        conn.execute("UPDATE inquiry_reassessments SET status=?,result_json=? WHERE task_id=? AND signature=?",
                     (status, dumps(result), job["tid"], job["signature"]))
