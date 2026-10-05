"""周报/月报智能体：数字由系统从已确认日报与 P6 统计，模型只写叙述；“数字守卫”拦截模型自造的数字。"""
from __future__ import annotations

import re

PROMPT_VERSION = "report-v1-20261005"

SYSTEM = """你是中国港湾海外项目的工程部资料工程师，负责撰写项目{kind}的文字部分。
要求：
1. 只能使用【统计事实】中出现的数字，不得自行计算、推算或编造任何新数字（包括百分比、天数、合计）。
2. 叙述中引用具体日报时用[L编号]标注，例如[L12]；引用预警用[W编号]。
3. 重点写：本期完成情况与计划对比、主要问题及原因、关键路径风险、下期重点和需要协调的事项。
4. 语言正式、简洁，适合直接报送项目经理和业主。只输出JSON：
{{"overview":"总体情况(150字内)","progress":"进度完成情况分析","issues":"质量安全及主要问题","risks":"进度风险与关键路径","next_plan":"下期工作重点","coordination":["需协调事项"]}}"""

FIELDS = ("overview", "progress", "issues", "risks", "next_plan")


def build_prompt(facts: dict) -> str:
    L = [f"项目：{facts['project']}；周期：{facts['period_start']} ~ {facts['period_end']}；",
         f"日报：应报{facts['logs']['expected']}份，实报{facts['logs']['count']}份，按时{facts['logs']['on_time']}份，技术员{facts['logs']['authors']}人，现场照片{facts['photos']}张。",
         "\n【统计事实】作业进度（作业代码 名称：本期完成量；期末累计%；期末计划%；偏差百分点）"]
    for p in facts["progress"]:
        qty = "、".join(f"{q['qty']:g}{q['unit']}" for q in p["qty"]) or "未填量"
        L.append(f"{p['code']} {p['name']}：{qty}；累计{_fmt(p['end_pct'])}%；计划{_fmt(p['plan_pct'])}%；偏差{_fmt(p['gap'])}")
    if facts["labor"]:
        L.append("人员（工种 日均人数）：" + "；".join(f"{x['name']} {x['avg']:g}" for x in facts["labor"]))
    if facts["machinery"]:
        L.append("机械（名称 日均台数）：" + "；".join(f"{x['name']} {x['avg']:g}" for x in facts["machinery"]))
    if facts["materials"]:
        L.append("材料：" + "；".join(f"{x['name']}{x['action']} {x['qty']:g}{x['unit']}" for x in facts["materials"]))
    L.append("\n问题记录：")
    for i in facts["issues"][:25]:
        L.append(f"[L{i['log_id']}] {i['date']} {i['type']}/{i['severity']}：{i['desc']}（措施：{i['measure'] or '未写'}）")
    L.append("\n进度预警：")
    for w in facts["alerts"][:15]:
        L.append(f"[W{w['id']}] {w['level_name']} {w['title']}（状态：{w['status_name']}）")
    L.append("\n施工内容摘录：")
    for w in facts["works"][:40]:
        L.append(f"[L{w['log_id']}] {w['date']} {w['text']}")
    L.append("\n下期P6计划作业：")
    for n in facts["next"][:20]:
        L.append(f"{n['code']} {n['name']}（{n['start']}~{n['finish']}{'，关键' if n['critical'] else ''}）")
    return "\n".join(L)


def _fmt(v):
    return "未知" if v is None else f"{v:g}"


_NUM = re.compile(r"(?<![A-Za-z\d])(\d+(?:\.\d+)?)")


def number_guard(narrative: dict, facts_text: str) -> list[dict]:
    """叙述中出现但统计事实里没有的数字 → 疑似模型自造。编号引用[L12]/[W3]与日期不算。"""
    allowed = {_canon(n) for n in _NUM.findall(facts_text)}
    issues = []
    for key, text in narrative.items():
        if not isinstance(text, str):
            text = "；".join(text) if isinstance(text, list) else str(text)
        scrub = re.sub(r"\[(?:L|W)\d+\]", "", text)
        scrub = re.sub(r"\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?", "", scrub)
        scrub = re.sub(r"\d{1,2}月\d{1,2}日", "", scrub)
        scrub = re.sub(r"[A-Za-z]+\d+", "", scrub)  # 作业代码、编号
        for n in _NUM.findall(scrub):
            if _canon(n) not in allowed:
                issues.append({"field": key, "number": n})
    return issues


def _canon(n: str) -> str:
    try:
        return f"{float(n):g}"
    except ValueError:
        return n


def normalize(data) -> dict:
    if not isinstance(data, dict):
        raise ValueError("顶层不是对象")
    out = {k: str(data.get(k) or "").strip() for k in FIELDS}
    coord = data.get("coordination") or []
    out["coordination"] = [str(c).strip() for c in coord if str(c).strip()] if isinstance(coord, list) else [str(coord)]
    if not out["overview"]:
        raise ValueError("缺少总体情况")
    return out


def mock(facts: dict) -> dict:
    behind = [p for p in facts["progress"] if p["gap"] is not None and p["gap"] < 0]
    return {
        "overview": f"（离线模拟）本期共收到日报{facts['logs']['count']}份。",
        "progress": "（离线模拟）" + ("；".join(f"{p['code']}{p['name']}偏差{_fmt(p['gap'])}" for p in behind[:3]) or "各作业基本按计划推进。"),
        "issues": "（离线模拟）" + ("；".join(f"{i['desc']}[L{i['log_id']}]" for i in facts["issues"][:3]) or "本期未记录问题。"),
        "risks": "（离线模拟）" + ("；".join(f"{w['title']}[W{w['id']}]" for w in facts["alerts"][:3]) or "暂无进度预警。"),
        "next_plan": "（离线模拟）" + "；".join(n["name"] for n in facts["next"][:5]),
        "coordination": [],
    }
