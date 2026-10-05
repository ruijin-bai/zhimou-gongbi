"""Typed value/physical facts already frozen in a report, never model arithmetic."""
import copy
from decimal import Decimal

from app.core.exceptions import ValidationException

VALUE_SOURCE = "historical_internal_value_plus_approved_net_actual"


def append_upgrade_facts(ledger, ledger_sha, facts, fact, digest):
    def add(field, value):
        if value is not None and value != "":
            facts.append(fact("ledger_snapshot", ledger_sha, field, value, ledger_sha))
    value = ledger.get("value_report")
    if value:
        payload = copy.deepcopy(value)
        sha = payload.pop("content_sha256", None)
        if not sha or digest(payload) != sha or value.get("scope") != ledger.get("scope"):
            raise ValidationException("冻结产值摘要或报告范围不一致")
        if value.get("version") != "value-report-v1" or value.get("value_basis") != VALUE_SOURCE:
            raise ValidationException("冻结产值计算口径不受支持")
        for key in ("version", "value_basis", "opening_cutoff_date", "opening_ids", "data_gaps"):
            add(f"value_report.{key}", value.get(key))
        for period in ("period", "previous_period", "annual", "cumulative"):
            stats = value.get(period) or {}
            for key in ("start_date", "end_date", "state", "entries_without_price"):
                add(f"value_report.{period}.{key}", stats.get(key))
            for index, row in enumerate(stats.get("amounts", [])):
                prefix = f"value_report.{period}.amounts.{index}"
                for key in ("amount", "known_subtotal", "currency", "missing_amount_records"):
                    add(f"{prefix}.{key}", row.get(key))
                add(f"{prefix}.source_kind", value["value_basis"])
    notes = ledger.get('field_notes')
    if notes and notes.get('version') == 'report-field-notes-v1':
        prefixes = {'activity_notes': '已受理人员文字（不是批准工程量）：', 'pending_text_clues': '待核文字线索（未确认为问题）：',
            'pending_image_clues': '待核图像观察（未人工确认，不代表安全结论）：',
            'registered_text_clues': '岗位已登记为问题的原文字线索（不是已销项）：',
            'registered_image_clues': '岗位已登记为问题的图像线索（不是已销项）：',
            'not_registered_text_clues': '岗位不登记的原文字线索（不是安全结论）：',
            'not_registered_image_clues': '岗位不登记的原图像观察（不是安全结论）：'}
        for group, prefix in prefixes.items():
            for index, row in enumerate(notes.get(group, [])):
                origin = '【仿真来源】' if row.get('source_kind') == 'synthetic' else '【演示来源】' if row.get('source_kind') == 'demo' else ''
                add(f'field_notes.{group}.{index}.qualified_text', origin + prefix + row['text'])
    physical = ledger.get("physical_progress")
    if not physical:
        return
    scope = ledger["scope"]
    if (physical.get("project_id") != str(scope["project_id"]) or physical.get("as_of") != scope.get("as_of")
            or (physical.get("fact_cutoff") or "").removesuffix("Z") != scope.get("fact_cutoff")):
        raise ValidationException("冻结物理进度项目或截点不一致")
    for key in ("project_id", "scope_key", "as_of", "fact_cutoff", "level", "rules_version", "basis_kind",
                "actual_percent", "planned_percent", "gap_pp", "comparison_as_of", "comparison_basis",
                "comparison_actual_percent", "known_subscope_percent", "coverage_percent", "data_gaps", "plan_source_refs"):
        add(f"physical_progress.{key}", physical.get(key))
    basis = physical.get("basis") or {}
    if basis and basis.get("project_id") != str(scope["project_id"]):
        raise ValidationException("冻结物理权重基准跨项目")
    for key in ("id", "scope_key", "scope_name", "scope_kind", "version_number", "baseline_ref", "data_date", "source_ref", "weight_method"):
        add(f"physical_progress.basis.{key}", basis.get(key))


