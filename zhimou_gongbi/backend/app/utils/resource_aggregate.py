"""旧口径资源解析兼容层；新周月报使用 resource_observations。

本模块的历史 count 累加不能认证为人天或台班，也不能用于新报告。
保留原解析行为供既有调用/回归核对，已冻结历史报告不回填新口径。

现场资源文本汇总（人员 / 机械 / 材料·工程量）。

日报的「人员投入 / 机械投入 / 材料使用」是自由文本填写，但周月报必须给出**汇总值**：
把各天原话用分号连起来（`施工组12人；施工组22人、技术员1人`）等于把加法丢给读者。

这里的规则：
- 人员：日均 / 峰值（带日期）/ 合计人天；缺填的天数显式说明，不当作 0
- 机械：按设备类型合并，给台班合计与峰值台数——同一设备绝不允许出现两个数量
- 材料：先识别该栏实际填的是「材料名」还是「工程量」，分别汇总，绝不把 m³ 当材料报出去
"""
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# 机械条目分隔符（中英文逗号、顿号、分号、斜杠）
_SPLIT_RE = re.compile(r"[，,、;；/]+")
_COUNT_RE = re.compile(r"[×xX*]\s*(\d+)")
_TAI_RE = re.compile(r"(\d+)\s*(?:台|辆|艘|部|个)")
# 「施工组17人」→ 班组名「施工组」
_CREW_RE = re.compile(r"([\u4e00-\u9fa5A-Za-z][\u4e00-\u9fa5A-Za-z0-9]{0,15}?)\s*\d+\s*人")
# 「51 m³」「6 根」「172 m³（含损耗）」→ 数值 + 单位
_QTY_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*([^\d\s（()]+)?\s*(?:[（(][^）)]*[）)])?$")


def fmt_num(value: Optional[float], digits: int = 2) -> str:
    """千分位；整数不带小数。"""
    if value is None:
        return "-"
    num = float(value)
    if abs(num - round(num)) < 1e-9:
        return f"{int(round(num)):,}"
    return f"{num:,.{digits}f}"


def _split_chunks(text: str) -> List[str]:
    """先按标点切分；若一段里出现多个台数标记，再按空白切（如「混凝土泵车x2 龙门吊×1」）。"""
    chunks: List[str] = []
    for raw in _SPLIT_RE.split(text):
        raw = raw.strip()
        if not raw:
            continue
        if len(_COUNT_RE.findall(raw)) + len(_TAI_RE.findall(raw)) > 1:
            chunks.extend(part.strip() for part in raw.split() if part.strip())
        else:
            chunks.append(raw)
    return chunks


def parse_machinery(text: Optional[str]) -> Dict[str, int]:
    """把「塔吊×2，混凝土泵车×2，龙门吊×1」解析成 {设备名: 台数}。"""
    result: Dict[str, int] = {}
    if not text:
        return result
    for chunk in _split_chunks(text):
        chunk = chunk.strip()
        if not chunk or chunk == "无":
            continue
        count = 1
        name = chunk
        m = _COUNT_RE.search(chunk)
        if m:
            count = int(m.group(1))
            name = chunk[: m.start()]
        else:
            m2 = _TAI_RE.search(chunk)
            if m2:
                count = int(m2.group(1))
                name = chunk[: m2.start()]
        name = name.strip().strip("-·、 ")
        if not name:
            continue
        result[name] = result.get(name, 0) + count
    return result


def machinery_stats(logs: Sequence) -> Optional[dict]:
    """机械投入结构化汇总：分设备台班/峰值 + 全场台班合计/日均/峰值。

    优先解析日报机械栏文本（可拆分设备）；文本没写台数时才退回结构化 machinery_count。
    """
    per_device: Dict[str, dict] = {}
    daily_totals: List[Tuple[object, int]] = []
    fallback_days: List[Tuple[object, int]] = []

    for log in logs:
        parsed = parse_machinery(getattr(log, "machinery", None))
        if parsed:
            total = 0
            for name, cnt in parsed.items():
                slot = per_device.setdefault(name, {"shifts": 0, "peak": 0, "peak_date": None})
                slot["shifts"] += cnt
                if cnt > slot["peak"]:
                    slot["peak"] = cnt
                    slot["peak_date"] = log.date
                total += cnt
            daily_totals.append((log.date, total))
        elif getattr(log, "machinery_count", None):
            # 文本没写台数时退回结构化字段（仅统计总量，无法拆分设备）
            fallback_days.append((log.date, int(log.machinery_count)))

    if not daily_totals and not fallback_days:
        return None

    days = daily_totals or fallback_days
    counts = [c for _, c in days]
    total_shifts = sum(counts)
    peak = max(counts)
    return {
        "total_shifts": total_shifts,
        "days": len(counts),
        "avg": total_shifts / len(counts),
        "peak": peak,
        "peak_date": next(d for d, c in days if c == peak),
        "devices": per_device,
        "fallback_days": len(fallback_days),
    }


