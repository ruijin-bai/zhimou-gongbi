"""Excel 日报部位核验。候选和确认共用，分段只核对原表与作业边界，不按长度推算工程量。"""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation


def _norm(value) -> str:
    return unicodedata.normalize("NFKC", str(value or "")).lower().strip()


# CH1+020、K1+020、CH 1+020 至 1+050。只把有明确连接符的两点组成范围。
_PREFIX = r"(?:ch(?:ainage)?|km?|sta(?:tion)?)\.?\s*:?\s*"
_STATION = re.compile(rf"(?:(?<![a-z0-9.])|(?<=to))(?:{_PREFIX})?(\d{{1,7}})\s*\+\s*(\d{{1,3}}(?:\.\d{{1,6}})?)(?!\d|\.\d)")
_INCOMPLETE = re.compile(rf"(?<![a-z]){_PREFIX}\d|\d\s*\+\s*\d|\+\s*\d")
_KM_NAME = re.compile(rf"(?<![a-z]){_PREFIX}(\d{{1,7}})(?![\d.]|\s*\+)")
_TO = re.compile(r"(?:[-‐‑‒–—−~～〜]+|至|到|to)")
_PIER = re.compile(
    r"(?<![a-z])(?:piers?\s*(?:nos?\.?)?|桥?墩号)\s*[-#:]*\s*(\d{1,8})(?!\d)"
    r"|(?<![a-z0-9.])(\d{1,8})\s*(?:[#号]\s*(?:桥?墩)?|桥?墩|pier\b)"
    r"|#\s*(\d{1,8})(?!\d)\s*(?:桥?墩|pier\b)?"
)
_LOT = re.compile(r"(?<![a-z])lot\s*[-#]?\s*0*(\d+)(?![a-z0-9])")
_SIDE = re.compile(r"左幅|右幅|左侧|右侧|\b(?:lhs|rhs|left|right)\b")
_LIST_JOIN = r"\s*(?:[、,/&~-]|和|及|与|至|到|and|to)\s*"


class _Position:
    def __init__(self, *fields, wbs=False):
        self.spans = set()
        self.piers = set()
        self.lots = set()
        self.sides = set()
        self.km = set()
        self.invalid = False
        for field in fields:
            text = _norm(field)
            self.lots.update(_LOT.findall(text))
            self.sides.update(side[0] in "左l" for side in _SIDE.findall(text))
            points = list(_STATION.finditer(text))
            previous = None
            for match in points:
                point = Decimal(match[1]) * 1000 + Decimal(match[2])
                if previous and _TO.fullmatch(text[previous.end():match.start()].strip()):
                    self.spans.add((min(start, point), max(start, point)))
                    previous = None
                else:
                    if previous:
                        self.spans.add((start, start))
                    previous, start = match, point
            if previous:
                self.spans.add((start, start))
            rest = _LOT.sub(" ", _STATION.sub("§", text))
            if wbs:
                # WBS 可按公里分组（CH1），仍需在作业名称或 WBS 中提供具体覆盖区间。
                self.km.update(int(km) for km in _KM_NAME.findall(rest))
                rest = _KM_NAME.sub(" ", rest)
            if _INCOMPLETE.search(rest):
                self.invalid = True
            for match in _PIER.finditer(rest):
                self.piers.add(int(next(group for group in match.groups() if group)))
            # 3、13号墩 / Pier 3 and 13 省略前后缀，不能只取有标记的一个。
            # 先移除完整编号，保留“3#墩、13#墩”明确分段的可能性。
            marks = _PIER.sub("@", rest)
            if re.search(rf"\d{_LIST_JOIN}@|@{_LIST_JOIN}\d|@[a-z]\b|§\s*{_TO.pattern}\s*\d", marks):
                self.invalid = True

    @property
    def multi(self):
        return len(self.spans) > 1 or len(self.piers) > 1


def _covers(outer, inner):
    return all(any(lo <= a <= b <= hi for lo, hi in outer) for a, b in inner)


def _in_km(km, spans):
    start = km * 1000
    return all(start <= a < start + 1000 and b <= start + 1000 for a, b in spans)


