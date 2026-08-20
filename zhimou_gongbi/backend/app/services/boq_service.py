"""BoqService — 工程量清单 Excel 导入 → 分部分项树（GB 国标划分）

清单 Excel（管理员按项目上传）是"单一事实源"：
- 每行一个清单项：项目编码 / 项目名称 / 项目特征 / 计量单位 / 清单工程量 / 综合单价
- 系统按项目编码位数推断层级（国标编码，每 2 位一级）：
  2位=单项工程 → 4位=单位工程 → 6位=分部工程 → 9位=分项工程 → 12位=检验批
- 据此生成/更新分部分项树（workpoints），节点即清单项
"""
import io
import logging
import re
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationException
from app.models.workpoint import Workpoint, NodeType, WorkpointStatus

logger = logging.getLogger(__name__)

# 国标编码位数 → 节点类型
_LEVEL_MAP = [
    (2, NodeType.single_item),
    (4, NodeType.unit),
    (6, NodeType.division),
    (9, NodeType.subdivision),
]
_INSPECTION_LEVEL = NodeType.inspection_batch


# 列名别名库（模糊匹配，兼容五花八门的清单表头）
_FIELD_ALIASES = {
    "code": ["项目编码", "清单编码", "编码", "编号", "清单项目编码", "原清单号", "item no", "item"],
    "name": ["项目名称", "清单项目名称", "名称", "分项名称", "工程名称", "description"],
    "desc": ["项目特征描述", "项目特征", "特征描述", "特征"],
    "unit": ["计量单位", "工程量单位", "单位", "unit"],
    "qty": ["清单工程量", "清单量", "工程量", "数量", "quantity"],
    "price": ["综合单价", "全费用单价", "单价", "rate"],
    "original_code": ["原清单号", "原item编号", "item no"],
    "level": ["层级", "级次", "工程类型", "节点类型"],
}
_FIELD_ORDER = ["code", "name", "desc", "unit", "qty", "price", "original_code", "level"]
_LEVEL_WORDS = {
    "单项": "single_item", "单位": "unit", "分部": "division",
    "分项": "subdivision", "检验批": "inspection_batch",
}


def _detect_columns(header_row) -> dict:
    """模糊识别列映射：字段名 → 列索引（表头包含别名关键字即命中）"""
    mapping = {}
    for idx, cell in enumerate(header_row):
        if cell is None:
            continue
        h = str(cell).strip().lower().replace(" ", "").replace("（", "(").replace("）", ")")
        for field in _FIELD_ORDER:
            if field in mapping:
                continue
            for alias in sorted(_FIELD_ALIASES[field], key=len, reverse=True):
                if alias.lower() in h:
                    mapping[field] = idx
                    break
    return mapping


def _find_header_row(rows):
    """定位表头行：取别名命中字段最多的一行（前 15 行内）"""
    best_idx, best_map, best_score = None, {}, -1
    for i, row in enumerate(rows[:15]):
        m = _detect_columns(row)
        score = sum(1 for f in ("code", "name", "unit", "qty", "price") if f in m)
        if score > best_score:
            best_idx, best_map, best_score = i, m, score
    return best_idx, best_map


def _cell(row, idx, default=None):
    if idx is None or idx >= len(row) or row[idx] is None:
        return default
    return str(row[idx]).strip()


def _parse_rows_to_items(rows, header_idx, cols) -> List[dict]:
    """按列映射把数据行解析为清单项（自动推断层级）"""
    items: List[dict] = []
    for row in rows[header_idx + 1:]:
        if not row or all(c is None or str(c).strip() == "" for c in row):
            continue
        raw_code = _cell(row, cols.get("original_code")) or _cell(row, cols.get("code"))
        name = _cell(row, cols.get("name"))
        if not raw_code and not name:
            continue
        # 编码：去除分隔符，仅保留数字；无数字则用行序号
        code = re.sub(r"\D", "", raw_code or "")
        if not code:
            code = str(len(items) + 1).zfill(12)
        level_word = _cell(row, cols.get("level")) if "level" in cols else None
        node_type = _infer_node_type(code, level_word)
        items.append({
            "code": code,
            "name": name,
            "description": _cell(row, cols.get("desc")) or None,
            "quantity_unit": _cell(row, cols.get("unit")) or None,
            "quantity_value": _to_float(_cell(row, cols.get("qty"))) if "qty" in cols else None,
            "unit_price": _to_float(_cell(row, cols.get("price"))) if "price" in cols else None,
            "node_type": node_type,
        })
    return items


def _sheet_key(title: str, index: int) -> str:
    """稳定的工作表前缀；避免同一项目中 LOT1/LOT2 的 ITEM 编号冲突。"""
    matched = re.search(r"lot\s*([a-z0-9]+)", title, re.I)
    return f"LOT{matched.group(1).upper()}" if matched else f"SHEET{index + 1}"


