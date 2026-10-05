"""进度分析师：在计算结果之上解释偏差、归纳原因、提出行动建议。

数值全部来自 progress_engine；本模块只做"选择要提醒什么 + 组织语言"。
模型可用时让模型改写解释，但输出中的数字必须出自计算结果，否则丢弃并回退规则文字。
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.siteloop import progress_engine
from app.services.siteloop.agent_runtime import AgentContext, llm_json, record_run, run_to_dict

ACTION_RULES = {
    "resource_drop": "恢复劳动力投入至前期水平，核实班组调离原因",
    "machine_drop": "补充或调回机械，核对设备故障/调配记录",
    "weather": "启用雨季施工预案，雨后优先安排可施工工序",
    "few_reports": "核实是否停工或漏报，督促现场按日快报",
    "pending_review": "尽快审核待批报量，避免实际进度被低估",
    "open_issues": "优先销项关联问题，解除对作业面的制约",
    "productivity": "增加作业面或班次，使日均产量达到按期完成所需水平",
}


def _explain(item: dict) -> Dict[str, Any]:
    unit = item.get("unit") or ""
    parts = []
    if item.get("actual_pct") is not None and item.get("planned_pct") is not None:
        parts.append(f"实物完成{item['actual_pct']}%，计划至今{item['planned_pct']}%（差{item.get('pct_gap')}个百分点）")
    if item.get("recent_rate") is not None:
        parts.append(f"近期日均{item['recent_rate']}{unit}")
    if item.get("required_rate"):
        parts.append(f"按期需{item['required_rate']}{unit}/工作日")
    if item.get("forecast_finish") and item.get("current_finish"):
        parts.append(f"按当前产量预测{item['forecast_finish']}完成，计划{item['current_finish']}")
    if item.get("slip_workdays") is not None:
        parts.append(f"滞后{item['slip_workdays']}个工作日")
    if item.get("total_float_days") is not None:
        parts.append(f"总浮时{item['total_float_days']}天")
    causes = item.get("causes") or []
    actions = [ACTION_RULES[c["code"]] for c in causes if c["code"] in ACTION_RULES]
    if item["risk"] == "high":
        actions.insert(0, "提请项目领导决策：赶工资源、调整逻辑或接受延期并通知相关方")
    return {
        "summary": "；".join(parts),
        "causes": [c["text"] for c in causes],
        "actions": list(dict.fromkeys(actions)) or ["持续跟踪，下周复核"],
    }


def _numbers(text: str) -> set:
    return set(re.findall(r"\d+(?:\.\d+)?", text or ""))


async def run(db: AsyncSession, *, project_id: str, actor_id: Optional[str], as_of: Optional[date] = None,
              trigger: str = "manual") -> dict:
    ctx = AgentContext(db=db, project_id=project_id, agent_code="progress", actor_id=actor_id, trigger=trigger)
    analysis = await progress_engine.compute(db, project_id, as_of)
    plan = analysis.get("plan") or {}
    ctx.tool("p6_activities", {"as_of": analysis["as_of"]}, {"activities": plan.get("activity_count"), "mapped": plan.get("mapped_activity_count")})
    ctx.tool("p6_calendars", {}, {"parsed": plan.get("calendars_parsed")})
    ctx.tool("ledger_actuals", {"as_of": analysis["as_of"]}, {"value_lines": len(analysis["value"])})
    ctx.tool("p6_relations", {}, {"has_relations": plan.get("has_relations")})

    flagged = [a for a in analysis["activities"] if a["risk"] in ("high", "medium")]
    explanations = {}
    for item in flagged:
        exp = _explain(item)
        explanations[item["p6_task_id"]] = exp

    # 可选：模型改写解释（只允许使用计算结果中的数字）
    if flagged:
        allowed = set()
        for item in flagged:
            allowed |= _numbers(str({k: v for k, v in item.items() if k not in ("entry_ids",)}))
        prompt = ("你是工程进度分析师。根据以下已计算结果，为每个作业写一句不超过60字的偏差解释，"
                  "只能使用给出的数字，不得推算新数字。输出JSON {\"items\":[{\"p6_task_id\":...,\"explanation\":...}]}\n" +
                  "\n".join(f"{i['p6_task_id']}|{i['task_code']} {i['task_name']}|{explanations[i['p6_task_id']]['summary']}|原因:{'；'.join(explanations[i['p6_task_id']]['causes'])}" for i in flagged[:12]))
        result = await llm_json(prompt, "只输出JSON。")
        if result:
            data, engine = result
            accepted = 0
            for row in data.get("items") or []:
                pid, text = row.get("p6_task_id"), row.get("explanation") or ""
                if pid in explanations and _numbers(text) <= allowed:
                    explanations[pid]["llm_text"] = text
                    accepted += 1
            ctx.engine = f"rules:v1+{engine}" if accepted else f"rules:v1(+{engine}输出未通过数字校验)"

    for item in flagged:
        exp = explanations[item["p6_task_id"]]
        evidence = [{"type": "p6_task", "id": item["p6_task_id"], "label": f"{item['task_code']} {item['task_name']}",
                     "value": {"baseline": f"{item.get('baseline_start')}~{item.get('baseline_finish')}",
                               "current_finish": item.get("current_finish"), "total_float_days": item.get("total_float_days"),
                               "is_critical": item.get("is_critical"), "calendar": item.get("calendar")}},
                    {"type": "metric", "id": "quantity", "label": "实物量",
                     "value": {"actual": item.get("actual_quantity"), "planned_to_date": item.get("planned_quantity_to_date"),
                               "target": item.get("target_quantity"), "unit": item.get("unit")}},
                    {"type": "metric", "id": "forecast", "label": "产量预测",
                     "value": {"recent_rate": item.get("recent_rate"), "window": item.get("recent_window"),
                               "required_rate": item.get("required_rate"), "forecast_finish": item.get("forecast_finish"),
                               "slip_workdays": item.get("slip_workdays")}}]
        if item.get("entry_ids"):
            evidence.append({"type": "actual_entries", "id": ",".join(item["entry_ids"][:5]), "label": f"账本实绩{item.get('entry_count')}条", "value": None})
        for c in item.get("causes") or []:
            evidence.append({"type": c["evidence"]["type"], "id": ",".join(c["evidence"]["ids"][:5]), "label": c["text"], "value": None})
        if item.get("downstream"):
            evidence.append({"type": "p6_relations", "id": item["p6_task_id"], "label": "受影响紧后作业",
                             "value": [f"{d['task_code']} {d['task_name']}" for d in item["downstream"][:6]]})
        ctx.suggest(
            kind="schedule_risk", severity=item["risk"],
            title=f"{item['task_code']} {item['task_name']}：" + ("可能影响完工" if item.get("completion_delay_lower_bound_workdays") else "进度滞后"),
            body=(exp.get("llm_text") or exp["summary"]) + ("\n可能原因：" + "；".join(exp["causes"]) if exp["causes"] else "") +
                 "\n建议：" + "；".join(exp["actions"]),
            evidence=evidence,
            proposed_action={"type": "decision" if item["risk"] == "high" else "follow_up", "actions": exp["actions"],
                             "risk_reasons": item.get("risk_reasons")},
            subject_type="p6_task", subject_id=item["p6_task_id"],
            dedupe_key=f"schedule:{item['p6_task_id']}:{analysis['as_of'][:7]}:{item['risk']}",
            audience="leader" if item["risk"] == "high" else "engineering",
        )
    run_row = await record_run(ctx, output={"as_of": analysis["as_of"], "schedule": analysis["schedule"],
                                            "value": analysis["value"], "flagged": len(flagged)},
                               input_digest={"plan": plan})
    return {"run": run_to_dict(run_row), "analysis": analysis, "explanations": explanations}
