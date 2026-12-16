"""赶工方案仅在问答中试算。存入原研判快照，不写 P6、正式方案、派单或审批。"""
from datetime import date
import logging
import re
import sqlite3

from .. import roles
from ..ai import recovery_review as ai
from ..ai.joint_review import LABEL
from . import brief, recovery_memory as memory, schedule

log = logging.getLogger("zhimou.recovery_review")
INTENT = re.compile(r"自主拟案|(?:自主|自行|主动|自己)(?:设计|提出|制定|编制|生成|拟定|拟)?(?:一[个套份项])?赶工方案|"
                    r"赶工方案.{0,18}(?:质疑|质询|多专业会审|反驳|修订后复算|多轮协商)|多专业会审赶工方案|"
                    r"(?:多轮协商|比较|比选|提出|拟定).{0,10}(?:两套|两个|多套|备选)?赶工方案")
MULTI = re.compile(r"多轮协商|重拟|备选|两套|两案|多套|比选")
RESUME = re.compile(r"(?:请|那|再|帮我|让智能体)*(?:继续协商|继续多轮协商|要求重拟|重新协商)(?:[，,。 ](?:请)?(?:比较|比选)两套备选方案)?[。？！?]*")
COMPARISON = re.compile(r"备选|哪一?套|两[个套]?(?:赶工)?方案|[AB]\s*(?:方?案|和|或|与|、|/)|比选依据|如何取舍|"
                        r"为什么.*(?:暂缓|重拟|优先)|协商结果|第三轮|资源差异", re.I)
FOLLOW = re.compile(r"(?:请|那|再|帮我|继续|让智能体)*(?:自主拟案|(?:自主|自行)(?:提出|拟定|制定|生成)?(?:一[个套份])?赶工方案)[。？！?]*")
RECHECK = re.compile(r"还(?:有|需).*?(?:异议|疑点|核实)|谁反对|质疑了什么|质询意见|二次复核|第二轮|各专业意见|自相矛盾|前后矛盾|答复.*矛盾")
QUESTION = re.compile(r"为什么(?:修改|修订|改案|撤回|保留)|初稿|修订稿|哪些异议|改了什么|" + RECHECK.pattern + "|" + COMPARISON.pattern + "|" + memory.FOLLOW.pattern)
STANCE = {"revise": "要求修订", "oppose": "反对", "verify": "待核实"}
DECISION = {"withdraw": "撤回", "retain": "保留初稿", "revise": "修订"}
LIMIT = 24


def requested(text):
    return bool((INTENT.search(text) or RESUME.fullmatch(text))
                and not re.search(r"不要|不必|无需|取消|不做|禁止|不想", text))


def query(ref):
    return f"围绕 {ref} 自主提出赶工方案，以项目整体提前为目标，进度、安全、质量分别质疑后再决定是否修订。"


def _source(stage):
    return {"mock": "离线模拟", "recorded": "留存意见", "unavailable": "未取得意见", "not_run": "未执行",
            "rule": "规则回退"}.get(stage["provider"], "模型")


def _catalog(conn, user, run, groups):
    net = schedule.build_network(conn, user["project_id"], date.today())
    if not net or net["import"]["id"] != run["batch"]:
        raise ValueError("计划变更")
    fw = schedule.forward(net)
    floats = schedule.backward_float(net, fw)
    candidates = [k for k, n in net["nodes"].items() if not n["milestone"] and not n["done"] and n["dur"] > 0
                  and (user["role"] not in roles.PM_SCOPE or brief.scope_ok(n["name"]))]
    candidates.sort(key=lambda k: (k != run["code"], floats[k], -fw[k][1], k))
    selected = set(candidates[:LIMIT])
    successors = {k: [] for k in selected}
    for r in net["rels"]:
        if r["pred_code"] in successors and r["succ_code"] in selected:
            successors[r["pred_code"]].append(r["succ_code"])
    pool = {}
    for k in sorted(selected):
        n = net["nodes"][k]
        issues = groups.get("act:" + k, [])
        pool[k] = {"名称": n["name"], "剩余时长": round(n["dur"], 2), "时差": floats[k],
                   "预计完成距今天数": round(fw[k][1], 2), "清单内后续作业": successors[k][:8],
                   "在办数量": {name: sum(t["agent"] == area for t in issues) for area, name in LABEL.items()}}
    return pool, len(candidates)