def _parse_hierarchical_sheet(rows, header_idx: int, cols: dict, sheet_key: str, sheet_title: str) -> List[dict]:
    """按清单自然层级建树，避免将无 ITEM 号的标题误判为分项。

    Bill、桥名及 ``EXCAVATION AND EARTHWORKS``、``BORED PILES`` 等均为结构标题；
    即使金额列填了 0，也不会成为可填报条目。只有 ITEM 列有编号且存在名称的行才是分项。
    """
    items: List[dict] = []
    used_codes: set[str] = set()
    branch_count = 0
    current_root: Optional[str] = None
    current_bill: Optional[str] = None
    current_unit: Optional[str] = None
    current_section: Optional[str] = None
    current_section_level = 0

    def add_node(code: str, **payload) -> str:
        unique_code = code
        suffix = 2
        while unique_code in used_codes:
            unique_code = f"{code}-{suffix}"
            suffix += 1
        used_codes.add(unique_code)
        items.append({"code": unique_code, **payload})
        return unique_code

    def add_root(name: str) -> str:
        normalized = re.sub(r"\W", "", name).upper() or f"ROOT{len(items) + 1}"
        return add_node(
            f"{sheet_key}-ROOT-{normalized}",
            name=name,
            node_type="single_item",
            hierarchy_level=0,
        )

    # ``MAIN LINE-LOT1`` 位于表头之前，是首个单项工程；项目总标题不导入。
    for row in rows[:header_idx]:
        text = next((str(cell).strip() for cell in row if cell is not None and str(cell).strip()), "")
        if re.search(r"\b(MAIN\s*LINE|INTERCHANGE)\b", text, re.I):
            current_root = add_root(text)
            break
    if current_root is None:
        current_root = add_root(sheet_title)

    # Bill 位于 ITEM 表头之前，必须从工作表首行扫描，不能只扫描表头之后的数据区。
    for row_index, row in enumerate(rows, start=1):
        raw_code = _cell(row, cols.get("original_code")) or _cell(row, cols.get("code"))
        name = _cell(row, cols.get("name"))
        qty = _to_float(_cell(row, cols.get("qty"))) if "qty" in cols else None
        price = _to_float(_cell(row, cols.get("price"))) if "price" in cols else None
        unit = _cell(row, cols.get("unit")) or None
        code_text = (raw_code or "").upper()
        name_text = (name or "").strip()
        upper_name = name_text.upper()

        if not raw_code and not name:
            continue
        if "TOTAL" in code_text or "SUB-TOTAL" in code_text or code_text in {"汇总", "SUMMARY", "ITEM"}:
            continue

        # MAIN LINE / INTERCHANGE 独占首列，是新单项工程；重复页眉不重复创建。
        is_section_root = bool(
            raw_code and not name and "BILL" not in code_text
            and re.search(r"\b(MAIN\s*LINE|INTERCHANGE)\b", raw_code, re.I)
        )
        if is_section_root:
            current_root_item = next((item for item in items if item["code"] == current_root), None)
            if current_root_item and current_root_item.get("name", "").strip().upper() == raw_code.strip().upper():
                continue
            current_root = add_root(raw_code)
            current_bill = None
            current_unit = None
            current_section = None
            current_section_level = 0
            continue

        if "BILL" in code_text:
            branch_count += 1
            current_bill = add_node(
                f"{current_root}-BILL-{branch_count:02d}",
                parent_code=current_root,
                name=raw_code,
                node_type="division",
                hierarchy_level=1,
            )
            current_unit = None
            current_section = current_bill
            current_section_level = 1
            continue

        # ITEM 列为空的描述行都是结构标题，不因数量或金额为 0 而降为分项。
        if not raw_code and name_text:
            if current_bill is None:
                continue
            branch_count += 1
            if "BRIDGE" in upper_name:
                current_unit = add_node(
                    f"{current_bill}-UNIT-{branch_count:03d}",
                    parent_code=current_bill,
                    name=name_text,
                    node_type="unit",
                    hierarchy_level=2,
                )
                current_section = current_unit
                current_section_level = 2
            else:
                parent_code = current_unit or current_bill
                parent_level = 3 if current_unit else 2
                current_section = add_node(
                    f"{parent_code}-DIV-{branch_count:03d}",
                    parent_code=parent_code,
                    name=name_text,
                    node_type="division",
                    hierarchy_level=parent_level,
                )
                current_section_level = parent_level
            continue

        # 唯一可填报节点：ITEM 号和清单名称都存在；数量或单价允许为 0/空。
        if raw_code and name_text and current_section:
            item_no = raw_code.strip() or str(row_index)
            add_node(
                f"{current_section}-ITEM-{item_no}",
                parent_code=current_section,
                name=name_text,
                description=_cell(row, cols.get("desc")) or None,
                quantity_unit=unit,
                quantity_value=qty,
                unit_price=price,
                node_type="subdivision",
                hierarchy_level=current_section_level + 1,
            )
    return items


