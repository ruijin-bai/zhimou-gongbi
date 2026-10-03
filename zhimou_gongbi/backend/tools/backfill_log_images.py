# -*- coding: utf-8 -*-
"""补齐日报的影像关联 —— 修「有日报、无影像」的演示数据缺口

## 背景

灌数脚本只建了日报与影像两条腿，没写中间关联表 `daily_log_images`，导致
实测 **193 篇日报零影像绑定**（LEKKI 157 / DEMO 34 / SPFL 2）。

危害不只是"覆盖率数字难看"：**日报审核门禁要求至少 1 张影像**，
这些日报在演示时根本过不了复核 —— 走查时会直接卡住。

## 匹配口径（宁缺毋滥）

  1) 同项目 + **同分项** + 同拍摄日期  ← 最强证据，唯一采用的口径
  2) 找不到就跳过，**不做假数据**（不做"随便找张图凑数"）

跳过哪些：该工点当天确实没有影像的日报。这些要如实报告，让人知道数据缺口在哪，
而不是靠填充数字掩盖。

## 幂等

已绑定的日报不再处理；单篇最多补 `--per-log` 张（默认 2 张，避免一篇挂几十张）。
可反复执行。

用法：
    python tools/backfill_log_images.py --dry-run     # 只看会改什么
    python tools/backfill_log_images.py               # 实际写入
"""
import argparse
import os
import sqlite3
import sys
import uuid
from datetime import datetime

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

DEFAULT_DB = os.path.join(_BACKEND_DIR, "zhimou.db")


def _hex(value: str) -> str:
    """统一为库内存储形式（32 位无连字符 hex）。"""
    return uuid.UUID(str(value)).hex


def backfill(db_path: str, per_log: int = 2, dry_run: bool = False) -> dict:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    stats = {"bound": 0, "skipped_no_image": 0, "skipped_projects": []}

    # 候选日报：有分项的、且当前无任何影像绑定
    logs = conn.execute(
        """
        select l.id, l.project_id, l.workpoint_id, l.date
        from daily_logs l
        where l.workpoint_id is not null
          and not exists (select 1 from daily_log_images d where d.daily_log_id = l.id)
        order by l.date
        """
    ).fetchall()

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")
    for log in logs:
        # 口径 1：同项目 + 同分项 + 同拍摄日期（capture_time 缺失时退回 created_at 的日期）
        images = conn.execute(
            """
            select i.id from site_images i
            where i.project_id = ?
              and i.workpoint_id = ?
              and date(coalesce(i.capture_time, i.created_at)) = ?
            limit ?
            """,
            (_hex(log["project_id"]), _hex(log["workpoint_id"]), log["date"], per_log),
        ).fetchall()

        if not images:
            stats["skipped_no_image"] += 1
            continue

        for image in images:
            if not dry_run:
                conn.execute(
                    "insert into daily_log_images (id, daily_log_id, image_id, created_at)"
                    " values (?,?,?,?)",
                    (uuid.uuid4().hex, _hex(log["id"]), _hex(image["id"]), now),
                )
            stats["bound"] += 1

    if not dry_run:
        conn.commit()

    # 仍未绑定的日报，按项目报告（如实暴露缺口，不填假数据）
    remaining = conn.execute(
        """
        select p.code, count(*) n
        from daily_logs l join projects p on p.id = l.project_id
        where not exists (select 1 from daily_log_images d where d.daily_log_id = l.id)
        group by p.code order by n desc
        """
    ).fetchall()
    stats["skipped_projects"] = [(r["code"], r["n"]) for r in remaining]
    conn.close()
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="补齐日报的影像关联（幂等）")
    parser.add_argument("--db", default=DEFAULT_DB, help="SQLite 路径")
    parser.add_argument("--per-log", type=int, default=2, help="单篇日报最多补几张（默认 2）")
    parser.add_argument("--dry-run", action="store_true", help="只统计不写入")
    args = parser.parse_args()

    result = backfill(args.db, args.per_log, args.dry_run)

    mode = "（dry-run，未写入）" if args.dry_run else ""
    print(f"补写关联 {result['bound']} 条{mode}")
    print(f"无匹配影像而跳过 {result['skipped_no_image']} 篇（该分项当天确实没影像，不做假数据）")
    if result["skipped_projects"]:
        print("\n仍无影像的日报（按项目）：")
        for code, count in result["skipped_projects"]:
            print(f"  {code:<18} {count} 篇")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
