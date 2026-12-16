"""后台巡查按项目、岗位保存最近一次核查结果。只读业务台账，不代表用户发起问答或执行指令。"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta

from ..db import all_, audit, dumps, loads, now_iso, one, tx
from . import cmd, joint_review as review, patrol_inquiry

FOCUS = r"(?:那|其中|还有|只看|只列出)?(?:有)?(?:哪些|哪几项|几项|什么)?(?:是|需要|已)?(?:逾期|超期|待复核|待审核整改|复核|变化|变动)(?:的|了|事项|项|问题|有哪些|的有哪些|的呢|呢)?"
QUESTION = re.compile(r"(?:请|帮我)?(?:查看|看看|查一下|查询)?(?:最近一次|上次|最新|本轮)?(?:后台|智能体|自动)?巡查"
                      rf"(?:清单|结果|报告|情况|发现了什么|有哪些风险|有哪些问题|发现了哪些问题|{FOCUS})?[？?。！!]*")
FOLLOW = re.compile(FOCUS + r"[？?。！!]*")
RETENTION = timedelta(days=7)
INTERVALS = (0, 6, 12, 24, 48)
GRACE = timedelta(minutes=30)


def settings(conn, project_id):
    row = one(conn, "SELECT config_json FROM projects WHERE id=?", (project_id,))
    hours = loads(row["config_json"], {}).get("patrol_hours", 24)
    if type(hours) is not int or hours not in INTERVALS:
        hours = 24
    return dict(hours=hours, scheduler=os.environ.get("ZB_SCHEDULER", "1") != "0")


def _due(auto_at, stamp, hours):
    if not auto_at:
        return True
    age = datetime.fromisoformat(stamp) - datetime.fromisoformat(auto_at)
    return age < timedelta(0) or age >= timedelta(hours=hours)


def run_now(conn, user):
    review._check(user)
    cmd.require_commander(user)
    scan(conn, user["project_id"], actor=user)
    return {"ok": True, "scanned_at": _row(conn, user)["scanned_at"]}


def query_kind(question):
    if re.fullmatch(r"(?:请|帮我)?(?:查看|看看|查一下)?(?:我的|项目|后台)?调查任务(?:清单|进展|有哪些)?[？?。！!]*", question):
        return "tasks"
    if re.fullmatch(r"(?:请|帮我)?(?:查看|看看|查一下)?(?:最近|本轮|后台|智能体)?(?:主动调查|主动发现|潜在风险|风险跟踪)(?:清单|记录|结果|了什么|有哪些)?[？?。！!]*", question):
        return "inquiry"
    topic, sep, follow = question.partition("\n追问：")
    if not QUESTION.fullmatch(topic) or (sep and not FOLLOW.fullmatch(follow)):
        return None
    target = follow or topic
    if "复核" in target or "待审核整改" in target:
        return "review"
    if "逾期" in target or "超期" in target:
        return "overdue"
    return "changes" if "变化" in target or "变动" in target else "all"


def _mark(task):
    # 不持久化人员姓名、作业名称和台账正文。换批、撤回或重新分派均使旧建议失效。
    return dict(source=review._digest([task["origin"], task["agent"]]),
                version=review._digest([task["review_version"], task["plan_batch"], task["subject"], task["owner"], task["next"]]),
                status=task["status"], overdue=task["overdue"], level=task["level"],
                owner=review._digest(task["owner"]) if task["owner"] else None)


def _transition(old, mark, task, initial):
    if not old or old["source"] != mark["source"]:
        return "" if initial else "新纳入"
    if old["status"] not in review.ACTIVE and task["active"]:
        return "重新打开"
    if old["status"] != mark["status"]:
        return task["state"]
    if mark["overdue"] and not old["overdue"]:
        return "转为逾期"
    if old["level"] != mark["level"]:
        return "风险等级调整"
    if old["owner"] != mark["owner"]:
        return "已派单" if not old["owner"] else "责任人调整"
    return "依据更新"


def _plan(items):
    """按作业列出并行核查与前置条件。每个专业保留独立的台账出处。"""
    head = review._headline(items)
    if len(head["areas"]) < 2 and not head["urgent"] and not any(
            t["status"] in ("rejected", "rectifying") for t in items):
        return None
    return dict(refs=[t["ref"] for t in items], decision=review._decision(items, (), 0),
                steps={t["ref"]: t["next"] for t in items})


def _row(conn, user):
    return one(conn, "SELECT * FROM agent_patrols WHERE project_id=? AND role=?",
               (user["project_id"], user["role"]))


def scan(conn, project_id, *, scheduled=False, actor=None):
    """单项目一轮。三类管理岗共享调度周期，独立筛选。失败回滚，下一轮仍与上次成功结果比较。"""
    if actor and actor["project_id"] != project_id:
        raise PermissionError("仅可巡查当前项目")
    scanned = False
    with tx(conn):
        cfg = settings(conn, project_id)
        if scheduled and (not cfg["hours"] or not cfg["scheduler"]):
            return
        now = now_iso()
        cutoff = (datetime.fromisoformat(now) - RETENTION).isoformat()
        roles = [actor] if actor else all_(conn, "SELECT DISTINCT project_id,role FROM users WHERE project_id=? AND active=1", (project_id,))
        for user in roles:
            if not cmd.is_commander(user) or not review.allowed(user):
                continue
            if scheduled:
                clock = one(conn, "SELECT auto_at FROM agent_patrols WHERE project_id=? AND role=?",
                            (project_id, user["role"]))
                if clock and not _due(clock["auto_at"], now, cfg["hours"]):
                    continue
            scanned = True
            row = _row(conn, user)
            previous = loads(row["marks_json"]) if row else {}
            tasks = review._collect(conn, user, previous)
            marks = {}
            for ref, task in tasks.items():
                old = previous.get(ref)
                mark = _mark(task)
                if old and old["version"] == mark["version"] and old["source"] == mark["source"]:
                    mark = old
                else:
                    mark.update(change=_transition(old, mark, task, not row), at=now)
                if task["active"] or mark["at"] >= cutoff:
                    marks[ref] = mark
            plans = [plan for items in review._ranked(review._groups(tasks)) if (plan := _plan(items))]
            conn.execute("""INSERT INTO agent_patrols(project_id,role,scanned_at,marks_json,plans_json,auto_at,manual)
                            VALUES (?,?,?,?,?,?,?) ON CONFLICT(project_id,role) DO UPDATE SET
                            scanned_at=excluded.scanned_at,marks_json=excluded.marks_json,plans_json=excluded.plans_json,
                            auto_at=excluded.auto_at,manual=excluded.manual""",
                         (project_id, user["role"], now, dumps(marks), dumps(plans),
                          (row or {}).get("auto_at") if actor else now, int(bool(actor))))
            if actor:
                audit(conn, actor["id"], "agent.patrol", f"project:{project_id}", actor["role"])
    if scanned and patrol_inquiry.enabled(conn, project_id):
        patrol_inquiry.run(conn, project_id, now)


def read(conn, user):
    review._check(user)
    row = _row(conn, user)
    stamp = row["scanned_at"] if row else None
    cfg = settings(conn, user["project_id"])
    automatic = cfg["hours"] and cfg["scheduler"]
    manual = bool(row and row["manual"])
    if not automatic and not manual:
        status = "off"
    elif not row:
        status = "waiting"
    else:
        elapsed = datetime.fromisoformat(now_iso()) - datetime.fromisoformat(stamp)
        valid_for = timedelta(hours=cfg["hours"] or 24) + GRACE
        status = "ready" if timedelta(0) <= elapsed <= valid_for else "stale"
    next_at = None
    if automatic and row and row["auto_at"]:
        next_at = (datetime.fromisoformat(row["auto_at"]) + timedelta(hours=cfg["hours"])).isoformat()
    return dict(status=status, scanned_at=stamp, manual=manual, next_at=next_at, **cfg,
                marks=loads(row["marks_json"]) if status == "ready" else {},
                plans=loads(row["plans_json"]) if status == "ready" else [])


def present(snapshot, tasks, groups, kind="all"):
    """按读者当前权限、有效出处和整组成员校验。页面访问不更新巡查时间。"""
    stamp = snapshot["scanned_at"]
    result = dict(status=snapshot["status"], scanned_at=stamp, plans=[], changes=[], pending=False,
                  manual=snapshot["manual"], hours=snapshot["hours"], scheduler=snapshot["scheduler"], next_at=snapshot["next_at"],
                  total=0, change_count=0, overdue=0, matched=0)
    if snapshot["status"] != "ready":
        return result
    marks = snapshot["marks"]
    valid = {ref for ref, mark in marks.items() if ref in tasks
             and all(mark[k] == v for k, v in _mark(tasks[ref]).items())}
    result["pending"] = len(valid) != len(marks) or any(t["active"] and r not in valid for r, t in tasks.items())
    cutoff = (datetime.fromisoformat(stamp) - RETENTION).isoformat()
    changes = sorted((r for r in valid if marks[r]["change"] and marks[r]["at"] >= cutoff),
                     key=lambda r: (marks[r]["at"], r), reverse=True)
    result["change_count"] = len(changes)
    for ref in changes[:8]:
        t = tasks[ref]
        result["changes"].append(dict(ref=ref, subject=t["subject"], area=review.ai.LABEL[t["agent"]],
                                      at=marks[ref]["at"], change=marks[ref]["change"], active=t["active"]))
    for plan in snapshot["plans"]:
        refs = plan["refs"]
        if not valid.issuperset(refs):
            continue
        items = groups.get(tasks[refs[0]]["key"], [])
        if refs != [t["ref"] for t in items]:
            continue
        result["total"] += 1
        result["overdue"] += sum(t["overdue"] for t in items)
        if kind == "overdue":
            items = [t for t in items if t["overdue"]]
        elif kind == "review":
            items = [t for t in items if t["status"] == "rectifying"]
        elif kind == "changes":
            items = [t for t in items if t["ref"] in changes[:8]]
        result["matched"] += len(items)
        if not items or len(result["plans"]) >= 5:
            continue
        # 按追问筛选整组后再截取，不能因首页摘要未展示而遗漏待复核事项。
        steps = [dict(ref=t["ref"], area=review.ai.LABEL[t["agent"]], state=t["state"], title=t["title"],
                      overdue=t["overdue"], owner=t["owner"], due=t["due"], next=plan["steps"][t["ref"]])
                 for t in review.sample(items, 6)]
        result["plans"].append({**review._headline(items), "decision": plan["decision"], "steps": steps})
    return result


def summary(data):
    stamp = (data["scanned_at"] or "")[:16].replace("T", " ")
    if data["status"] == "off":
        return "当前项目仅手动巡查。" if not data["hours"] else "本实例未启用自动巡查，可手动巡查。"
    if data["status"] == "waiting":
        return "后台巡查尚无结果，等待首次运行。"
    if data["status"] == "stale":
        return f"上次巡查 {stamp}，记录已过期，请核查调度状态。"
    source = "手动巡查" if data["manual"] else "后台巡查"
    text = f"{source} {stamp} · 清单内 {data['total']} 组，{data['overdue']} 项逾期。"
    if data["pending"]:
        text += "台账已变化，相关建议已隐藏，可立即巡查。"
    return text


def answer(conn, user, question, agent, kind):
    snapshot = read(conn, user)
    tasks = review._collect(conn, user, snapshot["marks"]) if snapshot["status"] == "ready" else {}
    data = present(snapshot, tasks, review._groups(tasks), kind)
    lines = [summary(data)]
    if kind == "tasks":
        from . import inquiry_tasks
        active = [t for t in inquiry_tasks.list_tasks(conn, user)["items"] if t["state"] != "closed"]
        lines.append(f"当前计划有 {len(active)} 项未结束的调查任务。可点“调查任务”登记核实依据。")
        for task in active[:8]:
            pending = "、".join(r["label"] for r in task["checks"] if not r["verified"])
            lines.append(task["name"] + " · " + task["title"] + (" · 待核 " + pending if pending else ""))
    if kind in ("all", "inquiry"):
        info = patrol_inquiry.read(conn, user)
        lines.extend(patrol_inquiry.lines(info))
        if kind == "inquiry" and not info:
            lines.append("项目未启用主动调查。管理员可在项目设置中开启。")
    refs = []
    if data["status"] == "ready" and kind not in ("inquiry", "tasks"):
        if kind in ("overdue", "review"):
            label = "逾期未整改" if kind == "overdue" else "待复核"
            lines.append(f"清单内{label} {data['matched']} 项。")
        if kind == "all" and data["total"] > len(data["plans"]):
            lines.append("按优先级展示前 5 组。")
        plans = data["plans"] if kind != "changes" else []
        for p in plans:
            decision = p["decision"] if kind == "all" and len(p["areas"]) > 1 else ""
            lines.append(f"\n{p['subject']} · {p['count']} 项。{decision}")
            for step in p["steps"]:
                refs.append(step["ref"])
                due = step["due"] + (" 已逾期" if step["overdue"] else " 到期") if step["due"] else ""
                title = step["title"] if step["title"] != p["subject"] else ""
                info = " · ".join(filter(None, (step["area"], title, step["state"], step["owner"], due, step["next"])))
                lines.append(f"{info} [{step['ref']}]")
            if p["count"] > len(p["steps"]):
                lines.append("本组展示各专业重点共 6 项，请进入协同研判继续核查。")
        if not data["total"] and not data["pending"] and kind == "all":
            lines.append("未发现需优先核查的在办事项，仍需现场核实。")
        if kind == "changes" or (kind == "all" and data["changes"]):
            limit = "，展示最近 8 项" if data["change_count"] > 8 else ""
            lines.append(f"\n近 7 天有 {data['change_count']} 项变化，每项只列最近一次{limit}。")
            for c in data["changes"]:
                refs.append(c["ref"])
                lines.append(f"{c['at'][5:16].replace('T', ' ')} · {c['subject']} · {c['area']} · {c['change']} [{c['ref']}]")
    refs = list(dict.fromkeys(refs))
    return dict(answer="\n".join(lines), question=question, refs=refs, facts_count=len(refs),
                choices=[dict(ref=p["ref"], subject=p["subject"]) for p in data["plans"]] if kind not in ("inquiry", "tasks") else [],
                plan=dict(need=[], keywords=[], activity_codes=[], date_from=None, date_to=None),
                action_target=None, agent=agent, scope="本岗位最近一次后台巡查", topics=[],
                provider="rule", degraded=False, patrol=True)
