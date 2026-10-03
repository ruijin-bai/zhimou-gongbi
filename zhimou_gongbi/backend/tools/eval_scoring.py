"""T12 严格评分内核 —— 数值/单位/类别/拒答分开判定

## 为什么不能再用"子串/词元重合"一把尺子

旧实现（`tools/eval_recognition.py` 的 `score_field`）用"双向包含 + 词元重合 ≥60%"做宽容命中。
它对**自由文本**是合理的，对**数值和单位**是灾难：

| 真值 | 预测 | 旧判定 | 实际含义 |
|---|---|---|---|
| `3台` | `30台` | contain（子串命中） | **数量差 10 倍**被算成命中 —— 这类错误会让评委一眼否掉整个评测 |
| `1570m²` | `1570m³` | contain | 面积与体积不是同一量纲 |
| `无问题` | `无法判断` | contain（共享"无法/问题"字面） | "没有发现异常"与"看不清"是完全不同的输出 |

所以按**值类型**分派判定：

- `refusal`（无法判断/看不清/未知）：与"有答案"必须分开统计 —— 拒答是一种正确输出，不是 miss；
- `numeric`（带单位的数量）：**数值与单位分别严格比对**，数值必须完全相等；
- `category`（工序/部位等短标签）：归一化后严格相等，允许同义词表内的等价；
- `free_text`（完成情况等长文本）：才使用词元重合的宽容判定。

并且**任何情况下数值都不走宽容路径**：数值只有"对"和"错"。
"""
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional, Tuple

# ---------------------------------------------------------------- 归一化

_PUNCT = re.compile(r"[\s，,。.、；;：:!！?？·\-—~～\"'“”‘’()（）\[\]【】<>《》/\\|]+")
_CN_DIGITS = {
    "零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9,
}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000}
_CN_NUM_SEQ = re.compile(r"[零一二两三四五六七八九十百千万]+")

# 拒答表达：识别不了就是识别不了，不能拿来当"答对了"
REFUSAL_PATTERNS = (
    "无法判断", "无法确定", "无法识别", "看不清", "看不清楚", "不清晰", "未知",
    "没有识别", "未能识别", "待复核", "证据不足", "图片不清晰", "无法辨认",
    "unknown", "unable", "n/a", "na", "none", "null",
)
# "无问题/未见异常"是**有结论**，不是拒答 —— 旧实现把二者都塞进宽容命中，是错的。
# ⚠️ 这里**不能**用裸"无"当子串匹配：那会把"无法判断"误判成"无问题"
# （我在写这个模块时就是这么踩的，靠用例 `test_no_issue_vs_cannot_judge_are_different` 抓住）。
NO_ISSUE_PATTERNS = ("无问题", "无异常", "未见异常", "没有问题", "noissue", "noerror")
# 只保留"整体等于"才算的短答；**不能**把"无"放进来做子串匹配（会吞掉"无法判断"）
NO_ISSUE_EXACT = ("正常", "none", "na")


def _cn_to_int(text: str) -> Optional[int]:
    """中文数字转整数（支持 十/十五/二十/一百 等常见写法）。"""
    if not text:
        return None
    if all(ch in _CN_DIGITS for ch in text):
        return int("".join(str(_CN_DIGITS[ch]) for ch in text))
    total = 0
    section = 0
    number = 0
    for ch in text:
        if ch in _CN_DIGITS:
            number = _CN_DIGITS[ch]
        elif ch in _CN_UNITS:
            unit = _CN_UNITS[ch]
            if unit >= 10000:
                section = (section + number) * unit
                total += section
                section = 0
            else:
                section += (number or 1) * unit
            number = 0
        else:
            return None
    return total + section + number


def normalize_text(value) -> str:
    """去空白与标点、小写、中文数字转阿拉伯。"""
    if value is None:
        return ""
    text = str(value).strip().lower()
    text = _CN_NUM_SEQ.sub(lambda m: str(_cn_to_int(m.group()) or m.group()), text)
    return _PUNCT.sub("", text)


# ---------------------------------------------------------------- 单位

