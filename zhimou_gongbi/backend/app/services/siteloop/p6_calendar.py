"""P6 日历（XER CALENDAR.clndr_data）解析：工作周与例外日。

只解析能确定的内容：
- DaysOfWeek：1=周日 … 7=周六；某天无时段 = 非工作日。
- Exceptions：d|<Excel序列日>；无时段 = 非工作日（节假日），有时段 = 加班工作日。
解析失败返回 None，调用方必须降级为"日历日参考口径"并标注，不能冒充P6工作日历。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import List, Optional, Set, Tuple

_EXCEL_EPOCH = date(1899, 12, 30)


@dataclass
class _Node:
    header: str
    attrs: str
    children: List["_Node"] = field(default_factory=list)


def _parse(s: str, i: int) -> Tuple[_Node, int]:
    while s[i].isspace():
        i += 1
    if s[i] != "(":
        raise ValueError("expected (")
    i += 1
    j = s.index("(", i)
    header = s[i:j].strip()
    k = s.index(")", j)
    attrs = s[j + 1:k]
    i = k + 1
    while s[i].isspace():
        i += 1
    if s[i] != "(":
        raise ValueError("expected children")
    i += 1
    children = []
    while True:
        while s[i].isspace():
            i += 1
        if s[i] == ")":
            i += 1
            break
        child, i = _parse(s, i)
        children.append(child)
    while s[i].isspace():
        i += 1
    if s[i] != ")":
        raise ValueError("expected )")
    return _Node(header, attrs, children), i + 1


def _name(node: _Node) -> str:
    return node.header.split("||", 1)[-1]


@dataclass
class WorkCalendar:
    name: str
    workdays: Set[int]          # Python weekday(): 0=周一 … 6=周日
    holidays: Set[date]
    extra_workdays: Set[date]
    day_hours: float = 8.0
    basis: str = "p6_calendar"

    def is_workday(self, d: date) -> bool:
        if d in self.holidays:
            return False
        if d in self.extra_workdays:
            return True
        return d.weekday() in self.workdays

    def workdays_between(self, start: date, end: date) -> int:
        """[start, end] 闭区间内工作日数；end<start 返回 0。"""
        if end < start:
            return 0
        n, d = 0, start
        while d <= end:
            n += self.is_workday(d)
            d += timedelta(days=1)
        return n

    def add_workdays(self, start: date, n: int) -> date:
        """从 start 之后起数 n 个工作日，返回第 n 个工作日。n<=0 返回 start。"""
        d, left = start, n
        guard = 0
        while left > 0 and guard < 20000:
            d += timedelta(days=1)
            guard += 1
            if self.is_workday(d):
                left -= 1
        return d


def calendar_days_reference(name: str = "日历日参考") -> WorkCalendar:
    return WorkCalendar(name=name, workdays=set(range(7)), holidays=set(), extra_workdays=set(),
                        basis="calendar_days_reference")


def parse_clndr_data(raw: Optional[str], name: str = "", day_hours: Optional[float] = None) -> Optional[WorkCalendar]:
    if not raw or "DaysOfWeek" not in raw:
        return None
    try:
        root, _ = _parse(raw.strip(), 0)
    except (ValueError, IndexError):
        return None
    workdays: Set[int] = set()
    holidays: Set[date] = set()
    extra: Set[date] = set()
    found_week = False

    def walk(node: _Node):
        nonlocal found_week
        n = _name(node)
        if n == "DaysOfWeek":
            found_week = True
            for day in node.children:
                try:
                    p6_day = int(_name(day))
                except ValueError:
                    continue
                if day.children:  # 有时段 = 工作日
                    workdays.add((p6_day + 5) % 7)  # 1=周日→6, 2=周一→0 …
        elif n == "Exceptions":
            for exc in node.children:
                parts = exc.attrs.split("|")
                if len(parts) >= 2 and parts[0] == "d":
                    try:
                        d = _EXCEL_EPOCH + timedelta(days=int(float(parts[1])))
                    except ValueError:
                        continue
                    (extra if exc.children else holidays).add(d)
        else:
            for child in node.children:
                walk(child)

    walk(root)
    if not found_week or not workdays:
        return None
    return WorkCalendar(name=name or "P6日历", workdays=workdays, holidays=holidays, extra_workdays=extra,
                        day_hours=float(day_hours) if day_hours else 8.0)


def to_excel_serial(d: date) -> int:
    return (d - _EXCEL_EPOCH).days


def build_clndr_data(workdays_p6: List[int], holidays: List[date], hours=("08:00", "17:00")) -> str:
    """生成 P6 风格 clndr_data（仿真 XER 用）。workdays_p6 采用 P6 编号 1=周日…7=周六。"""
    days = []
    for p6_day in range(1, 8):
        if p6_day in workdays_p6:
            days.append(f"(0||{p6_day}()((0||0(s|{hours[0]}|f|{hours[1]})())))")
        else:
            days.append(f"(0||{p6_day}()())")
    exc = "".join(f"(0||{i}(d|{to_excel_serial(h)})())" for i, h in enumerate(holidays))
    return f"(0||CalendarData()((0||DaysOfWeek()({''.join(days)}))(0||VIEW(ShowTotal|Y)())(0||Exceptions()({exc}))))"
