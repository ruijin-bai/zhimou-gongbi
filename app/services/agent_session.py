"""问答路由与短追问。只复用本人同一智能体的问题，数据和权限每次重新查。"""
import re

from ..agents import AGENT_BY_KEY
from ..db import all_, dumps, one, tx
from ..routers import myagents
from . import qa


class PlanChanged(ValueError):
    pass


def _require_batch(conn, user, expected):
    if expected is None:
        return
    from . import p6
    if user["role"] not in ("manager", "eng_sup"):
        raise PermissionError("当前岗位不能从计划体检转问")
    if (p6.current_import(conn, user["project_id"]) or {}).get("id") != expected:
        raise PlanChanged("P6 已换版，原节点没有提交。请核对当前批次、节点名称和日期后重新提问。")


class AgentMissing(ValueError):
    pass


def resolve(conn, user, agent=None, custom=None):
    if custom is not None:
        card = myagents.get_mine(conn, user, custom)
        if not card:
            raise AgentMissing("自定义智能体不存在或已删除，请重新选择")
        agent, style, name = card["base"] or None, card["instructions"], card["name"]
    else:
        style, name = "", AGENT_BY_KEY.get(agent or "analyst", {}).get("name", "")
    if not qa.can_ask(user, agent):
        raise PermissionError("该智能体不在你的岗位可提问范围内")
    return agent, style, name


def addressed(conn, user, text):
    aliases = [(row["name"], None, row["id"]) for row in all_(conn,
               "SELECT id,name FROM custom_agents WHERE project_id=? AND user_id=? AND deleted_at IS NULL",
               (user["project_id"], user["id"]))]
    for key, card in AGENT_BY_KEY.items():
        for alias in {card["name"], card["name"].removesuffix("Agent"), key}:
            aliases.append((alias, key, None))
    matches = []
    for alias, key, cid in aliases:
        m = re.match(re.escape(alias) + r"(?:[\s：:,，]+|$)", text[1:], re.I)
        if m:
            matches.append((len(alias), key, cid, text[1 + m.end():].strip()))
    if not matches:
        raise ValueError("找不到指定智能体，请用“@名称 空格 问题”或直接点选智能体")
    longest = max(m[0] for m in matches)
    best = [r for r in matches if r[0] == longest]
    if len(best) > 1:
        raise ValueError("存在同名智能体，请直接点选对应卡片或修改名称")
    return best[0][1:]


_FOLLOW = re.compile(r"^(?:请|能否|能不能)?(?:那|它|这|该|其中|还有|再|为什么|原因|谁|责任人|什么时候|期限|影响|依据|怎么|具体|哪些|哪天|按|继续|仅|只|如何|有没有|整改了|何时|多少|还差|展开|是否|已完成|给出|列出|换成)")
_NEW = re.compile(r"[A-Za-z]+\d+|\d+\s*[#号]|换个问题|另外|新问题")


