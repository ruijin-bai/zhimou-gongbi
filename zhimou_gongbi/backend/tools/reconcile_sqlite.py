"""SQLite 历史库一次性 Reconciliation —— 阶段 1B 债务清算（白总裁决 §5）

职责（仅限）：
- 补齐 SQLite 历史库**可安全在线补**的缺失 schema：普通索引 + 唯一索引
  （SQLite 唯一索引与唯一约束在约束语义上等价，无需重建表）；
- 明确不做：FK 在线补（SQLite 不支持 ALTER ADD FK，重建表属 E 类，阶段 2 PG 收口）；
  不删任何表/列/数据；不改任何业务数据。
- 幂等：全部 IF NOT EXISTS / 存在性守卫；第二次运行 = 无操作安全退出（exit 0）。

用法：
    python tools/reconcile_sqlite.py [--db path] [--dry-run]
退出码：0=完成（含无操作） 2=有失败项
"""
import argparse
import sqlite3
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

# (索引名, 表, 列, 是否唯一)
INDEX_SPECS = [
    ("ix_daily_logs_template_id", "daily_logs", ["template_id"], False),
    ("ix_recognition_jobs_retry_of_job_id", "recognition_jobs", ["retry_of_job_id"], False),
    ("ix_recognition_results_needs_review", "recognition_results", ["needs_review"], False),
    ("ix_archive_signatures_lookup", "archive_signatures", ["entity_type", "entity_id", "revision"], False),
    ("uq_sqlite_users_username", "users", ["username"], True),
    ("uq_sqlite_projects_code", "projects", ["code"], True),
    ("uq_sqlite_system_config_key", "system_config", ["key"], True),
    ("uq_sqlite_recognition_results_image_id", "recognition_results", ["image_id"], True),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    db_path = args.db
    if not db_path:
        from app.config import settings
        if not settings.DATABASE_URL.startswith("sqlite"):
            print("仅支持 SQLite")
            return 2
        db_path = settings.DATABASE_URL.split("///")[-1].lstrip("./")
        if not Path(db_path).is_absolute():
            db_path = str(BACKEND_DIR / db_path)

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    failures = 0
    applied = 0
    skipped = 0

    for name, table, cols, unique in INDEX_SPECS:
        if table not in [r[0] for r in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]:
            print(f"⚠️ 跳过（表不存在）: {table}")
            skipped += 1
            continue
        exists = cur.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name=?", (name,)
        ).fetchone()
        if exists:
            skipped += 1
            continue
        cols_ok = all(
            any(r[1] == c for r in cur.execute(f"PRAGMA table_info('{table}')").fetchall())
            for c in cols
        )
        if not cols_ok:
            print(f"❌ 列缺失，无法建 {name}")
            failures += 1
            continue
        kind = "UNIQUE INDEX" if unique else "INDEX"
        sql = f"CREATE {kind} IF NOT EXISTS {name} ON {table} ({', '.join(cols)})"
        if args.dry_run:
            print(f"[dry-run] {sql}")
            continue
        try:
            cur.execute(sql)
            applied += 1
            print(f"✅ {sql}")
        except sqlite3.IntegrityError as e:
            # 唯一索引建立时若历史数据有重复会失败——这正是要人工看的数据风险
            print(f"❌ {name} 建立失败（疑似历史重复数据，需人工处理）: {e}")
            failures += 1
        conn.commit()

    conn.close()
    print(f"\n完成: 新建 {applied} / 已存在跳过 {skipped} / 失败 {failures}（失败项需人工裁决）")
    return 0 if failures == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