def append_upgrade_measurements(ledger, ledger_sha, catalogue, result):
    def add(role, period, prefix, field, dependencies, *, currency=None, missing=None):
        ids = [f"ledger_snapshot:{ledger_sha}#{name}" for name in dependencies]
        value_id = f"ledger_snapshot:{ledger_sha}#{prefix}.{field}"
        if any(key not in catalogue for key in [value_id, *ids]):
            return
        from app.services.report_measurement_service import decimal_text
        number = decimal_text(catalogue[value_id]["value"])
        if number is None:
            return
        scope = ledger["scope"]
        result.append({"measurement_id": value_id, "role": role, "period": period,
            "project_id": str(scope["project_id"]), "workpoint_id": scope.get("workpoint_id") if role.startswith("internal_value") else None,
            "work_task_id": None, "object_name": None, "metric_code": "internal_value" if currency else "physical_work",
            "value": number, "unit": "pp" if field == "gap_pp" else "%" if not currency else None,
            "currency": currency, "source_kind": VALUE_SOURCE if currency else "confirmed_physical_basis",
            "start_date": scope.get("start_date") if period == "period" else None,
            "as_of": scope["as_of"], "fact_cutoff": scope["fact_cutoff"],
            "entries_without_price": missing, "fact_ids": list(dict.fromkeys([value_id, *ids]))})
    value = ledger.get("value_report") or {}
    for period in ("period", "previous_period", "annual", "cumulative"):
        for index, row in enumerate((value.get(period) or {}).get("amounts", [])):
            prefix = f"value_report.{period}.amounts.{index}"
            complete = row.get("amount") is not None
            field = "amount" if complete else "known_subtotal"
            # An unknown-currency placeholder has subtotal zero. Do not describe it
            # as confirmed zero production; the primary table still shows unknown.
            from app.services.report_measurement_service import decimal_text
            number = decimal_text(row.get(field))
            if not complete and (number is None or Decimal(number) == 0):
                continue
            add("internal_value" if complete else "internal_value_known_subtotal", period, prefix, field,
                [f"{prefix}.{name}" for name in (field, "currency", "missing_amount_records", "source_kind")]
                + ["value_report.version", "value_report.value_basis", "value_report.opening_ids"],
                currency=row.get("currency"), missing=row.get("missing_amount_records"))
    physical = ledger.get("physical_progress") or {}
    basis = physical.get("basis") or {}
    if not basis:
        return
    deps = ["physical_progress.basis." + field for field in ("id", "scope_key", "scope_kind", "version_number", "baseline_ref", "data_date", "source_ref")]
    deps += ["physical_progress." + field for field in ("project_id", "as_of", "fact_cutoff", "scope_key", "rules_version", "basis_kind", "coverage_percent")]
    for field in ("actual_percent", "known_subscope_percent", "coverage_percent"):
        add("physical_" + field, "physical", "physical_progress", field, deps)
    comparison_deps = deps + ["physical_progress." + field for field in ("comparison_as_of", "comparison_basis", "plan_source_refs")]
    for field in ("planned_percent", "comparison_actual_percent", "gap_pp"):
        add("physical_" + field, "physical", "physical_progress", field, comparison_deps)
    for row in result:
        if row["role"].startswith("physical_"):
            row.update(basis_id=basis["id"], basis_version=basis["version_number"], scope_name=basis.get("scope_name") or basis["scope_key"],
                comparison_as_of=physical.get("comparison_as_of") if row["role"] in
                    ("physical_planned_percent", "physical_comparison_actual_percent", "physical_gap_pp") else physical["as_of"])


def render_upgrade_measurement(row):
    if row["role"].startswith("internal_value"):
        period = {"period": "本期", "previous_period": "前一等长日期窗", "annual": "本年度", "cumulative": "项目开累"}[row["period"]]
        partial = row["role"] == "internal_value_known_subtotal"
        scope = "部位范围" if row.get("workpoint_id") else "项目范围"
        text = f"{period}{scope}内部产值{'已知小计' if partial else ''}{row['value']}{row['currency']}（原粒度历史记录及期初衔接后的批准净增量，不是成本、支付或业主认证）。"
        if partial:
            text += "完整产值未知，不能把小计当完整金额。"
        return text
    names = {"actual_percent": "物理实际进度", "planned_percent": "同日期权威计划进度",
        "comparison_actual_percent": "同日期物理实际进度", "gap_pp": "同日期物理偏差",
        "known_subscope_percent": "已知子范围物理进度（不是全范围进度）", "coverage_percent": "物理权重数据覆盖率"}
    field = row["role"].removeprefix("physical_")
    return f"项目权重范围{row['scope_name']}〔基准{row['basis_id'][-8:]}版本{row['basis_version']}，截至{row['comparison_as_of']}〕{names[field]}{row['value']}{row['unit']}（冻结权重及计划点口径，不推算影响天数、完工日期或业主认证）。"
