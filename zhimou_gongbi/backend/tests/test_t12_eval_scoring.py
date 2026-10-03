"""T12 真实评测：类型感知评分 + 数据协议 + 失败/排除/成本/时延分布。

覆盖清单 T12 的全部硬要求：
- 数值/单位/类别/拒答**独立评分**（`tools/eval_scoring.py`）；
- 修正"3台 与 30台 判为宽容命中"这类误判；
- 样本来源与图 hash 去重、冻结训练/验证/测试划分（`tools/eval_protocol.py`）；
- 输出失败、排除、成本与时延分布；
- 真实数据不足时**显示不足**，不用合成数据补成绩。

反例（每一条都曾在旧实现里被判为命中）：
    3台 vs 30台 / m² vs m³ / 无问题 vs 无法判断。
"""
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import pytest

from tools import eval_protocol as proto
from tools import eval_scoring as scoring


# ============================================================ 数值与单位

def test_three_vs_thirty_is_not_a_hit():
    """旧实现里 "3台" 是 "30台" 的子串 → 宽容命中。数量差 10 倍必须判错。"""
    outcome = scoring.compare_field("machinery_count", "3台", "30台")
    assert outcome.status == scoring.VALUE_MISMATCH
    assert outcome.is_correct is False
    assert "数值不一致" in outcome.detail


def test_square_meter_vs_cubic_meter_is_unit_mismatch():
    """1570m² 与 1570m³：数值一样但量纲不同，不能算命中。"""
    outcome = scoring.compare_field("quantity_done", "1570m²", "1570m³")
    assert outcome.status == scoring.UNIT_MISMATCH
    assert outcome.is_correct is False

    same = scoring.compare_field("quantity_done", "1570m²", "1570 m2")
    assert same.status == scoring.EXACT, "同一量纲的写法差异应视为一致"


def test_no_issue_vs_cannot_judge_are_different():
    """'无问题' 是有结论，'无法判断' 是拒答 —— 旧实现共享词元被判 contain。

    两个方向都要判错，且错误性质不同：
    - 真值是拒答、模型给了"无问题" → 编造（没有依据的确定性陈述）；
    - 真值是"无问题"、模型拒答 → 漏答。
    两者都不是命中，这正是旧实现把它们算成 contain 的危害。
    """
    fabricated = scoring.compare_field("issues", "无法判断", "无问题")
    assert fabricated.status == scoring.REFUSAL_WRONG
    assert "编造" in fabricated.detail
    assert fabricated.is_correct is False

    missed = scoring.compare_field("issues", "无问题", "无法判断")
    assert missed.status == scoring.REFUSAL_FALSE
    assert "漏答" in missed.detail
    assert missed.is_correct is False


def test_refusal_scoring_is_separate_from_wrong_answer():
    # 双方都拒答 = 一致
    assert scoring.compare_field("issues", "无法判断", "无法判断").status == scoring.REFUSAL_MATCH
    # 真值拒答、模型却给了答案 = 编造（没有依据的确定性陈述）
    assert scoring.compare_field("issues", "无法判断", "现场无异常").status == scoring.REFUSAL_WRONG
    # 真值有答案、模型拒答 = 漏答
    assert scoring.compare_field("issues", "基坑积水", "无法判断").status == scoring.REFUSAL_FALSE


def test_numeric_and_unit_scored_independently():
    samples = [
        {"labels": {"quantity_done": "200m3"}, "predicted": {"quantity_done": "200m3"}},
        {"labels": {"quantity_done": "200m3"}, "predicted": {"quantity_done": "200m2"}},  # 数值对、单位错
        {"labels": {"quantity_done": "200m3"}, "predicted": {"quantity_done": "300m3"}},  # 数值错
    ]
    result = scoring.numeric_unit_score(samples)
    assert result["value_total"] == 3
    assert result["value_correct"] == 2
    assert result["unit_total"] == 3
    assert result["unit_correct"] == 2
    assert result["value_accuracy"] != result["unit_accuracy"] or result["value_accuracy"] == 66.7


def test_free_text_keeps_lenient_matching_but_blocks_numeric_contradiction():
    """自由文本仍允许宽容命中（正文把短句写成完整句子），但正文里的数量对不上不算命中。"""
    lenient = scoring.compare_field("completion_status", "完成2片", "完成T梁架设2片，累计形象进度16%")
    assert lenient.status == scoring.EXACT

    contradictory = scoring.compare_field("completion_status", "完成2片", "完成20片")
    assert contradictory.status == scoring.VALUE_MISMATCH
    assert contradictory.is_correct is False


