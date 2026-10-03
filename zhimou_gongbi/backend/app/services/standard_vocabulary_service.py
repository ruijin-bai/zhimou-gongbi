"""标准工程量清单词表（CWICR 对齐）

## 这个模块解决什么

现场填报与 AI 识别产出的都是**自由文本**：「清表」「清除表土」「Clear 400mm topsoil」
是同一种工序，但在数据里是三串字。没有标准词表，就做不了"同一工序跨月对比"，
也没法把施工记录挂到造价口径上。

## 与 CWICR 的关系（诚实说明）

CWICR（Construction Work Items, Costs & Resources）是国际开放的工程量清单基准库。
本模块**采用其字段结构**（code / description / unit / division / source），
并提供官方数据导入器 `tools/import_cwicr.py`。

⚠️ **本模块不内置任何 CWICR 编码**：编码必须来自官方数据集，凭空编造一组
"看起来像"的编码，会把造价口径引向错误结论，比没有词表更危险。
在官方数据导入之前，匹配以**本项目合同清单（BOQ）**为基准 ——
那是本项目真实、权威、可追溯的词表来源。

## 三种匹配来源（按可信度）

1. `cwicr`：官方导入的标准条目（有标准编码，可跨项目/跨国对比）；
2. `boq`  ：本项目合同清单里的分项名（有合同工程量与单价，可直接挂造价）；
3. `builtin`：内置单位归一规则（仅用于"单位写法统一"，不冒充标准工序）。
"""
import json
import logging
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_CJK = re.compile(r"[\u4e00-\u9fff]")

# 官方 CWICR 数据导入后的存放位置（由 tools/import_cwicr.py 生成）
DATA_DIR = Path(__file__).resolve().parents[1] / "data"
CWICR_FILE = DATA_DIR / "cwicr_items.json"

SOURCE_CWICR = "cwicr"
SOURCE_BOQ = "boq"
SOURCE_BUILTIN = "builtin"

# ---------------------------------------------------------------- 单位归一

# 单位写法归一：现场/模型输出五花八门，不归一就没法做累计
_UNIT_ALIASES: Dict[str, Tuple[str, ...]] = {
    "m³": ("m3", "M3", "m^3", "立方米", "方", "立方", "cu.m", "cum"),
    "m²": ("m2", "M2", "m^2", "平方米", "平米", "sq.m", "sqm"),
    "m": ("M", "米", "延米", "延米(m)", "lm", "meter", "metre"),
    "km": ("KM", "千米", "公里"),
    "t": ("T", "吨", "ton", "tonne", "MT"),
    "kg": ("KG", "千克", "公斤"),
    "根": ("根数", "条", "根(pcs)"),
    "片": ("片数", "榀", "块"),
    "个": ("只", "件", "pcs", "pc", "nos", "no."),
    "套": ("组", "台套"),
    "台": ("台班", "台数"),
    "m³/m": ("m3/m",),
    "人天": ("工日", "人·天", "人日"),
    "台班": ("台·班",),
    "延米": ("延米",),
    "项": ("项(总价)", "总价", "ls", "sum"),
    "处": ("处数",),
    "m²/处": ("m2/处",),
}

# 反查表：别名（小写、去空白）→ 规范写法
_UNIT_LOOKUP: Dict[str, str] = {}
for _canonical, _aliases in _UNIT_ALIASES.items():
    _UNIT_LOOKUP[_canonical.strip().lower()] = _canonical
    for _alias in _aliases:
        _UNIT_LOOKUP[_alias.strip().lower()] = _canonical


def normalize_unit(text: Optional[str]) -> Optional[str]:
    """把单位写法归一为规范形式；认不出就原样返回（**不猜**）。

    认不出时保留原文而不是硬套一个单位：单位错了会让工程量累计出现数量级错误，
    比"看起来不规范"严重得多。
    """
    if text is None:
        return None
    raw = str(text).strip()
    if not raw:
        return None
    return _UNIT_LOOKUP.get(raw.lower(), raw)


def known_units() -> List[str]:
    """内置规范单位清单（不含项目自定义单位）"""
    return sorted(_UNIT_ALIASES.keys())


# ---------------------------------------------------------------- 词条

