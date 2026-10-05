"""“问工笔”：规划 → 检索 → 有据回答。"""
from __future__ import annotations

from datetime import date, timedelta

from ..ai import qa_agent
from ..ai.client import call_json
from ..db import all_, loads
from . import p6
from .logs import progress_state


def ask(conn, user: dict, question: str) -> dict:
    question = question.strip()
    if not question or len(question) > 300:
        raise ValueError("问题不能为空且不超过300字")
    pid = user["project_id"]
    acts = p6.current_activities(conn, pid)
    by_code = {a["code"]: a for a in acts}
    hint = [f"{a['code']} {a['name']}" for a in acts if not a.get("act_finish")]
    plan = call_json(
        "qa.plan", system=qa_agent.PLAN_SYSTEM.replace("{today}", date.today().isoformat()),
        user=qa_agent.plan_prompt(question, hint), prompt_version=qa_agent.PROMPT_VERSION,
        mock=lambda: qa_agent.mock_plan(question, acts), validate=lambda d: qa_agent.normalize_plan(d, set(by_code)),
        project_id=pid, user_id=user["id"], max_tokens=500, temperature=0.0, input_meta={"q_chars": len(question)},
    ).data
    today = date.today()
    df = plan["date_from"] or (today - timedelta(days=30)).isoformat()
    dt = plan["date_to"] or today.isoformat()
    codes, words = set(plan["activity_codes"]), plan["keywords"]
    facts: list[str] = []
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
        q = "SELECT * FROM alerts WHERE project_id=? ORDER BY id DESC LIMIT 40"
        for a in all_(conn, q, (pid,)):
            if not codes or a["activity_code"] in codes or any(w in a["title"] for w in words):
                d = loads(a["detail_json"], {})
                exp = loads(a["explanation_json"], {}) or {}
                facts.append(f"[W{a['id']}] {a['as_of']} {a['title']}（状态{a['status']}，滞后{d.get('slip_days')}天，浮时{d.get('total_float_d')}天）"
                             + (f" 分析：{exp.get('judgement')}" if exp.get("judgement") else ""))
    if "plan" in plan["need"] or "progress" in plan["need"]:
        imp = p6.current_import(conn, pid)
        state = progress_state(conn, pid, imp) if imp else {}
        targets = [by_code[c] for c in codes] if codes else [a for a in acts if any(w in a["name"] for w in words)][:15]
        for a in targets:
            st = state.get(a["code"]) or {}
            facts.append(f"[{a['code']}] {a['name']}：P6计划 {a.get('early_start')}~{a.get('early_finish')}，总浮时{a.get('total_float_d')}天，"
                         f"P6完成{a.get('phys_pct')}%（数据日期{imp['data_date'] if imp else '无'}），日报最新累计{st.get('pct')}%（{st.get('pct_date')}）")
    facts_text = "\n".join(facts[:160]) or "（没有检索到记录）"
    ans = call_json(
        "qa.answer", system=qa_agent.ANSWER_SYSTEM, user=f"用户问题：{question}\n\n【检索结果】\n{facts_text}",
        prompt_version=qa_agent.PROMPT_VERSION, mock=lambda: qa_agent.mock_answer(question, facts_text),
        validate=qa_agent.normalize_answer, project_id=pid, user_id=user["id"], max_tokens=1200, input_meta={"facts": len(facts)},
    ).data
    return {"question": question, "plan": plan, "answer": ans["answer"], "refs": ans["refs"], "facts_count": len(facts)}
