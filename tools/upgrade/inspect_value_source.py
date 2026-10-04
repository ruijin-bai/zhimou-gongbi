"""Read-only workbook inventory. Cache/formula pairs remain separate; never recalculate source."""
import hashlib
import json
from pathlib import Path
from openpyxl import load_workbook

SOURCE = Path("D:/桌面/CHEC/P00-莱基疏港路★/产值计算/产值计算表更正7.20/产值计算表7.22.xlsx")
target = Path(__file__).resolve().parents[2] / "output/upgrade/source-inventory.json"
target.parent.mkdir(parents=True, exist_ok=True)
formulas = load_workbook(SOURCE, data_only=False, read_only=True)
cached = load_workbook(SOURCE, data_only=True, read_only=True)
result = {"sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(), "sheets": []}
for sheet in formulas:
    values = cached[sheet.title]
    rows = []
    for row, cache_row in zip(sheet.iter_rows(), values.iter_rows()):
        cells = [{"cell": cell.coordinate, "value": cache_cell.value,
                  "formula": cell.value if cell.data_type == "f" else None,
                  "source": cell.value if cell.data_type != "f" else None}
                 for cell, cache_cell in zip(row, cache_row) if cell.value is not None]
        if cells:
            rows.append(cells)
    result["sheets"].append({"name": sheet.title, "rows": sheet.max_row, "columns": sheet.max_column, "cells": rows})
    print(json.dumps({"sheet": sheet.title, "rows": sheet.max_row, "columns": sheet.max_column}, ensure_ascii=False))
target.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
formulas.close()
cached.close()
print(f"Read-only inventory: {target}")
