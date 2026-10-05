"""周度产值台账导入（CSV/XLSX）。

列（中英文表头均可）：week_start/周开始, week_end/周结束(可空=开始+6), output_value/产值, currency/币种,
planned_value/计划产值(可空), note/备注。
source_kind：real_import（真实台账）或 synthetic（仿真），两者分列存储、不混算；
仿真记录只能用于演示与仿真约束。
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException, ValidationException
from app.core.ids import normalize_uuid
from app.models.siteloop import WeeklyValueRecord

ALIASES = {
    "week_start": ("week_start", "周开始", "开始日期", "周起", "week"),
    "week_end": ("week_end", "周结束", "结束日期", "周止"),
    "output_value": ("output_value", "产值", "完成产值", "本周产值", "value"),
    "planned_value": ("planned_value", "计划产值", "plan"),
    "currency": ("currency", "币种"),
    "note": ("note", "备注"),
}
TEMPLATE_CSV = "week_start,week_end,output_value,currency,planned_value,note\n2026-06-01,2026-06-07,125000.00,USD,,示例行（请替换为真实台账）\n"


def _rows(content: bytes, filename: str) -> List[dict]:
    if filename.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        values = list(ws.iter_rows(values_only=True))
        if not values:
            return []
        header = [str(h or "").strip() for h in values[0]]
        return [dict(zip(header, row)) for row in values[1:] if any(v not in (None, "") for v in row)]
    text = content.decode("utf-8-sig")
    return [r for r in csv.DictReader(io.StringIO(text)) if any((v or "").strip() for v in r.values())]


def _pick(row: dict, key: str):
    for alias in ALIASES[key]:
        for k, v in row.items():
            if k and str(k).strip().lower() == alias.lower():
                return v
    return None


def _date(v) -> Optional[date]:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v).strip()[:10])


async def import_records(db: AsyncSession, *, project_id: str, content: bytes, filename: str, source_kind: str,
                         actor_id: str, replace: bool = False) -> dict:
    if source_kind not in ("real_import", "synthetic"):
        raise ValidationException("source_kind 只能是 real_import 或 synthetic")
    rows = _rows(content, filename)
    if not rows:
        raise ValidationException("文件没有数据行")
    parsed, errors = [], []
    for i, row in enumerate(rows, start=2):
        try:
            ws = _date(_pick(row, "week_start"))
            if ws is None:
                raise ValueError("缺少周开始日期")
            we = _date(_pick(row, "week_end")) or ws + timedelta(days=6)
            if we < ws:
                raise ValueError("周结束早于周开始")
            raw_v = _pick(row, "output_value")
            if raw_v in (None, ""):
                raise ValueError("缺少产值（未知不补零）")
            value = Decimal(str(raw_v).replace(",", ""))
            cur = str(_pick(row, "currency") or "").strip().upper()
            if len(cur) != 3:
                raise ValueError("币种须为3位代码，不能猜测")
            pv_raw = _pick(row, "planned_value")
            pv = Decimal(str(pv_raw).replace(",", "")) if pv_raw not in (None, "") else None
            parsed.append({"week_start": ws, "week_end": we, "output_value": value, "planned_value": pv, "currency": cur,
                           "note": _pick(row, "note"), "source_row": i})
        except (ValueError, InvalidOperation) as exc:
            errors.append({"row": i, "error": str(exc)})
    if errors:
        raise ValidationException(f"有{len(errors)}行无法导入，整批未写入", data={"errors": errors[:50]})
    seen = set()
    for p in parsed:
        if p["week_start"] in seen:
            raise ValidationException(f"文件中 {p['week_start']} 周重复出现")
        seen.add(p["week_start"])
    existing = {r.week_start: r for r in (await db.execute(select(WeeklyValueRecord).where(
        WeeklyValueRecord.project_id == project_id, WeeklyValueRecord.source_kind == source_kind,
        WeeklyValueRecord.week_start.in_(list(seen))))).scalars().all()}
    if existing and not replace:
        raise ConflictException(f"{len(existing)}周已有{source_kind}记录；确认替换请勾选“替换已有周”",
                                data={"weeks": sorted(d.isoformat() for d in existing)})
    created = updated = 0
    for p in parsed:
        row = existing.get(p["week_start"])
        if row is None:
            db.add(WeeklyValueRecord(project_id=project_id, source_kind=source_kind, source_file=filename[:255],
                                     created_by=actor_id, **p))
            created += 1
        else:
            for k, v in p.items():
                setattr(row, k, v)
            row.source_file = filename[:255]
            updated += 1
    await db.flush()
    return {"created": created, "updated": updated, "source_kind": source_kind, "weeks": len(parsed)}


async def list_records(db: AsyncSession, project_id: str) -> List[dict]:
    rows = (await db.execute(select(WeeklyValueRecord).where(WeeklyValueRecord.project_id == project_id)
                             .order_by(WeeklyValueRecord.week_start, WeeklyValueRecord.source_kind))).scalars().all()
    return [{"id": normalize_uuid(r.id), "week_start": r.week_start.isoformat(), "week_end": r.week_end.isoformat(),
             "output_value": float(r.output_value), "planned_value": float(r.planned_value) if r.planned_value is not None else None,
             "currency": r.currency, "source_kind": r.source_kind, "source_file": r.source_file, "source_row": r.source_row,
             "note": r.note} for r in rows]
