"""隔离合成 Excel 行，覆盖建议与确认共用的部位、工序、单位、分段边界。"""
import pytest

from app.services.xlsx_location import check, overlap, scope

PILE = dict(area="LOT1", location="3#墩", content="桩基钻孔", unit="根")
PIER3 = dict(code="A1010", name="3#墩桩基施工", wbs_path="示例大桥 / 3#墩")
ROAD = dict(area="LOT1", location="CH1+000-CH1+100", content="路基填砂", unit="米")
FILL = dict(code="A3020", name="Subgrade Fill CH1+000-CH1+100", unit="m")


def part(location, unit="m", qty=60):
    return dict(location=location, unit=unit, qty=qty, evidence="合成分段量测记录")


@pytest.mark.parametrize("where", [
    "3#墩", "3号墩", "3＃", "3号", "Pier 3", "PIER No. 03", "Pier #3", "3墩", "墩号：3", "Pier-03", "#3",
])
def test_pier_is_not_a_substring(where):
    row = {**PILE, "location": where}
    assert check(row, PIER3) == ""
    assert check(row, {"name": "Pier 03 Bored Pile Construction", "unit": "No."}) == ""
    for name in ("13#墩桩基钻孔", "Pier 13 Pile drilling", "Pier 30 Pile drilling", "3号墩及13号墩 桩基施工", "桩基施工"):
        assert check(row, {"name": name})


def test_pier_checks_every_column_and_wbs():
    assert check(PILE, {"name": "Pile drilling", "wbs_path": "LOT1 / Pier 03"}) == ""
    assert check({**PILE, "location": "", "content": "桩基钻孔\nPier 03"}, PIER3) == ""
    assert check({**PILE, "content": "桩基钻孔\nPier 13"}, PIER3)
    assert check({**PILE, "area": "LOT2 / Pier 13"}, PIER3)
    assert check(PILE, {**PIER3, "wbs_path": "Pier 13"})
    assert check(PILE, {**PIER3, "wbs_path": "LOT2 / 3#墩"})
    assert check({**PILE, "location": "3#墩 左幅"}, {**PIER3, "wbs_path": "RHS / Pier 3"})
    assert check({**PILE, "location": "Pier 3 and 13"}, PIER3)
    assert check({**PILE, "location": "13、3号墩"}, PIER3)
    for extra in ("Pier-13", "墩号13", "#13"):
        assert check({**PILE, "location": f"3#墩和{extra}"}, PIER3)
    row = {**PILE, "location": "3#墩、13#墩"}
    assert check(row, PIER3)
    assert check(row, PIER3, part("Pier 3", "根")) == ""
    assert check(row, PIER3, part("Pier 13", "根"))


def test_same_task_at_different_named_sites():
    for source, target in [("东桥", "西桥"), ("乙区", "甲区"), ("A区", "AA区")]:
        row = {**PILE, "location": source}
        assert check(row, {"name": f"{target}桩基钻孔"})
        assert check(row, {"name": "桩基钻孔"})
        assert check(row, {"name": f"{source}桩基钻孔"}) == ""
        assert check(row, {"name": "Pile drilling", "wbs_path": f"LOT1 / {source}"}) == ""
    assert check({**PILE, "location": "左幅"}, {"name": "LHS Pile drilling"}) == ""
    assert check({**PILE, "location": "左幅"}, {"name": "RHS Pile drilling"})


@pytest.mark.parametrize("location", [
    "CH1+020-CH1+040", "ch1+040 至 ch1+020", "K1+020.45~1+040", "CH 1+020 to CH 1+040",
    "CH1+020－CH1+040", "CH1+020 — CH1+040", "CH1+020.123", "CH 1+020\n至\nCH 1+040",
    "CH1+020toCH1+040",
])
def test_range_equivalent_numbers(location):
    row = {**ROAD, "location": location}
    assert check(row, FILL) == ""
    assert check({**row, "content": f"路基填筑\n{location}"}, FILL) == ""
    assert check({**row, "content": "路基填砂\nCH3+030-CH3+050"}, FILL)
    assert check(row, {"name": "Subgrade Fill CH3+000-CH3+500"})


