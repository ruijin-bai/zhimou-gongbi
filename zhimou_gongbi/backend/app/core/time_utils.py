"""时间工具：统一 naive-UTC 写库值（PG timestamp without time zone + asyncpg 严格模式）。

阶段 2B 教训：aware datetime 写入 timestamp without time zone 列，
SQLite 无感但 asyncpg 直接 TypeError。全链写库值统一用 utcnow_naive()。
"""
from datetime import datetime, timezone, time, timedelta
from zoneinfo import ZoneInfo


def utcnow_naive() -> datetime:
    """当前 UTC 时间的 naive 形式（去 tzinfo，值仍为 UTC）。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def project_date(instant: datetime, timezone_name: str):
    """Legacy naive timestamps explicitly mean UTC; never use host timezone."""
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.astimezone(ZoneInfo(timezone_name)).date()


def project_day_bounds(day, timezone_name: str):
    """Half-open local day as naive UTC database bounds; handles DST."""
    zone = ZoneInfo(timezone_name)
    start = datetime.combine(day, time.min, zone)
    end = datetime.combine(day + timedelta(days=1), time.min, zone)
    return tuple(value.astimezone(timezone.utc).replace(tzinfo=None) for value in (start, end))
