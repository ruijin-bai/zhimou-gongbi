"""约束解码测试 —— 保证「识别结果 100% 可解析」

## 为什么必须锁

大模型返回的"JSON"经常不合法：Markdown 代码围栏、尾逗号、单引号、
Python 字面量（None/True）、被 max_tokens 截断、前后夹带说明文字。

早期实现在解析失败时返回**空结果**，调用方看到的是"识别成功、字段全空"：
- 现场以为"AI 这次没看出来"，实际上模型输出根本没解析成功；
- 评测集被污染 —— 把格式失败算成模型能力不足，指标无端变低；
- 真正的提示词/模型问题永远暴露不出来。

本测试锁定三条：
1. 常见畸形输出都能被**修复并成功解析**（不浪费一次 48–61 秒的调用）；
2. 修复不了就**抛 RecognitionParseError**，绝不返回空结果；
3. 解析成功后字段结构**完整**（缺失字段补 None），调用方不必到处判 key。
"""
import pytest

from app.ai.base_provider import parse_elements_json
from app.ai.json_guard import (
    RecognitionParseError, coerce_fields, extract_json_object,
)
from app.ai.prompts import FIELD_KEYS


# ------------------------------------------------------------ 可修复的畸形输出

@pytest.mark.parametrize("raw,describe", [
    ('{"process":"T梁架设"}', "标准 JSON"),
    ('```json\n{"process":"T梁架设"}\n```', "Markdown 围栏"),
    ('```\n{"process":"T梁架设"}\n```', "无语言标记的围栏"),
    ('根据图片分析，结果如下：\n{"process":"T梁架设"}\n以上。', "前后夹带说明文字"),
    ('{"process":"T梁架设",}', "尾逗号"),
    ('{"process":"T梁架设",  }', "尾逗号带空格"),
    ("{'process':'T梁架设'}", "单引号"),
    ('{"process":"T梁架设","machinery":True}', "Python 字面量 True"),
    ('{"process":"T梁架设","personnel":None}', "Python 字面量 None"),
    ('{"process":"T梁架设"', "缺右括号（截断）"),
    ('{"process":"T梁架设", "materials":"完成', "截断在字符串中间"),
    ('{"process":"T梁架设",}', "尾逗号（无围栏）"),
])
def test_malformed_outputs_are_repaired(raw, describe):
    elements = parse_elements_json(raw)
    assert elements is not None, f"{describe} 应可修复"
    assert elements.process == "T梁架设", f"{describe} 的字段值应正确取出"


def test_repair_tag_reports_what_was_done():
    """修复手法要能说出来：频繁修复说明该换更严格的输出约束或换模型。"""
    data, tag = extract_json_object('{"a":1}')
    assert tag == "as_is"
    assert data == {"a": 1}

    _, tag2 = extract_json_object('```json\n{"a":1}\n```')
    assert tag2 == "strip_fence"

    _, tag3 = extract_json_object('说明{"a":1,}')
    assert "trailing_comma" in tag3


# ------------------------------------------------------------ 不可修复 → 明确失败

@pytest.mark.parametrize("raw,describe", [
    ("这不是 JSON", "纯文本"),
    ("", "空字符串"),
    ("   \n  ", "只有空白"),
    ("{未闭合的键", "残缺到无法确定结构"),
])
def test_unrepairable_output_raises_instead_of_faking_success(raw, describe):
    with pytest.raises(RecognitionParseError) as exc:
        parse_elements_json(raw)
    assert exc.value.message, "异常必须带可读原因"
    assert exc.value.raw_excerpt is not None, "必须保留原文片段用于排障"


def test_error_excerpt_is_truncated_to_avoid_log_explosion():
    """原文片段要截断，避免把整段模型输出写进日志/任务台账。"""
    with pytest.raises(RecognitionParseError) as exc:
        parse_elements_json("x" * 10000)
    assert len(exc.value.raw_excerpt) <= 500


def test_single_item_array_is_unwrapped_but_multi_item_is_rejected():
    """`[{...}]` 只有一个对象可接受；多个对象一律拒绝（无法确定哪个是本次结果）。"""
    elements = parse_elements_json('[{"process":"T梁架设"}]')
    assert elements.process == "T梁架设"

    with pytest.raises(RecognitionParseError) as exc:
        parse_elements_json('[{"process":"A"},{"process":"B"}]')
    assert "数组" in str(exc.value), "拒绝时要说明原因"
    # 后缀形式的数组（`打散`在 JSON 里）同样按数组处理
    with pytest.raises(RecognitionParseError):
        parse_elements_json('[{"a":1},{"b":2}]')


# ------------------------------------------------------------ 结构完整性

def test_coerce_fields_guarantees_complete_structure():
    partial = {"process": "T梁架设"}
    filled = coerce_fields(partial, FIELD_KEYS)
    for key in FIELD_KEYS:
        assert key in filled, f"缺失字段 {key} 必须补为 None，保证结构完整"
    assert filled["process"] == "T梁架设"
    assert filled["personnel"] is None


def test_parsed_elements_always_have_all_attributes():
    """解析成功即保证 7 个字段属性都存在（下游无需判 key）。"""
    elements = parse_elements_json('{"process":"T梁架设"}')
    for key in FIELD_KEYS:
        assert hasattr(elements, key), f"缺少属性 {key}"
    assert elements.materials is None
    assert elements.issues == "无", "未提到问题时应归一为「无」而非空"


def test_all_providers_share_one_parse_implementation():
    """四家 provider 必须共用同一份解析 —— 不允许各自保留会吞异常的副本。"""
    import inspect

    from app.ai.glm_provider import GLM4VProvider
    from app.ai.jiaorong_provider import JiaorongProvider
    from app.ai.openai_provider import OpenAIProvider
    from app.ai.qwen_provider import QwenVLProvider

    for cls in (GLM4VProvider, JiaorongProvider, OpenAIProvider, QwenVLProvider):
        source = inspect.getsource(cls._parse_response)
        assert "parse_elements_json(content)" in source, f"{cls.__name__} 未使用共用解析"
        assert "return RecognitionElements()" not in source, (
            f"{cls.__name__} 仍在解析失败时返回空结果（会伪装成识别成功）"
        )
        assert "except json.JSONDecodeError" not in source, (
            f"{cls.__name__} 仍在吞掉解析异常"
        )


def test_parse_failure_is_recorded_as_its_own_failure_code():
    """解析失败必须记成独立故障码，便于区分「要改提示词」与「要查网络」。"""
    import inspect

    from app.services.recognition_service import RecognitionService

    source = inspect.getsource(RecognitionService.recognize_single)
    assert "AI_OUTPUT_UNPARSABLE" in source, "解析失败应有独立故障码"
    assert "RecognitionParseError" in source, "应显式捕获解析异常"
