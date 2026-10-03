"""Exact task-level assumptions; no calendar, CPM reschedule or causal-benefit claims."""
import hashlib
import json
import math
import re
from datetime import date, datetime, timezone
from decimal import Context, Decimal, localcontext
from enum import Enum
from uuid import UUID

from pydantic import BaseModel

from app.schemas.measure_decision import ComparisonInput

VERSION = "measure_comparison_v1"


def _decimal_string(value: Decimal) -> str:
    if not value.is_finite():
        raise ValueError("snapshot numbers must be finite")
    if value == 0:
        return "0"
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _json_value(value, depth=0):
    if depth > 40:
        raise ValueError("snapshot nesting exceeds 40 levels")
    if isinstance(value, BaseModel):
        return _json_value(value.model_dump(mode="python", by_alias=True), depth + 1)
    if isinstance(value, Decimal):
        return _decimal_string(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        instant = value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value
        return instant.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Enum):
        return _json_value(value.value, depth + 1)
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return value
    if isinstance(value, list):
        return [_json_value(item, depth + 1) for item in value]
    if isinstance(value, dict) and all(isinstance(key, str) for key in value):
        return {key: _json_value(item, depth + 1) for key, item in value.items()}
    raise ValueError("snapshot must contain only finite JSON values and explicit dates/IDs")


def context_sha256(context: object) -> str:
    """Stable finite JSON digest; unknown, booleans and numeric values stay distinct."""
    encoded = json.dumps(_json_value(context), ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _whole_nonnegative(value: Decimal | None) -> bool:
    return value is not None and value >= 0 and value == value.to_integral_value()


def _production_shifts(quantity: Decimal, productivity: Decimal) -> int:
    # Integer ratios avoid any Decimal-context or binary-float rounding before ceil.
    numerator, denominator = quantity.as_integer_ratio()
    rate_numerator, rate_denominator = productivity.as_integer_ratio()
    dividend, divisor = numerator * rate_denominator, denominator * rate_numerator
    return (dividend + divisor - 1) // divisor


def _cost(mobilization: Decimal, per_shift: Decimal, production: int) -> str:
    precision = (max(len(mobilization.as_tuple().digits),
                     len(per_shift.as_tuple().digits) + len(str(production)))
                 + abs(mobilization.as_tuple().exponent - per_shift.as_tuple().exponent) + 4)
    with localcontext(Context(prec=max(40, precision))):
        # Preparation days are intentionally excluded from production-day increments.
        return _decimal_string(mobilization + per_shift * production)


def comparison_snapshot(input: ComparisonInput | dict, quantity_basis: str,
                        quantity_note: str | None) -> dict:
    """Freeze all alternatives, including invalid ones and unknown fees, after recomputing."""
    value = ComparisonInput.model_validate(input.model_dump() if isinstance(input, ComparisonInput) else input)
    if quantity_basis not in {"frozen_task", "manual_assumption"}:
        raise ValueError("quantity basis must be frozen_task or manual_assumption")
    if quantity_note is not None and not isinstance(quantity_note, str):
        raise ValueError("quantity note must be explicit text or null")
    note = quantity_note.strip() or None if quantity_note is not None else None
    if quantity_basis == "manual_assumption" and not note:
        raise ValueError("manual remaining quantity needs an explicit assumption basis")
    results = []
    for option in value.measures:
        errors, gaps = [], []
        if value.remaining_quantity is None or value.remaining_quantity < 0:
            errors.append("剩余量须为已知的非负数量")
        if not value.unit:
            errors.append("请先明确工程量单位")
        if option.productivity is None or option.productivity <= 0:
            errors.append("有效生产率须大于零")
        if not _whole_nonnegative(option.preparation_shifts):
            errors.append("准备时间须明确为非负整数作业日")
        if value.available_shifts is not None and not _whole_nonnegative(value.available_shifts):
            errors.append("可用时间须为非负整数作业日")
        if not option.basis:
            errors.append("请记录生产率与准备时间的依据")
        for amount, label in ((option.mobilization_cost, "单次增量成本"),
                              (option.incremental_cost_per_shift, "每生产作业日增量成本")):
            if amount is not None and amount < 0:
                errors.append(f"{label}须为非负数")
        result = {"option_id": option.id, "name": option.name, "production_shifts": None,
                  "total_shifts": None, "window_gap": None, "incremental_cost": None,
                  "currency": value.currency, "errors": errors, "gaps": gaps}
        if not errors:
            production = _production_shifts(value.remaining_quantity, option.productivity)
            total = production + int(option.preparation_shifts)
            result.update(production_shifts=production, total_shifts=total)
            if value.available_shifts is None:
                gaps.append("未给可用作业日，不能判断是否满足窗口")
            else:
                result["window_gap"] = max(0, total - int(value.available_shifts))
            if option.mobilization_cost is None or option.incremental_cost_per_shift is None:
                gaps.append("成本未完整输入，不能比较增量费用")
            if not value.currency or not re.fullmatch(r"[A-Z]{3}", value.currency):
                gaps.append("请填写三位币种代码后比较费用")
            elif option.mobilization_cost is not None and option.incremental_cost_per_shift is not None:
                result["incremental_cost"] = _cost(option.mobilization_cost, option.incremental_cost_per_shift, production)
        results.append(result)
    return {"version": VERSION, "input": _json_value(value), "quantity_basis": quantity_basis,
            "quantity_note": note, "results": results}


def validate_comparison_selection(snapshot: dict, selected_option_id: str) -> dict:
    """A selected alternative and at least one other alternative must have valid time inputs."""
    if not isinstance(snapshot, dict) or snapshot.get("version") != VERSION:
        raise ValueError("comparison snapshot version is invalid")
    results = snapshot.get("results")
    if not isinstance(results, list) or not 2 <= len(results) <= 5:
        raise ValueError("comparison needs 2–5 alternatives")
    ids = [result.get("option_id") for result in results if isinstance(result, dict)]
    if len(ids) != len(results) or any(not isinstance(identifier, str) or not identifier for identifier in ids) or len(ids) != len(set(ids)):
        raise ValueError("comparison option IDs must be distinct")
    valid = [result for result in results if result.get("errors") == [] and
             type(result.get("production_shifts")) is int and result["production_shifts"] >= 0 and
             type(result.get("total_shifts")) is int and result["total_shifts"] >= result["production_shifts"]]
    if len(valid) < 2:
        raise ValueError("至少两个方案须具备有效数量、单位、生产率、准备时间与依据")
    selected = next((result for result in valid if result["option_id"] == selected_option_id), None)
    if selected is None:
        raise ValueError("请明确选择一个有效备选方案")
    return selected
