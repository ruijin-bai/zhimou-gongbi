"""Read original period/cumulative cells without recalculation or fabricated day records."""
import calendar
import hashlib
import io
import re
import zipfile
from xml.etree import ElementTree as ET
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from app.core.exceptions import ValidationException

MAX_BYTES = 50 * 1024 * 1024
MAX_EXPANDED = 200 * 1024 * 1024
MONEY = Decimal(".01")
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def decimal_value(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    number = Decimal(str(value))
    return number if number.is_finite() else None


def money(value):
    if value is None:
        return None
    rounded = value.quantize(MONEY, rounding=ROUND_HALF_UP)
    return format(abs(rounded) if rounded == 0 else rounded, "f")


def cell_snapshot(sheet, row, column, formulas, cached, gaps):
    address = f"{get_column_letter(column)}{row}"
    raw, value = formulas.get((row, column)), cached.get((row, column))
    formula = raw if isinstance(raw, str) and raw.startswith("=") else None
    if isinstance(value, str) and value.startswith(("#REF!", "#VALUE!", "#DIV/0!", "#N/A", "#NUM!", "#NAME?", "#NULL!")):
        gaps.append({"code": "source_formula_error", "sheet": sheet, "cell": address, "value": value})
    elif formula and value is None:
        gaps.append({"code": "formula_cache_missing", "sheet": sheet, "cell": address})
    return {"cell": address, "raw_decimal": str(decimal_value(value)) if decimal_value(value) is not None else None,
        "formula": formula, "source_value": raw.isoformat() if isinstance(raw, (date, datetime)) else raw if not formula else None,
        "cached_value": value.isoformat() if isinstance(value, (date, datetime)) else value}


def detect_periods(formulas, max_column, header_row=3):
    periods = []
    for col in range(1, max_column + 1):
        label = formulas.get((header_row, col))
        if isinstance(label, str):
            monthly = re.fullmatch(r"(\d{4})年(\d{1,2})月已完成", label.strip())
            annual = re.fullmatch(r"(\d{4})年已完成", label.strip())
            if monthly:
                year, month = map(int, monthly.groups())
                if not 1900 <= year <= 2200 or not 1 <= month <= 12:
                    raise ValidationException("来源月份不合法")
                start, end, grain = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1]), "month"
            elif annual:
                year = int(annual.group(1))
                if not 1900 <= year <= 2200:
                    raise ValidationException("来源年份不合法")
                start, end, grain = date(year, 1, 1), date(year, 12, 31), "year"
            else:
                continue  # Remaining-contract columns are never treated as completed opening.
            if formulas.get((header_row + 1, col)) != "工程数量" or formulas.get((header_row + 1, col + 1)) != "产值":
                raise ValidationException("来源月/年数量与产值列不能确认，未猜测布局")
            if periods and start <= date.fromisoformat(periods[-1]["period_end"]):
                raise ValidationException("来源月/年期间重叠或倒序")
            periods.append({"granularity": grain, "period_start": start.isoformat(), "period_end": end.isoformat(),
                "quantity_column": col, "amount_column": col + 1, "cumulative_quantity_column": None,
                "cumulative_amount_column": None, "header_cell": f"{get_column_letter(col)}{header_row}",
                "boundary_basis": "source_calendar_label", "source_label": label})
        elif isinstance(label, (date, datetime)):
            end = label.date() if isinstance(label, datetime) else label
            if not periods:
                raise ValidationException("首次周记录缺前序期间，不能猜测覆盖起点")
            previous_end = date.fromisoformat(periods[-1]["period_end"])
            if end <= previous_end:
                raise ValidationException("来源期间倒序或重叠，不能直接导入")
            headers = [formulas.get((header_row + 1, col + i)) for i in range(4)]
            if headers != ["本周工程量", "本周产值", "开累工程量", "开累产值"]:
                raise ValidationException("来源周工程量/产值/开累计列布局不能确认")
            periods.append({"granularity": "week", "period_start": (previous_end + timedelta(days=1)).isoformat(), "period_end": end.isoformat(),
                "quantity_column": col, "amount_column": col + 1, "cumulative_quantity_column": col + 2,
                "cumulative_amount_column": col + 3, "header_cell": f"{get_column_letter(col)}{header_row}",
                "boundary_basis": "end_from_source_start_after_previous_period", "source_label": end.isoformat()})
    return periods


