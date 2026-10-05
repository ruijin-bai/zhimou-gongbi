"""预警分析智能体：对规则判定的预警，结合日报证据解释原因、评估影响、给出措施。

判定由规则引擎完成（可回测）；本智能体只做“为什么、怎么办”，且原因必须引用日报编号 L{id}
或 P6 事实，否则标为“证据不足”，不臆测。
"""
from __future__ import annotations

import re

PROMPT_VERSION = "alert-v1-20261005"

SYSTEM = """你是中国港湾海外项目的计划工程师。系统已按P6计划和现场日报判定出一条进度预警，请你：
1. 根据给定的日报摘录找出最可能的滞后原因。每条原因必须在evidence中引用日报编号(如L12)或"P6"；没有证据支持的原因不要写，改写入data_gaps。
2. 说明对后续作业/关键节点的影响，只使用给定的数字，不要自行计算新的工期数字。
3. 给出2-4条可执行的赶工或纠偏措施，写明建议责任岗位和完成时限。
4. 用简洁中文。只输出JSON：
{"judgement":"一句话结论","causes":[{"type":"材料|设备|人员|天气|图纸|外部|工序衔接|其他","cause":"原因","evidence":["L12"]}],
 "impact":"影响说明","measures":[{"action":"措施","owner":"责任岗位","due":"时限"}],"data_gaps":["缺少哪些信息"]}"""


def build_prompt(alert: dict, act: dict, logs: list[dict]) -> str:
    f = alert["detail"]
    lines = [
        f"预警：{alert['title']}（等级：{ {'red': '红色', 'orange': '橙色', 'yellow': '黄色'}[alert['level']] }，规则：{alert['rule_name']}）",
        f"P6作业：{act['code']} {act['name']}；WBS：{act.get('wbs_path') or ''}",
        f"计划：{f.get('early_start')} ~ {f.get('early_finish')}；总浮时 {f.get('total_float_d')} 天；关键作业：{'是' if f.get('critical') else '否'}",
        f"判定日应完成 {f.get('planned_pct')}%，实际 {f.get('actual_pct')}%（来源：{f.get('actual_source')}），滞后 {f.get('slip_days')} 天，剩余浮时 {f.get('float_left_d')} 天，预测完成 {f.get('forecast_finish')}",
    ]
    if f.get("milestones"):
        lines.append("下游里程碑：" + "；".join(f"{m['code']} {m['name']}(计划{m.get('planned')})" for m in f["milestones"]))
    if f.get("risk_signals"):
        lines.append("日报风险信号：" + "；".join(f"L{r['log_id']} {r['date']} {r['type']}：{r['desc']}" for r in f["risk_signals"]))
    lines.append("\n近期相关日报摘录：")
    if not logs:
        lines.append("（无相关日报）")
    for lg in logs:
        items = "；".join(lg["items"] + lg["general"])
        lines.append(f"L{lg['log_id']} {lg['date']} {lg['author']}：{items}")
    return "\n".join(lines)


def normalize(data, valid_logs: set[str]) -> dict:
    if not isinstance(data, dict):
        raise ValueError("顶层不是对象")

    def ev(v):
        refs = re.findall(r"L\d+|P6", " ".join(v) if isinstance(v, list) else str(v or ""))
        return [r for r in dict.fromkeys(refs) if r == "P6" or r in valid_logs]
    causes = []
    gaps = [str(g) for g in data.get("data_gaps") or [] if str(g).strip()]
    for c in data.get("causes") or []:
        if not isinstance(c, dict) or not str(c.get("cause") or "").strip():
            continue
        refs = ev(c.get("evidence"))
        if not refs:
            gaps.append(f"未证实的推测原因：{c.get('cause')}")
            continue
        causes.append({"type": str(c.get("type") or "其他"), "cause": str(c["cause"]).strip(), "evidence": refs})
    measures = [{"action": str(m.get("action") or "").strip(), "owner": str(m.get("owner") or "").strip(), "due": str(m.get("due") or "").strip()}
                for m in data.get("measures") or [] if isinstance(m, dict) and str(m.get("action") or "").strip()]
    return {"judgement": str(data.get("judgement") or "").strip(), "causes": causes, "impact": str(data.get("impact") or "").strip(),
            "measures": measures[:5], "data_gaps": gaps[:6]}


def mock(alert: dict, logs: list[dict]) -> dict:
    f = alert["detail"]
    causes = []
    for lg in logs:
        for item in lg["items"] + lg["general"]:
            if item.startswith("问题"):
                causes.append({"type": "其他", "cause": item, "evidence": [f"L{lg['log_id']}"]})
    return {
        "judgement": f"（离线模拟）{alert['activity_code']} 滞后 {f.get('slip_days')} 天，剩余浮时 {f.get('float_left_d')} 天。",
        "causes": causes[:3], "impact": "（离线模拟）若不纠偏，将影响后续作业。",
        "measures": [{"action": "核实现场资源投入并制定赶工计划", "owner": "工区负责人", "due": "3天内"}],
        "data_gaps": [] if causes else ["近期日报未记录与该作业相关的问题"],
    }