def ask(conn, user, text, agent=None, custom=None, previous_id=None, *, plan_batch=None):
    _require_batch(conn, user, plan_batch)
    question = text.strip()
    if question.startswith(("@", "＠")):
        agent, custom, question = addressed(conn, user, question)
        previous_id = None
    if not question or len(question) > 300:
        raise ValueError("问题不能为空且不超过300字")
    agent, style, name = resolve(conn, user, agent, custom)
    if previous_id and one(conn, """SELECT 1 FROM ask_answer_basis b JOIN ask_history h ON h.id=b.history_id
                         WHERE h.id=? AND h.project_id=? AND h.user_id=? AND b.role<>?""",
                         (previous_id, user["project_id"], user["id"], user["role"])):
        previous_id = None
    mode, key = ("custom", str(custom)) if custom is not None else ("ask", agent or "")
    effective = question
    from . import agent_patrol, resource_agent
    resource_follow = resource_agent.FOLLOW.fullmatch(question)
    if previous_id and (_FOLLOW.search(question) or agent_patrol.FOLLOW.fullmatch(question) or resource_follow) and not _NEW.search(question):
        row = one(conn, """SELECT c.query,c.base,c.action_target FROM ask_history h JOIN ask_context c ON h.id=c.history_id
                          WHERE h.id=? AND h.project_id=? AND h.user_id=? AND h.mode=? AND h.agent=? AND h.deleted_at IS NULL""",
                  (previous_id, user["project_id"], user["id"], mode, key))
        if row and row["base"] == (agent or "") and resource_agent.INTENT.search(row["query"].split("\n追问：")[0]):
            follow = resource_agent.continuation(row["query"].split("\n追问：")[0], question)
            if follow and len(follow) <= 300:
                effective = follow
        elif row and row["base"] == (agent or "") and (_FOLLOW.search(question) or agent_patrol.query_kind(row["query"])):
            # 保留主题和当前追问，避免对话越长旧问题越多、旧回答被当作事实。
            topic = row["query"].split("\n追问：", 1)[0]
            if row["action_target"] and re.search(r"谁|责任人|期限|这条|该隐患|何时整改", question):
                topic = row["action_target"] + " 整改情况"
            combined = topic + "\n追问：" + question
            if len(combined) <= 300:
                effective = combined
    from . import joint_review, review_memory, review_tools, node_advice, p6, recovery_memory, recovery_review
    from .brief import ask_scope_ok
    from .. import roles
    result = qa.project_refusal(conn, user, question, agent)
    can_review = not result and agent in (None, "", "analyst") and (user["role"] not in roles.PM_SCOPE or ask_scope_ok(question))
    if not result and not recovery_review.requested(question):
        result = node_advice.try_ask(conn, user, question, agent, previous_id, mode, key)
    shortcut = (review_tools.clarify_scenario(conn, user, previous_id, mode, key, agent, question)
                if previous_id and can_review and joint_review.allowed(user) else None)
    if result:
        effective = result.pop("_topic", question)
    elif shortcut:
        effective, target = shortcut
        result = joint_review.run(conn, user, effective, style, target=target)
    elif can_review and joint_review.allowed(user) and review_memory.QUERY.fullmatch(question):
        effective = question
        result = review_memory.answer(conn, user, mode, key)
    elif can_review and joint_review.allowed(user) and recovery_memory.QUERY.fullmatch(question):
        effective = question
        result = recovery_memory.answer(conn, user, question)
    elif (can_review and joint_review.allowed(user) and previous_id
          and re.fullmatch(r"(?:请|再|帮我)*(?:比较|比选|对比)(?:一下)?(?:这|上面这)?两[个套]?(?:赶工)?方案[。？！?]*", question)
          and (result := joint_review.follow(conn, user, previous_id, mode, key, agent, question))):
        effective = question
    elif can_review and joint_review.allowed(user) and joint_review.requested(question):
        effective = question
        target = None
        resume = recovery_review.RESUME.fullmatch(question)
        prior_id = None
        if resume:
            link = joint_review.previous(conn, user, previous_id, mode, key, agent)
            if not link:
                raise ValueError("请先在本会话打开一份有效的赶工会审记录")
            prior_id, target = link["history_id"], link["subject_key"]
        elif (previous_id and review_tools.requested(question) and not _NEW.search(question)
                and (recovery_review.FOLLOW.fullmatch(question) or re.fullmatch(r"(?:那|再|继续|上次|这个|本作业|该作业|如果|假如|将|把|对它|按|改成|请|帮我|"
                                 r"深度研判|深入研判|综合决策|交叉验证|剩余工期|分别|缩短|压缩|减少|和|与|或|及|"
                                 r"能否赶工|能不能赶工|可以赶工吗|赶工|对比方案|试算|复算|影响|会怎样|呢|[0-9%％，。、！？,?\s])+", question))):
            link = joint_review.previous(conn, user, previous_id, mode, key, agent)
            if link:
                old = joint_review.current(conn, user, link["history_id"])
                if old["missing"] or not old["pending"]:
                    raise ValueError("原研判对象已变化，请明确当前作业编号")
                target = link["subject_key"]
        result = joint_review.run(conn, user, question, style, target=target, prior_id=prior_id)
        if prior_id:
            effective = result["review"]["subject"] + "\n追问：" + question
        elif target:
            effective = old["subject"] + "\n追问：" + question
    elif can_review and not _NEW.search(question):
        result = joint_review.follow(conn, user, previous_id, mode, key, agent, question)
    if not result:
        result = qa.ask(conn, user, effective, agent, style)
    with tx(conn):
        # 读取后若换版，在写事务内再拦截一次，不落入问答历史或计量。
        _require_batch(conn, user, plan_batch or result.get("comparison_batch"))
        context = result.pop("_node_context", None)
        if context and (p6.current_import(conn, user["project_id"]) or {}).get("id") != context[0]:
            raise ValueError("P6 已换版，请重新指定节点")
        hid = myagents.record_ask(conn, user, mode, question, result["answer"], key, name)
        # 会审单另有不可变快照和失效规则，保留原决定供复查。
        refs = [] if result.get("_snapshot") or result.get("tracking_id") else result.get("refs") or []
        conn.execute("INSERT INTO ask_answer_basis(history_id,role,basis_json) VALUES(?,?,?)",
                     (hid, user["role"], dumps(myagents.reference_basis(conn, user, refs))))
        if not result.get("out_of_scope"):
            conn.execute("INSERT INTO ask_context(history_id,query,base,action_target) VALUES(?,?,?,?)",
                         (hid, effective, agent or "", result.get("action_target")))
        if context:
            conn.execute("INSERT INTO ask_node_context(history_id,import_id,milestone_code,focus_code,slip_days,params_json) VALUES(?,?,?,?,?,?)",
                         (hid, *context))
            transfer = result.get("node", {}).get("calc", {}).get("transfer") or {}
            for ordinal, option in enumerate(transfer.get("options", []), 1):
                option["reference"] = f"{hid}/{ordinal}"
        snapshot = result.pop("_snapshot", None)
        if snapshot:
            result["review"] = joint_review.record(conn, user, hid, snapshot)
            if result["review"].get("investigation", {}).get("stale"):
                result["answer"] = "研判期间依据发生变化或清单未覆盖全部事项，请重新核查。"
                result["degraded"] = True
                conn.execute("UPDATE ask_history SET answer=? WHERE id=?", (result["answer"], hid))
        if result.get("tracking_id"):
            conn.execute("INSERT INTO joint_followups(history_id,review_id) VALUES(?,?)", (hid, result["tracking_id"]))
    return {**result, "history_id": hid, "question": question, "effective_question": effective,
            "continued": effective != question or bool(result.get("tracking_id")), "agent": agent, "agent_name": name, "custom": custom}
