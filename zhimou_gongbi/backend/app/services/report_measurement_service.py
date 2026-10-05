"""Typed report facts from the frozen ledger; no model arithmetic or live reads."""
import copy
from decimal import Decimal, InvalidOperation

CONTRACT = "frozen_facts_v2"
SOURCE_LABELS = {"real_capture": "现场采集", "synthetic": "合成测试", "demo": "演示", "legacy_unknown": "来源待核"}
PERIOD_LABELS = {"period": "本期", "cumulative": "累计", "configured": "截点配置"}


def decimal_text(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite():
        return None
    return format(number, "f")


def build_measurements(ledger, ledger_sha, facts):
    """IDs and dependencies bind the exact scope, object, role, unit and source."""
    catalogue = {row["fact_id"]: row for row in facts}
    scope = ledger["scope"]
    result = []
    def add(role, period, prefix, value_field, fields, *, task_id=None, name=None, metric=None, source=None, unit=None, currency=None, missing=None):
        ids = [f"ledger_snapshot:{ledger_sha}#{prefix}.{field}" for field in fields]
        if any(ref not in catalogue for ref in ids):
            return
        value_id = f"ledger_snapshot:{ledger_sha}#{prefix}.{value_field}"
        value = decimal_text(catalogue[value_id]["value"])
        if value is None:
            return
        result.append({"measurement_id": value_id, "role": role, "period": period,
            "project_id": str(scope["project_id"]), "workpoint_id": scope.get("workpoint_id"),
            "work_task_id": task_id, "object_name": name, "metric_code": metric,
            "value": value, "unit": unit, "currency": currency, "source_kind": source,
            "start_date": scope.get("start_date") if period == "period" else None,
            "as_of": scope.get("as_of"), "fact_cutoff": scope.get("fact_cutoff"),
            "entries_without_price": missing, "fact_ids": ids})
    for period in ("period", "cumulative"):
        stats = ledger.get(period) or {}
        for index, item in enumerate(stats.get("actuals", [])):
            add("approved_net_quantity", period, f"{period}.actuals.{index}", "net_quantity",
                ("net_quantity", "unit", "source_kind", "work_task_id", "work_task_name", "metric_code"),
                task_id=item.get("work_task_id"), name=item.get("work_task_name"), metric=item.get("metric_code"),
                source=item.get("source_kind"), unit=item.get("unit"))
        for index, item in enumerate(stats.get("amounts", [])):
            missing = stats.get("entries_without_price")
            missing = missing if type(missing) is int and missing >= 0 else None
            add("priced_amount", period, f"{period}.amounts.{index}", "amount", ("amount", "currency", "source_kind"),
                source=item.get("source_kind"), currency=item.get("currency"), missing=missing)
            if result and result[-1]["measurement_id"] == f"ledger_snapshot:{ledger_sha}#{period}.amounts.{index}.amount":
                count_id = f"ledger_snapshot:{ledger_sha}#{period}.entries_without_price"
                if count_id in catalogue:
                    result[-1]["fact_ids"].append(count_id)
        # A count is explicitly the whole period scope, not a task/currency group.
        add("entries_without_price", period, period, "entries_without_price", ("entries_without_price",), metric="entry_count", unit="条")
    for task_id, config in (ledger.get("task_configuration") or {}).items():
        if not isinstance(config, dict):
            continue
        add("task_target_quantity", "configured", f"task_configuration.{task_id}", "target_quantity",
            ("target_quantity", "unit", "process_name", "metric_code"), task_id=str(task_id),
            name=config.get("process_name"), metric=config.get("metric_code"), unit=config.get("unit"))
    from app.services.report_upgrade_narrative_facts import append_upgrade_measurements
    append_upgrade_measurements(ledger, ledger_sha, catalogue, result)
    return sorted(result, key=lambda row: row["measurement_id"])


def render_measurement(row):
    if row["role"].startswith(("internal_value", "physical_")):
        from app.services.report_upgrade_narrative_facts import render_upgrade_measurement
        return render_upgrade_measurement(row)
    period = PERIOD_LABELS[row["period"]]
    value = row["value"]
    unit = {"m3": "m³", "m2": "m²"}.get(row.get("unit"), row.get("unit") or "")
    source = SOURCE_LABELS.get(row.get("source_kind"), "来源待核")
    if row["role"] in ("approved_net_quantity", "task_target_quantity"):
        name = row.get("object_name") or "任务名称待核"
        # Include the stable object, even if two tasks have identical names.
        task = f"{name}〔任务 {row['work_task_id'][-8:]}〕"
        metric = "工程量" if row.get("metric_code") == "quantity" else f"指标 {row.get('metric_code') or '待核'}"
        if row["role"] == "task_target_quantity":
            return f"{task}：截点任务配置目标量{value}{unit}（{metric}，不是完成量或合同认证量）。"
        return f"{period}{task}：{source}记录批准净量{value}{unit}（{metric}）。"
    if row["role"] == "priced_amount":
        location = "报告部位范围" if row.get("workpoint_id") else "报告项目范围"
        missing = row.get("entries_without_price")
        price_scope = "已计价账本" if missing == 0 else "已计价部分"
        text = f"{period}{location}：{source}记录{price_scope}金额{value}{row['currency']}。"
        if missing:
            text += f"{period}报告全范围有{missing}条缺单价或币种记录，此数量不归属于单一任务、来源或币种。"
        elif missing is None:
            text += f"{period}报告全范围缺价条数未核定，所列金额不代表完整计价范围。"
        return text
    return f"{period}报告全范围缺单价或币种记录{value}条（不是单一任务或币种数量）。"


def selected_measurements(ids, context):
    catalogue = {row["measurement_id"]: row for row in context.get("measurements", [])}
    if not isinstance(ids, list) or len(ids) > 8 or any(not isinstance(key, str) or key not in catalogue for key in ids) or len(ids) != len(set(ids)):
        from app.ai.factory import AIServiceUnavailable
        raise AIServiceUnavailable("AI量化事实选择不属于本报告冻结目录，结果未采纳")
    return [copy.deepcopy(catalogue[key]) for key in ids]
