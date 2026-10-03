"""风险规则（版本化口径）—— T10

## 为什么阈值必须版本化

设计第 7 节要求"阈值版本化，调参记录，不在测试集上反复调阈值后报告原测试成绩"。
做法：每条规则有 `code` + `version` + 参数；一旦改了阈值就升 `version`。
每条预警都带产生它的规则版本，因此"上月为什么报这条"永远可复算。

## 规则与"证据不足"的区分（01 §7.5）

- **实际落后**：有实绩、且落后于计划 → `EVIDENCE_OK`
- **未报/证据不足**：没有实报、或缺少可比数据 → `EVIDENCE_MISSING`

这两类绝不混在同一个数字里：前者是工程问题，后者是资料/采集问题，
处置动作完全不同（一个要抢工，一个要补报）。
"""
from dataclasses import dataclass, field
from typing import Dict, Optional

# 证据状态：decision 里显式区分，不允许用 None 含混表达
EVIDENCE_OK = "sufficient"
EVIDENCE_MISSING = "insufficient"


@dataclass(frozen=True)
class WarningRule:
    """一条风险规则。参数即阈值，改动必须升 version。"""

    code: str
    version: str
    title: str
    description: str
    severity: str
    params: Dict[str, float] = field(default_factory=dict)


# 当前生效规则集。v1 为竞赛首版阈值，全部可解释、可复算。
RULES: Dict[str, WarningRule] = {
    rule.code: rule
    for rule in (
        WarningRule(
            code="P6_TASK_OVERDUE",
            version="v2",
            title="作业已过计划完成日仍未完成",
            description="as_of 已晚于计划完成日，且实物完成度未达 100%。属实际落后，不是资料问题。",
            severity="critical",
        ),
        WarningRule(
            code="P6_FLOAT_EXHAUSTED",
            version="v1",
            title="总浮时不足",
            description="P6 报出的总浮时低于阈值（小时），关键节点随时可能被拖。",
            severity="critical",
            params={"total_float_hours_max": 8.0},
        ),
        WarningRule(
            code="P6_PROGRESS_BEHIND",
            version="v2",
            title="进度偏差超出阈值",
            description="实际完成度落后计划完成度超过阈值（百分点）。计划完成度按基线/目标日期推算。",
            severity="warning",
            params={"percent_gap_pp": 10.0},
        ),
        WarningRule(
            code="FACT_NOT_REPORTED",
            version="v2",
            title="应报未报（证据不足）",
            description="作业已开工且在期内，但没有已批准实绩。属资料/采集问题，单列，不得与落后混计。",
            severity="warning",
        ),
        WarningRule(
            code="FACT_UNIT_INCOMPARABLE",
            version="v1",
            title="单位不一致，无法比较数量",
            description="计划单位与实绩单位不一致（如 t 与 m³）。不折算、不相加，只作提示。",
            severity="info",
        ),
    )
}


def get_rule(code: str) -> Optional[WarningRule]:
    return RULES.get(code)


def rule_catalog() -> list:
    """给前端/对接方的规则目录（含版本与阈值，便于人工核对口径）。"""
    return [
        {
            "code": rule.code,
            "version": rule.version,
            "title": rule.title,
            "description": rule.description,
            "severity": rule.severity,
            "params": rule.params,
        }
        for rule in RULES.values()
    ]
