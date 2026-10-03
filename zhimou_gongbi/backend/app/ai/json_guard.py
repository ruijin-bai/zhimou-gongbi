"""JSON 守护 —— 保证「识别结果 100% 可解析」

## 问题

大模型返回的"JSON"经常不是严格 JSON：
```
```json
{ "process": "T梁架设", }      ← 尾逗号
```
```
`{'process': 'T梁架设'}`          ← 单引号
`{ "process": "T梁架设"`          ← 缺右括号（被 max_tokens 截断）
`根据图片，结果如下：{...}`        ← 带前后说明文字
`{"personnel": None, "machinery": True}`  ← Python 字面量而非 JSON

早期实现在解析失败时返回**空结果**：调用方看到的是"识别成功、字段全空"，
现场只会觉得"AI 这次啥也没看出来"，而真相是**模型输出根本没能解析**。
静默失败比显式失败危险得多 —— 它会污染评测集（把解析失败算成模型能力不足），
也让提示词/模型的真实问题永远暴露不出来。

## 本模块的原则

1. **先修再判**：按从"无损"到"有损"的顺序依次尝试修复（见 `_REPAIRS`），
   能修好就正常返回，不因为格式问题浪费一次识别调用（一次调用 48–61 秒）。
2. **修不好就明确失败**：抛 `RecognitionParseError`，由上层记为 `AI_OUTPUT_UNPARSABLE`
   的失败任务，**绝不返回空结果冒充成功**。
3. **字段补全**：解析成功但缺字段时补为 None（下游按"未识别"处理），
   保证调用方永远拿到结构完整的对象，不用到处判 `key in data`。
"""
import json
import re
from typing import Any, Dict, List, Optional, Tuple


class RecognitionParseError(RuntimeError):
    """模型输出无法解析为结构化识别结果（需记为失败任务，而非静默成功）"""

    def __init__(self, message: str, raw_excerpt: str = ""):
        super().__init__(message)
        self.message = message
        # 保留原文片段用于排障（截断，避免日志爆炸）
        self.raw_excerpt = raw_excerpt[:500]


_FENCE = re.compile(r"```(?:json|JSON)?\s*(.*?)```", re.DOTALL)
_TRAILING_COMMA = re.compile(r",\s*([}\]])")
_SMART_QUOTES = {"“": '"', "”": '"', "‘": "'", "’": "'"}
_JSON_TRUE, _JSON_FALSE, _JSON_NULL = "true", "false", "null"


def _balanced_slice(text: str, open_ch: str = "{", close_ch: str = "}") -> Optional[str]:
    """取出第一个括号配对完整的片段；字符串内的括号不计数。

    用于处理"前后有说明文字"与"被截断"两种情况：
    配对失败（截断）时返回 None，交给后面的补括号逻辑处理。
    """
    start = text.find(open_ch)
    if start < 0:
        return None
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        ch = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return None


def _close_truncated(text: str) -> Optional[str]:
    """补全被 max_tokens 截断的 JSON（缺右引号/右括号）。

    只处理"能确定唯一补法"的情况：末尾截断在字符串内 → 补引号；否则按栈补括号。
    不确定就不硬修 —— 猜错会造出一个看似合理但内容错误的结果，比失败更糟。
    """
    start = text.find("{")
    if start < 0:
        return None
    body = text[start:]
    depth = 0
    in_string = False
    escaped = False
    for ch in body:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
    if depth <= 0:
        return None
    repaired = body
    if in_string:
        repaired += '"'
    # 去掉末尾可能残留的半个键值对（如 `"personnel":` 或 `"personnel"`）
    repaired = re.sub(r',\s*"[^"]*"\s*:?\s*$', "", repaired)
    repaired += "}" * max(depth, 1)
    return repaired


def _to_json_literals(text: str) -> str:
    """把 Python 字面量与中文引号换成 JSON 合法写法。"""
    for bad, good in _SMART_QUOTES.items():
        text = text.replace(bad, good)
    # 只替换"值位置"的 Python 字面量：None/True/False
    text = re.sub(r"(?<=[\[:,])\s*None\b", " null", text)
    text = re.sub(r"(?<=[\[:,])\s*True\b", " true", text)
    text = re.sub(r"(?<=[\[:,])\s*False\b", " false", text)
    # 单引号包裹的字符串 → 双引号（仅在明显成对时，避免误伤英文撇号）
    if "'" in text and '"' not in text:
        text = text.replace("'", '"')
    return text


def _repair_candidates(text: str) -> List[Tuple[str, str]]:
    """按"损失从小到大"的顺序给出修复候选，附带修复手法名（便于统计）。"""
    candidates: List[Tuple[str, str]] = []
    stripped = (text or "").strip()
    if not stripped:
        return candidates

    candidates.append((stripped, "as_is"))

    fenced = _FENCE.search(stripped)
    if fenced:
        candidates.append((fenced.group(1).strip(), "strip_fence"))

    bal = _balanced_slice(stripped)
    if bal:
        candidates.append((bal, "balanced_slice"))

    for base, tag in list(candidates):
        fixed = _TRAILING_COMMA.sub(r"\1", base)
        if fixed != base:
            candidates.append((fixed, tag + "+drop_trailing_comma"))
        literals = _to_json_literals(base)
        if literals != base:
            candidates.append((literals, tag + "+py_literals"))

    truncated = _close_truncated(stripped)
    if truncated:
        candidates.append((truncated, "close_truncated"))

    # 去重保序
    seen = set()
    unique = []
    for text_candidate, tag in candidates:
        if text_candidate in seen:
            continue
        seen.add(text_candidate)
        unique.append((text_candidate, tag))
    return unique


def extract_json_object(text: str) -> Tuple[Dict[str, Any], str]:
    """从模型返回文本中取出 JSON 对象。

    Returns:
        (数据, 使用的修复手法)。修复手法为 `as_is` 表示原文即合法 JSON。

    Raises:
        RecognitionParseError: 所有修复手段都失败。
    """
    stripped = (text or "").strip()

    # 顶层数组单独处理：`[{...}]` 只有一个对象时可接受（部分模型习惯包一层数组），
    # 但**多个对象一律拒绝** —— 无法判断哪个是本次结果，
    # 静默取第一个等于替调用方做了一个可能错的假设。
    if stripped.startswith("["):
        try:
            as_json = json.loads(stripped)
        except (json.JSONDecodeError, ValueError):
            as_json = None
        if isinstance(as_json, list):
            if len(as_json) == 1 and isinstance(as_json[0], dict):
                return as_json[0], "unwrap_single_item_array"
            raise RecognitionParseError(
                f"模型返回了数组（{len(as_json)} 个元素），无法确定哪一个是本次识别结果",
                raw_excerpt=stripped,
            )

    attempts: List[str] = []
    for candidate, tag in _repair_candidates(stripped):
        try:
            data = json.loads(candidate)
        except (json.JSONDecodeError, ValueError) as exc:
            attempts.append(tag)
            continue
        if isinstance(data, dict):
            return data, tag
        attempts.append(tag + ":not_object")
    raise RecognitionParseError(
        "模型返回内容无法解析为 JSON 对象（已尝试 " + "、".join(attempts or ["全部修复手法"]) + "）",
        raw_excerpt=stripped,
    )


def coerce_fields(data: Dict[str, Any], field_keys: Tuple[str, ...]) -> Dict[str, Any]:
    """保证所有预期字段都存在（缺的补 None），让调用方拿到结构完整的对象。"""
    result = dict(data)
    for key in field_keys:
        result.setdefault(key, None)
    return result