def _trial(conn, user, run, pool, rows, previous=None):
    params = [dict(activity_code=m["activity_code"], duration_factor=1-m["cut"]/100) for m in rows]
    result = schedule.what_if(conn, user["project_id"], params)
    if result["import_id"] != run["batch"]:
        raise ValueError("试算期间计划变更")
    plan = [dict(m, name=pool[m["activity_code"]]["名称"], single=x["project_finish"]["gain_days"], without=x["without_measure"]["after"],
                 marginal=x["gain_at_risk_days"]) for m, x in zip(rows, result["measures"], strict=True)]
    targets = {t["code"]: {"name": t["name"], "gain": t["gain_days"], "code": t["code"], "base": t["base"], "after": t["after"]} for t in result["targets"]
               if user["role"] not in roles.PM_SCOPE or brief.scope_ok(t["name"])}
    for m, detail in zip(plan, result["measures"], strict=True):
        lost = [{"name": targets[k]["name"], "days": v} for k, v in detail["target_loss_days"].items()
                if k in targets]
        m["node_losses"] = sorted(lost, key=lambda v: -v["days"])[:5]
        m["affected_nodes"] = len(lost)
    trial = {"measures": plan, "project": result["project_finish"],
             "targets": list(targets.values())[:5], "target_count": len(targets)}
    history = run["proposal"].get("experience")
    if history:
        codes = {m["activity_code"] for m in plan}
        relevant = [e for e in history["items"] if any(m["activity_code"] in codes for m in e["measures"])]
        trial["prior_feedback"] = [e["summary"] for e in relevant]
        # 比选限制对全部匹配记录生效，不受传给模型的条数限制。
        records = (memory.recall(conn, user["project_id"], run["batch"], {k: v["名称"] for k, v in pool.items()})
                   if history["total"] > len(history["items"]) else history["items"])
        trial["feedback_checks"] = memory.cautions(records, plan)
    constraints = memory.holds(conn, user["project_id"], plan)
    if constraints:
        trial.setdefault("feedback_checks", []).extend(constraints)
    if previous is not None:
        if previous.keys() != targets.keys():
            raise ValueError("两轮节点不一致")
        losses = [f"{t['name']}由提前 {previous[k]['gain']:g} 天变为" +
                  (f"提前 {t['gain']:g} 天" if t["gain"] else "不提前")
                  for k, t in targets.items() if t["gain"] < previous[k]["gain"]]
        if losses:
            trial["tradeoff"] = "、".join(losses[:3]) + (f"等 {len(losses)} 项" if len(losses) > 3 else "")
    return trial, targets


def _facts(groups, run, trial):
    codes = {m["activity_code"] for m in trial["measures"]}
    facts = {}
    for area in LABEL:
        facts[area] = {"在办记录": [{"作业": code, "编号": t["ref"], "事项": t["title"], "状态": t["state"],
                               "是否逾期": t["overdue"]} for code in sorted(codes)
                              for t in groups.get("act:" + code, []) if t["agent"] == area][:20],
                       "入口作业核查": [s["detail"] for s in run["steps"] if s["area"] == area
                                      and run["code"] in codes]}
    return facts


def _changes(before, after):
    old = {m["activity_code"]: m for m in before["measures"]}
    new = {m["activity_code"]: m for m in after["measures"]}
    changes = []
    for key, m in old.items():
        n = new.get(key)
        if not n:
            changes.append("移除" + m["name"])
            continue
        if n["cut"] != m["cut"]:
            changes.append(f"{m['name']}缩短比例由 {m['cut']}% 调至 {n['cut']}%")
        if (n["needs"], n["action"]) != (m["needs"], m["action"]):
            changes.append(m["name"] + "调整措施或资源")
    changes.extend("增加" + new[k]["name"] for k in new if k not in old)
    return changes


