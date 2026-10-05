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


def get_report_week_range(d: date, end_weekday: int | None = None) -> Tuple[date, date]:
    """Project reporting week, inclusive; Python weekday 0=Monday, 6=Sunday.

    Planning continues to use get_week_range. An unconfigured project keeps ISO weeks.
    """
    if end_weekday is None:
        return get_week_range(d)
    if isinstance(end_weekday, bool) or not isinstance(end_weekday, int) or not 0 <= end_weekday <= 6:
        from app.core.exceptions import ValidationException
        raise ValidationException("周报结算日须为0至6（周一至周日）")
    start = d - timedelta(days=(d.weekday() - (end_weekday + 1) % 7) % 7)
    return start, start + timedelta(days=6)


def require_report_week_start(d: date, end_weekday: int | None = None) -> date:
    if end_weekday is None:
        return require_iso_week_start(d)
    start, end = get_report_week_range(d, end_weekday)
    if d != start:
        from app.core.exceptions import ValidationException
        raise ValidationException("新周报须使用项目报告周的起点", data={
            "canonical_week_start": start.isoformat(), "canonical_week_end": end.isoformat(),
            "weekly_report_end_weekday": end_weekday})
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
