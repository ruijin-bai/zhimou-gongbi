"""资源汇总解析单测：人员/机械/材料的文本 → 汇总值。

这些断言都是现场真实写法（日报是自由文本，格式不可控）。
"""
from datetime import date

import pytest

from app.utils.resource_aggregate import (
    aggregate_materials,
    aggregate_personnel,
    format_machinery,
    machinery_stats,
    parse_machinery,
)


class _Log:
    def __init__(self, d, personnel=None, personnel_count=None, machinery=None, machinery_count=None, materials=None):
        self.date = d
        self.personnel = personnel
        self.personnel_count = personnel_count
        self.machinery = machinery
        self.machinery_count = machinery_count
        self.materials = materials


def test_parse_machinery_common_formats():
    assert parse_machinery("塔吊×2，混凝土泵车×2，龙门吊×1") == {"塔吊": 2, "混凝土泵车": 2, "龙门吊": 1}
    assert parse_machinery("泥浆泵×1，旋挖钻机×1，汽车吊×1、自卸车×1") == {
        "泥浆泵": 1, "旋挖钻机": 1, "汽车吊": 1, "自卸车": 1,
    }
    assert parse_machinery("汽车吊1台") == {"汽车吊": 1}
    # 空格分隔的多个设备必须被拆开
    assert parse_machinery("混凝土泵车x2 龙门吊×1") == {"混凝土泵车": 2, "龙门吊": 1}
    # 无台数视为 1 台
    assert parse_machinery("挖掘机") == {"挖掘机": 1}
    assert parse_machinery("无") == {}
    assert parse_machinery(None) == {}


def test_machinery_same_device_merged_not_repeated():
    """同一设备绝不允许出现两个数量（原文「…龙门吊×1；龙门吊×2」）。"""
    logs = [
        _Log(date(2026, 6, 15), machinery="混凝土泵车×2，龙门吊×2，塔吊×1"),
        _Log(date(2026, 6, 18), machinery="龙门吊×2"),
    ]
    stats = machinery_stats(logs)
    assert stats["devices"] == {"混凝土泵车": {"shifts": 2, "peak": 2, "peak_date": date(2026, 6, 15)},
                                "龙门吊": {"shifts": 4, "peak": 2, "peak_date": date(2026, 6, 15)},
                                "塔吊": {"shifts": 1, "peak": 1, "peak_date": date(2026, 6, 15)}}
    assert stats["total_shifts"] == 7
    assert stats["peak"] == 5
    text = format_machinery(stats)
    assert "龙门吊 4 台班" in text
    assert text.count("龙门吊") == 1


def test_machinery_falls_back_to_structured_count():
    logs = [_Log(date(2026, 6, 15), machinery=None, machinery_count=3),
            _Log(date(2026, 6, 16), machinery="", machinery_count=2)]
    stats = machinery_stats(logs)
    assert stats["total_shifts"] == 5
    assert stats["devices"] == {}
    assert "未拆分设备" in format_machinery(stats)


def test_machinery_empty_returns_none():
    assert machinery_stats([]) is None
    assert format_machinery(None) is None


def test_personnel_daily_peak_total_and_missing_days():
    logs = [
        _Log(date(2026, 6, 15), personnel="施工组12人", personnel_count=12),
        _Log(date(2026, 6, 18), personnel="施工组22人、技术员1人", personnel_count=22),
        _Log(date(2026, 6, 19), personnel="施工组20人", personnel_count=None),
    ]
    text = aggregate_personnel(logs)
    assert "合计 34 人天" in text
    assert "日均 17" in text
    assert "峰值 22 人（2026-06-18）" in text
    assert "施工组、技术员" in text
    assert "1 天日报未填人数" in text  # 缺填不是 0 人


def test_personnel_without_counts_does_not_fake_zero():
    logs = [_Log(date(2026, 6, 15), personnel="施工组12人", personnel_count=None)]
    text = aggregate_personnel(logs)
    assert "涉及班组：施工组" in text
    assert "无法汇总人天" in text
    assert aggregate_personnel([_Log(date(2026, 6, 15))]) is None


def test_materials_distinguishes_quantity_from_material():
    """日报「材料使用」栏常被填成工程量，必须识别出来，不能当材料报出去。"""
    text, kind = aggregate_materials(["110 m³", "46 m³"])
    assert kind == "quantity"
    assert "m³ 156" in text

    text, kind = aggregate_materials(["钢筋 2t", "水泥 10 袋"])
    assert kind == "material"
    assert "钢筋 2t" in text

    text, kind = aggregate_materials(["钢筋 2t", "51 m³"])
    assert kind == "mixed"

    assert aggregate_materials(["无", None]) == (None, None)