def _review_round(conn, user, run, groups, pool, rows, prior=None, previous=None):
    trial, targets = _trial(conn, user, run, pool, rows, previous)
    opinions = ai.challenge(user, trial, _facts(groups, run, trial), prior)
    return {"trial": trial, "reviews": opinions}, targets


def _summary(run, status, note, *, failed=False):
    p = run["proposal"]
    p.update(status=status, note=note)
    run["degraded"] = bool(failed or run["planner"]["provider"] == "rule" or any(
        s["status"] == "error" for s in run["steps"]))
    run["confidence"] = {"blocked": "暂停拟案", "incomplete": "会审未完成", "withdraw": "已撤回",
                         "disputed": "仍有异议", "verify": "仅供人工复核", "none": "未提出措施"}[status]
    run["decision"] = run["confidence"] + "。" + note
    if run["holds"]:
        run["decision"] += "入口作业仍有 " + "、".join(run["holds"]) + " 待核实。"
    run["decision"] += "未放行，未改写计划。"
    # 具体质询只挂到被评的措施，不把其他作业的风险贴回入口作业。
    return [dict(agent=area, provider=r["provider"], run_id=r["run_id"], checks={}, refs=[])
            for area, r in (p["rounds"][-1]["reviews"] if p["rounds"] else {}).items()]