@pytest.mark.parametrize("location", [
    "CH1+000-CH1+101", "CH0+999.999-CH1+000", "CH1+001\nCH1+090",
    "CH1+010-CH1+050 / CH1+060-CH1+100", "CH1+020, CH1+040", "CH1+030\nCH3",
    "CH1+020-CH3+050", "CH1+020-CH1+1000", "CH1+020-CH1+", "CH1+020-CH1+100.001",
    "CH1+020-CH1+040 13#墩", "", "CH1", "CH1+000-100", "CH1+010~200",
])
def test_never_infer_coverage(location):
    assert check({**ROAD, "location": location}, FILL)


def test_must_cover_from_one_activity_and_one_source_range():
    original = {**ROAD, "content": "路基填砂\nCH3+000-CH3+100"}
    first = {**FILL, "name": "Subgrade Fill CH1+000-CH1+060"}
    last = {**FILL, "name": "Subgrade Fill CH3+000-CH3+040"}
    assert check(original, first)
    assert check(original, first, part("K1+000-1+060")) == ""
    assert check(original, last, part("K3+000-3+040", qty=40)) == ""
    assert check(original, first, part("K1+000-1+061"))
    assert check(original, last, part("K1+000-1+040"))
    assert check(original, first, part("K1+000-1+010\nCH3+000-CH3+040"))
    wide = {"name": "路基填筑 CH0+000-CH5+000"}
    assert check(original, wide, part("CH1+050-CH3+000"))
    assert check(original, wide, part("CH3+000-CH3+101"))
    assert check(original, wide, part("CH0+000-CH0+040"))
    assert check(original, {"name": "路基填筑"}, part("CH1+000-CH1+040"))
    assert check(original, first, part(""))
    assert check(original, first, part("项目东侧"))
    assert check({**ROAD, "location": "CH1+000，CH1+100"}, FILL, part("K1+000-1+060"))
    assert check({**ROAD, "location": ""}, first, part("K1+000-1+060")) == ""
    assert check({**ROAD, "location": ""}, first)
    assert check(ROAD, {**FILL, "wbs_path": "CH3+000-CH3+250"})
    assert check(ROAD, {**FILL, "wbs_path": "LOT1 / CH1"}) == ""
    assert check(ROAD, {**FILL, "wbs_path": "LOT1 / CH13"})


@pytest.mark.parametrize("a,b,expected", [
    ("CH1+000-CH1+060", "CH1+060-CH1+100", False),
    ("CH1+000-CH1+060", "CH1+059.999-CH1+100", True),
    ("CH1+000-CH1+060", "K1+060 至 1+000", True),
    ("CH1+000-CH1+060", "CH1+020-CH1+030", True),
    ("CH1+000-CH1+060", "CH1+030", True),
    ("CH1+000", "K1+000", True),
    ("CH1+000-CH1+060", "CH3+000-CH3+060", False),
    ("3#墩", "Pier 03", True), ("3#墩", "Pier 13", False),
])
def test_repeated_or_overlapping_parts(a, b, expected):
    assert overlap(a, b) is expected
    assert overlap(b, a) is expected


def test_explicit_unit_preserved_no_conversion():
    for original, target in [("m³", "方"), ("m^2", "㎡"), ("m2", "平方米"), ("t", "吨"), ("根", "Nos")]:
        assert check({**ROAD, "unit": original}, {**FILL, "unit": target}) == ""
    for unit in (None, "", "未知", "-", "m3?", "米/方"):
        assert check({**ROAD, "unit": unit}, {"name": FILL["name"]})
    for target in ("桶?", "km", "m2", "方", "No."):
        assert check(ROAD, {**FILL, "unit": target})
    assert check(PILE, {**PIER3, "unit": "片"})
    assert check(ROAD, FILL, part("CH1+000-1+060", "m²"))
    assert check(ROAD, FILL, part("CH1+000-1+060", ""))
    assert check(ROAD, FILL, part("CH1+000-1+060")) == ""


