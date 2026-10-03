"""XER 解析器单元测试（纯标准库，无第三方依赖）。

重点验证：
- 表/字段/记录结构正确解析，不依赖字段白名单；
- 编码自动探测（UTF-8 / UTF-8-BOM / UTF-16LE-BOM）；
- WBS 路径拼装；
- 日期解析失败返回 None 而非抛异常。
"""
import codecs
from datetime import datetime
from pathlib import Path

import pytest

from app.utils.xer_parser import (
    build_wbs_path,
    decode_xer_bytes,
    grab,
    parse_p6_date,
    parse_p6_datetime,
    parse_xer,
)

FIXTURE = Path(__file__).parent / "fixtures" / "leki_sample.xer"


def test_parse_fixture_structure():
    text = FIXTURE.read_text(encoding="utf-8")
    tables = parse_xer(text)
    assert "PROJECT" in tables
    assert "PROJWBS" in tables
    assert "TASK" in tables
    assert len(tables["TASK"]) == 5
    assert len(tables["PROJWBS"]) == 4

    task = tables["TASK"][0]
    # 字段名 -> 原样字符串
    assert task["task_code"] == "A1010"
    assert task["task_name"] == "Earthwork Excavation"
    # 字段缺失返回 None
    assert grab(task, "nonexistent_field") is None


def test_parse_handles_empty_parent_wbs():
    tables = parse_xer(
        "%T\tPROJWBS\n"
        "%F\twbs_id\tparent_wbs_id\tproj_id\twbs_name\n"
        "%R\t10\t\tP1\tRoot\n"
        "%R\t20\t10\tP1\tChild\n"
        "%E\tPROJWBS\n"
    )
    assert tables["PROJWBS"][0]["parent_wbs_id"] == ""


def test_build_wbs_path():
    tables = parse_xer(FIXTURE.read_text(encoding="utf-8"))
    paths = build_wbs_path(tables["PROJWBS"])
    # wbs_id=30 (Pile Foundation) 应拼出完整路径
    assert paths["30"] == "Lekki Road / Bridge / Pile Foundation"
    assert paths["20"] == "Lekki Road / Bridge"
    assert paths["10"] == "Lekki Road"


def test_build_wbs_path_with_unknown_field_names():
    """字段名不同时仍能拼路径（兼容不同 P6 语言/版本）。"""
    wbs = [
        {"wbs_id": "a", "parent_wbs_id": "", "wbs_short_name": "Top"},
        {"wbs_id": "b", "parent_wbs_id": "a", "wbs_short_name": "Sub"},
    ]
    paths = build_wbs_path(wbs)
    assert paths["b"] == "Top / Sub"


def test_parse_p6_datetime_formats():
    assert parse_p6_datetime("2026-03-01 08:00") == datetime(2026, 3, 1, 8, 0)
    assert parse_p6_datetime("2026-03-01") == datetime(2026, 3, 1)
    assert parse_p6_datetime("") is None
    assert parse_p6_date("2026-03-01 08:00").isoformat() == "2026-03-01"
    # 非法日期不抛异常，返回 None
    assert parse_p6_datetime("not-a-date") is None


def test_decode_utf8_bom():
    raw = codecs.BOM_UTF8 + "hello".encode("utf-8")
    assert decode_xer_bytes(raw) == "hello"


def test_decode_utf16le_bom():
    raw = codecs.BOM_UTF16_LE + "任务\tA1010".encode("utf-16-le")
    decoded = decode_xer_bytes(raw)
    assert "\t" in decoded
    assert "A1010" in decoded


def test_parse_utf16le_bytes():
    content = (
        "%T\tTASK\n%F\ttask_id\ttask_code\n%R\t1\tA1010\n%E\tTASK\n"
    ).encode("utf-16-le")
    raw = codecs.BOM_UTF16_LE + content
    tables = parse_xer(decode_xer_bytes(raw))
    assert tables["TASK"][0]["task_code"] == "A1010"


def test_grab_tries_candidates():
    rec = {"a": "", "b": "value"}
    assert grab(rec, "a", "b") == "value"
    assert grab({}, "x") is None
