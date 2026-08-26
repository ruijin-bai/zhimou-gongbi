"""数据库时间工具。

当前 Alembic 历史 schema 的 DateTime 列在 PostgreSQL 中为 ``TIMESTAMP WITHOUT TIME ZONE``。
因此所有写入这些列的 UTC 时间统一保存为“UTC 语义的 naive datetime”，避免 asyncpg
在 offset-aware datetime 与 timestamp without time zone 之间编码失败。

JWT、HTTP 时间和其他真正需要时区信息的逻辑不得使用本函数替代 aware datetime。
"""
from datetime import datetime, timezone


def utcnow_naive() -> datetime:
    """返回以 UTC 表示、但不携带 tzinfo 的当前时间，专用于 DB DateTime 持久化。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)
