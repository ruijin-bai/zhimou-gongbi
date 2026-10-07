"""“问工笔”：规划 → 检索 → 有据回答。"""
from __future__ import annotations

from datetime import date, timedelta

from .. import roles as R
from ..ai import qa_agent
from ..ai.client import call_json
from ..agents import AGENT_BY_KEY
from ..db import all_, loads
from . import facts as facts_svc
from . import output as output_svc
from . import p6
from . import reports as report_svc
from .logs import progress_state

# 各 Agent 的问答范围：只查本职相关的数据源，回答时只以本职身份作答。key 与 agents.py 一致；analyst/空 = 全部数据（问工笔）。
# sources：logs 日志/进度，alerts 进度预警，plan P6计划，findings:<agent> 该Agent发现的事项台账，dq 日志预审结果，output 周产值，reports 周月报，brief 今日简报
SCOPES: dict[str, dict] = {
    "scribe": {"sources": ["logs"], "scope": "施工日志的内容与整理情况（做了什么、投入多少人和机械、遇到什么问题）"},
    "safety": {"sources": ["findings:safety"], "scope": "安全隐患台账（隐患、等级、责任人、期限、整改与复核结论）"},
    "quality": {"sources": ["findings:quality", "logs"], "scope": "质量问题与质控提醒台账，以及日志中记录的质量类问题"},
    "dq": {"sources": ["dq"], "scope": "日志数据审核结果（预审评分与发现的完整性、一致性、重复照片等问题）"},
    "progress": {"sources": ["alerts", "plan", "logs"], "scope": "P6 计划、进度预警、关键作业滞后及原因"},
    "output": {"sources": ["output"], "scope": "周产值（实际与计划）、月末预测和产值分析"},
    "report": {"sources": ["reports"], "scope": "已生成的周报、月报内容"},
    "brief": {"sources": ["brief", "alerts"], "scope": "今日简报与进度预警中需要关注或决策的事项"},
}
# 问工笔（不指定 Agent / analyst）只检索日志、进度预警与 P6 计划；产值、日志预审只经对应 Agent 问，且项目经理不开放（见 ask 的岗位检查）
DEFAULT_SOURCES = ("logs", "alerts", "plan")


def _findings_facts(conn, pid: int, agent: str, words: list[str]) -> list[str]:
    rows = all_(conn, "SELECT * FROM findings WHERE project_id=? AND agent=? AND confirmed_at IS NOT NULL ORDER BY id DESC LIMIT 80", (pid, agent))
    out = []
    for r in rows:
        body, ver = loads(r["body_json"], {}), loads(r["verify_json"]) or {}
        text = f"{r['title']} {body.get('desc', '')} {body.get('measure', '')}"
        if words and not any(w in text for w in words) and len(rows) > 30:
            continue
        out.append(f"[F{r['id']}] {r['created_at'][:10]} {r['kind']} 等级{r['level']} 状态{r['status']}：{r['title']}"
                   + (f" 措施：{body.get('measure')}" if body.get("measure") else "") + (f" 期限{r['due_date']}" if r["due_date"] else "")
                   + _verify_fact(ver, r["status"]))
    return out


def _verify_fact(ver: dict, status: str) -> str:
    """整改复核写成“AI 建议”（4.4 契约）：闭环前不写成已确认，模型给的理由跟在建议后面。"""
    from .site_agents import verify_label
    label = verify_label(ver, status)
    if not label:
        return ""
    reason = (ver.get("reason") or "").strip() if label.startswith("AI 建议") else ""
    return f" 整改复核：{label}" + (f"（{reason}）" if reason else "")


# 项目经理问到范围外的事（填报、记录率、日志/数据审核、产值等，关键词表与简报守卫 brief.scope_ok 同一张）：确定性拒答，不调用 AI
PM_REFUSAL = "不在项目经理的查看范围。可以问进度、质量、安全方面的问题，例如关键作业进度、预警、隐患整改。"


def _refuse(question: str, agent: str | None) -> dict:
    plan = {"need": [], "activity_codes": [], "keywords": [], "date_from": None, "date_to": None}
    return {"question": question, "plan": plan, "answer": PM_REFUSAL, "refs": [], "facts_count": 0,
            "agent": agent if agent in SCOPES else None, "degraded": False, "out_of_scope": True}