def format_machinery(stats: Optional[dict]) -> Optional[str]:
    """机械汇总文本（人话版）。"""
    if not stats:
        return None
    lines = [
        f"台班合计 {fmt_num(stats['total_shifts'], 0)} 个 / 日均 {fmt_num(stats['avg'], 1)} 台 / "
        f"峰值 {fmt_num(stats['peak'], 0)} 台（{stats['peak_date'].isoformat()}）"
    ]
    devices = stats.get("devices") or {}
    if devices:
        ranked = sorted(devices.items(), key=lambda kv: (-kv[1]["shifts"], kv[0]))
        lines.append(
            "；".join(
                f"{name} {fmt_num(v['shifts'], 0)} 台班（峰值 {v['peak']} 台）" for name, v in ranked
            )
        )
    if stats.get("fallback_days"):
        lines.append(
            f"另有 {stats['fallback_days']} 天机械栏无台数文字，按结构化台数计入总量，未拆分设备"
        )
    return "\n".join(lines)


def aggregate_machinery(logs: Sequence) -> Optional[str]:
    """机械投入汇总文本（设备级合并，同一设备绝不出现两个数量）。"""
    return format_machinery(machinery_stats(logs))


def aggregate_personnel(logs: Sequence) -> Optional[str]:
    """人员投入汇总：合计人天 / 日均 / 峰值（带日期）+ 涉及班组。"""
    entries = [(log.date, int(log.personnel_count)) for log in logs if getattr(log, "personnel_count", None)]
    missing = len(logs) - len(entries)
    crews: List[str] = []
    for log in logs:
        for crew in _CREW_RE.findall(getattr(log, "personnel", None) or ""):
            if crew not in crews:
                crews.append(crew)

    if not entries:
        if crews:
            return f"涉及班组：{'、'.join(crews)}（日报未填结构化人数，无法汇总人天）"
        return None

    total = sum(c for _, c in entries)
    avg = total / len(entries)
    peak = max(c for _, c in entries)
    peak_date = next(d for d, c in entries if c == peak)
    lines = [
        f"合计 {fmt_num(total, 0)} 人天 / 日均 {fmt_num(avg, 1)} 人 / "
        f"峰值 {fmt_num(peak, 0)} 人（{peak_date.isoformat()}）"
    ]
    if crews:
        lines.append(f"涉及班组：{'、'.join(crews)}")
    if missing:
        lines.append(f"注：{missing} 天日报未填人数，未计入合计（不是 0 人）")
    return "\n".join(lines)


def aggregate_materials(texts: Iterable[Optional[str]]) -> Tuple[Optional[str], Optional[str]]:
    """材料栏汇总。返回 (文本, 类型)；类型用于前端正名，避免把工程量当材料报出去。

    类型取值：material（材料名）/ quantity（工程量填报）/ mixed（两者都有）/ None（无内容）
    """
    quantities: Dict[str, dict] = {}
    names: Dict[str, int] = {}

    for text in texts:
        if not text:
            continue
        for chunk in _split_chunks(text):
            chunk = chunk.strip()
            if not chunk or chunk == "无":
                continue
            m = _QTY_RE.match(chunk)
            if m:
                unit = (m.group(2) or "无单位").strip()
                slot = quantities.setdefault(unit, {"total": 0.0, "days": 0})
                slot["total"] += float(m.group(1))
                slot["days"] += 1
            else:
                # 不是纯数值 → 视为材料条目（含「钢筋 2t」这种带量的写法）
                names[chunk] = names.get(chunk, 0) + 1

    if not quantities and not names:
        return None, None

    lines: List[str] = []
    if quantities:
        ranked = sorted(quantities.items(), key=lambda kv: (-kv[1]["total"], kv[0]))
        lines.append(
            "工程量填报合计：" + "；".join(
                f"{unit} {fmt_num(v['total'])}（{v['days']} 天）" for unit, v in ranked
            )
        )
    if names:
        lines.append(
            "材料：" + "；".join(
                f"{n}（{c} 天）" for n, c in sorted(names.items(), key=lambda kv: (-kv[1], kv[0]))
            )
        )

    if quantities and names:
        kind = "mixed"
    elif quantities:
        kind = "quantity"
    else:
        kind = "material"
    return "\n".join(lines), kind
