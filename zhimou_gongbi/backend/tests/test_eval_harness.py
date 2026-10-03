"""AI 评测框架测试 —— 锁死指标口径，防止"把 demo 算进去"得出假结论

## 为什么必须锁

库里 133 条识别结果里 **120 条是 demo 产出**（字段值是「施工部位（演示）」这类占位文本）。
若评测把它们算进指标，会得出"施工部位准确率 0%"——那不是模型差，是数据本就不该参与评测。
一个错误的低分和错误的高分一样有害：前者让人误判模型不可用，后者让人误判可以省掉人工复核。

本测试锁定四件事：
1. demo / rule_engine 产出**默认被排除**，且报告里明示排除了多少条；
2. 文本归一化能识别"同一答案的不同写法"（标点/空白/中文数字）；
3. 宽容命中判定不会把无关内容算成命中；
4. 无真实样本时报告必须说"不具备评测条件"，**不得输出任何准确率结论**。
"""
import importlib.util
import json
from pathlib import Path

import pytest

_TOOL = Path(__file__).resolve().parent.parent / "tools" / "eval_recognition.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("eval_recognition", _TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ev():
    return _load_module()


# ------------------------------------------------------------ 文本归一化

def test_normalization_treats_formatting_differences_as_same_answer(ev):
    assert ev.normalize_text("16 人") == ev.normalize_text("16人")
    assert ev.normalize_text("完成 2 片。") == ev.normalize_text("完成2片")
    assert ev.normalize_text("十六人") == ev.normalize_text("16人")
    assert ev.normalize_text(None) == ""


def test_score_field_three_levels(ev):
    # 严格一致
    assert ev.score_field("完成2片", "完成 2 片") == "exact"
    # 宽容命中：日报把模型短句写成完整句子
    assert ev.score_field("完成2片", "完成T梁架设2片，累计形象进度16%") == "contain"
    assert ev.score_field("完成T梁架设2片，累计16%", "完成2片") == "contain"
    # 未命中：无关内容不得算命中
    assert ev.score_field("承台钢筋", "疏浚作业") == "miss"
    assert ev.score_field("完成2片", "") == "miss"
    # 双方都空视为一致（都表示"无此项"）
    assert ev.score_field("", None) == "exact"


def test_partial_overlap_threshold_does_not_over_credit(ev):
    """词元重合要够阈值才算命中，避免"沾一点边就给分"。"""
    # 仅共享一个常见词，重合率低 → 不命中
    assert ev.score_field("承台钢筋绑扎", "路基填筑") == "miss"
    # 主要词元一致 → 命中
    assert ev.score_field("桩基钻孔灌注", "桩基钻孔灌注桩施工") == "contain"


# ------------------------------------------------------------ demo 排除（核心）

def _sample(source: str, predicted: dict, labels: dict) -> dict:
    return {
        "image_id": "img-1",
        "labels": labels,
        "predicted": predicted,
        "provenance": {"recognition_source": source},
    }


def test_demo_and_rule_engine_are_excluded_by_default(ev, tmp_path):
    samples = [
        _sample("demo", {"process": "施工部位（演示）"}, {"process": "承台钢筋"}),
        _sample("rule_engine", {"process": "规则命中"}, {"process": "承台钢筋"}),
        _sample("ai", {"process": "承台钢筋绑扎"}, {"process": "承台钢筋绑扎"}),
    ]
    report = ev.score(samples, "offline", tmp_path / "s.jsonl", "v-test", "弱标注")
    assert report.samples == 3
    assert report.scored_samples == 1, "只有真实 AI 样本参与评分"
    assert report.excluded_not_ai == 2
    assert report.excluded_reasons == {"demo": 1, "rule_engine": 1}
    # 指标只由那条真实 AI 样本决定
    stat = report.fields["process"]
    assert stat.exact == 1 and stat.miss == 0


def test_including_demo_would_fabricate_a_zero_score(ev, tmp_path):
    """对照实验：把 demo 算进去就会得到 0% —— 用它证明"排除"不是可有可无。"""
    samples = [
        _sample("demo", {"construction_part": "施工部位（演示）"}, {"construction_part": "承台钢筋"}),
        _sample("demo", {"construction_part": "施工部位（演示）"}, {"construction_part": "桥墩混凝土"}),
    ]
    excluded = ev.score(samples, "offline", tmp_path / "s.jsonl", "v-test", "弱标注")
    assert excluded.scored_samples == 0, "demo 样本默认不参与评分"

    included = ev.score(samples, "offline", tmp_path / "s.jsonl", "v-test", "弱标注",
                        include_non_ai=True)
    assert included.scored_samples == 2
    assert included.fields["construction_part"].hit_rate == 0.0, (
        "若把 demo 算进去会得出 0% 的假结论 —— 这正是必须默认排除的原因"
    )


def test_report_without_real_samples_makes_no_accuracy_claim(ev, tmp_path):
    samples = [_sample("demo", {"process": "演示"}, {"process": "真实"})]
    report = ev.score(samples, "offline", tmp_path / "s.jsonl", "v2", "弱标注")
    text = ev.render_report(report)
    assert "没有可评分的真实 AI 样本" in text
    assert "不构成任何准确率结论" in text
    # 报告必须写明提示词版本，否则指标无法归因
    assert "v2" in text
    # 必须交代真值是弱标注及其偏差，不能让读者误以为是双盲标注
    assert "弱标注" in text
    assert "双盲" in text


def test_report_renders_metrics_and_flags_small_sample(ev, tmp_path):
    labels = {"process": "承台钢筋绑扎", "personnel": "16人"}
    samples = [
        _sample("ai", {"process": "承台钢筋绑扎", "personnel": "16人"}, labels),
        _sample("ai", {"process": "承台钢筋", "personnel": "12人"}, labels),
    ]
    report = ev.score(samples, "offline", tmp_path / "s.jsonl", "v-test", "弱标注")
    text = ev.render_report(report)
    assert report.fields["process"].exact == 1
    assert report.fields["process"].contain == 1
    assert report.fields["personnel"].miss == 1
    assert "当前可评分样本 2 < 100" in text, "样本量不足必须显式告警"


# ------------------------------------------------------------ 评测集读写

def test_set_roundtrip_and_bad_line_is_reported(ev, tmp_path):
    path = tmp_path / "set.jsonl"
    ev.write_set(path, [_sample("ai", {"process": "x"}, {"process": "x"})], "# header\n")
    loaded = ev.load_set(path)
    assert len(loaded) == 1
    assert loaded[0]["image_id"] == "img-1"

    bad = tmp_path / "bad.jsonl"
    bad.write_text("# ok\n{not json}\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        ev.load_set(bad)
    assert "不是合法 JSON" in str(exc.value)


def test_missing_set_gives_actionable_error(ev, tmp_path):
    with pytest.raises(SystemExit) as exc:
        ev.load_set(tmp_path / "nope.jsonl")
    assert "--bootstrap" in str(exc.value), "报错要给出下一步命令，而不是只说找不到文件"