@dataclass
class StandardItem:
    """标准清单条目（字段对齐 CWICR）"""
    code: Optional[str]           # 标准编码（CWICR 导入的条目才有）
    description: str              # 标准描述（英文原文或合同清单原文）
    description_zh: Optional[str]  # 中文说明（CWICR 条目可有；没有就留空，不臆造）
    unit: Optional[str]           # 规范单位
    division: Optional[str]       # 所属分部/章节
    source: str                   # cwicr / boq / builtin
    extra: Optional[Dict[str, Any]] = None  # 其他元数据（单价、工程量等）

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _normalize_for_match(text: Optional[str]) -> str:
    """匹配用归一化：小写、去标点空白、中文数字统一、去无意义后缀。

    ⚠️ 只用于**匹配**，不改写原文 —— 原文是证据，不能被"顺手美化"。
    """
    if not text:
        return ""
    value = str(text).strip().lower()
    value = re.sub(r"[\s，,。.、；;：:!！?？·\-—~～\"'“”‘’()（）\[\]【】<>《》/\\|]+", "", value)
    return value


def _tokens(text: str) -> set:
    """粗分词：连续字母/数字成串，中文按双字滑窗（不引入分词依赖）"""
    value = _normalize_for_match(text)
    if not value:
        return set()
    tokens = set(re.findall(r"[a-z]+|\d+", value))
    for seg in re.findall(r"[\u4e00-\u9fff]+", value):
        if len(seg) <= 2:
            tokens.add(seg)
        else:
            tokens.update(seg[i:i + 2] for i in range(len(seg) - 1))
    return tokens


def similarity(query: str, candidate: str) -> float:
    """相似度 0–1：完全相同 > 双向包含 > 词元重合 > 短查询字符覆盖。

    用最朴素的可解释算法，不上向量检索 —— 词表匹配结果要能被现场质疑和复核，
    "黑盒相似度 0.83" 无法解释对错。

    ⚠️ 短查询规则（2–6 个汉字）是为现场简称加的：
    技术员写「清除表土」，合同清单写「清除路基范围内 400mm 厚表土」；
    词元（双字滑窗）重合率只有 0.3 左右，会匹配不上 —— 而这恰恰是最常见的用法。
    故对短查询补一条**汉字覆盖率**判定（查询里 ≥50% 的字出现在候选中即给分，
    上限 0.75，低于"完全相同"）。

    这条规则的代价是**召回偏松**：它可能给出几个相关候选。这是可接受的 ——
    本服务只产出**待人确认的候选**，不自动写入任何字段。
    """
    q, c = _normalize_for_match(query), _normalize_for_match(candidate)
    if not q or not c:
        return 0.0
    if q == c:
        return 1.0

    score = 0.0
    # 双向包含：短边被长边包含时按长度比例给分（短词被长句包含不应等于完全一致）
    if q in c or c in q:
        shorter, longer = (q, c) if len(q) <= len(c) else (c, q)
        score = 0.75 + 0.25 * (len(shorter) / len(longer))

    # 词元重合（Dice）
    qt, ct = _tokens(query), _tokens(candidate)
    if qt and ct:
        score = max(score, 2 * len(qt & ct) / (len(qt) + len(ct)))

    # 短查询字符覆盖（现场简称：清表 / 桩基 / 涵洞）
    q_cjk = set(_CJK.findall(q))
    c_cjk = set(_CJK.findall(c))
    if 2 <= len(q_cjk) <= 6 and c_cjk:
        coverage = len(q_cjk & c_cjk) / len(q_cjk)
        if coverage >= 0.5:
            score = max(score, 0.5 + 0.25 * coverage)

    # 非完全相同不给满分：留给"人确认"的空间
    return min(score, 0.99)