def deliberate(conn, user, question, items, groups, run):
    if run.get("source_history_id"):
        p = run["proposal"]
        try:
            pool, _ = _catalog(conn, user, run, groups)
            first = p["rounds"][0]["trial"]
            rows = [{k: m[k] for k in ("activity_code", "cut", "action", "needs", "risk")} for m in first["measures"]]
            original, targets = _trial(conn, user, run, pool, rows)
            if original["project"] != first["project"] or original["targets"] != first["targets"]:
                raise ValueError("原试算已变更")
            return _negotiate(conn, user, question, run, groups, pool, targets, p["status"], p["note"])
        except (ValueError, KeyError, ArithmeticError, TypeError, sqlite3.Error, RuntimeError):
            log.exception("原会审无法续议")
            return _summary(run, "incomplete", "原会审未能按同版计划继续，请重新拟案。", failed=True)
    p = run["proposal"] = {"rounds": [], "changes": []}
    run["merge"] = {"provider": "not_run", "run_id": None}
    run["holds"] = [t["ref"] for t in items if t["agent"] != "progress"]
    run["batch"] = items[0].get("plan_batch")
    checks = {s["tool"]: s["status"] for s in run["steps"]}
    if (not run["code"] or any(checks.get(k) != "ok" for k in ("baseline", "path", "actual"))
            or set(checks.values()) & {"error", "conflict"} or len(items) != len(groups.get(items[0]["key"], []))):
        return _summary(run, "blocked", "计划、完成率、预警或下游关系未核清，请核实后再拟案。")
    try:
        pool, total = _catalog(conn, user, run, groups)
        p.update(eligible=total, considered=len(pool))
        if not pool:
            return _summary(run, "blocked", "当前计划缺少可试算的未完作业。")
        evidence = {"入口编码": run["code"], **{s["label"]: s["detail"] for s in run["steps"]
                                            if s["area"] == "progress"}}
        records = memory.recall(conn, user["project_id"], run["batch"], {k: v["名称"] for k, v in pool.items()})
        selected = memory.sample(records)
        if selected:
            p["experience"] = {"total": len(records),
                               "items": [dict(e, summary=memory.describe(e)) for e in selected]}
        draft = p["draft"] = ai.draft(user, question, pool, evidence, memory.context(selected))
        if draft["data"] is None:
            return _summary(run, "incomplete", "拟案未取得有效模型结果，未生成替代方案。", failed=True)
        rows = draft["data"]["measures"]
        if not rows:
            return _summary(run, "none", "起草人没有提出足以试算的措施。")
        first, targets = _review_round(conn, user, run, groups, pool, rows)
        p["rounds"].append(first)
        objections = {k: r["data"] for k, r in first["reviews"].items()}
        if not all(objections.values()):
            return _summary(run, "incomplete", "初稿缺少有效专业意见，不进入修订。", failed=True)
        revision = p["revision"] = ai.revise(user, question, pool, rows, first["trial"], objections)
        run["merge"] = {k: revision[k] for k in ("provider", "run_id")}
        result = revision["data"]
        if not result:
            return _summary(run, "incomplete", "未取得完整答复，初稿仅留作核查记录。", failed=True)
        if result["decision"] == "withdraw":
            return _summary(run, "withdraw", "起草人已撤回初稿，第一次试算不再作为建议。")
        if result["decision"] == "revise":
            prior = {k: {"初稿及复算": first["trial"], "质询": v, "答复": result["responses"][k]}
                     for k, v in objections.items()}
            second, _ = _review_round(conn, user, run, groups, pool, result["measures"], prior, targets)
            if first["trial"]["project"]["base"] != second["trial"]["project"]["base"]:
                raise ValueError("两轮基准不一致")
            p["rounds"].append(second)
            p["changes"] = _changes(first["trial"], second["trial"])
        final = p["rounds"][-1]
        if not all(r["data"] for r in final["reviews"].values()):
            return _summary(run, "incomplete", "修订后缺少有效复核意见，两稿均不能视为通过。", failed=True)
        disputed = [LABEL[k] for k, r in final["reviews"].items() if r["data"]["stance"] != "verify"]
        gain = final["trial"]["project"]["gain_days"]
        note = ("修订稿" if len(p["rounds"]) > 1 else "保留初稿，") + (
            f"按假设组合复算，项目预计提前 {gain:g} 天。" if gain > 0 else "未使项目完工提前。")
        if disputed:
            note += "、".join(disputed) + "仍有反对或修改意见。"
        if final["trial"].get("tradeoff"):
            note += final["trial"]["tradeoff"] + "。请核对节点优先级。"
        if len(p["rounds"]) > 1 and gain < first["trial"]["project"]["gain_days"]:
            note += f"较初稿少提前 {first['trial']['project']['gain_days'] - gain:.1f} 天（按展示值比较）。"
        holds = [t["ref"] for m in final["trial"]["measures"] if m["activity_code"] != run["code"]
                 for t in groups.get("act:" + m["activity_code"], []) if t["agent"] != "progress"]
        if holds:
            note += f"其他拟赶工作业仍有 {len(holds)} 项安全或质量事项（" + "、".join(holds[:5]) + "）待处理。"
        checks = final["trial"].get("feedback_checks")
        if checks:
            note += f"另有 {len(checks)} 项复盘条件待核实。"
        status = "disputed" if disputed or holds or checks or gain <= 0 else "verify"
        return _negotiate(conn, user, question, run, groups, pool, targets, status, note + "资源和工序条件待人工核实。")
    except (ValueError, KeyError, ArithmeticError, TypeError, sqlite3.Error, RuntimeError):
        log.exception("赶工试算或会审未完成")
        return _summary(run, "incomplete", "未取得同版计划的完整复算与会审结果，请重核。", failed=True)


