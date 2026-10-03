"""CWICR 官方标准工程量清单导入器

## 为什么用导入器而不是内置数据

CWICR（Construction Work Items, Costs & Resources）是开放的国际工程量清单基准库。
**我们在代码里不内置任何 CWICR 编码** —— 编码必须来自官方数据集：
凭空编造一组"看起来像"的编码，会让造价口径被引向错误结论，比没有词表更危险。

## 支持格式

CWICR 官方发布有 CSV / Parquet 等格式。本工具支持 **CSV 与 JSON**：

    python tools/import_cwicr.py --file <官方导出.csv> \
        --code-col code --desc-col description --unit-col unit --division-col division

列名可自定义（不同版本的导出表头不同，硬编码列名会让工具下次就失效）。
也支持 `--mapping` 传入列名映射 JSON：

    {"code": "Code", "description": "Description", "unit": "Unit", "division": "Division"}

导入结果写入 `backend/app/data/cwicr_items.json`（可反复执行，幂等覆盖）。
"""
import argparse
import csv
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

DATA_DIR = BACKEND_DIR / "app" / "data"
OUT_FILE = DATA_DIR / "cwicr_items.json"

# 常见列名候选：不同版本导出表头不同，自动识别可少踩一次坑
CANDIDATES = {
    "code": ("code", "item_code", "work_item_code", "编码", "清单编码", "编号"),
    "description": ("description", "name", "item", "work_item", "描述", "名称", "清单名称"),
    "unit": ("unit", "uom", "unit_of_measure", "单位"),
    "division": ("division", "section", "category", "trade", "分部", "章节", "专业"),
}


def _pick_columns(header, overrides) -> dict:
    resolved = {}
    lowered = {str(h).strip().lower(): h for h in header}
    for field, candidates in CANDIDATES.items():
        explicit = overrides.get(field)
        if explicit and explicit in header:
            resolved[field] = explicit
            continue
        for candidate in candidates:
            if candidate in lowered:
                resolved[field] = lowered[candidate]
                break
    return resolved


def load_csv(path: Path, overrides: dict):
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        columns = _pick_columns(header, overrides)
        if "description" not in columns:
            raise SystemExit(
                f"未能在表头中识别描述列。实际表头：{header}\n"
                "请用 --mapping 显式指定：{\"description\": \"<你的列名>\"}"
            )
        print(f"  列映射：{columns}")
        for row in reader:
            description = (row.get(columns["description"]) or "").strip()
            if not description:
                continue
            yield {
                "code": (row.get(columns.get("code", "")) or "").strip() or None,
                "description": description,
                "unit": (row.get(columns.get("unit", "")) or "").strip() or None,
                "division": (row.get(columns.get("division", "")) or "").strip() or None,
            }


def load_json(path: Path, overrides: dict):
    raw = json.loads(path.read_text(encoding="utf-8"))
    entries = raw if isinstance(raw, list) else raw.get("items", [])
    if not entries:
        raise SystemExit("JSON 文件里没有条目")
    for entry in entries:
        description = str(entry.get("description") or entry.get("name") or "").strip()
        if not description:
            continue
        yield {
            "code": entry.get("code"),
            "description": description,
            "description_zh": entry.get("description_zh"),
            "unit": entry.get("unit"),
            "division": entry.get("division"),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="导入 CWICR 官方标准工程量清单")
    parser.add_argument("--file", required=True, help="官方导出文件（.csv / .json）")
    parser.add_argument("--mapping", help="列名映射 JSON 文件（表头不标准时使用）")
    parser.add_argument("--code-col"), parser.add_argument("--desc-col")
    parser.add_argument("--unit-col"), parser.add_argument("--division-col")
    parser.add_argument("--limit", type=int, help="只导入前 N 条（先验证格式时用）")
    parser.add_argument("--dry-run", action="store_true", help="只统计不写文件")
    args = parser.parse_args()

    path = Path(args.file)
    if not path.exists():
        raise SystemExit(f"文件不存在：{path}")

    overrides: dict = {}
    if args.mapping:
        overrides = json.loads(Path(args.mapping).read_text(encoding="utf-8"))
    for field, value in (("code", args.code_col), ("description", args.desc_col),
                         ("unit", args.unit_col), ("division", args.division_col)):
        if value:
            overrides[field] = value

    if path.suffix.lower() == ".csv":
        rows = load_csv(path, overrides)
    elif path.suffix.lower() == ".json":
        rows = load_json(path, overrides)
    else:
        # Parquet 等列式格式需要额外依赖，项目约定不引入新依赖 → 请用户先转 CSV
        raise SystemExit(
            f"暂不支持的格式：{path.suffix}。请先用官方工具或 pandas 转成 CSV 再导入。"
        )

    items = []
    for row in rows:
        items.append(row)
        if args.limit and len(items) >= args.limit:
            break

    if not items:
        raise SystemExit("没有解析到任何条目，请检查列映射（--mapping）")

    units = sorted({i["unit"] for i in items if i.get("unit")})
    divisions = sorted({i["division"] for i in items if i.get("division")})
    with_code = sum(1 for i in items if i.get("code"))
    print(f"解析到条目 {len(items)} 条（含编码 {with_code} 条，单位 {len(units)} 种，分部 {len(divisions)} 个）")
    print(f"  单位样例：{units[:12]}")
    print(f"  分部样例：{divisions[:8]}")

    if args.dry_run:
        print("（--dry-run：未写入）")
        return 0

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(
        json.dumps({"source": str(path.name), "count": len(items), "items": items},
                   ensure_ascii=False, indent=None),
        encoding="utf-8", newline="\n",
    )
    print(f"已写入 {OUT_FILE}")
    print("说明：本文件由官方数据集生成，请勿手工编辑；重新导入会整体覆盖。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