def scope(act: dict, wbs_scope: str) -> bool:
    """沿用 WBS 原文和代码前缀授权，部位编号不可截断或与作业名矛盾。"""
    path, code = act.get("wbs_path") or "", act.get("code") or ""
    parts = [p.strip() for p in (wbs_scope or "").replace("，", ",").split(",") if p.strip()]
    if not parts:
        return True
    for part in parts:
        if part not in path and not code.startswith(part):
            continue  # 不因别名或作业名扩大授权
        selector = _norm(part)
        if not (_KM_NAME.search(selector) or _PIER.search(selector) or _STATION.search(selector) or _LOT.search(selector)):
            return True
        boundary = rf"(?<!\d){re.escape(part)}(?!\d|\.\d)"
        if not (re.search(boundary, path) or re.match(boundary, code)):
            continue
        allowed = _Position(part, wbs=True)
        actual = _Position(path, act.get("name"), wbs=True)
        if allowed.invalid or actual.invalid:
            continue
        if allowed.piers and not actual.piers <= allowed.piers:
            continue
        if allowed.lots and not actual.lots <= allowed.lots:
            continue
        if allowed.spans and not _covers(allowed.spans, actual.spans):
            continue
        if allowed.km and (not actual.km <= allowed.km or not all(_in_km(km, actual.spans) for km in allowed.km)):
            continue
        return True
    return False


def overlap(a: str, b: str) -> bool:
    """两段共用一个端点允许，重复报一个点、同墩或区间内部相交均须核对。"""
    left, right = _Position(a), _Position(b)
    if left.piers & right.piers:
        return True
    for x, y in left.spans:
        for u, v in right.spans:
            if max(x, u) < min(y, v) or (x == y and u <= x <= v) or (u == v and x <= u <= y):
                return True
    return bool(_norm(a)) and _norm(a) == _norm(b)


# 只归并同一计量单位的写法，不在导入环节隐式换算。No. 是 P6 常见的通用计数单位。
_UNITS = {
    "m": "米 延米 metre meter metres meters lm", "m2": "m^2 平方米 平方 ㎡ sqm",
    "m3": "m^3 立方米 立方 方 砼方 cum cbm", "km": "公里 千米", "cm": "厘米", "mm": "毫米",
    "t": "吨 吨重 ton tons tonne tonnes", "kg": "千克 公斤", "ha": "公顷",
    "no": "no. nos nos. nr number each ea pc pcs",
}
_ALIAS = {alias: unit for unit, names in _UNITS.items() for alias in [unit, *names.split()]}
_COUNT = set("个根片座处件块榀套节跨道孔组台段项支箱车次口棵层") | {"no"}


def _unit(value):
    raw = _norm(value).replace(" ", "")
    return raw if raw in _COUNT else _ALIAS.get(raw)


def _compatible(a, b):
    return a == b or ("no" in (a, b) and {a, b} <= _COUNT)


def _unit_error(row, act, segment):
    original = _unit(row.get("unit"))
    if "unit" in row and not original:
        return "原表单位不明，请核对"
    if segment is not None and (not original or _unit(segment.get("unit")) != original):
        return "分段单位须与原表单位一致"
    target = _unit(act.get("unit"))
    if _norm(act.get("unit")) and not target:
        return "作业单位不明，请核对"
    suffix = re.search(r"[\[(]\s*(单位|unit)?\s*:?\s*([^\[\]()]+)[\])]\s*$", _norm(act.get("name")))
    declared = _unit(suffix[2]) if suffix else None
    if suffix and suffix[1] and not declared:
        return "作业名称标注的单位不明"
    if target and declared and not _compatible(target, declared):
        return "作业名称与计划单位不一致"
    if original and any(u and not _compatible(original, u) for u in (target, declared)):
        return "作业与原表单位不一致"
    return ""


# 部件和工序分开核对。如“3#墩”本身不是“墩身”，pile cap 也不能当作桩基。
_PARTS = (
    r"桩基|钻孔桩|灌注桩|\bpiles?\b(?![\s-]*cap)|\bpiling\b",
    r"承台|\bpile[\s-]*cap", r"墩身|\bpier[\s-]*(?:shaft|column|stem)",
    r"盖梁|\bpier[\s-]*cap", r"系梁|\btie[\s-]*beam",
    r"路基|\bsubgrade\b|\bembankment", r"涵洞|[箱管]涵|\bculvert",
    r"边沟|排水|水沟|\bdrain", r"路面|\bpavement",
)
_STEPS = (
    r"钻孔|\bbored\b|\bdrill|\bboring", r"钢筋|\brebar|\breinforcement|\bcage",
    r"浇筑|灌注(?!桩)|\bpour|\bconcreting", r"填砂|填方|填筑|回填|\bfill|\bbackfill|\bembankment",
    r"挖方|开挖|\bexcavat|\bcutting", r"清表|清荒|\bclear(?:ance|ing)", r"碾压|强夯|\bcompaction",
    r"预制|\bprecast", r"架设|\berection",
)


