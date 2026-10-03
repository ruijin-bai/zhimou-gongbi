"""P6 XER 纯文本解析器（仅依赖标准库）。

XER 是 Primavera P6 进度计划导出的**制表符分隔纯文本**。结构示例：

    %T<TAB>TASK
    %F<TAB>task_id<TAB>proj_id<TAB>wbs_id<TAB>task_code<TAB>task_name<TAB>...
    %R<TAB>1001<TAB>1<TAB>55<TAB>A1010<TAB>Earthwork...
    %E<TAB>TASK

行首标记约定：
    %T  表名（开始一张新表）
    %F  字段名（紧随 %T，定义本表列顺序）
    %R  一条记录（字段值按 %F 的列序）
    %E  表结束

设计原则（与项目「绝不伪造、绝不硬编码」一致）：
- 不硬编码任何字段白名单：每张表解析为 ``list[dict[str, str]]``（字段名 → 原样字符串）。
  服务层再按常见字段名取值，取不到即 ``None``，**任何 P6 版本/语言导出都不会崩**。
- 编码自动探测：P6 导出常见 UTF-16LE（带 BOM ``\\xff\\xfe``）或 UTF-8（可能带 BOM），
  顺带处理行尾 ``\\r\\n``。
- 单条记录解析失败不影响整表：日期/数值解析失败返回 ``None``，不抛异常中断。
"""
import codecs
import math
import re
from datetime import datetime
from typing import Dict, List, Optional


# --------------------------------------------------------------------------- #
# 编码探测与解码
# --------------------------------------------------------------------------- #
def decode_xer_bytes(raw: bytes) -> str:
    """把 (可能带 BOM 的) 字节探测解码为 ``str``。

    探测顺序：UTF-16LE(BOM) → UTF-16BE(BOM) → UTF-8(BOM) → UTF-8 → UTF-16 → latin-1。
    最后兜底 latin-1 保证「永远能解码出字符串」而非抛 UnicodeDecodeError。
    """
    if not raw:
        return ""

    if raw.startswith(codecs.BOM_UTF16_LE):
        return raw[len(codecs.BOM_UTF16_LE):].decode("utf-16-le", errors="replace")
    if raw.startswith(codecs.BOM_UTF16_BE):
        return raw[len(codecs.BOM_UTF16_BE):].decode("utf-16-be", errors="replace")
    if raw.startswith(codecs.BOM_UTF8):
        return raw[len(codecs.BOM_UTF8):].decode("utf-8", errors="replace")

    # 无 BOM：先试最普遍的 UTF-8，失败再试 UTF-16，最后 latin-1 兜底
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("utf-16")
    except UnicodeDecodeError:
        return raw.decode("latin-1", errors="replace")


# --------------------------------------------------------------------------- #
# 顶层解析
# --------------------------------------------------------------------------- #
class ParsedXer(dict):
    """保持原表/记录dict契约，出处通过独立侧车保留，包含重复字段和值。"""
    def __init__(self, source_sha256=None):
        super().__init__()
        self.source_rows = {}
        self.source_sha256 = source_sha256


class WbsPaths(dict):
    def __init__(self):
        super().__init__()
        self.issues = []


def parse_xer(text: str, source_sha256: Optional[str] = None) -> Dict[str, List[dict]]:
    """解析 XER 文本为 ``{表名: [记录dict, ...]}``。

    每张表的每条记录是 ``字段名 → 原样字符串`` 的字典；字段名取自该表最近的 ``%F`` 行。
    行首标记不是 ``%T/%F/%R/%E`` 的行（如 ``%PRESERVED_VERSION=...`` 头）一律忽略。
    返回字典的 key 顺序与文件中出现的顺序一致（Python 3.7+ dict 保序）。
    """
    tables = ParsedXer(source_sha256=source_sha256)
    current_table: Optional[str] = None
    fields: List[str] = []

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.rstrip("\r")
        if not line:
            continue
        parts = line.split("\t")
        marker = parts[0]

        if marker == "%T":
            # 表名（%T 后的第一个 token），可能带尾随空串，取首个非空
            current_table = parts[1] if len(parts) > 1 else None
            fields = []
            if current_table is not None:
                tables.setdefault(current_table, [])
        elif marker == "%F":
            fields = [p for p in parts[1:]]
        elif marker == "%E":
            # 表结束：重置上下文，等待下一张 %T
            current_table = None
            fields = []
        elif marker == "%R":
            if current_table is None:
                # 记录出现在任何表头之前：丢弃（不该发生，但容错）
                continue
            values = parts[1:]
            record: dict = {}
            for i, value in enumerate(values):
                key = fields[i] if i < len(fields) else f"col_{i}"
                record[key] = value
            tables.setdefault(current_table, []).append(record)
            sources = tables.source_rows.setdefault(current_table, [])
            sources.append({"line_number": line_number, "table_row_number": len(sources) + 1,
                            "raw_line": line, "field_names": list(fields), "raw_values": list(values),
                            "fields": dict(record)})
        # 其它以 % 开头的头信息行直接忽略

    return tables


