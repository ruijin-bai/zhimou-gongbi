"""全程使用临时项目、合成日报和合成计划。逐条核定时按原表行冻结来源。"""
from contextlib import closing
from datetime import timedelta
from io import BytesIO

import openpyxl
import pytest

from app import db
from app.services import field_efficiency, logs, p6, slow_diag
from conftest import login, sample_xer
from test_daily_chain import DAY, draft, ok, submit
from test_roles import _add
from test_weekly import LAST_MON, _weekly_project
from test_xlsx_daily import _upload, book


@pytest.fixture
def road(env):
    _add(env, "eng", "eng_sup", "核量主管")
    _add(env, "road", "tech", "核量员", "甲队", "路基")
    data = sample_xer(data_date=(LAST_MON - timedelta(days=1)).isoformat()).decode()
    data = data.replace("路基土方开挖", "路基填砂 CH1+000-CH1+060 (m)").replace(
        "路基填筑\t", "路基填砂 CH1+060-CH1+100 (m)\t")
    eng = login("eng")
    ok(eng.post("/api/p6/import", files={"file": ("test.xer", data.encode())}))
    with closing(db.connect()) as c:
        yield login("road"), eng, c, env["project_id"]


def upload(tech, *lines, merge=False):
    wb = openpyxl.load_workbook(BytesIO(book(day=DAY)))
    ws = wb.active
    ws.unmerge_cells("B14:B15")
    ws.delete_rows(13, 8)
    ws["A7"] = ws["A8"] = None
    for i, (start, end, qty, unit) in enumerate(lines, 1):
        ws.append([i, "LOT1", "路基填砂", unit, 100, f"CH1+{start:03d}-CH1+{end:03d}", qty])
    if merge:
        ws.merge_cells("D13:D14")
    ws.append(["明日施工计划/Tomorrow's Construction Plan"])
    buf = BytesIO()
    wb.save(buf)
    preview = ok(_upload(tech, buf.getvalue()))
    return "/api/logs/xlsx/" + str(preview["import_id"]), preview["parsed"]["rows"]


def confirm(tech, url, *choices, **kw):
    return tech.post(url + "/confirm", json=dict(log_date=DAY, decisions=choices, **kw))


def part(a=0, b=60, qty=60, code="A3010", proof="复测单 01"):
    return dict(activity_code=code, unit="m", qty=qty, location=f"CH1+{a:03d}-CH1+{b:03d}", evidence=proof)


def split(*parts):
    return dict(i=0, action="split", segments=parts)


def whole(i=0):
    return dict(i=i, action="p6", activity_code="A3010")


def review(eng, log_id, action="approve"):
    url = "/api/logs/" + str(log_id)
    version = ok(eng.get(url))["version"]
    return ok(eng.post(url + "/review", json={"version": version, "action": action, "note": "核对复测单"}))


def test_split_refuses_excess_conflict_or_missing_proof_and_preserves_draft(road):
    t, _, c, _ = road
    url, rows = upload(t, (0, 100, 100, "m"))
    assert not rows[0]["candidates"] and rows[0]["review_reason"]
    for decision in (whole(), split(), split(part(proof=" ")), split(part(), part(60, 100, 50, "A3020")),
                     split(part(0, 35, 30), part(30, 60, 30)), split(part(60, 100, 40)),
                     split({**part(), "unit": "m3"}), split(part(qty=True)), split(part(qty=-1))):
        assert confirm(t, url, decision).status_code == 400
    assert not db.all_(c, "SELECT id FROM logs")
    lid = ok(confirm(t, url, split(part())))["log_id"]
    day_url = f"/api/logs/{lid}"
    day = ok(t.get(day_url))
    original = day["content"]["progress"][0]
    assert "待核 40m" in day["excel_rows"]["A3010"][0]
    assert t.post(day_url + "/draft", json={"voice_text": "路基填筑"}).status_code == 409
    for change in (dict(qty=100), dict(activity_code="A3020"), dict(sources=[]), dict(unit="m³")):
        day["content"]["progress"] = [{**original, **change}]
        assert t.put(day_url, json={"version": day["version"], "content": day["content"]}).status_code in (400, 409)
    assert ok(t.get(day_url))["content"]["progress"] == [original]
    assert confirm(t, url, split(part())).status_code == 409
    assert ok(t.get(url))["revision"] == day["version"]