class StandardVocabularyService:
    """标准词表查询与匹配（CWICR 导入数据 + 项目合同清单 + 内置单位规则）"""

    _cwicr_cache: Optional[List[StandardItem]] = None

    # ---------------------------------------------------------- CWICR 官方数据

    @classmethod
    def load_cwicr(cls, force: bool = False) -> List[StandardItem]:
        """加载导入的 CWICR 条目（文件不存在则为空 —— 不伪造）"""
        if cls._cwicr_cache is not None and not force:
            return cls._cwicr_cache
        if not CWICR_FILE.exists():
            cls._cwicr_cache = []
            return cls._cwicr_cache
        try:
            raw = json.loads(CWICR_FILE.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            logger.warning("CWICR 词表读取失败（按空处理）：%s", exc)
            cls._cwicr_cache = []
            return cls._cwicr_cache
        items = []
        for entry in raw if isinstance(raw, list) else raw.get("items", []):
            items.append(StandardItem(
                code=entry.get("code"),
                description=entry.get("description") or "",
                description_zh=entry.get("description_zh"),
                unit=normalize_unit(entry.get("unit")),
                division=entry.get("division"),
                source=SOURCE_CWICR,
                extra={k: v for k, v in entry.items()
                       if k not in ("code", "description", "description_zh", "unit", "division")},
            ))
        cls._cwicr_cache = items
        logger.info("已加载 CWICR 标准条目 %d 条", len(items))
        return items

    @classmethod
    def cwicr_loaded(cls) -> bool:
        return bool(cls.load_cwicr())

    # ---------------------------------------------------------- 项目合同清单

    @staticmethod
    async def _boq_items(db, project_id: str) -> List[StandardItem]:
        """以项目合同清单（工点树）为词表来源：有编码、有单价、可直接挂造价"""
        from sqlalchemy import select

        from app.models.workpoint import Workpoint

        rows = (await db.execute(
            select(Workpoint).where(Workpoint.project_id == project_id)
        )).scalars().all()
        name_by_id = {str(w.id): w.name for w in rows}
        items = []
        for wp in rows:
            if not wp.name:
                continue
            items.append(StandardItem(
                code=wp.code,
                description=wp.name,
                description_zh=None,
                unit=normalize_unit(wp.quantity_unit),
                division=name_by_id.get(str(wp.parent_id)) if wp.parent_id else None,
                source=SOURCE_BOQ,
                extra={"workpoint_id": str(wp.id), "unit_price": (
                    float(wp.unit_price) if wp.unit_price is not None else None)},
            ))
        return items

    # ---------------------------------------------------------- 匹配

    @classmethod
    async def match(
        cls, db, project_id: Optional[str], text: str,
        limit: int = 5, min_score: float = 0.45,
    ) -> Dict[str, Any]:
        """把一段自由文本匹配到标准条目。

        返回结果**带来源与得分**，由调用方/现场决定是否采纳 ——
        本服务只提供候选，不替人做决定，也不会"为了提高命中率"放宽到乱匹配。
        """
        query = (text or "").strip()
        if not query:
            return {"query": text, "matches": [], "searched": 0, "cwicr_loaded": cls.cwicr_loaded()}

        pool: List[StandardItem] = []
        pool.extend(cls.load_cwicr())
        if project_id:
            pool.extend(await cls._boq_items(db, project_id))

        scored: List[Tuple[float, StandardItem]] = []
        for item in pool:
            score = max(
                similarity(query, item.description),
                similarity(query, item.description_zh) if item.description_zh else 0.0,
            )
            if score >= min_score:
                scored.append((score, item))

        # 同分时 CWICR 优先（有标准编码，更利于跨项目对比），其次合同清单
        order = {SOURCE_CWICR: 0, SOURCE_BOQ: 1, SOURCE_BUILTIN: 2}
        scored.sort(key=lambda pair: (-pair[0], order.get(pair[1].source, 9)))
        top = scored[:limit]

        return {
            "query": query,
            "searched": len(pool),
            "cwicr_loaded": cls.cwicr_loaded(),
            "matches": [
                {**item.to_dict(), "score": round(score, 3)}
                for score, item in top
            ],
            # 词表来源要如实交代：没有导入 CWICR 时不能让人以为在用国际标准
            "note": (
                "匹配基准：CWICR 官方词表 + 本项目合同清单"
                if cls.cwicr_loaded() else
                "尚未导入 CWICR 官方词表，当前仅以本项目合同清单为基准"
                "（执行 python tools/import_cwicr.py 可导入）"
            ),
        }

    @staticmethod
    def stats() -> Dict[str, Any]:
        """词表规模（用于对外说明"有没有在用标准词表"）"""
        items = StandardVocabularyService.load_cwicr()
        divisions = sorted({i.division for i in items if i.division})
        return {
            "cwicr_loaded": bool(items),
            "cwicr_item_count": len(items),
            "cwicr_division_count": len(divisions),
            "cwicr_file": str(CWICR_FILE),
            "builtin_unit_count": len(known_units()),
            "builtin_units": known_units(),
        }