# 单位等价表：只在同一量纲内做等价（m² 与 m³ 永远不等价）
UNIT_ALIASES: Dict[str, Tuple[str, ...]] = {
    "m2": ("m²", "㎡", "平方米", "平米", "squaremeter", "sqm", "m^2"),
    "m3": ("m³", "立方米", "方", "cubicmeter", "cum", "m^3"),
    "m": ("米", "延米", "延米", "meter", "lm"),
    "t": ("吨", "ton", "tonne", "mt"),
    "kg": ("千克", "公斤", "kilogram"),
    "pcs": ("片", "根", "个", "件", "块", "台", "台班", "套", "条", "piece", "pcs", "nos"),
    "person": ("人", "人次", "person", "pax"),
    "day": ("天", "工日", "人天", "day"),
}
_UNIT_LOOKUP: Dict[str, str] = {}
for _canonical, _aliases in UNIT_ALIASES.items():
    _UNIT_LOOKUP[_canonical] = _canonical
    for _alias in _aliases:
        _UNIT_LOOKUP[_alias] = _canonical

_NUM_UNIT_RE = re.compile(
    r"^\s*([+-]?\d+(?:\.\d+)?)\s*([a-zA-Z\u4e00-\u9fff²³^0-9]*)\s*$"
)
_NUM_ONLY_RE = re.compile(r"[+-]?\d+(?:\.\d+)?")


def canonical_unit(unit: Optional[str]) -> Optional[str]:
    """单位归一化到量纲内的标准写法；无法识别时返回原样小写串（**不猜**）。"""
    if unit is None:
        return None
    text = str(unit).strip().lower().replace(" ", "")
    if not text:
        return None
    return _UNIT_LOOKUP.get(text, text)