def follow(run, question, origins=False):
    """只引用仍有效的研判快照。分开呈现模型意见、程序观察与台账状态。"""
    p = run["proposal"]
    out = [run["decision"]]
    if memory.FOLLOW.search(question):
        return out + (_experience_lines(p) or ["这次拟案未引用项目复盘，不能据此推断历史效果。"])
    if origins:
        out.extend(_experience_lines(p))
        out.append("程序校验权限与证据冲突，每稿最多三项措施，允许一次修订，最多再比选两套新方案，缩短比例限 1% 至 50%。"
                   "单项、组合、移除措施后的贡献和节点变化由排程程序计算。")
        if "eligible" in p:
            out.append(f"程序从 {p['eligible']} 项可试算作业中提供 {p['considered']} 项。")
        if p.get("draft") and (p["draft"]["data"] or {}).get("measures"):
            out.append(_source(p["draft"]) + "选择作业、比例及措施。")
        planner = run["planner"]
        optional = [planner["options"][k] for k in planner["selected"] if k not in planner["required"]]
        out.append("程序要求必查 " + "、".join(planner["options"][k] for k in planner["required"]) + "。")
        if optional:
            out.append(_source(planner) + "另选 " + "、".join(optional) + "。")
        out.append("专业分工、复核顺序、限制条件由程序固定。未解决的反对、暂不纳入承诺或相关安全质量事项会限制推荐，是否批准须由人决定。")
    if not origins and COMPARISON.search(question) and p.get("negotiation"):
        detail = bool(re.search("详细|展开|逐项|具体|措施|复审|各专业", question))
        return out + _comparison_lines(p, detail=detail)
    if not origins and not RECHECK.search(question):
        return lines(run)
    revision = (p.get("revision") or {}).get("data")
    for i, record in enumerate(p["rounds"]):
        trial = record["trial"]
        names = {m["activity_code"]: m["name"] for m in trial["measures"]}
        out.append(("初稿" if not i else "修订稿") + " · " +
                   "、".join(f"{m['name']}缩短 {m['cut']}%" for m in trial["measures"]) +
                   f"。程序复算项目提前 {trial['project']['gain_days']:g} 天。")
        for area, r in record["reviews"].items():
            v = r["data"]
            if not v:
                out.append(LABEL[area] + "未取得有效意见。")
                continue
            out.append(f"{LABEL[area]} · {_source(r)} · {names[v['activity_code']]} · {STANCE[v['stance']]}。{v['issue']}")
            if not i and revision and not origins:
                out.append("起草人答复 · " + revision["responses"][area])
            if i or not revision:
                out.append("还需核实 · " + v["check"])
        if not i and revision:
            out.append(_source(p["revision"]) + "决定" + DECISION[revision["decision"]] + "。" + "。".join(p["changes"]))
    return out + _comparison_lines(p, detail=not origins)


def _experience_lines(p):
    exp = p.get("experience")
    if not exp:
        return []
    draft = p.get("draft") or {}
    lessons = {l["ref"]: l for l in (draft.get("data") or {}).get("lessons", [])}
    labels = {"adapt": "借鉴", "avoid": "规避", "verify": "待复核"}
    lines = [f"程序匹配 {exp['total']} 组历史反馈，提供 {len(exp['items'])} 组。初稿明确引用 {len(lessons)} 组。"]
    for item in exp["items"]:
        lines.append(item["summary"])
        use = lessons.get(item["ref"])
        if use:
            lines.append(f"{_source(draft)}初稿意图 · {labels[use['use']]} · {use['reason']}")
            if p["rounds"]:
                lines.append("程序对照 · " + memory.compare_draft(item, p["rounds"][0]["trial"]["measures"]))
    for key, r in [*(("初稿" if not i else "修订稿", r) for i, r in enumerate(p["rounds"])),
                   *((p.get("negotiation") or {}).get("options") or {}).items()]:
        lines.extend(key + " · 程序复核 · " + t for t in r["trial"].get("feedback_checks", []))
    lines.append("历史效果和资源状态仅供核实，不折算成本次工期收益。")
    return lines