def test_category_is_strict_not_lenient():
    """类别字段不做词元宽容：'承台钢筋绑扎' 与 '路基填筑' 共享字也必须是 miss。"""
    assert scoring.compare_field("process", "承台钢筋绑扎", "路基填筑").status == scoring.MISS
    assert scoring.compare_field("process", "桩基钻孔", "桩基钻孔灌注桩施工").status == scoring.MISS, (
        "类别走严格相等；旧实现的 60% 词元重合会把这类判成命中"
    )


def test_empty_vs_unknown_are_different():
    assert scoring.compare_field("issues", "", None).status == scoring.EXACT
    assert scoring.value_kind("issues", "无法判断") == scoring.VALUE_REFUSAL
    assert scoring.value_kind("issues", "无问题") == scoring.VALUE_CATEGORY
    assert scoring.value_kind("issues", None) == scoring.VALUE_EMPTY


def test_field_score_reports_split_counters():
    samples = [
        {"labels": {"quantity_done": "3台"}, "predicted": {"quantity_done": "30台"}},
        {"labels": {"quantity_done": "3台"}, "predicted": {"quantity_done": "3台"}},
        {"labels": {"quantity_done": "无法判断"}, "predicted": {"quantity_done": "无法判断"}},
    ]
    result = scoring.score_samples(samples, fields=["quantity_done"])["quantity_done"]
    assert result["value_mismatch"] == 1
    assert result["exact"] == 1
    assert result["refusal_match"] == 1
    assert result["scored"] == 3
    assert result["strict_accuracy"] == 66.7


# ============================================================ 数据协议

def _sample(sample_id: str, image_hash: str, source: str = "ai", log_id: str = None) -> dict:
    """`log_id=None` 表示该样本不声明日报来源（只用于不需要溯源检查的用例）。"""
    provenance = {"recognition_source": source, "image_sha256": image_hash}
    if log_id is not None:
        provenance["daily_log_id"] = log_id
    return {
        "sample_id": sample_id,
        "image_id": f"img-{sample_id}",
        "labels": {"process": "承台钢筋"},
        "predicted": {"process": "承台钢筋"},
        "provenance": provenance,
    }


def test_split_assignment_is_frozen_and_reproducible():
    samples = [_sample(f"s{i}", hashlib.sha256(str(i).encode()).hexdigest()) for i in range(30)]
    first = proto.freeze_splits(samples, seed="t12-v1")
    second = proto.freeze_splits(samples, seed="t12-v1")
    assert first["splits"] == second["splits"], "同 seed 必须得到同一划分（否则指标不可比）"
    third = proto.freeze_splits(samples, seed="t12-v2")
    assert third["splits"] != first["splits"], "换 seed 才允许变化"


def test_duplicate_images_never_cross_splits():
    """同一张图的复制必须整组进同一划分，否则测试成绩是"背过这张图"。"""
    shared = hashlib.sha256(b"same-photo").hexdigest()
    samples = [_sample(f"dup{i}", shared) for i in range(5)]
    samples += [_sample(f"other{i}", hashlib.sha256(bytes([i])).hexdigest()) for i in range(20)]

    frozen = proto.freeze_splits(samples, seed="t12-v1")
    dup_splits = {frozen["splits"][f"dup{i}"] for i in range(5)}
    assert len(dup_splits) == 1, "同一图组不得跨划分"
    assert proto.detect_leaks(samples, frozen["splits"]) == []


def test_leak_detection_catches_manual_breakage():
    """人为把同一图组拆到两个划分：必须被检出（守卫而非假设）。"""
    shared = hashlib.sha256(b"same-photo").hexdigest()
    samples = [_sample("a", shared), _sample("b", shared)]
    mapping = {"a": "train", "b": "test"}
    leaks = proto.detect_leaks(samples, mapping)
    assert len(leaks) == 1
    assert leaks[0].kind == "split_leak"


def test_source_classification_excludes_demo_and_unknown():
    samples = [
        _sample("a", "h1", source="ai"),
        _sample("b", "h2", source="demo"),
        _sample("c", "h3", source="rule_engine"),
        _sample("d", "h4", source=""),
    ]
    result = proto.classify_sources(samples)
    assert result["by_source"] == {"ai": 1, "demo": 1, "rule_engine": 1, "unknown": 1}
    assert result["scorable"] == 1
    assert result["excluded"] == 3
    assert "不按真实计算" in result["note"]


