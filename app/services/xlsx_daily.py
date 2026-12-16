"""Excel 日报导入（RJ 2026-10-09 意见 7：技术员习惯用 Excel 编日报）：上传 → 识别 → 预览核对 → 技术员确认后生成系统日志草稿。

- 按项目现用的“生产日报/Daily Report”模板识别（表头标签找位置，不写死行列）：单位、施工日期、天气、中方/属地人数、进场设备、
  填报人/复核人、当日施工内容简述、现场进度表（施工区域/内容/单位/设计量/桩号位置/当日完成/累计完成/累计占比）、明日施工计划；
- 识别是规则解析，不调用模型、不补数：表格里是“\\”、空白、文字的数量一律记为“未填”（None），不当 0；识别不了的列和行写进 warnings；
- 进度表每一行给出候选 P6 作业（按桩号重叠与关键词打分），只是建议：每行由技术员决定“计入工程量（选定作业与数量）/只记施工内容/不导入”，
  全部决定后才生成日志草稿；草稿照常走日志核对、提交、审核，导入本身不提交、不改进度；
- 只存识别结果与文件指纹（sha256），不保存原始 Excel。
"""
from __future__ import annotations

import hashlib
import io
import math
import re
import zipfile
from decimal import Decimal
from datetime import date, datetime

from ..db import all_, dumps, event, insert, loads, now_iso, one, tx
from . import logs as log_svc
from . import p6, p6ext, xlsx_location as location

MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS, MAX_COLS = 400, 30
SRC = "X"  # 日志里的依据代号：Excel 日报


class XlsxError(ValueError):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


# ----------------------------------------------------------------------------- 读表

def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v)).strip()


_BLANK = {"", "\\", "/", "-", "—", "--", "无", "n/a", "N/A", "/ ", "\\\\"}