def _infer_node_type(code: str, level_word: Optional[str] = None) -> str:
    """推断层级：优先「层级」列文本；否则按编码位数（2/4/6/9/12）"""
    if level_word:
        for k, v in _LEVEL_WORDS.items():
            if k in level_word:
                return v
    for limit, nt in _LEVEL_MAP:
        if len(code) <= limit:
            return nt.value
    return _INSPECTION_LEVEL.value


def parse_boq_excel(file_bytes: bytes, filename: str = "") -> dict:
    """解析清单 Excel → {columns, items}；columns 为识别到的列映射，便于前端展示纠错"""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(file_bytes), data_only=True)
    except Exception as e:
        raise ValidationException(f"无法解析 Excel 文件（请使用 .xlsx/.xls 工程量清单）：{e}")

    items: List[dict] = []
    all_columns: dict = {}
    for sheet_index, ws in enumerate(wb.worksheets):
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        header_idx, cols = _find_header_row(rows)
        if header_idx is None or "name" not in cols:
            continue
        all_columns[ws.title] = {f: i for f, i in cols.items()}
        # 该格式明确把「项目编码」留空，原清单号承载叶子项标识，必须按章节建树。
        code_header = _cell(rows[header_idx], cols.get("code")) or ""
        is_item_based_boq = code_header.strip().upper().replace(".", "") in {"ITEM", "ITEM NO"}
        if "original_code" in cols or "原清单号" in code_header or is_item_based_boq or all(_cell(r, cols.get("code")) is None for r in rows[header_idx + 1:header_idx + 8]):
            items.extend(_parse_hierarchical_sheet(rows, header_idx, cols, _sheet_key(ws.title, sheet_index), ws.title))
        else:
            items.extend(_parse_rows_to_items(rows, header_idx, cols))
    if not items:
        raise ValidationException("未识别到清单表头或有效清单数据行（需包含项目名称和工程量/原清单号列）")

    return {
        "columns": all_columns,
        "items": items,
    }


def preview_boq(file_bytes: bytes, filename: str = "") -> dict:
    """清单预览（供前端编辑纠错后提交）"""
    return parse_boq_excel(file_bytes, filename)


def _to_float(v) -> Optional[float]:
    if v is None:
        return None
    try:
        return float(str(v).replace(",", "").strip())
    except (ValueError, TypeError):
        return None


def _node_type_for_code(code: str) -> NodeType:
    """按编码位数推断层级：2=单项 4=单位 6=分部 9=分项 12=检验批"""
    for limit, nt in _LEVEL_MAP:
        if len(code) <= limit:
            return nt
    return _INSPECTION_LEVEL


def _resolve_node_type(item: dict, code: str) -> NodeType:
    """节点类型：优先人工修正的 item.node_type，否则按编码推断"""
    nt = item.get("node_type")
    if nt:
        try:
            return NodeType(nt)
        except (ValueError, KeyError):
            pass
    return _node_type_for_code(code)