class ValueWorkbookParser:
    @staticmethod
    def preview(content: bytes, *, file_name="source.xlsx"):
        if not content or len(content) > MAX_BYTES:
            raise ValidationException("工作簿为空或超过50MB")
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as package:
                if len(package.infolist()) > 10000 or sum(info.file_size for info in package.infolist()) > MAX_EXPANDED:
                    raise ValidationException("工作簿解压体积超出解析上限")
                if any(info.filename.endswith("vbaProject.bin") for info in package.infolist()):
                    raise ValidationException("历史预览只接收无宏xlsx")
            raw = load_workbook(io.BytesIO(content), read_only=True, data_only=False, keep_links=False)
            values = load_workbook(io.BytesIO(content), read_only=True, data_only=True, keep_links=False)
        except ValidationException:
            raise
        except Exception as exc:
            raise ValidationException("无法读取xlsx工作簿") from exc
        result = {"schema_version": "history-preview-v1", "parser_version": "value-workbook-v1",
            "source_sha256": hashlib.sha256(content).hexdigest(), "file_name": file_name,
            "sheets": [], "gaps": [], "business_database_modified": False}
        try:
            for sheet in raw:
                if not sheet.max_row or not sheet.max_column or sheet.max_row > 20000 or sheet.max_column > 300:
                    raise ValidationException("工作表行列超出预览上限")
                formulas, cached = {}, {}
                # Excel's cached empty string is a known blank, distinct from absent formula cache.
                with zipfile.ZipFile(io.BytesIO(content)) as package:
                    xml = ET.fromstring(package.read(sheet._worksheet_path))
                    blank_cache = {c.attrib["r"] for c in xml.iter(NS + "c") if c.attrib.get("t") == "str"
                        and c.find(NS + "f") is not None and c.find(NS + "v") is not None and c.find(NS + "v").text is None}
                # Paired row iterators avoid quadratic XML rescanning for read-only cells.
                for row, value_row in zip(sheet.iter_rows(), values[sheet.title].iter_rows()):
                    for cell, value_cell in zip(row, value_row):
                        if cell.value is not None:
                            formulas[cell.row, cell.column] = cell.value
                            cached[cell.row, cell.column] = "" if cell.coordinate in blank_cache else value_cell.value
                periods = detect_periods(formulas, sheet.max_column)
                if not periods:
                    result["gaps"].append({"code": "sheet_layout_unrecognized", "sheet": sheet.title})
                    continue
                summary_rows = [r for (r, c), value in formulas.items() if c == 1 and str(value).strip() == "汇总"]
                if len(summary_rows) != 1:
                    raise ValidationException("每个LOT须有唯一汇总行；不能自动合并重复汇总")
                summary_row = summary_rows[0]
                source_currency = str(formulas.get((4, 5), ""))
                currency = "USD" if "USD" in source_currency.upper() else None
                gaps, items = [], []
                for previous, current in zip(periods, periods[1:]):
                    if date.fromisoformat(current["period_start"]) != date.fromisoformat(previous["period_end"]) + timedelta(days=1):
                        gaps.append({"code": "source_period_gap", "after": previous["period_end"], "before": current["period_start"]})
                if currency is None:
                    gaps.append({"code": "currency_confirmation_required", "source_label": source_currency})
                section = ""
                for row in range(5, summary_row):
                    code, description, unit = [formulas.get((row, c)) for c in range(1, 4)]
                    if isinstance(code, str) and "BILL" in code.upper():
                        section = code
                    if not description or not isinstance(unit, str) or not unit.strip() or unit.strip().upper() == "UNIT":
                        continue
                    item = {"source_row": row, "source_key": f"{sheet.title}:{row}", "boq_code": str(code) if code is not None else None,
                        "description": str(description), "unit": unit.strip(), "section": section,
                        "contract_quantity": cell_snapshot(sheet.title, row, 4, formulas, cached, gaps),
                        "rate": cell_snapshot(sheet.title, row, 5, formulas, cached, gaps), "periods": []}
                    for period in periods:
                        cells = {field: cell_snapshot(sheet.title, row, period[column], formulas, cached, gaps) for field, column in
                            (("quantity", "quantity_column"), ("amount", "amount_column"))}
                        for field, column in (("cumulative_quantity", "cumulative_quantity_column"), ("cumulative_amount", "cumulative_amount_column")):
                            cells[field] = cell_snapshot(sheet.title, row, period[column], formulas, cached, gaps) if period[column] else None
                        if any(c and c["raw_decimal"] is not None for c in cells.values()):
                            item["periods"].append({"period_end": period["period_end"], **cells})
                    items.append(item)
                summaries = []
                cumulative_period_amount = Decimal(0)
                complete_period_amounts = True
                for period in periods:
                    summary = cell_snapshot(sheet.title, summary_row, period["amount_column"], formulas, cached, gaps)
                    row_amounts = [next((p["amount"]["raw_decimal"] for p in item["periods"] if p["period_end"] == period["period_end"]), None) for item in items]
                    known = [Decimal(v) for v in row_amounts if v is not None]
                    detail_sum = sum(known, Decimal(0)) if known else None
                    source_amount = Decimal(summary["raw_decimal"]) if summary["raw_decimal"] is not None else None
                    # A missing annual total can be previewed from source amounts, with explicit derivation.
                    amount = source_amount if source_amount is not None else detail_sum
                    cumulative = cell_snapshot(sheet.title, summary_row, period["cumulative_amount_column"], formulas, cached, gaps) if period["cumulative_amount_column"] else None
                    cumulative_amount = Decimal(cumulative["raw_decimal"]) if cumulative and cumulative["raw_decimal"] is not None else None
                    if amount is not None:
                        cumulative_period_amount += amount
                    else:
                        complete_period_amounts = False
                    if source_amount is not None and detail_sum is not None and abs(source_amount - detail_sum) >= MONEY / 2:
                        gaps.append({"code": "summary_detail_mismatch", "cell": summary["cell"], "delta": money(source_amount - detail_sum)})
                    if cumulative_amount is not None and complete_period_amounts and abs(cumulative_amount - cumulative_period_amount) >= MONEY / 2:
                        gaps.append({"code": "cumulative_period_mismatch", "cell": cumulative["cell"], "period_end": period["period_end"],
                            "delta": money(cumulative_amount - cumulative_period_amount)})
                    summaries.append({**period, "summary_source": summary, "amount": money(amount), "raw_amount": str(amount) if amount is not None else None,
                        "amount_basis": "source_summary_cache" if source_amount is not None else "source_item_amounts_sum" if detail_sum is not None else "unknown",
                        "known_amount_items": len(known), "item_count": len(items), "detail_raw_sum": str(detail_sum) if detail_sum is not None else None,
                        "detail_cent_sum": money(sum((v.quantize(MONEY, rounding=ROUND_HALF_UP) for v in known), Decimal(0))) if known else None,
                        "summary_vs_detail_raw_delta": str(source_amount - detail_sum) if source_amount is not None and detail_sum is not None else None,
                        "summary_vs_detail_cent_delta": money(source_amount - detail_sum) if source_amount is not None and detail_sum is not None else None,
                        "cumulative_source": cumulative, "cumulative_amount": money(cumulative_amount), "raw_cumulative_amount": str(cumulative_amount) if cumulative_amount is not None else None,
                        "cumulative_vs_period_raw_delta": str(cumulative_amount - cumulative_period_amount) if cumulative_amount is not None and complete_period_amounts else None,
                        "cumulative_vs_period_cent_delta": money(cumulative_amount - cumulative_period_amount) if cumulative_amount is not None and complete_period_amounts else None})
                row_differences = []
                period_positions = {p["period_end"]: i for i, p in enumerate(periods)}
                for item in items:
                    previous = None
                    for period in item["periods"]:
                        current = period.get("cumulative_quantity")
                        q = period["quantity"]["raw_decimal"]
                        if not current or current["raw_decimal"] is None:
                            continue
                        if previous and q is not None and period_positions[period["period_end"]] == period_positions[previous[1]] + 1:
                            delta = Decimal(current["raw_decimal"]) - Decimal(previous[0]["raw_decimal"]) - Decimal(q)
                            if delta != 0:
                                row_differences.append({"source_key": item["source_key"], "boq_code": item["boq_code"],
                                    "period_end": period["period_end"], "unit": item["unit"], "quantity_delta": str(delta),
                                    "weekly_quantity_source": period["quantity"], "cumulative_quantity_source": current, "previous_cumulative_source": previous[0]})
                        previous = (current, period["period_end"])
                latest = next((p for p in reversed(summaries) if p["cumulative_amount"] is not None), None)
                opening_items = []
                if latest:
                    for item in items:
                        row = next((p for p in item["periods"] if p["period_end"] == latest["period_end"]), None)
                        if row and row["cumulative_quantity"] and row["cumulative_quantity"]["raw_decimal"] is not None:
                            opening_items.append({"source_key": item["source_key"], "source_row": item["source_row"], "boq_code": item["boq_code"],
                                "unit": item["unit"], "quantity": row["cumulative_quantity"]["raw_decimal"], "quantity_source": row["cumulative_quantity"],
                                "amount_source": row["cumulative_amount"]})
                result["sheets"].append({"sheet": sheet.title, "title": formulas.get((1, 1)), "currency": currency, "currency_source_label": source_currency,
                    "summary_row": summary_row, "periods": summaries, "items": items, "gaps": gaps, "row_reconciliation_differences": row_differences,
                    "opening_preview": {"cutoff_date": latest["period_end"] if latest else None, "amount": latest["cumulative_amount"] if latest else None,
                        "raw_amount": latest["raw_cumulative_amount"] if latest else None, "amount_source": latest["cumulative_source"] if latest else None,
                        "quantity_items": opening_items, "known_quantity_items": len(opening_items), "item_count": len(items),
                        "included_history": True, "daily_logs_created": 0, "historical_approvals_created": 0}})
        except (ValueError, KeyError, ET.ParseError, zipfile.BadZipFile) as exc:
            raise ValidationException("工作簿内容或期间无效，未猜测缺失数据") from exc
        finally:
            raw.close(); values.close()
        if not result["sheets"]:
            raise ValidationException("工作簿没有可识别的历史产值期间")
        return result