def test_same_code_daily_accounting_freezes_exact_row_and_counts_resources_once(road):
    t, eng, c, pid = road
    url, _ = upload(t, (0, 30, 30, "m"), (30, 60, 30, "m"))
    lid = ok(confirm(t, url, whole(), whole(1)))["log_id"]
    zero, _ = upload(t, (0, 5, 0, "m"))
    assert ok(confirm(t, zero, whole()))["log_id"] == lid
    day = ok(t.get(f"/api/logs/{lid}"))
    assert [r["qty"] for r in day["content"]["progress"]] == [30, 30, 0]
    ok(submit(t, day, None))
    review(eng, lid)
    facts = ok(eng.post("/api/reports", json=dict(kind="week", ref_date=DAY)))["facts"]
    rows = facts["field_index"]["entries"]
    assert len(rows) == 3 and [r["qty"] for r in rows] == [30, 30, 0]
    for entry, ref in zip(rows, ("#1 第13行", "#1 第14行", "#2 第13行")):
        assert len(entry["excel_rows"]) == 1 and ref in entry["excel_rows"][0]
    state = logs.progress_state(c, pid, p6.current_import(c, pid))["A3010"]
    assert state["reports"] == 1 and state["qty_approved"] == 60 and state["log_ids_approved"] == [lid]
    exported = openpyxl.load_workbook(BytesIO(eng.get("/api/p6/export-progress").content))["TASK"]
    entry = next(r for r in exported.rows if r[0].value == "A3010")
    assert entry[8].value == 1 and entry[6].comment.text.count("Excel #") == 3
    assert sum("Excel #" in x for x in logs.progress_sources(c, pid, DAY)["A3010"]) == 3
    current = field_efficiency.collect(c, pid, field_efficiency.periods(LAST_MON + timedelta(days=7)))[0]["rows"][0]["now"]
    assert (current["approved"], current["people"], current["machines"], current["rate"]) == (60, 42, 9, 1.428571)


def test_partial_cannot_be_completed_by_weekly_override_or_given_all_inputs(road, env):
    t, eng, c, pid = road
    _weekly_project(env)
    url, _ = upload(t, (0, 100, 100, "m"))
    lid = ok(confirm(t, url, split(part())))["log_id"]
    w = draft(t)
    assert submit(t, w, [dict(key="A3010", decision="modify", final=100, reason="补量")]).status_code == 400
    ok(submit(t, w, [dict(key="A3010", decision="confirm")]))
    review(eng, w["id"])
    assert lid in slow_diag.signals(c, pid, "A3010", DAY)["shared_log_ids"]
    current = field_efficiency.collect(c, pid, field_efficiency.periods(LAST_MON + timedelta(days=7)))[0]["rows"][0]["now"]
    assert current["approved"] == 60 and current["rate"] is None and current["people"] is None
    assert "待核" in str(current["reasons"])


def test_return_add_remaining_and_freeze_approved_sources(road, env):
    t, eng, c, _ = road
    _weekly_project(env)
    url, _ = upload(t, (0, 100, 100, "m"))
    lid = ok(confirm(t, url, split(part())))["log_id"]
    old = ok(t.get(url))["revision"]
    w = draft(t)
    ok(submit(t, w, [dict(key="A3010", decision="confirm")]))
    review(eng, w["id"], "return")
    assert ok(t.get(f"/api/logs/{lid}"))["status"] == "returned"
    decision = split(part(), part(60, 100, 40, "A3020", "复测单 02"))
    assert confirm(t, url, decision, revision=old).status_code == 409
    fresh = ok(t.get(url))["revision"]
    assert ok(confirm(t, url, decision, revision=fresh))["log_id"] == lid
    assert confirm(t, url, decision, revision=fresh).status_code == 409
    w = draft(t)
    ok(submit(t, w, [dict(key=k, decision="confirm") for k in ("A3010", "A3020")]))
    approved = review(eng, w["id"])
    assert [r["qty"] for r in logs.progress_rows_of(c, w["id"])["voided"]] == [60]
    f = ok(eng.post("/api/reports", json=dict(kind="week", ref_date=DAY)))["facts"]
    assert [(r["code"], r["qty"][0]["approved"]) for r in f["progress"]] == [("A3010", 60), ("A3020", 40)]
    for n, r in enumerate(f["field_index"]["entries"], 1):
        assert r["version"] == approved["version"] and r["days"] == [lid]
        assert len(r["excel_rows"]) == 1 and f"复测单 0{n}" in r["excel_rows"][0]
    assert not ok(t.get(url))["can_revise"]


def test_blank_nonnumeric_skip_and_merged_unit_have_distinct_meanings(road):
    t, _, _, _ = road
    url, rows = upload(t, (0, 10, 0, "m"), (10, 20, 10, None), (20, 30, None, "m"), (30, 40, "约8", "m"))
    assert not rows[1]["candidates"] and rows[1]["unit_inherited"]
    text = [dict(i=i, action="text") for i in (2, 3)]
    assert confirm(t, url, whole(), whole(1), *text).status_code == 400
    skip = dict(i=1, action="skip")
    for idx in (2, 3):
        attempt = [{**whole(i), "qty": 0} if idx == i else text[i-2] for i in (2, 3)]
        assert confirm(t, url, whole(), skip, *attempt).status_code == 400
    lid = ok(confirm(t, url, whole(), skip, *text))["log_id"]
    d = ok(t.get(f"/api/logs/{lid}"))
    assert [r["qty"] for r in d["content"]["progress"]] == [0]
    assert all(s in str(d["excel_rows"]["未计量"]) for s in ("未填", "约8", "主动跳过", "仅作文字"))
    _, merged = upload(t, (0, 10, 0, "m"), (10, 20, 10, None), merge=True)
    assert merged[1]["allowed_codes"] == ["A3010"] and not merged[1].get("unit_inherited")