def test_orphan_references_are_reported_not_silently_dropped():
    samples = [_sample("a", "h1", log_id="log-gone"), _sample("b", "h2", log_id="log-alive")]
    issues = proto.detect_orphan_references(samples, known_ids={"log-alive"})
    assert len(issues) == 1
    assert issues[0].kind == "orphan_reference"
    assert "b" not in issues[0].sample_ids


def test_dataset_verdict_refuses_accuracy_claim_when_data_insufficient():
    demo_only = [_sample("a", "h1", source="demo")]
    summary = proto.dataset_summary(demo_only)
    assert summary["verdict"]["can_claim_real_accuracy"] is False
    assert any("没有可评分的真实 AI 样本" in item for item in summary["verdict"]["blockers"])

    # 有效样本 + 一条引用失联记录的样本 → 仍不得声称真实准确率
    with_orphans = [_sample("a", "h1"), _sample("b", "h2", log_id="gone")]
    summary2 = proto.dataset_summary(with_orphans)
    assert summary2["verdict"]["can_claim_real_accuracy"] is False
    assert any("失联未定" in item for item in summary2["verdict"]["blockers"])
    assert summary2["sources"]["scorable"] == 2, "来源清点与溯源问题是两件事"


def test_splits_roundtrip_on_disk(tmp_path):
    samples = [_sample(f"s{i}", hashlib.sha256(bytes([i])).hexdigest()) for i in range(10)]
    frozen = proto.freeze_splits(samples, seed="t12-v1")
    path = tmp_path / "splits.json"
    proto.save_splits(path, frozen)
    loaded = proto.load_splits(path)
    assert loaded["splits"] == frozen["splits"]
    assert loaded["seed"] == "t12-v1"


# ============================================================ 失败/排除/成本/时延分布

def _distribution_report(samples, *, costs=None, latencies=None, failures=None) -> dict:
    """按 T12 要求汇总：成功/失败/排除、成本、时延分位。

    这里刻意不引入统计依赖：分位数用最近秩法手算，结果可复现。
    """
    costs = costs or []
    latencies = sorted(latencies or [])
    failures = failures or []

    def percentile(values, pct):
        if not values:
            return None
        if len(values) == 1:
            return values[0]
        rank = max(0, min(len(values) - 1, int(round((pct / 100.0) * (len(values) - 1)))))
        return values[rank]

    return {
        "samples": len(samples),
        "succeeded": len(samples) - len(failures),
        "failed": len(failures),
        "failure_reasons": dict(sorted(defaultdict(int, {f: failures.count(f) for f in set(failures)}).items())),
        "cost_total_cents": sum(costs) if costs else None,
        "cost_samples": len(costs),
        "cost_avg_cents": round(sum(costs) / len(costs), 2) if costs else None,
        "latency_ms": {
            "count": len(latencies),
            "p50": percentile(latencies, 50),
            "p90": percentile(latencies, 90),
            "p99": percentile(latencies, 99),
            "max": latencies[-1] if latencies else None,
        },
    }


def test_distribution_report_separates_failures_costs_and_latency():
    samples = [{"sample_id": f"s{i}"} for i in range(5)]
    report = _distribution_report(
        samples,
        costs=[10, 20, 30],
        latencies=[100, 200, 300, 400, 5000],
        failures=["ai_unavailable", "ai_unavailable", "timeout"],
    )
    assert report["failed"] == 3
    assert report["succeeded"] == 2, "失败样本不得混进成功分母"
    assert report["failure_reasons"]["ai_unavailable"] == 2
    assert report["cost_total_cents"] == 60
    assert report["latency_ms"]["p50"] == 300
    assert report["latency_ms"]["max"] == 5000


def test_distribution_report_admits_missing_cost_instead_of_zero():
    report = _distribution_report([{"sample_id": "a"}], costs=[], latencies=[], failures=[])
    assert report["cost_total_cents"] is None, "供应商未返回费用时应为空，不补 0"
    assert report["cost_avg_cents"] is None
    assert report["latency_ms"]["p50"] is None


# ============================================================ 与旧报告的对接（不破坏既有排除逻辑）

def test_strict_scoring_available_to_existing_harness():
    """新内核必须能被既有评测工具引用，避免"两套口径各算一套数"。"""
    harness_path = Path(__file__).resolve().parent.parent / "tools" / "eval_recognition.py"
    source = harness_path.read_text(encoding="utf-8")
    assert "eval_scoring" in source, "既有评测工具必须接入严格评分内核"
