"""日期工具 — 周/月计算"""
from datetime import date, datetime, timedelta
from typing import Tuple


def get_week_range(d: date) -> Tuple[date, date]:
    """获取自然周范围（周一到周日）

    Args:
        d: 日期

    Returns:
        (周开始日期, 周结束日期)
    """
    monday = d - timedelta(days=d.weekday())
    sunday = monday + timedelta(days=6)
    return monday, sunday


def require_iso_week_start(d: date) -> date:
    """Reject ambiguous new periods; do not silently normalize persisted reports."""
    if d.weekday() != 0:
        from app.core.exceptions import ValidationException
        monday, sunday = get_week_range(d)
        iso_year, iso_week, _ = monday.isocalendar()
        raise ValidationException("新周报必须使用ISO自然周的周一起点", data={
            "canonical_week_start": monday.isoformat(), "canonical_week_end": sunday.isoformat(),
            "iso_year": iso_year, "iso_week": iso_week})
    return d


def get_month_range(d: date) -> Tuple[date, date]:
    """获取自然月范围

    Args:
        d: 日期

    Returns:
        (月第一天, 月最后一天)
    """
    first_day = date(d.year, d.month, 1)
    if d.month == 12:
        last_day = date(d.year, 12, 31)
    else:
        last_day = date(d.year, d.month + 1, 1) - timedelta(days=1)
    return first_day, last_day


def get_month_string(d: date) -> str:
    """获取月份字符串 YYYY-MM"""
    return d.strftime("%Y-%m")


def date_range_list(start: date, end: date) -> list:
    """生成日期列表"""
    dates = []
    current = start
    while current <= end:
        dates.append(current)
        current += timedelta(days=1)
    return dates


def parse_date(date_str: str) -> date:
    """解析日期字符串"""
    return datetime.strptime(date_str, "%Y-%m-%d").date()