def _conflict(content, name):
    for group in (_PARTS, _STEPS):
        source = {word for word in group if re.search(word, content)}
        target = {word for word in group if re.search(word, name)}
        if source and target and source.isdisjoint(target):
            return True
    return False


def _length_error(part, segment):
    if not part.spans or _unit(segment.get("unit")) != "m":
        return ""
    lo, hi = next(iter(part.spans))
    try:
        quantity = Decimal(str(segment.get("qty")))
    except InvalidOperation:
        return "分段数量无效"
    if not quantity.is_finite() or quantity < 0:
        return "分段数量无效"
    if quantity > hi - lo:
        return "米制分段数量超过所填桩号区间长度"
    return ""


def _text_location_matches(row, act, target):
    """未编号的文字工点需能在作业或 WBS 中原样核实，不能只因工序相同就挂接。"""
    where = _norm(row.get("location"))
    if not where or _PIER.search(where) or _STATION.search(where):
        return True
    if _SIDE.fullmatch(where):
        return bool(target.sides)
    if _LOT.fullmatch(where):
        return bool(target.lots)
    text = _norm(act.get("name")) + " / " + _norm(act.get("wbs_path"))
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(where)}(?![a-z0-9])", text))


def check(row: dict, act: dict, segment: dict | None = None) -> str:
    """空串表示部位、单位和显式工序相容。权限、同分、数量守恒及凭据由调用方处理。"""
    error = _unit_error(row, act, segment)
    if error:
        return error
    origin = _Position(row.get("location"), row.get("content"), row.get("area"))
    target = _Position(act.get("name"))
    wbs = _Position(act.get("wbs_path"), wbs=True)
    if origin.invalid or target.invalid or wbs.invalid:
        return "桩号或墩号范围不明，请核对完整部位"
    if target.spans and wbs.spans and not _covers(wbs.spans, target.spans):
        return "作业与 WBS 桩号范围矛盾"
    target.spans = target.spans or wbs.spans
    if wbs.km and (not target.spans or not all(_in_km(km, target.spans) for km in wbs.km)):
        return "作业桩号范围缺失或与 WBS 公里段矛盾"
    target.piers.update(wbs.piers)
    target.sides.update(wbs.sides)
    target.lots.update(wbs.lots)
    if target.multi:
        return "目标作业含多段桩号或多个墩号，无法确定唯一部位"
    if segment is None:
        if not origin.spans and not origin.piers and _norm(row.get("location")) in ("", "-", "/", "待定", "无"):
            return "原行缺少明确部位"
        if origin.multi:
            return "一行含多段桩号或多个墩号，请按凭据逐段核量"
        part = origin
    else:
        part = _Position(segment.get("location"))
        if part.invalid or part.multi or not (part.piers or part.spans):
            return "每段须填写一个明确的桩号范围或墩号"
        if len(origin.spans) > 1 and any(a == b for a, b in origin.spans):
            return "原行含多个桩号且区间不明"
        if origin.spans and (not part.spans or not _covers(origin.spans, part.spans)):
            return "分段桩号须在原行明确的单一区间内"
        if origin.piers and (not part.piers or not part.piers <= origin.piers):
            return "分段墩号须与原行对应"
        error = _length_error(part, segment)
        if error:
            return error
    if len(origin.lots | target.lots | part.lots) > 1 or len(origin.sides | target.sides | part.sides) > 1:
        return "标段或左右幅不一致，请核对部位"
    if not _text_location_matches(row, act, target):
        return "原表文字部位无法在作业或 WBS 中核实"
    if part.piers != target.piers:
        return "原行或分段与作业墩号不一致，或一方缺少墩号"
    if bool(part.spans) != bool(target.spans) or not _covers(target.spans, part.spans):
        return "作业桩号未能覆盖原行或分段，或一方缺少桩号"
    if _conflict(_norm(row.get("content")), _norm(act.get("name"))):
        return "原行与作业工序不一致"
    return ""
