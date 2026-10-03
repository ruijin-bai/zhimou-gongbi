"""数据库备份工具 — 支持 SQLite（本地开发）与 PostgreSQL（生产）。

用法：
    python tools/backup.py              # 备份到 backend/backups/
    python tools/backup.py --keep 14    # 保留最近 14 份（默认 30）

行为：
- 从 DATABASE_URL 自动识别引擎；
- SQLite：一致性快照（sqlite3 .backup API，在线安全）；
- PostgreSQL：调用 pg_dump 输出自定义格式压缩包；
- 文件名含时间戳，自动清理超出保留份数的旧备份。

注意：不要用 cp 直接复制 SQLite（写入中的库会得到损坏快照）。
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

# 让脚本能从 backend/tools/ 直接运行并 import app.*
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings

BACKUP_DIR = Path(__file__).resolve().parent.parent / "backups"


def _sqlite_backup(url: str, dest: Path) -> None:
    # sqlite3 的 backup API 是最安全的一致性快照方式
    import sqlite3

    db_path = url.replace("sqlite+aiosqlite:///", "").replace("sqlite:///", "")
    if db_path == ":memory:":
        raise ValueError("内存数据库无备份意义")
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(dest)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()


def _postgres_backup(dest: Path) -> None:
    pg_dump = shutil.which("pg_dump")
    if not pg_dump:
        raise RuntimeError("未找到 pg_dump，请安装 PostgreSQL 客户端工具")
    subprocess.run(
        [pg_dump, "-Fc", "-f", str(dest), settings.DATABASE_URL],
        check=True,
    )


def _cleanup(keep: int) -> None:
    backups = sorted(BACKUP_DIR.glob("*.db.bak")) + sorted(BACKUP_DIR.glob("*.dump"))
    backups.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in backups[keep:]:
        stale.unlink(missing_ok=True)
        print(f"  清理旧备份: {stale.name}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", type=int, default=30, help="保留最近 N 份备份")
    args = parser.parse_args()

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    url = settings.DATABASE_URL
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")

    if url.startswith("sqlite"):
        dest = BACKUP_DIR / f"zhimou-{ts}.db.bak"
        print(f"[SQLite] 备份 -> {dest.name}")
        _sqlite_backup(url, dest)
    elif url.startswith("postgresql"):
        dest = BACKUP_DIR / f"zhimou-{ts}.dump"
        print(f"[PostgreSQL] 备份 -> {dest.name}")
        _postgres_backup(dest)
    else:
        print(f"不支持的数据库 URL: {url.split('://')[0]}", file=sys.stderr)
        sys.exit(1)

    _cleanup(args.keep)
    print(f"完成，共保留 {len(list(BACKUP_DIR.glob('*'))) - 0} 份。")


if __name__ == "__main__":
    main()