def parse_numeric(value) -> Optional[Tuple[Decimal, Optional[str]]]:
    """把"1570m²"/"3台"/"12" 解析为 (数值, 单位)。

    解析不出数值时返回 None（交给类别/文本判定），**绝不猜**一个数出来。
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    # 中文数字前缀（"三台"）
    text = _CN_NUM_SEQ.sub(lambda m: str(_cn_to_int(m.group()) or m.group()), text)
    match = _NUM_UNIT_RE.match(text)
    if not match:
        return None
    try:
        number = Decimal(match.group(1))
    except (InvalidOperation, ValueError):
        return None
    return number, canonical_unit(match.group(2) or None)


def extract_numbers(value) -> List[Decimal]:
    """抽出文本里的全部数字（用于自由文本里的数值一致性检查）。"""
    if value is None:
        return []
    text = _CN_NUM_SEQ.sub(lambda m: str(_cn_to_int(m.group()) or m.group()), str(value))
    numbers: List[Decimal] = []
    for raw in _NUM_ONLY_RE.findall(text):
        try:
            numbers.append(Decimal(raw))
        except InvalidOperation:
            continue
    return numbers


# ---------------------------------------------------------------- 值类型

VALUE_REFUSAL = "refusal"
VALUE_NUMERIC = "numeric"
VALUE_CATEGORY = "category"
VALUE_FREE_TEXT = "free_text"
VALUE_EMPTY = "empty"

# 这些字段是短标签，走类别判定；其余长文本走自由文本判定
CATEGORY_FIELDS = ("construction_part", "process", "machinery", "materials")
# 这些字段必须是数量（带单位）
NUMERIC_FIELDS = ("quantity_done", "personnel_count", "machinery_count")


def value_kind(field_key: str, value) -> str:
    """判定值的类型。字段语义优先于字面形态。"""
    if value is None or (isinstance(value, str) and not value.strip()):
        return VALUE_EMPTY
    normalized = normalize_text(value)
    if not normalized:
        return VALUE_EMPTY
    # ⚠️ "无问题/未见异常"必须**先于**拒答判断：裸"无"这类子串匹配会把"无法判断"
    # 也吞成"无问题"（我写这个模块时正是这么踩的，靠用例抓住）。
    if field_key == "issues" and (
        any(pat in normalized for pat in NO_ISSUE_PATTERNS) or normalized in NO_ISSUE_EXACT
    ):
        return VALUE_CATEGORY
    if any(pat in normalized for pat in REFUSAL_PATTERNS):
        return VALUE_REFUSAL
    if field_key in NUMERIC_FIELDS:
        return VALUE_NUMERIC if parse_numeric(value) is not None else VALUE_FREE_TEXT
    if field_key in CATEGORY_FIELDS:
        return VALUE_CATEGORY
    if parse_numeric(value) is not None:
        return VALUE_NUMERIC
    return VALUE_FREE_TEXT


# ---------------------------------------------------------------- 判定结果

EXACT = "exact"
VALUE_MISMATCH = "value_mismatch"     # 数值不同
UNIT_MISMATCH = "unit_mismatch"       # 单位不同（同字段）
MISS = "miss"
REFUSAL_MATCH = "refusal_match"       # 双方都拒答 = 一致
REFUSAL_FALSE = "refusal_false"       # 该答却拒答（漏答）
REFUSAL_WRONG = "refusal_wrong"       # 该拒答却给了答案（编造）


@dataclass
class FieldOutcome:
    """单个字段的判定结果（口径可追）。"""

    status: str
    expected_kind: str
    actual_kind: str
    detail: str = ""

    @property
    def is_correct(self) -> bool:
        return self.status in (EXACT, REFUSAL_MATCH)

    @property
    def is_refusal_related(self) -> bool:
        return self.status in (REFUSAL_MATCH, REFUSAL_FALSE, REFUSAL_WRONG)


def _text_overlap(expected: str, actual: str, threshold: float = 0.6) -> bool:
    def tokens(text: str) -> set:
        tokens_set = set(re.findall(r"[a-z]+|\d+", text))
        for seg in re.findall(r"[\u4e00-\u9fff]+", text):
            if len(seg) <= 2:
                tokens_set.add(seg)
            else:
                tokens_set.update(seg[i:i + 2] for i in range(len(seg) - 1))
        return tokens_set

    expected_tokens, actual_tokens = tokens(expected), tokens(actual)
    if not expected_tokens or not actual_tokens:
        return False
    return len(expected_tokens & actual_tokens) / min(len(expected_tokens), len(actual_tokens)) >= threshold


def compare_field(field_key: str, expected, actual) -> FieldOutcome:
    """类型感知的字段比对。**数值与单位绝不走宽容路径。**"""
    expected_kind = value_kind(field_key, expected)
    actual_kind = value_kind(field_key, actual)

    # 拒答必须分开统计：它不是"答错"，也不该被当成答对
    if expected_kind == VALUE_REFUSAL and actual_kind == VALUE_REFUSAL:
        return FieldOutcome(REFUSAL_MATCH, expected_kind, actual_kind, "双方均为拒答")
    # "该答却拒答"（漏答）优先于"歧义"：模型拒答时，不管真值是什么形态都算漏答
    if actual_kind == VALUE_REFUSAL and expected_kind != VALUE_REFUSAL:
        return FieldOutcome(REFUSAL_FALSE, expected_kind, actual_kind, "模型拒答，真值有答案（漏答）")
    if expected_kind == VALUE_REFUSAL and actual_kind != VALUE_REFUSAL:
        return FieldOutcome(
            REFUSAL_WRONG, expected_kind, actual_kind,
            "真值为拒答，模型却给出了答案（可能是没有依据的编造）",
        )

    if expected_kind == VALUE_EMPTY and actual_kind == VALUE_EMPTY:
        return FieldOutcome(EXACT, expected_kind, actual_kind, "双方均无此项")
    if expected_kind == VALUE_EMPTY or actual_kind == VALUE_EMPTY:
        return FieldOutcome(MISS, expected_kind, actual_kind, "一方为空")

    exp_norm, act_norm = normalize_text(expected), normalize_text(actual)

    # 至少一方是数值 → 走数值/单位判定（数值必须完全相等，单位必须同量纲）
    if expected_kind == VALUE_NUMERIC or actual_kind == VALUE_NUMERIC:
        exp_parsed = parse_numeric(expected)
        act_parsed = parse_numeric(actual)
        if exp_parsed is not None and act_parsed is not None:
            exp_value, exp_unit = exp_parsed
            act_value, act_unit = act_parsed
            if exp_value != act_value:
                return FieldOutcome(
                    VALUE_MISMATCH, expected_kind, actual_kind,
                    f"数值不一致：真值 {exp_value} vs 预测 {act_value}",
                )
            if (exp_unit or None) != (act_unit or None):
                return FieldOutcome(
                    UNIT_MISMATCH, expected_kind, actual_kind,
                    f"数值一致但单位不同：真值 {exp_unit or '无'} vs 预测 {act_unit or '无'}（不同量纲不可视为命中）",
                )
            return FieldOutcome(EXACT, expected_kind, actual_kind, "数值与单位均一致")
        # 一方是数量、另一方不是可解析的数量：先抓数值矛盾，再判命中
        exp_numbers = set(extract_numbers(expected))
        act_numbers = set(extract_numbers(actual))
        if exp_numbers and act_numbers and not (exp_numbers & act_numbers):
            return FieldOutcome(
                VALUE_MISMATCH, expected_kind, actual_kind,
                f"数值不一致：真值 {sorted(map(str, exp_numbers))} vs 预测 {sorted(map(str, act_numbers))}",
            )
        if exp_norm and act_norm and (exp_norm in act_norm or act_norm in exp_norm):
            return FieldOutcome(EXACT, expected_kind, actual_kind, "包含关系（数值一致）")
        return FieldOutcome(MISS, expected_kind, actual_kind, "一方是数量、另一方不是可解析的数量")

    # 类别：归一化后严格相等（不做任何宽容）
    if exp_norm == act_norm:
        return FieldOutcome(EXACT, expected_kind, actual_kind)
    if expected_kind == VALUE_CATEGORY and actual_kind == VALUE_CATEGORY:
        return FieldOutcome(MISS, expected_kind, actual_kind, "类别不同（类别不做宽容命中）")

    # 自由文本：先拦数值矛盾，再允许宽容命中
    exp_numbers, act_numbers = set(extract_numbers(expected)), set(extract_numbers(actual))
    if exp_numbers and act_numbers and not (exp_numbers & act_numbers):
        return FieldOutcome(
            VALUE_MISMATCH, expected_kind, actual_kind,
            f"文本里的数值不一致：真值 {sorted(map(str, exp_numbers))} vs 预测 {sorted(map(str, act_numbers))}",
        )
    if exp_norm in act_norm or act_norm in exp_norm:
        return FieldOutcome(EXACT, expected_kind, actual_kind, "包含关系（自由文本宽容命中）")
    if _text_overlap(exp_norm, act_norm):
        return FieldOutcome(EXACT, expected_kind, actual_kind, "词元重合达标（自由文本宽容命中）")
    return FieldOutcome(MISS, expected_kind, actual_kind)


# ---------------------------------------------------------------- 汇总

@dataclass
class FieldScore:
    """单字段评分：把"对/错/拒答"三类分开计，不用一个数糊住。"""

    field_key: str
    exact: int = 0
    value_mismatch: int = 0
    unit_mismatch: int = 0
    miss: int = 0
    refusal_match: int = 0
    refusal_false: int = 0
    refusal_wrong: int = 0
    outcomes: List[FieldOutcome] = field(default_factory=list)

    @property
    def scored(self) -> int:
        return (
            self.exact + self.value_mismatch + self.unit_mismatch + self.miss
            + self.refusal_match + self.refusal_false + self.refusal_wrong
        )

    @property
    def correct(self) -> int:
        return self.exact + self.refusal_match

    @property
    def strict_accuracy(self) -> Optional[float]:
        """严格准确率：拒答也被计入分母（拒答正确是加分项，漏答/编造是减分项）。"""
        return round(self.correct * 100.0 / self.scored, 1) if self.scored else None

    @property
    def abstention_rate(self) -> Optional[float]:
        answered = self.scored - self.refusal_match
        if answered <= 0:
            return None
        return round((self.refusal_false) * 100.0 / answered, 1)

    def add(self, outcome: FieldOutcome) -> None:
        self.outcomes.append(outcome)
        setattr(self, outcome.status, getattr(self, outcome.status) + 1)

    def as_dict(self) -> dict:
        return {
            "field_key": self.field_key,
            "scored": self.scored,
            "exact": self.exact,
            "value_mismatch": self.value_mismatch,
            "unit_mismatch": self.unit_mismatch,
            "miss": self.miss,
            "refusal_match": self.refusal_match,
            "refusal_false": self.refusal_false,
            "refusal_wrong": self.refusal_wrong,
            "strict_accuracy": self.strict_accuracy,
            "abstention_rate": self.abstention_rate,
        }


def score_samples(samples: List[dict], fields: Optional[List[str]] = None) -> dict:
    """对样本逐个字段评分。`fields` 为空时取样本里出现过的全部字段。"""
    if fields is None:
        keys = set()
        for sample in samples:
            keys.update((sample.get("labels") or {}).keys())
            keys.update((sample.get("predicted") or {}).keys())
        fields = sorted(keys)

    scores: Dict[str, FieldScore] = {key: FieldScore(field_key=key) for key in fields}
    for sample in samples:
        labels = sample.get("labels") or {}
        predicted = sample.get("predicted") or {}
        for key in fields:
            outcome = compare_field(key, labels.get(key), predicted.get(key))
            scores[key].add(outcome)
    return {key: score.as_dict() for key, score in scores.items()}


# ---------------------------------------------------------------- 数值/单位专项

def numeric_unit_score(samples: List[dict], field_key: str = "quantity_done") -> dict:
    """数值与单位分开的正确率 —— 竞赛材料里必须给这两个分开的分子/分母。"""
    value_ok = value_total = 0
    unit_ok = unit_total = 0
    for sample in samples:
        labels = sample.get("labels") or {}
        predicted = sample.get("predicted") or {}
        exp = parse_numeric(labels.get(field_key))
        act = parse_numeric(predicted.get(field_key))
        if exp is None:
            continue
        value_total += 1
        if act is not None and act[0] == exp[0]:
            value_ok += 1
        if exp[1]:
            unit_total += 1
            if act is not None and act[1] == exp[1]:
                unit_ok += 1
    return {
        "field_key": field_key,
        "value_correct": value_ok,
        "value_total": value_total,
        "value_accuracy": round(value_ok * 100.0 / value_total, 1) if value_total else None,
        "unit_correct": unit_ok,
        "unit_total": unit_total,
        "unit_accuracy": round(unit_ok * 100.0 / unit_total, 1) if unit_total else None,
    }


def refusal_score(samples: List[dict], field_key: str = "issues") -> dict:
    """拒答质量：该拒答时是否拒答、不该拒答时是否乱拒答。"""
    should_refuse = refused_correctly = refused_wrongly = 0
    should_answer = answered_correctly = over_refused = 0
    for sample in samples:
        labels = sample.get("labels") or {}
        predicted = sample.get("predicted") or {}
        expected_kind = value_kind(field_key, labels.get(field_key))
        actual_kind = value_kind(field_key, predicted.get(field_key))
        if expected_kind == VALUE_REFUSAL:
            should_refuse += 1
            if actual_kind == VALUE_REFUSAL:
                refused_correctly += 1
            else:
                refused_wrongly += 1
        else:
            should_answer += 1
            if actual_kind == VALUE_REFUSAL:
                over_refused += 1
            elif compare_field(field_key, labels.get(field_key), predicted.get(field_key)).is_correct:
                answered_correctly += 1
    return {
        "field_key": field_key,
        "should_refuse": should_refuse,
        "refused_correctly": refused_correctly,
        "refused_wrongly": refused_wrongly,
        "should_answer": should_answer,
        "answered_correctly": answered_correctly,
        "over_refused": over_refused,
        "refusal_recall": round(refused_correctly * 100.0 / should_refuse, 1) if should_refuse else None,
        "over_refusal_rate": round(over_refused * 100.0 / should_answer, 1) if should_answer else None,
    }


# formal_v2 独立口径：旧 T12 的默认调用/历史报告不作静默重算。
FORMAL_PROTOCOL = "formal_v2"
_FORMAL_UNITS = {alias: canonical for canonical, aliases in {
    "m2": ("m²", "㎡", "平方米", "平米", "m^2", "sqm"),
    "m3": ("m³", "立方米", "方", "m^3", "cum"),
    "m": ("米", "延米", "meter"), "t": ("吨", "ton", "tonne"),
    "kg": ("千克", "公斤"), "person": ("人", "person", "pax"),
    "person_visit": ("人次",), "machine": ("台",), "machine_shift": ("台班",),
    "person_day": ("人天", "工日"), "day": ("天", "day"),
}.items() for alias in (canonical, *aliases)}
_FORMAL_TOKEN_UNIT = "|".join(re.escape(unit) for unit in sorted(_FORMAL_UNITS, key=len, reverse=True))
_FORMAL_TOKENS = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*(" + _FORMAL_TOKEN_UNIT + r")?", re.IGNORECASE)


def formal_unit(value):
    if value is None or not str(value).strip():
        return None
    unit = str(value).strip().lower().replace(" ", "")
    return _FORMAL_UNITS.get(unit, unit)


def _formal_number_text(value):
    def replace(match):
        number = _cn_to_int(match.group())
        return str(number) if number is not None else match.group()
    # 0是已知数值，不能用“or原文”把中文零丢回未知；仅改正式口径。
    return _CN_NUM_SEQ.sub(replace, str(value))


def formal_numeric(value):
    if isinstance(value, dict):
        if set(value) - {"value", "unit"} or "value" not in value or isinstance(value["value"], bool):
            return None
        try:
            number = Decimal(str(value["value"]))
            return (number, formal_unit(value.get("unit"))) if number.is_finite() else None
        except InvalidOperation:
            return None
    if isinstance(value, bool):
        return None
    text = _formal_number_text(value)
    parsed = parse_numeric(text)
    if parsed is None:
        return None
    # parse_numeric 的旧 pcs/person 合并不可进入 formal_v2；按原单位重读。
    match = _NUM_UNIT_RE.fullmatch(text)
    if match and re.search(r"\d", match.group(2) or "") and formal_unit(match.group(2)) not in ("m2", "m3"):
        # 旧正则容许单位尾部带数字，不能把 3台30人 的后半段吞成未知单位。
        return None
    return (parsed[0], formal_unit(match.group(2))) if match else None


def formal_tokens(value):
    parsed = formal_numeric(value)
    if parsed is not None:
        return [parsed]
    if value is None or isinstance(value, (dict, list, bool)):
        return []
    text = _formal_number_text(value)
    return [(Decimal(match.group(1)), formal_unit(match.group(2))) for match in _FORMAL_TOKENS.finditer(text)]


def compare_field_formal_v2(field_key, expected, actual):
    """完整数量序列/原单位先核对；不靠共同数字或子串把漏量当正确。"""
    exp_numeric, act_numeric = formal_numeric(expected), formal_numeric(actual)
    expected_kind = VALUE_NUMERIC if exp_numeric is not None else value_kind(field_key, expected)
    actual_kind = VALUE_NUMERIC if act_numeric is not None else value_kind(field_key, actual)
    if expected_kind == VALUE_REFUSAL and actual_kind == VALUE_EMPTY:
        return FieldOutcome(MISS, expected_kind, actual_kind, "未提供答案，也未明确拒答；不能记为有依据的拒答或编造回答")
    if expected_kind == VALUE_REFUSAL and actual_kind == VALUE_REFUSAL and formal_tokens(actual):
        # 正式字段不能凭“未知/无法判断”子串掩盖同时给出的估计量；0也属于量值。
        # 补证/引用说明应独立于被评分字段，不猜这些数字是否有充分依据。
        return FieldOutcome(REFUSAL_WRONG, expected_kind, actual_kind, "拒答同时含数值陈述，不能计为正确拒答")
    if VALUE_REFUSAL in (expected_kind, actual_kind) or VALUE_EMPTY in (expected_kind, actual_kind):
        return compare_field(field_key, expected, actual)
    exp_tokens, act_tokens = formal_tokens(expected), formal_tokens(actual)
    if [item[0] for item in exp_tokens] != [item[0] for item in act_tokens]:
        return FieldOutcome(VALUE_MISMATCH, expected_kind, actual_kind, "完整数值序列不一致或有数量漏答/添答")
    if [item[1] for item in exp_tokens] != [item[1] for item in act_tokens]:
        return FieldOutcome(UNIT_MISMATCH, expected_kind, actual_kind, "单位序列不一致；台/台班、人/人次分别计量，不作换算")
    if exp_numeric is not None and act_numeric is not None:
        return FieldOutcome(EXACT, expected_kind, actual_kind, "数值与原计量单位一致")
    # 长文本仍是明确的文本一致性评测，不能借共同数字认定工程事实正确。
    if normalize_text(expected) == normalize_text(actual):
        return FieldOutcome(EXACT, expected_kind, actual_kind, "归一化文本一致")
    return FieldOutcome(MISS, expected_kind, actual_kind, "正式口径不采用自由文本子串/词元宽容命中")