def _dq_facts(conn, pid: int) -> list[str]:
    out = []
    for r in all_(conn, "SELECT id, log_date, dq_json FROM logs WHERE project_id=? AND dq_json IS NOT NULL ORDER BY id DESC LIMIT 40", (pid,)):
        dq = loads(r["dq_json"], {})
        out.append(f"[L{r['id']}] {r['log_date']} 预审：{str(dq)[:260]}")
    return out


def _output_facts(conn, pid: int) -> list[str]:
    ov = output_svc.overview(conn, pid)
    out = [f"[产值] 周产值 {w['week']}：实际{w['record_actual'] if w['record_actual'] is not None else w['system']}，计划{w['planned']}（{ov['currency']}）" for w in ov["series"][-12:]]
    if ov.get("analysis"):
        out.append(f"[产值] 产值分析：{str(ov['analysis'].get('summary') or ov['analysis'])[:400]}")
    out.append(f"[产值] 清单映射：已确认{ov['maps_confirmed']}条，待确认{ov['maps_suggested']}条")
    return out


def _report_facts(conn, pid: int, role: str = "") -> list[str]:
    from ..ai import report_agent
    out = []
    for r in all_(conn, "SELECT id, kind, period_start, period_end, facts_json, narrative_json FROM reports WHERE project_id=? ORDER BY id DESC LIMIT 6", (pid,)):
        nar = loads(r["narrative_json"], {})
        if R.hides_output(role):  # 项目经理口径：与报表详情同一裁剪（不含产值节，其他节里的产值句也去掉）
            facts = loads(r["facts_json"], {}) or {}
            _f, _t, nar, _c = report_svc.pm_scope(facts, facts.get("template") or report_agent.default_template(r["kind"]), nar, [])
        out.append(f"[R{r['id']}] {'周报' if r['kind'] == 'week' else '月报'} {r['period_start']}~{r['period_end']}：{str(nar)[:500]}")
    return out


def _brief_facts(conn, pid: int) -> list[str]:
    from .brief import latest
    b = latest(conn, pid)
    if not b:
        return []
    return [f"[简报] {b.get('headline')}"] + [f"[简报] [{i.get('area')}] {i.get('title')}：{i.get('detail')} → {i.get('action')}" for i in b.get("items", [])]