def lines(run):
    p = run["proposal"]
    out = [run["decision"]]
    out.extend(_experience_lines(p))
    revision = (p.get("revision") or {}).get("data")
    for index, record in enumerate(p["rounds"]):
        trial = record["trial"]
        finish = trial["project"]
        out.append(("初稿" if index == 0 else "修订稿") +
                   f" · 项目预计完工 {finish['after']}，较基准 {finish['base']} 提前 {finish['gain_days']:g} 天。")
        out.extend(f"{t['name']}预计提前 {t['gain']:g} 天。" for t in trial["targets"])
        names = {m["activity_code"]: m["name"] for m in trial["measures"]}
        for m in trial["measures"]:
            out.append(f"{m['name']}剩余工期缩短 {m['cut']}% · {m['action']}。资源假设 · {m['needs']}。待核 · {m['risk']}。"
                       f"单项提前 {m['single']:g} 天，移除后组合减少 {m['marginal']:g} 天。")
            for node in m.get("node_losses", []):
                out.append(f"仅移除此措施，{node['name']}少提前 {node['days']:g} 天。")
        for area, opinion in record["reviews"].items():
            v = opinion["data"]
            if not v:
                out.append(LABEL[area] + "未取得有效意见。")
            else:
                out.append(f"{LABEL[area]} · {_source(opinion)} · {names[v['activity_code']]} · "
                           f"{STANCE[v['stance']]}。{v['issue']}。{v['check']}")
            if index == 0 and revision:
                out.append("答复 · " + revision["responses"][area])
        if index == 0 and revision:
            out.append(_source(p["revision"]) + "决定" + DECISION[revision["decision"]] + "。" + "。".join(p["changes"]))
    out.extend(_comparison_lines(p))
    out.append("试算收益不可相加，未核验成本、资源可得性或现场实施效果。")
    return [s.replace("。。", "。") for s in out]



def _limitations(option, groups, pledges):
    trial = option["trial"]
    blocks = list(trial.get("feedback_checks", []))
    if trial["project"]["gain_days"] <= 0:
        blocks.append("未取得全线工期收益")
    for m in trial["measures"]:
        k = m["activity_code"]
        if k in pledges:
            blocks.append(m["name"] + "有暂不纳入的承诺，须先补证")
        pending = [t["ref"] for t in groups.get("act:" + k, []) if t["agent"] != "progress"]
        if pending:
            blocks.append(m["name"] + "仍有安全或质量事项 " + "、".join(pending[:5]))
    for area, reviewer in option["reviews"].items():
        if not reviewer["data"]:
            blocks.append(LABEL[area] + "未完成复审")
        elif reviewer["data"]["stance"] != "verify":
            blocks.append(LABEL[area] + STANCE[reviewer["data"]["stance"]])
    return blocks