def num(v) -> float | None:
    """数量：数字原样；“\\”、“/”、空白、文字一律 None（未填，不当 0）。"""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = _text(v).replace("，", ",")
    if re.fullmatch(r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?", s):
        s = s.replace(",", "")
    if s in _BLANK:
        return None
    return float(s) if re.fullmatch(r"-?\d+(\.\d+)?", s) and math.isfinite(float(s)) else None


def _count(v) -> int | None:
    """人数、台数：取开头的整数（“74台（发电机15台…）”→ 74）；没有数字为 None。"""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return int(v)
    m = re.match(r"\s*(\d+)", _text(v))
    return int(m.group(1)) if m else None


def parse_day(v, filename: str = "") -> str | None:
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    for s in (_text(v), filename or ""):
        m = re.search(r"(20\d{2})\s*[.\-/年]\s*(\d{1,2})\s*[.\-/月]\s*(\d{1,2})", s)
        if m:
            try:
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
            except ValueError:
                continue
    return None


def _load(raw: bytes):
    if not raw:
        raise XlsxError("文件是空的")
    if len(raw) > MAX_BYTES:
        raise XlsxError("文件不超过 10MB", 413)
    if raw[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise XlsxError("这是旧版 .xls 文件，请在 Excel 里“另存为 .xlsx”后再导入")
    if not raw.startswith(b"PK"):
        raise XlsxError("只支持 Excel .xlsx 文件")
    import openpyxl
    try:
        return openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as exc:
        raise XlsxError(f"Excel 文件打不开：{exc.__class__.__name__}") from None


def _grid(ws) -> list[list]:
    rows = []
    for r in ws.iter_rows(min_row=1, max_row=min(ws.max_row or 0, MAX_ROWS), max_col=min(ws.max_column or 0, MAX_COLS)):
        rows.append([c.value for c in r])
    return rows


def _has(cells: list, *keys: str) -> bool:
    return any(any(k in _text(c) for k in keys) for c in cells)


def _is_table_head(cells: list) -> bool:
    return _has(cells, "施工内容", "Construction content") and _has(cells, "当日完成", "Daily completed", "累计完成", "Accumulated")


# 表头标签 → 字段；值取同一行标签右边第一个非空、且不是另一个标签的格子
_LABELS = [
    ("section", ("单位名称", "Section Name")),
    ("date", ("施工日期", "Construction date")),
    ("reporter", ("填报人", "Reporter")),
    ("reviewer", ("复核人", "Reviewer")),
    ("weather", ("天气", "Weather")),
    ("staff_cn", ("中方人员", "Chinese personnel")),
    ("staff_local", ("属地员工", "Nigerian employees", "当地员工")),
    ("equipment", ("进场设备", "Equipment Onsite")),
]


def _label_of(v) -> str | None:
    t = _text(v)
    if not t:
        return None
    for key, words in _LABELS:
        if any(w in t for w in words):
            return key
    return None


_SEC_OVERVIEW = ("当日施工内容", "Overview of construction")
_SEC_PROGRESS = ("现场进度情况", "On site Progress")
_SEC_TOMORROW = ("明日施工计划", "Tomorrow")
_SEC_PHOTO = ("现场形象进度照片", "Progress Photograph")

_COLS = [
    ("no", ("序号", "No")),
    ("area", ("施工区域", "Construction Area")),
    ("content", ("施工内容", "Construction content")),
    ("design", ("设计总工程量", "Total design")),
    ("location", ("桩号", "位置", "Location")),
    ("daily", ("当日完成", "Daily completed")),
    ("pct", ("累计完成占比", "completion percentage", "占比")),
    ("cum", ("累计完成数量", "Accumulated completed quantity", "累计完成")),
    ("unit", ("单位", "unit")),
]


def _colmap(cells: list) -> dict[str, int]:
    out: dict[str, int] = {}
    for i, c in enumerate(cells):
        t = _text(c)
        if not t:
            continue
        for key, words in _COLS:
            if key in out:
                continue
            if key == "no" and not (t.startswith("序号") or t.lower().startswith("no")):
                continue
            if key == "unit" and not (t.startswith("单位") or t.lower().startswith("unit")):
                continue
            if any(w in t for w in words):
                out[key] = i
                break
    return out


def _first(cells: list) -> str:
    for c in cells:
        t = _text(c)
        if t:
            return t
    return ""


def _line_items(rows: list[list]) -> list[dict]:
    """简述/计划的文字行：“LOT1:”“莱基半岛：”这类小标题作为分组带到下面各行；“无”跳过；去掉行首编号。"""
    out, group = [], ""
    for cells in rows:
        t = _first(cells)
        if not t or t in ("无", "/", "\\"):
            continue
        if re.fullmatch(r"[^，。；;、]{1,20}[:：]", t):
            group = t.rstrip(":：").strip()
            continue
        desc = re.sub(r"^\s*\d{1,2}\s*[、.．)）]\s*", "", t).strip()
        if desc:
            out.append({"group": group, "text": desc})
    return out


def _pct_text(v) -> str:
    n = num(v)
    if n is None:
        return _text(v) if _text(v) not in _BLANK else ""
    return f"{round(n * 100 if n <= 1 else n, 1):g}%"


def parse(raw: bytes, filename: str = "") -> dict:
    """识别一份 Excel 日报，返回结构化结果（不入库）。找不到进度表也照样返回已识别的部分，warnings 写明。"""
    wb = _load(raw)
    sheets = wb.worksheets
    ws = next((s for s in sheets if any(_is_table_head(r) for r in _grid(s))), None) or \
        next((s for s in sheets if any(_has(r, "日报", "Daily Report") for r in _grid(s)[:5])), None) or sheets[0]
    grid = _grid(ws)
    head: dict = {}
    warnings: list[str] = []

    # 表头字段
    for cells in grid[:12]:
        for i, c in enumerate(cells):
            key = _label_of(c)
            if not key or key in head:
                continue
            val = None
            for v in cells[i + 1:]:
                if _text(v) == "":
                    continue
                if _label_of(v):
                    break
                val = v
                break
            head[key] = val

    # 分段
    def find(words, start=0):
        for i in range(start, len(grid)):
            if any(w in _first(grid[i]) for w in words):
                return i
        return None

    i_over = find(_SEC_OVERVIEW)
    i_head = next((i for i, r in enumerate(grid) if _is_table_head(r)), None)
    i_prog = find(_SEC_PROGRESS)
    i_tom = find(_SEC_TOMORROW)
    i_photo = find(_SEC_PHOTO)
    ends = [x for x in (i_prog, i_head, i_tom, i_photo, len(grid)) if x is not None]

    overview = []
    if i_over is not None:
        stop = min(x for x in ends if x > i_over)
        overview = _line_items(grid[i_over + 1:stop])
    else:
        warnings.append("没找到“当日施工内容简述”")

    rows = []
    if i_head is not None:
        cols = _colmap(grid[i_head])
        missing = [n for k, n in (("content", "施工内容"), ("daily", "当日完成数量")) if k not in cols]
        if missing:
            warnings.append("进度表缺少列：" + "、".join(missing))
        stop = min([x for x in (i_tom, i_photo, len(grid)) if x is not None and x > i_head])
        prev = {"area": "", "content": "", "unit": ""}
        for r_i in range(i_head + 1, stop):
            cells = grid[r_i]
            cell = lambda k: cells[cols[k]] if k in cols and cols[k] < len(cells) else None  # noqa: E731
            vals = {k: cell(k) for k in ("area", "content", "unit", "design", "location", "daily", "cum", "pct")}
            if not any(_text(v) not in ("",) for v in vals.values()):
                continue
            area, content, unit = _text(vals["area"]), _text(vals["content"]), _text(vals["unit"])
            if not unit and "unit" in cols:
                col = cols["unit"] + 1
                for merged in ws.merged_cells.ranges:
                    if merged.min_col == col == merged.max_col and merged.min_row < r_i + 1 <= merged.max_row:
                        unit = _text(ws.cell(merged.min_row, col).value)
                        break
            unit_missing = not unit
            # 合并单元格的续行：施工区域、内容（以及单位）沿用上一行
            area = area or prev["area"]
            if not content:
                content = prev["content"]
                unit = unit or prev["unit"]
            elif not unit and content == prev["content"]:  # 同一内容分几行写、后面几行没填单位（四航局模板“软基清淤”）
                unit = prev["unit"]
            prev = {"area": area, "content": content, "unit": unit}
            daily, cum = num(vals["daily"]), num(vals["cum"])
            item = {"i": len(rows), "excel_row": r_i + 1, "area": area, "content": content, "unit": unit,
                    "design": num(vals["design"]), "location": _text(vals["location"]), "daily": daily, "raw_daily": _text(vals["daily"]), "cum": cum,
                    "pct_text": _pct_text(vals["pct"])}
            if unit_missing and unit:
                item["unit_inherited"] = True
            if daily is None and _text(vals["daily"]) not in _BLANK:
                warnings.append(f"第 {r_i + 1} 行当日完成数量“{_text(vals['daily'])}”不是数字，按未填处理")
            if not content:
                warnings.append(f"第 {r_i + 1} 行没有施工内容，已跳过")
                continue
            rows.append(item)
        for n, r in enumerate(rows):
            r["i"] = n
    else:
        warnings.append("没找到现场进度表（需有“施工内容”和“当日完成数量”列）")

    tomorrow = []
    if i_tom is not None:
        stop = min([x for x in (i_photo, len(grid)) if x is not None and x > i_tom])
        tomorrow = _line_items(grid[i_tom + 1:stop])

    if not rows and not overview and not tomorrow:  # 如同包里的设备监控表等其他报表：不是生产日报，直接说明，不给空预览
        raise XlsxError("没识别出生产日报的内容（施工内容简述、现场进度表、明日计划都没有），请确认上传的是“生产日报/Daily Report”")
    day = parse_day(head.get("date"), filename)
    if not day:
        warnings.append("施工日期没识别出来，请在下面选择")
    equipment = _text(head.get("equipment"))
    return {
        "sheet": ws.title, "date": day, "section": _text(head.get("section")), "weather": _text(head.get("weather")),
        "reporter": _text(head.get("reporter")), "reviewer": _text(head.get("reviewer")),
        "staff_cn": _count(head.get("staff_cn")), "staff_local": _count(head.get("staff_local")),
        "equipment": equipment, "equipment_count": _count(head.get("equipment")), "machines": machines_of(equipment),
        "overview": overview, "rows": rows, "tomorrow": tomorrow, "warnings": warnings,
    }


def machines_of(text: str) -> list[dict]:
    """“74台（发电机15台、加油车1台…）”里括号内的分项 → [{name, count}]；没有分项为空。"""
    inner = re.search(r"[（(](.*)[)）]?", text or "")
    if not inner:
        return []
    out = []
    for name, n in re.findall(r"([一-龥A-Za-z][一-龥A-Za-z0-9\-]{0,11}?)\s*(\d+)\s*(?:台|辆|套|部)", inner.group(1)):
        out.append({"name": name, "count": int(n)})
    return out


# ----------------------------------------------------------------------------- 候选 P6 作业（只是建议）

_CH = re.compile(r"(?:CH|K)\s*(\d+)\s*\+\s*(\d+(?:\.\d+)?)", re.I)
# 中文工序词 → P6 作业名里常见的英文词（P6 作业为英文名时用）
_KW = {
    "清表": ["clearance", "topsoil", "clearing"], "清荒": ["clearance", "clearing"], "清淤": ["mud", "removal", "dredg"],
    "换填": ["replacement", "replace"], "填砂": ["sand", "fill"], "填方": ["fill", "embankment"], "路基": ["subgrade", "embankment", "fill"],
    "涵洞": ["culvert"], "圆管涵": ["pipe", "culvert"], "箱涵": ["box", "culvert"], "桩基": ["pile"], "钻孔": ["bored", "pile", "drill"],
    "钢筋笼": ["cage", "pile", "reinforcement"], "灌注": ["pile", "concret"], "承台": ["cap", "pile cap"], "墩": ["pier"], "盖梁": ["cap", "pier cap"],
    "系梁": ["tie beam"], "梁场": ["girder", "precast"], "预制": ["precast"], "台座": ["precast", "girder"], "拌合站": ["batching"],
    "搅拌站": ["batching"], "营地": ["camp"], "围墙": ["fenc", "wall"], "排水": ["drain"], "水沟": ["drain"], "边沟": ["side drain"],
    "碎石": ["crushed stone", "gravel"], "水稳": ["cement-stabilized", "stabilized"], "沥青": ["asphalt"], "路面": ["pavement"],
    "土工布": ["geotextile"], "砂袋": ["sand bag", "sandbag"], "强夯": ["compaction"], "冲击碾压": ["impact compaction"], "碾压": ["compaction"],
    "栈桥": ["trestle"], "平台": ["platform"], "护栏": ["barrier"], "路缘石": ["kerb"], "沼泽": ["swamp"], "便道": ["access road", "haul road"],
}
_STOP = {"and", "the", "of", "in", "on", "for", "with", "side", "hand", "left", "right", "left-hand", "right-hand", "construction", "works", "work"}


def _ranges(text: str) -> list[tuple[float, float]]:
    pts = [int(a) * 1000 + float(b) for a, b in _CH.findall(text or "")]
    if not pts:
        return []
    if len(pts) == 1:
        return [(pts[0], pts[0])]
    return [(min(a, b), max(a, b)) for a, b in zip(pts[0::2], pts[1::2])] + ([(pts[-1], pts[-1])] if len(pts) % 2 else [])


def _overlap(a: list, b: list) -> bool:
    return any(x0 <= y1 + 1 and y0 <= x1 + 1 for x0, x1 in a for y0, y1 in b)


def _score(row: dict, act: dict) -> int:
    name = (act.get("name") or "").lower()
    text = f"{row['area']} {row['content']}"
    s = 0
    words = {w for w in re.findall(r"[a-z][a-z\-]{2,}", text.lower()) if w not in _STOP}
    s += 2 * sum(1 for w in words if w in name)
    for cn, ens in _KW.items():
        if cn in text and any(e in name for e in ens):
            s += 3
    s += min(5, sum(1 for ch in set(re.sub(r"[^一-龥]", "", f"{text} {row['location']}")) if ch in name))  # 中文作业名
    s += 2 * sum(1 for t in re.findall(r"\d+#[一-龥]", f"{text} {row['location']}") if re.search(r"(?<!\d)" + re.escape(t), name))  # 3#墩 这类部位
    rr, ar = _ranges(f"{row['location']} {row['content']}"), _ranges(act.get("name") or "")
    if rr and ar:
        s += 5 if _overlap(rr, ar) else -2
    if act.get("code") and re.search(r"(?<![a-z0-9])" + re.escape(act["code"].lower()) + r"(?![a-z0-9])", text.lower()):
        s += 10
    return s


def _rank(acts: list[dict], row: dict, limit: int = 3, *, minimum: int = 3) -> list[dict]:
    scored = sorted(((_score(row, a), a) for a in acts), key=lambda x: (-x[0], x[1]["code"]))
    return [{"code": a["code"], "name": a["name"], "score": sc} for sc, a in scored[:limit] if sc >= minimum]


def candidates(acts: list[dict], row: dict, limit: int = 3) -> list[dict]:
    """对外与预览共享相同的部位、工序、单位及同分保护。"""
    item = {"daily": None, "excel_row": 0, **row}
    _match_rows({"rows": [item], "warnings": []}, acts)
    return item["candidates"][:limit]


def _acts(conn, user: dict) -> list[dict]:
    pid = user["project_id"]
    acts = [a for a in p6.current_activities(conn, pid)
            if not a.get("is_milestone") and p6.in_scope(a, user.get("wbs_scope", ""))]
    ext = p6ext.ext_map(conn, acts[0]["import_id"]) if acts else {}
    for act in acts:
        act["unit"] = p6ext.quantity_of(ext.get(act["code"], {}))[1]
    return acts


def _match_rows(parsed: dict, acts: list[dict]) -> None:
    """先校验部位再排序。候选只代表能整行归属的作业，分段另行校验。"""
    acts_by_code = {a["code"]: a for a in acts}
    for r in parsed["rows"]:
        ranked, reason = [], ""
        for item in _rank(acts, r, len(acts), minimum=2):
            act = acts_by_code[item["code"]]
            error = location.check(r, act)
            if not error:
                words = _score({**r, "area": "", "location": "", "content": _CH.sub("", r["content"])},
                               {**act, "name": _CH.sub("", act["name"])})
                if words < 2:
                    error = "只有部位线索，工序不明"
            if error:
                reason = reason or error
            else:
                ranked.append(item)
        if r.get("unit_inherited"):
            reason, ranked = "原行未写单位，仅展示上行单位供核实", []
        if ranked:
            reason = ""
            if len(ranked) > 1 and ranked[0]["score"] == ranked[1]["score"]:
                reason = "多个作业同分，须补充分段依据"
                ranked = []
        else:
            reason = reason or "无可核实的匹配作业"
        r["allowed_codes"] = [a["code"] for a in ranked]
        r["candidates"], r["review_reason"] = ranked[:3], reason
        if reason and r["daily"] is not None:
            parsed["warnings"].append(f"第 {r['excel_row']} 行{reason}。请留作文字或按凭据分段核量。")


def _key(parsed):
    # Excel 另存会改变 zip 时间。按同一日期的原表行识别重传，不采信客户端的行号或候选快照。
    rows = [[r.get(k) for k in ("area", "content", "unit", "unit_inherited", "location", "daily", "raw_daily", "cum", "design")]
            for r in parsed["rows"]]
    return hashlib.sha256(dumps([parsed.get("date"), rows]).encode()).hexdigest()


def preview(conn, user: dict, raw: bytes, filename: str) -> dict:
    parsed = parse(raw, filename)
    parsed["source_key"] = _key(parsed)
    sha = hashlib.sha256(raw).hexdigest()
    with tx(conn):
        parsed["p6_import_id"] = (p6.current_import(conn, user["project_id"]) or {}).get("id")
        iid = insert(conn, "xlsx_imports", {"project_id": user["project_id"], "user_id": user["id"],
                     "filename": (filename or "")[:120], "sha256": sha, "parsed_json": dumps(parsed), "created_at": now_iso()})
    return view(conn, user, iid)


def _mine(conn, user: dict, iid: int) -> dict:
    row = one(conn, "SELECT * FROM xlsx_imports WHERE id=? AND user_id=? AND project_id=?", (iid, user["id"], user["project_id"]))
    if not log_svc.log_units.same(row,user):
        raise XlsxError("导入记录不存在", 404)
    return row


def view(conn, user: dict, iid: int) -> dict:
    row = _mine(conn, user, iid)
    parsed = loads(row["parsed_json"], {})
    same = one(conn, """SELECT id,log_id,confirmed_at FROM xlsx_imports WHERE project_id=? AND user_id=?
                       AND sha256=? AND id<>? AND unit_company=? AND unit_role=? AND confirmed_at IS NOT NULL ORDER BY id DESC LIMIT 1""",
               (user["project_id"], user["id"], row["sha256"], iid, *log_svc.log_units.identity(user)))
    acts = _acts(conn, user)
    current = parsed.get("p6_import_id") == (p6.current_import(conn, user["project_id"]) or {}).get("id")
    if not current:
        parsed["warnings"].append("进度计划已更新。要计入工程量，请重新上传日报核对作业。")
        acts = []
    _match_rows(parsed, acts)
    day = parsed.get("date")
    lg = log_svc.get_log(conn, row["log_id"]) if row["log_id"] else None
    if not lg and day:
        lg = one(conn, """SELECT id,status,log_date,version FROM logs WHERE project_id=? AND author_id=?
                         AND log_date=? AND mode='ai' AND period='day' AND unit_owner=? AND unit_role=?""", (user["project_id"], user["id"], day, *log_svc.log_units.identity(user)))
    editable = bool(lg and row["confirmed_at"] and current and parsed.get("source_key")
                    and not parsed.get("superseded_by") and lg["status"] in ("draft", "returned"))
    choices = [{k: v for k, v in d.items() if k not in ("progress", "works")} for d in loads(row["decisions_json"], [])]
    return {"import_id": iid, "filename": row["filename"], "parsed": parsed, "confirmed_at": row["confirmed_at"],
            "log_id": row["log_id"], "log_date": lg["log_date"] if lg else day,
            "can_revise": editable, "revision": lg["version"] if editable else None,
            "keep": parsed.get("keep", {}), "decisions": choices,
            "imported_before": {"log_id": same["log_id"], "at": same["confirmed_at"]} if same else None,
            "activities": [{k: a[k] for k in ("code", "name", "unit")} for a in acts],
            "day_log": {"id": lg["id"], "status": lg["status"]} if lg else None}


def _works_from(parsed: dict) -> list[dict]:
    return [{"part": x["group"], "process": "", "desc": x["text"], "activity_code": "", "sources": [SRC]} for x in parsed.get("overview", [])]


def _qty(v, line):
    try:
        if isinstance(v, bool):
            raise ValueError
        q = float(v)
    except (TypeError, ValueError, OverflowError):
        raise XlsxError(f"{line}数量不是数字") from None
    if not math.isfinite(q) or q < 0:
        raise XlsxError(f"{line}数量须为非负有限数字")
    return q


def _string(value, size, line):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > size:
        raise XlsxError(f"{line}请填明部位和核量凭据（各限 120、300 字）")
    return value.strip()


def _decide(r, choice, acts, iid):
    action = choice["action"]
    line = f"第 {r['excel_row']} 行"
    d = {"i": r["i"], "action": action, "progress": [], "works": []}
    if choice.get("reason"):
        d["reason"] = _string(choice["reason"], 300, line)
    label = (r["area"] + " " + r["content"]).strip()
    where = f"（{r['location']}）" if r["location"] else ""
    original = r["daily"]
    unit = r["unit"]

    def work(desc, code=""):
        d["works"].append({"part": r["area"], "process": r["content"], "desc": desc, "activity_code": code, "sources": [SRC]})

    if action == "skip":
        return d
    if action == "text":
        suffix = "" if original is None else f"，当日完成 {original:g}{unit}"
        work(f"{label}{where}{suffix}")
        return d
    if original is None or original < 0:
        raise XlsxError(f"{line}没有当日完成数量或为负，不能计入工程量（可改为只记施工内容）")
    if r.get("unit_inherited"):
        raise XlsxError(f"{line}原行未写明单位，不能据上行推断，请核对原表")
    split = action == "split"
    parts = choice.get("segments") if split else [choice]
    if not isinstance(parts, list) or not 1 <= len(parts) <= 100 or not all(isinstance(s, dict) for s in parts):
        raise XlsxError(f"{line}请按凭据填写 1 到 100 段")
    total, segments = Decimal(0), []
    for n, part in enumerate(parts, 1):
        code = str(part.get("activity_code") or "").strip()
        if not code:
            raise XlsxError(f"{line}请选择 P6 作业")
        if code not in acts:
            raise XlsxError(f"{line}请选择负责范围内的非里程碑作业")
        qty = _qty(part.get("qty", None if split else original), line)
        target = acts[code]
        if split:
            if not qty:
                raise XlsxError(f"{line}分段须为正量，明示零请按整行办理")
            loc = _string(part.get("location"), 120, line)
            proof = _string(part.get("evidence"), 300, line)
            if proof.lower() in _BLANK | {"无依据", "待核", "待补", "无凭据"}:
                raise XlsxError(f"{line}缺少核量凭据，未核部分请保留待核")
            if any(location.overlap(s["location"], loc) for s in segments):
                raise XlsxError(f"{line}分段部位重复或重叠")
            total += Decimal(str(qty))
            if total > Decimal(str(original)):
                raise XlsxError(f"{line}分段合计超过原表当日量 {original:g}{unit}")
            segment = {"activity_code": code, "location": loc, "qty": qty, "unit": part.get("unit"), "evidence": proof}
            error = location.check(r, target, segment)
            if error:
                raise XlsxError(line + error)
            segments.append(segment)
            note = f"Excel #{iid} 第{r['excel_row']}行／段{n} {loc} · {proof}"
            work(f"{label}（{loc}），当日完成 {qty:g}{unit}", code)
        else:
            if code not in r["allowed_codes"] or "unit" in part and part["unit"] != unit:
                raise XlsxError(line + (r["review_reason"] or "部位、工序或单位不符，请核对原行"))
            if qty > original:
                raise XlsxError(f"{line}计入量不能超过原表当日量 {original:g}{unit}")
            if qty != original and not d.get("reason"):
                raise XlsxError(f"{line}请填写与原表数量不一致的依据")
            d.update(activity_code=code, qty=qty)
            note = f"Excel：{label}{where}" + (f"，累计 {r['cum']:g}{unit}" if r["cum"] is not None else "") + (f"，累计占比 {r['pct_text']}" if r["pct_text"] else "")
            work(f"{label}{where}，当日完成 {qty:g}{unit}", code)
        d["progress"].append({"activity_code": code, "qty": qty, "unit": unit, "pct": None, "note": note[:200], "sources": [SRC]})
    if split:
        d.update(segments=segments, pending=float(Decimal(str(original)) - total))
    return d


def _previous(conn, user, record, parsed, choices, day):
    """同表重传只允许原选择幂等覆盖，分段调整走带版本的修订。"""
    previous = None
    for item in all_(conn, """SELECT x.*,l.log_date FROM xlsx_imports x JOIN logs l ON l.id=x.log_id
                     WHERE x.project_id=? AND x.confirmed_at IS NOT NULL AND l.project_id=x.project_id
                     AND (x.sha256=? OR json_extract(x.parsed_json,'$.source_key')=?)""",
                     (user["project_id"], record["sha256"], parsed["source_key"])):
        old = loads(item["parsed_json"], {})
        if old.get("superseded_by"):
            continue
        if not log_svc.log_units.same(item,user) or item["user_id"] != user["id"] or item["log_date"] != day:
            raise XlsxError("同一日报已在其他记录中确认，请核对原日志，不能重复计量", 409)
        if not old.get("source_key") or old.get("p6_import_id") != parsed.get("p6_import_id"):
            raise XlsxError("这份日报已有历史记录，不能覆盖旧版，请核对原日志", 409)
        for d in loads(item["decisions_json"], []):
            new = choices[d["i"]]
            if (d["action"] != new["action"] or
                d.get("reason", "") != (new.get("reason") or "") or
                d["action"] == "p6" and (d["activity_code"] != new.get("activity_code") or
                    d["qty"] != new.get("qty", parsed["rows"][d["i"]]["daily"])) or
                d["action"] == "split" and d["segments"] != new.get("segments")):
                raise XlsxError("请从原日志修订该行，不能重传后改挂或移除原有量", 409)
        previous = item
    return previous


def _replace_rows(base, previous, selected):
    """仅取出原批次的确切明细，保留同一作业的其他来源和手填完成率。"""
    if not previous:
        return
    for d in loads(previous["decisions_json"], []):
        incoming = list(selected[d["i"]]["progress"])
        for src in d["progress"]:
            keys = ("activity_code", "unit", "qty", "sources", "note")
            old = next((p for p in base["progress"] if all(p.get(k) == src[k] for k in keys)), None)
            if old is None:
                raise XlsxError("日报数量或来源已经修改，请先核对原日志，未覆盖任何行", 409)
            if old.get("pct") is not None:
                same = next((p for p in incoming if all(p[k] == old.get(k) for k in keys)), None)
                if not same:
                    raise XlsxError("已填写累计完成率，请在原日志核对工程量和完成率", 409)
                same["pct"] = old["pct"]
                incoming.remove(same)
            base["progress"].remove(old)
        for src in d["works"]:
            old = next((w for w in base["works"] if all(w.get(k) == v for k, v in src.items())), None)
            if old:
                base["works"].remove(old)


def _check_segments(conn, log, parsed, selected, previous):
    # 同日同作业的多行、多批次也要对照；不同工序可在同一地点施工。
    seen = {}

    def add(source, entries, existing=False):
        for d in entries:
            r = source["rows"][d["i"]]
            for n, p in enumerate(d.get("progress", [])):
                if p["qty"] == 0:
                    continue
                split = d["action"] == "split"
                loc = d["segments"][n]["location"] if split else (r["location"] + " " + r["content"])
                prior = seen.setdefault(p["activity_code"], [])
                for other, was_split in prior:
                    if not existing and (split or was_split or _ranges(loc)) and location.overlap(loc, other):
                        raise XlsxError(f"第 {r['excel_row']} 行与本日同一作业已登记部位重复或重叠")
                prior.append((loc, split))

    for item in all_(conn, """SELECT id,parsed_json,decisions_json FROM xlsx_imports
                           WHERE project_id=? AND log_id=? AND confirmed_at IS NOT NULL""",
                     (log["project_id"], log["id"])):
        src = loads(item["parsed_json"], {})
        if not src.get("superseded_by") and (not previous or item["id"] != previous["id"]):
            add(src, loads(item["decisions_json"], []), True)
    add(parsed, selected.values())


def _merge(base, parsed, selected, keep, row, revise):
    progress = [p for d in selected.values() for p in d["progress"]]
    works = _works_from(parsed) if keep["overview"] and not revise else []
    works.extend(w for d in selected.values() for w in d["works"])
    base["progress"].extend(progress)
    base["works"].extend(works)
    if revise:
        return progress, works
    if keep["staff"]:
        labor = [{"trade": t, "count": parsed.get(k), "sources": [SRC]} for k, t in
                 (("staff_cn", "中方人员"), ("staff_local", "属地员工")) if parsed.get(k) is not None]
        if labor:
            base["labor"] = labor
    if keep["machinery"]:
        machinery = [{"name": m["name"], "count": m["count"], "status": "正常", "sources": [SRC]} for m in parsed.get("machines", [])]
        if not machinery and parsed.get("equipment_count") is not None:
            machinery = [{"name": "进场设备（合计）", "count": parsed["equipment_count"], "status": "正常", "sources": [SRC]}]
        if machinery:
            base["machinery"] = machinery
    if keep["tomorrow"]:
        for x in parsed.get("tomorrow", []):
            item = {"desc": (f"{x['group']}：" if x["group"] else "") + x["text"], "activity_code": "", "sources": [SRC]}
            if item not in base["tomorrow"]:
                base["tomorrow"].append(item)
    src_note = f"已从 Excel 日报导入（{row['filename'] or '未命名'}，填报人 {parsed.get('reporter') or '未填'}）"
    if parsed.get("equipment") and keep["machinery"]:
        src_note += f"；进场设备原文：{parsed['equipment']}"
    if src_note not in (base.get("notes") or "").splitlines():
        base["notes"] = (base.get("notes") + "\n" if base.get("notes") else "") + src_note
    return progress, works


def confirm(conn, user, iid, log_date, decisions, keep=None, revision=None):
    try:
        day = date.fromisoformat(log_date or "").isoformat()
    except ValueError:
        raise XlsxError("请选择施工日期") from None
    if day > date.today().isoformat():
        raise XlsxError("施工日期不能晚于今天")
    with tx(conn):
        row = _mine(conn, user, iid)
        parsed = loads(row["parsed_json"], {})
        revise = bool(row["confirmed_at"])
        if not parsed.get("source_key") or parsed.get("superseded_by"):
            raise XlsxError("此为旧版导入记录，请核对当前日志", 409)
        if revise:
            current = log_svc.get_log(conn, row["log_id"])
            if not log_svc.log_units.same(current,user) or revision != current["version"] or current["log_date"] != day:
                raise XlsxError("该日报已生成过日志，请从最新原单修订", 409)
        elif revision is not None:
            raise XlsxError("导入状态已变，请刷新核对", 409)
        choices = {}
        for d in decisions:
            i = d.get("i")
            if type(i) is not int or i < 0 or i >= len(parsed["rows"]) or i in choices:
                raise XlsxError("日报行号重复或不存在，请重新核对")
            if d.get("action") in ("p6", "split", "skip", "text"):
                choices[i] = d
        left = len(parsed["rows"]) - len(choices)
        if left:
            raise XlsxError(f"还有 {left} 行没决定（计入工程量 / 分段核量 / 只记施工内容 / 不导入）")
        previous = row if revise else _previous(conn, user, row, parsed, choices, day)
        plan_id = (p6.current_import(conn, user["project_id"]) or {}).get("id")
        moving = any(d["action"] in ("p6", "split") for d in choices.values())
        if (revise or moving) and parsed.get("p6_import_id") != plan_id:
            raise XlsxError("进度计划已更新，请重新上传日报核对作业", 409)
        owner = one(conn, "SELECT wbs_scope FROM users WHERE id=? AND project_id=?", (user["id"], user["project_id"]))
        if not owner:
            raise XlsxError("当前项目成员身份已变", 403)
        acts = _acts(conn, {**user, **owner})
        temp = {"rows": [dict(r) for r in parsed["rows"]], "warnings": []}
        _match_rows(temp, acts)
        codes = {a["code"]: a for a in acts}
        selected = {r["i"]: _decide(r, choices[r["i"]], codes, iid) for r in temp["rows"]}
        lg = log_svc.ensure_log(conn, user, day, "ai", "day")
        log_svc._editable(lg, user)
        basis = one(conn, "SELECT import_id FROM log_plan_basis WHERE log_id=?", (lg["id"],))
        if one(conn, """SELECT 1 FROM xlsx_imports WHERE log_id=? AND confirmed_at IS NOT NULL
                               AND json_extract(parsed_json,'$.source_key') IS NULL""", (lg["id"],)):
            raise XlsxError("日志含旧版 Excel 明细，不能自动合并，请核对原单", 409)
        if moving and basis and plan_id != basis["import_id"]:
            raise XlsxError("原日志属于旧版计划，请先核对", 409)
        _check_segments(conn, lg, parsed, selected, previous)
        content = loads(lg["content_json"], {}) or {}
        base = {k: content.get(k, v) for k, v in log_svc.log_agent.empty_content().items()}
        _replace_rows(base, previous, selected)
        if previous:
            old = loads(previous["parsed_json"], {})
            keep = old["keep"]
            if not revise:
                old["superseded_by"] = iid
                conn.execute("UPDATE xlsx_imports SET parsed_json=? WHERE id=?", (dumps(old), previous["id"]))
        else:
            keep = {"overview": True, "tomorrow": True, "staff": True, "machinery": True, **(keep or {})}
        progress, works = _merge(base, parsed, selected, keep, row, bool(previous))
        parsed.update(keep=keep, confirmed_version=lg["version"] + 1)
        conn.execute("UPDATE xlsx_imports SET confirmed_at=?,log_id=?,decisions_json=?,parsed_json=? WHERE id=?",
                     (now_iso(), lg["id"], dumps(list(selected.values())), dumps(parsed), iid))
        conn.execute("""UPDATE logs SET content_json=?,weather=CASE WHEN weather='' THEN ? ELSE weather END,
                     version=version+1 WHERE id=?""", (dumps(base), parsed.get("weather") or "", lg["id"]))
        event(conn, "xlsx.revise" if previous else "xlsx.confirm", project_id=user["project_id"], user_id=user["id"],
              ref_id=iid, data={"log_id": lg["id"], "version": lg["version"] + 1, "plan": plan_id,
                                "previous": previous["id"] if previous else None, "decisions": list(selected.values())})
    lg = log_svc.get_log(conn, lg["id"])
    log_svc.recheck(conn, lg, user)
    return {"log_id": lg["id"], "log_date": day, "progress": len(progress), "works": len(works)}
