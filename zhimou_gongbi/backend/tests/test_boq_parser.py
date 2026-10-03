"""工程量清单层级解析回归测试。"""

from app.services.boq_service import _parse_hierarchical_sheet


def test_item_based_boq_keeps_bridge_headings_as_structure_nodes():
    """桥名及 0 金额的小标题不能被识别为可填报分项。"""
    rows = [
        ["PROJECT LOT1"],
        ["MAIN LINE-LOT1"],
        ["BILL NO. 6: BRIDGES(MAIN LINE)"],
        ["ITEM", "DESCRIPTION", "UNIT", "QUANTITY", "RATE"],
        [None, "6b Lagoon Bridge", None, None, None],
        [None, "EXCAVATION AND EARTHWORKS", None, None, 0],
        ["6b.01", "Excavate foundations", "m³", 100, 10],
        [None, "BORED PILES", None, None, 0],
        ["6b.02", "Construct bored piles", "m", 50, 20],
        ["TOTAL OF BILL NO. 6", None, None, None, 3000],
    ]
    cols = {"code": 0, "name": 1, "unit": 2, "qty": 3, "price": 4}

    items = _parse_hierarchical_sheet(rows, 3, cols, "LOT1", "LOT1")
    by_name = {item["name"]: item for item in items}

    assert by_name["6b Lagoon Bridge"]["node_type"] == "unit"
    assert by_name["EXCAVATION AND EARTHWORKS"]["node_type"] == "division"
    assert by_name["BORED PILES"]["node_type"] == "division"
    assert by_name["Excavate foundations"]["node_type"] == "subdivision"
    assert by_name["Construct bored piles"]["node_type"] == "subdivision"
    assert by_name["Excavate foundations"]["parent_code"] == by_name["EXCAVATION AND EARTHWORKS"]["code"]
    assert by_name["Construct bored piles"]["parent_code"] == by_name["BORED PILES"]["code"]
    assert "TOTAL OF BILL NO. 6" not in by_name