def _negotiate(conn, user, question, run, groups, pool, targets, status, note):
    """上轮答复即使写了采纳也要独立复核。最多追加一对备选，缺少任一专业意见便停止比选。"""
    from . import review_tools

    p = run["proposal"]
    latest = p["rounds"][-1]
    goal = run.get("objective", question)
    explicit = bool(run.get("source_history_id") or MULTI.search(question))
    n = p["negotiation"] = {"options": {}, "pick": None}

    def fresh():
        return review_tools.stamp(conn, user, "act:" + run["code"], run["checked"]) == run["signature"]

    def stop(message):
        return _summary(run, "incomplete", message + "未给出优先方案。", failed=True)

    if not fresh():
        return stop("核查依据已变化。")
    stage = n["moderator"] = ai.reconcile(user, goal, p, explicit)
    if not stage["data"]:
        return stop("未取得有效的分歧核查意见。")
    n["pledges"] = ai._pledges(p)
    instruction = {**stage["data"], "pledged": list(n["pledges"])}
    action = instruction["decision"]
    if action == "keep":
        return _summary(run, status, note)
    if action == "pause":
        return _summary(run, "disputed", "会审建议暂停重拟，先补证。")
    if not fresh():
        return stop("分歧核查期间依据已变化。")
    offered = n["redraft"] = ai.alternatives(user, goal, pool, p, instruction)
    if offered["data"] is None:
        return stop("未取得两套不同且可独立试算的备选。")
    if not offered["data"]["A"]:
        return _summary(run, "disputed", "起草人未找到两套可比较的假设，暂缓取舍。")
    options = n["options"]
    for key in ("A", "B"):
        if not fresh():
            return stop("重拟期间依据已变化。")
        rows = offered["data"][key]
        prior = {k: {"备选": key, "主持人要求": instruction["request"],
                     "前稿措施": latest["trial"]["measures"],
                     "上轮意见": r["data"], "原答复": p["revision"]["data"]["responses"][k]}
                 for k, r in latest["reviews"].items()}
        option, _ = _review_round(conn, user, run, groups, pool, rows, prior, targets)
        if option["trial"]["project"]["base"] != latest["trial"]["project"]["base"]:
            return stop("两案基准不一致。")
        option["blocks"] = _limitations(option, groups, n["pledges"])
        option["changes"] = _changes(latest["trial"], option["trial"])
        options[key] = option
    if not all(v["data"] for row in options.values() for v in row["reviews"].values()):
        return stop("备选缺少完整的三方复审意见。")
    if not fresh():
        return stop("复审期间依据已变化。")
    active = {m["name"] for r in options.values() for m in r["trial"]["measures"]}
    removed = {m["name"] for r in p["rounds"] for m in r["trial"]["measures"]
               if m["name"] and not any(m["name"] in current for current in active)}
    comparison = n["comparison"] = ai.compare(user, goal, options, removed)
    if not comparison["data"]:
        return stop("比选结果不完整或未通过限制校验。")
    pick = n["pick"] = comparison["data"]["pick"]
    gains = "，".join(f"{k} 案预计提前 {r['trial']['project']['gain_days']:g} 天" for k, r in options.items())
    if pick in options:
        delta = round(options[pick]["trial"]["project"]["gain_days"] - latest["trial"]["project"]["gain_days"], 1)
        gains += f"。仅在 A、B 中比选，所选方案较前稿全线提前量变化 {delta:+g} 天"
    if pick == "hold":
        return _summary(run, "disputed", gains + "。暂缓取舍，先补充核查资料。")
    return _summary(run, "verify", gains + f"。建议优先核查 {pick} 案的实施条件，尚不能实施。")


def _comparison_lines(p, *, detail=True):
    n = p.get("negotiation") or {}
    moderator = n.get("moderator") or {}
    m = moderator.get("data")
    if not m:
        return []
    decision = {"redraft": "要求重拟", "pause": "暂缓", "keep": "保留当前稿"}[m["decision"]]
    out = [f"主持人 · {_source(moderator)} · {decision}。{m['reason']}", "核查要求 · " + m["request"]]
    if m["withheld"]:
        out.append("答复承诺暂不纳入但仍在方案中 · " + "、".join(m["withheld"]))
    if n.get("redraft"):
        out.append("重拟来源 · " + _source(n["redraft"]))
    for k, r in n["options"].items():
        trial = r["trial"]
        out.append(f"{k} 案 · " + "、".join(f"{x['name']}缩短 {x['cut']}%" for x in trial["measures"]) +
                   f"。复算项目提前 {trial['project']['gain_days']:g} 天。")
        out.extend(f"{t['name']}提前 {t['gain']:g} 天。" for t in trial["targets"])
        if r.get("changes"):
            out.append("相对前稿 · " + "、".join(r["changes"]))
        if detail:
            out.extend(f"{x['name']} · {x['action']}　资源假设 · {x['needs']}　待核 · {x['risk']}" for x in trial["measures"])
            for area, review in r["reviews"].items():
                v = review["data"]
                if v:
                    out.append(f"{LABEL[area]} · {_source(review)} · {STANCE[v['stance']]}。{v['issue']}　{v['check']}")
        if r["blocks"]:
            out.append("不列为优先核查对象 · " + "、".join(r["blocks"]))
    result = (n.get("comparison") or {}).get("data")
    if result:
        out.append("综合比选 · " + _source(n["comparison"]) + " · " + result["reason"])
        out.extend(label + " · " + result[k] for k, label in {**LABEL, "resources": "资源"}.items())
    return [re.sub("withheld", "承诺未兑现清单", s, flags=re.I) for s in out]