# --------------------------------------------------------------------------- #
# 字段取值助手（按候选字段名依次尝试，兼容不同 P6 语言/版本导出）
# --------------------------------------------------------------------------- #
def grab(record: dict, *candidates: str) -> Optional[str]:
    """从记录中按候选字段名取第一个「存在且非空」的值；都没有返回 ``None``。"""
    if not record:
        return None
    for name in candidates:
        if name in record:
            val = record[name]
            if val is not None and str(val).strip() != "":
                return str(val).strip()
    return None


# --------------------------------------------------------------------------- #
# 日期 / 数值解析（失败返回 None，不抛异常）
# --------------------------------------------------------------------------- #
def parse_p6_datetime(value: Optional[str]) -> Optional[datetime]:
    """解析 P6 日期，形如 ``2026-03-01 08:00``（或带秒）或 ``2026-03-01``。
    解析失败返回 ``None``。
    """
    if not value:
        return None
    s = str(value).strip()
    if not s:
        return None
    # 去掉可能的毫秒 / 时区尾巴（P6 偶尔导出 2026-03-01 08:00:00.000）
    s = re.split(r"[.\+Z]", s)[0]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def parse_p6_date(value: Optional[str]):
    """返回 ``date`` 对象；失败返回 ``None``。"""
    dt = parse_p6_datetime(value)
    return dt.date() if dt else None


def parse_decimal(value: Optional[str]):
    """解析数值字符串为 ``float``；失败返回 ``None``。"""
    if not value:
        return None
    s = str(value).strip().replace(",", "")
    if s == "":
        return None
    try:
        number = float(s)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


# --------------------------------------------------------------------------- #
# WBS 路径拼装
# --------------------------------------------------------------------------- #
def _first_present(rows: List[dict], candidates: List[str]) -> Optional[str]:
    if not rows:
        return None
    present = set()
    for r in rows:
        present.update(k for k in r.keys())
    for name in candidates:
        if name in present:
            return name
    return None


def build_wbs_path(wbs_rows: List[dict]) -> Dict[str, str]:
    """用 ``wbs_id`` / ``parent_wbs_id`` / ``wbs_name`` 拼出层级路径。

    返回 ``{wbs_id: "Lekki Road / Bridge / Pile"}``。
    - 字段名兼容多种 P6 导出（wbs_id / parent_wbs_id / wbs_name 等都做了候选兜底）；
    - 无父节点的视为根；循环/缺父记录在 ``paths.issues``，不递归溢出；
    - 缺字段时返回空字典，绝不抛异常。
    """
    id_key = _first_present(wbs_rows, ["wbs_id"])
    parent_key = _first_present(wbs_rows, ["parent_wbs_id"])
    name_key = _first_present(wbs_rows, ["wbs_name", "wbs_short_name", "name"])
    if not id_key or not name_key:
        return {}

    by_id: Dict[str, dict] = {}
    for row in wbs_rows:
        wid = row.get(id_key)
        if wid:
            by_id[wid] = row

    paths = WbsPaths()
    # 迭代式向上遍历；深链不依赖Python递归栈，循环只保留节点名和明确缺口。
    for wid in by_id:
        if wid in paths:
            continue
        chain, positions = [], {}
        cursor = wid
        prefix = None
        while cursor in by_id and cursor not in paths and cursor not in positions:
            positions[cursor] = len(chain)
            chain.append(cursor)
            parent = by_id[cursor].get(parent_key) if parent_key else None
            if not parent:
                cursor = None
                break
            cursor = parent
        if cursor in positions:
            cyclic = chain[positions[cursor]:]
            paths.issues.append({"reason": "wbs_cycle", "source_ids": cyclic})
            for node in cyclic:
                paths[node] = str(by_id[node].get(name_key) or node)
            # 循环节点的祖先路径不可解释，不把循环名拼成有效层级。
            for node in chain[:positions[cursor]]:
                paths[node] = str(by_id[node].get(name_key) or node)
            continue
        if cursor in paths:
            prefix = paths[cursor]
        elif cursor:
            paths.issues.append({"reason": "missing_wbs_parent", "source_id": wid, "parent_id": cursor})
        for node in reversed(chain):
            name = str(by_id[node].get(name_key) or node)
            prefix = f"{prefix} / {name}" if prefix else name
            paths[node] = prefix
    return paths
