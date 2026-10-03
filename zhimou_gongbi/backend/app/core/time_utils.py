"""时间工具：统一 naive-UTC 写库值（PG timestamp without time zone + asyncpg 严格模式）。

阶段 2B 教训：aware datetime 写入 timestamp without time zone 列，
SQLite 无感但 asyncpg 直接 TypeError。全链写库值统一用 utcnow_naive()。
"""
from datetime import datetime, timezone


def utcnow_naive() -> datetime:
    """当前 UTC 时间的 naive 形式（去 tzinfo，值仍为 UTC）。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)