async def import_boq_to_tree(project_id: str, file_bytes: bytes = b"", db: AsyncSession = None, filename: str = "", items: Optional[List[dict]] = None) -> dict:
    """导入清单 → 生成/更新分部分项树。

    items 为解析/人工修正后的清单项（含 code/name/node_type/unit_price 等）；
    若未传 items 则从 file_bytes 解析。按编码匹配更新，新节点创建，不删除有数据的旧节点。
    """
    if items is None:
        parsed = parse_boq_excel(file_bytes, filename)
        items = parsed["items"]
    items = [i for i in items if i.get("code") and i.get("name")]
    items.sort(key=lambda i: (i.get("hierarchy_level", 99), len(i["code"])))

    existing = (await db.execute(
        select(Workpoint).where(Workpoint.project_id == project_id)
    )).scalars().all()
    by_code = {w.code: w for w in existing if w.code}

    created, updated = 0, 0
    code_node: Dict[str, Workpoint] = dict(by_code)

    for item in items:
        code = item["code"]
        node = code_node.get(code)
        parent = None
        explicit_parent_code = item.get("parent_code")
        if explicit_parent_code:
            parent = code_node.get(explicit_parent_code)
            if parent is None:
                raise ValidationException(f"清单结构错误：未找到父级 {explicit_parent_code}")
        elif len(code) > 2 and item.get("hierarchy_level", 1) > 0:
            # 父级 = code 的最长真前缀（已存在的节点编码；未命中则按 -2 隐式分组）
            parent_code = None
            for l in range(len(code) - 1, 1, -1):
                pref = code[:l]
                if pref in code_node:
                    parent_code = pref
                    break
            if parent_code is None:
                parent_code = code[:-2]
            parent = code_node.get(parent_code)
            if parent is None:
                # 隐式父级（清单缺该级行时按编码生成分组节点）
                parent = Workpoint(
                    project_id=project_id,
                    name=f"清单分组 {parent_code}",
                    code=parent_code,
                    node_type=_node_type_for_code(parent_code),
                    hierarchy_level=0,  # 占位，建树后统一按深度赋值
                    status=WorkpointStatus.active,
                )
                db.add(parent)
                await db.flush()
                code_node[parent_code] = parent
                created += 1
        if node is None:
            node = Workpoint(
                project_id=project_id,
                name=item["name"],
                code=code,
                parent_id=parent.id if parent else None,
                node_type=_resolve_node_type(item, code),
                hierarchy_level=0,  # 占位，建树后统一按深度赋值
                status=WorkpointStatus.active,
                description=item.get("description"),
                quantity_unit=item.get("quantity_unit"),
                quantity_value=item.get("quantity_value"),
                unit_price=item.get("unit_price"),
            )
            db.add(node)
            code_node[code] = node
            created += 1
        else:
            # 更新既有节点（清单重导）
            node.name = item["name"]
            node.parent_id = parent.id if parent else node.parent_id
            node.node_type = _resolve_node_type(item, code)
            node.description = item.get("description") or node.description
            node.quantity_unit = item.get("quantity_unit") or node.quantity_unit
            if item.get("quantity_value") is not None:
                node.quantity_value = item["quantity_value"]
            if item.get("unit_price") is not None:
                node.unit_price = item["unit_price"]
            updated += 1
        # 叶子清单项不再作为后续父级时延迟 flush；数百行导入由逐行落库
        # 降为仅结构节点取 ID，显著缩短国标清单的快速导入耗时。
        if item.get("node_type") != NodeType.inspection_batch.value:
            await db.flush()

    await db.flush()
    # 按深度统一赋值 hierarchy_level（从根 0 开始 BFS）
    id_node = {str(n.id): n for n in code_node.values()}
    depth: Dict[str, int] = {}
    queue = [nid for nid, n in id_node.items() if not n.parent_id]
    for nid in queue:
        depth[nid] = 0
    while queue:
        nid = queue.pop(0)
        node = id_node.get(nid)
        if node:
            node.hierarchy_level = depth.get(nid, 0)
            for ch in id_node.values():
                if ch.parent_id and str(ch.parent_id) == nid and str(ch.id) not in depth:
                    depth[str(ch.id)] = depth.get(nid, 0) + 1
                    queue.append(str(ch.id))
    await db.flush()

    logger.info("清单导入: 项目=%s 新建=%d 更新=%d", project_id, created, updated)
    return {"created": created, "updated": updated, "total_items": len(items)}


def build_template_excel() -> bytes:
    """生成工程量清单导入模板（含示例，便于管理员参考格式）"""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "工程量清单"
    headers = ["序号", "项目编码", "项目名称", "项目特征", "计量单位", "清单工程量", "综合单价"]
    ws.append(headers)
    sample = [
        [1, "04", "码头工程（单项工程示例）", "", "", "", ""],
        [2, "0401", "沉箱泊位（单位工程示例）", "", "", "", ""],
        [3, "040101", "基槽开挖（分部工程示例）", "", "m³", "", ""],
        [4, "040101001", "基槽开挖", "土质为砂质粘土，开挖深度 ≤5m", "m³", 12000, 46.00],
        [5, "040101002", "基槽换填碎石", "换填厚度 0.5m", "m³", 3500, 128.00],
        [6, "040102", "沉箱预制（分部工程示例）", "", "m³", "", ""],
        [7, "040102001", "C40 混凝土沉箱浇筑", "含模板、钢筋、预埋件", "m³", 6800, 860.00],
        [8, "04", "道路工程（单项工程示例）", "", "", "", ""],
        [9, "0402", "路基工程（单位工程示例）", "", "", "", ""],
        [10, "040201", "路基填筑（分部工程示例）", "", "m³", "", ""],
        [11, "040201001", "路基土方填筑", "压实度 ≥96%", "m³", 56000, 42.00],
    ]
    for row in sample:
        ws.append(row)
    for col, w in zip("ABCDEFG", [8, 14, 28, 32, 10, 14, 12]):
        ws.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
