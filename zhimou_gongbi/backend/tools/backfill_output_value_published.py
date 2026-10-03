# -*- coding: utf-8 -*-
"""回填产值发布标记 —— 配合「提交 ≠ 批准」口径改造（必做，否则产值归零）

## 背景

产值口径从「日报 status = submitted」改为「output_value_published_at 非空」。
现有已批准的历史日报**没有这个标记**，改完口径后：

    产值统计 = SUM(0) = 0        ← 不是"少算"，是瞬间归零

OpenConstructionERP 的 `v3286_diary_labour_published` 迁移写得很清楚：
改产值口径**必须加幂等标记**，否则历史数据会在新逻辑生效的瞬间被重复计入
（他们那边是"二次计入"，我们这边因为没有标记而是"归零"，同样致命）。

## 回填口径

`status = submitted`（= 已批准）的日报 → `output_value_published_at` 取
`approved_at`（缺失时依次退回 `submitted_at` / `created_at`），
`output_value_published_by` 取 `approved_by`（缺失时取 `submitted_by`）。

**幂等**：已有标记的日报不动（保留首次发布时间），可反复执行。

用法：
    python tools/backfill_output_value_published.py --dry-run
    python tools/backfill_output_value_published.py
"""
import argparse
import os
import sqlite3
import sys

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

DEFAULT_DB = os.path.join(_BACKEND_DIR, "zhimou.db")


def has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r[1] == column for r in rows)


def backfill(db_path: str, dry_run: bool = False) -> dict:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    if not has_column(conn, "daily_logs", "output_value_published_at"):
        conn.close()
        # 列还没建：需先启动一次后端（SQLite 下 init_db 会自动补齐新增列）
        print("！daily_logs 缺少 output_value_published_at 列。")
        print("  请先启动一次后端（会执行 init_db 自动补列），再运行本脚本。")
        return {"error": "missing_column"}

    pending = conn.execute(
        """
        select count(*) from daily_logs
        where status = 'submitted' and output_value_published_at is null
        """
    ).fetchone()[0]

    if not dry_run and pending:
        conn.execute(
            """
            update daily_logs
               set output_value_published_at =
                       coalesce(approved_at, submitted_at, created_at),
                   output_value_published_by =
                       coalesce(approved_by, submitted_by)
             where status = 'submitted'
               and output_value_published_at is null
            """
        )
        conn.commit()

    published = conn.execute(
        "select count(*) from daily_logs where output_value_published_at is not null"
    ).fetchone()[0]
    total_value = conn.execute(
        "select coalesce(sum(daily_output_value), 0) from daily_logs"
        " where output_value_published_at is not null"
    ).fetchone()[0]
    still_null = conn.execute(
        """
        select count(*) from daily_logs
        where not (status = 'submitted' and output_value_published_at is not null)
          and not (status <> 'submitted')
        """
    ).fetchone()[0]

    conn.close()
    return {
        "pending": pending,
        "published": published,
        "value": float(total_value),
        "inconsistent": still_null,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="回填产值发布标记（幂等）")
    parser.add_argument("--db", default=DEFAULT_DB, help="SQLite 路径")
    parser.add_argument("--dry-run", action="store_true", help="只统计不写入")
    args = parser.parse_args()

    result = backfill(args.db, args.dry_run)
    if result.get("error"):
        return 1

    mode = "（dry-run，未写入）" if args.dry_run else ""
    print(f"待回填 {result['pending']} 篇{mode}")
    print(f"已发布报表 {result['published']} 篇，发布时间口径下产值 ¥{result['value']:,.2f}")
    print(f"异常（非已批准却带发布标记）{result['inconsistent']} 篇")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