def ask(conn, user: dict, question: str, agent: str | None = None) -> dict:
    question = question.strip()
    if not question or len(question) > 300:
        raise ValueError("问题不能为空且不超过300字")
    if agent and R.hides_output(user["role"]) and agent not in R.PM_AGENTS:
        # 项目经理只关注进度、质量、安全：日志整理、日志预审、产值 Agent 的问答不开放（前端不列，接口同样拒绝）
        raise PermissionError("该智能体不在项目经理的查看范围")
    if user["role"] in R.PM_SCOPE:
        from .brief import scope_ok
        if not scope_ok(question):
            return _refuse(question, agent)
    pid = user["project_id"]
    acts = p6.current_activities(conn, pid)
    by_code = {a["code"]: a for a in acts}
    hint = [f"{a['code']} {a['name']}" for a in acts if not a.get("act_finish")]
    plan_res = call_json(
        "qa.plan", system=qa_agent.PLAN_SYSTEM.replace("{today}", date.today().isoformat()),
        user=qa_agent.plan_prompt(question, hint), prompt_version=qa_agent.PROMPT_VERSION,
        mock=lambda: qa_agent.mock_plan(question, acts), validate=lambda d: qa_agent.normalize_plan(d, set(by_code)),
        # 规划输出不合格时降级为按关键词/日期规则检索（检索范围更宽，但仍只依据真实记录作答）
        fallback=lambda _t: qa_agent.normalize_plan(qa_agent.mock_plan(question, acts), set(by_code)),
        project_id=pid, user_id=user["id"], max_tokens=500, temperature=0.0, input_meta={"q_chars": len(question)},
    )
    plan = plan_res.data
    today = date.today()
    df = plan["date_from"] or (today - timedelta(days=30)).isoformat()
    dt = plan["date_to"] or today.isoformat()
    codes, words = set(plan["activity_codes"]), plan["keywords"]
    scope = SCOPES.get(agent or "")
    srcs = scope["sources"] if scope else None  # None = 问工笔：DEFAULT_SOURCES（日志、预警、P6），不含产值、日志预审
    if not scope:
        plan["need"] = [n for n in plan["need"] if n in DEFAULT_SOURCES or n == "progress"]
    else:
        plan["need"] =[n for n in ("logs", "alerts", "plan") if n in srcs] + (["progress"] if "plan" in srcs and "logs" in srcs else [])
    facts: list[str] = []
    for s_ in srcs or []:
        if s_.startswith("findings:"):
            facts += _findings_facts(conn, pid, s_.split(":")[1], words)
    if srcs:
        facts += (_dq_facts(conn, pid) if "dq" in srcs else []) + (_output_facts(conn, pid) if "output" in srcs else [])             + (_report_facts(conn, pid, user["role"]) if "reports" in srcs else []) + (_brief_facts(conn, pid) if "brief" in srcs else [])
    if "logs" in plan["need"] or "progress" in plan["need"]:
        rows = all_(conn, """SELECT l.id, l.log_date, l.content_json, u.name author FROM logs l JOIN users u ON u.id=l.author_id
                             WHERE l.project_id=? AND l.mode='ai' AND l.status IN ('submitted','approved') AND l.log_date BETWEEN ? AND ?
                             ORDER BY l.log_date DESC LIMIT 120""", (pid, df, dt))
        for r in rows:
            c = loads(r["content_json"], {})
            items = [("施工", w.get("activity_code"), f"{w.get('part', '')}{w.get('process', '')}：{w.get('desc', '')}") for w in c.get("works", [])]
            items += [("进度", p.get("activity_code"), f"{p.get('qty') or ''}{p.get('unit') or ''} 累计{p.get('pct')}%") for p in c.get("progress", [])]
            items += [("问题", i.get("activity_code"), f"{i.get('type')}/{i.get('severity')}：{i.get('desc')} 措施：{i.get('measure')}") for i in c.get("issues", [])]
            items += [("人员", None, f"{x['trade']}{x.get('count') or ''}人") for x in c.get("labor", [])]
            items += [("机械", None, f"{x['name']}{x.get('count') or ''}台 {x.get('status', '')}") for x in c.get("machinery", [])]
            for kind, code, text in items:
                hit = (not codes and not words) or (code and code in codes) or any(w in text for w in words)
                if hit:
                    facts.append(f"[L{r['id']}] {r['log_date']} {r['author']} {kind}{'(' + code + ')' if code else ''}：{text}")
            if len(facts) > 120:
                break
    if "alerts" in plan["need"]:
        q = "SELECT * FROM alerts WHERE project_id=? AND rule<>'stale' ORDER BY id DESC LIMIT 40"
        for a in all_(conn, q, (pid,)):
            if not codes or a["activity_code"] in codes or any(w in a["title"] for w in words):
                d = loads(a["detail_json"], {})
                judge = facts_svc.alert_judgement(conn, a) if a["explanation_json"] else ""  # 与最新判定天数不一致的旧分析不再引用
                facts.append(f"[W{a['id']}] {a['as_of']} {a['title']}（状态{a['status']}，滞后{d.get('slip_days')}天，浮时{d.get('total_float_d')}天）"
                             + (f" 分析：{judge}" if judge else ""))
    if "plan" in plan["need"] or "progress" in plan["need"]:
        imp = p6.current_import(conn, pid)
        state = progress_state(conn, pid, imp) if imp else {}
        targets = [by_code[c] for c in codes] if codes else [a for a in acts if any(w in a["name"] for w in words)][:15]
        for a in targets:
            st = state.get(a["code"]) or {}
            facts.append(f"[{a['code']}] {a['name']}：P6计划 {a.get('early_start')}~{a.get('early_finish')}，总浮时{a.get('total_float_d')}天，"
                         f"P6完成{a.get('phys_pct')}%（数据日期{imp['data_date'] if imp else '无'}），日报最新累计{st.get('pct')}%（{st.get('pct_date')}）")
    facts_text = "\n".join(facts[:160]) or "（没有检索到记录）"
    res = call_json(
        "qa.answer", system=qa_agent.ANSWER_SYSTEM, user=f"用户问题：{question}\n\n【检索结果】\n{facts_text}",
        prompt_version=qa_agent.PROMPT_VERSION, mock=lambda: qa_agent.mock_answer(question, facts_text),
        validate=qa_agent.normalize_answer, fallback=qa_agent.fallback_answer, project_id=pid, user_id=user["id"],
        max_tokens=1200, input_meta={"facts": len(facts)},
    )
    ans = res.data
    return {"question": question, "plan": plan, "answer": ans["answer"], "refs": ans["refs"], "facts_count": len(facts),
            "agent": agent if scope else None, "degraded": bool(res.degraded or plan_res.degraded)}