def test_reject_obvious_mismatch_even_at_same_location():
    for name in ("3#墩承台钢筋绑扎", "Pier 3 Pile Cap", "3#墩墩身施工", "3#墩路基填筑", "Pier 3 pile concreting"):
        assert check(PILE, {"name": name})
    assert check({**PILE, "content": "承台钢筋绑扎"}, {"name": "3#墩承台混凝土浇筑"})
    assert check(ROAD, {"name": "路基土方开挖 CH1+000-CH1+100"})
    assert check(ROAD, {"name": "Subgrade excavation CH1+000-CH1+100"})
    assert check(ROAD, {"name": "路基填筑 CH1+000-CH1+100"}) == ""


def test_length_is_an_upper_bound_only_for_metres():
    assert check(ROAD, FILL, part("CH1+000-1+059.999"))
    assert check(ROAD, FILL, part("CH1+000-1+060")) == ""
    assert check(ROAD, FILL, part("CH1+060-1+100", qty=40)) == ""
    assert check(ROAD, FILL, part("CH1+000-1+060", qty="40.5")) == ""
    assert check(ROAD, FILL, part("CH1+060-1+100", qty=50))
    assert check({**ROAD, "unit": "m³"}, {**FILL, "unit": "m3"}, part("CH1+000-1+040", "方")) == ""


@pytest.mark.parametrize("suffix", ["(m)", "（米）", "[m]", "[Unit: m]"])
def test_unit_in_activity_title(suffix):
    target = {"name": FILL["name"] + suffix}
    assert check(ROAD, target) == ""
    assert check({**ROAD, "unit": "m³"}, target)
    assert check(ROAD, {**target, "unit": "方"})
    assert check(ROAD, {**FILL, "name": FILL["name"] + "（m³）"})
    assert check(ROAD, {**FILL, "name": FILL["name"] + "（单位：未知）"})
    assert check({**ROAD, "unit": "m³"}, {"name": FILL["name"] + "（m³）"}) == ""


def test_scope_respects_original_grants_and_numeric_boundaries():
    for selector in ("", "3#墩", "示例大桥", "A1", "A1010", "路基，3#墩"):
        assert scope(PIER3, selector)
    assert not scope(PIER3, "13#墩")
    assert not scope(PIER3, "4#墩")
    assert not scope({**PIER3, "name": "Pier 13 Piling"}, "3#墩")
    assert not scope({"name": "3#墩施工", "wbs_path": "桥梁"}, "3#墩")
    for selector, good, bad in [
        ("3#墩", "大桥 / 3#墩", "大桥 / 13#墩"),
        ("3号", "3号墩", "13号墩"),
        ("Pier 3", "Pier 3", "Pier 30"),
        ("CH1", "CH1+000-CH1+100", "CH13+000-CH13+100"),
        ("K1", "K1+000-K1+100", "K13+000-K13+100"),
        ("LOT1", "路基/LOT1", "路基/LOT13"),
        ("CH1+000-CH1+100", "路基/CH1+000-CH1+100", "路基/CH1+000-CH1+100.5"),
    ]:
        assert scope({"wbs_path": good}, selector)
        assert not scope({"wbs_path": bad}, selector)
    assert not scope({"wbs_path": "CH1", "name": "Subgrade Fill CH13+000-CH13+100"}, "CH1")
    assert not scope({"wbs_path": "CH1", "name": "Subgrade Fill CH2+000"}, "CH1")
    assert scope({"wbs_path": "CH1", "name": "Subgrade Fill CH1+000-CH2+000"}, "CH1")
    assert not scope({"wbs_path": "CH1+000-CH1+100", "name": "Road CH1+000-CH1+150"}, "CH1+000-CH1+100")
    assert not scope({"code": "CH13X"}, "CH1")
    assert scope({"wbs_path": "路基工程"}, "桥梁,路基")


def test_p6_keeps_code_prefix_grants():
    from app.services.p6 import in_scope

    assert in_scope(PIER3, "A1")
    assert in_scope(PIER3, "A2，A101")
    assert not in_scope(PIER3, "A2")
    assert not in_scope({"code": "A1010", "wbs_path": "桥梁 / 13#墩"}, "3#墩")
