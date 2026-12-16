"""合成 Excel → 日报 → 周确认 → 核定、产值、预警、周报。只通过临时项目运行。"""
from datetime import timedelta
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app import db
from app.ai import log_agent, report_agent
from app.services import logs, output, reports
from conftest import login, sample_xer
from test_roles import _add
from test_weekly import LAST_MON, _weekly_project
from test_xlsx_daily import book, _upload

DAY = LAST_MON.isoformat()
END = (LAST_MON + timedelta(days=6)).isoformat()
CODE = "A1010"
CHOOSE = [{"key": CODE, "decision": "confirm"}]


def ok(response):
    assert response.status_code == 200, response.text[:400]
    return response.json()


def plan(eng):
    raw = sample_xer(data_date=(LAST_MON - timedelta(days=1)).isoformat(), progress={"M0000": 100, CODE: 10})
    return ok(eng.post("/api/p6/import", files={"file": ("plan.xer", raw)}))


def excel(tech, qty=2, day=DAY, code=CODE, raw=None):
    data = ok(_upload(tech, raw or book(day=day)))
    choices = [{"i": 0, "action": "p6", "activity_code": code, "qty": qty,
                "reason": "实测回单" if qty != data["parsed"]["rows"][0]["daily"] else ""},
               *({"i": n, "action": "skip"} for n in range(1, 4))]
    res = tech.post(f"/api/logs/xlsx/{data['import_id']}/confirm", json={"log_date": day, "decisions": choices})
    return data, res


def draft(tech, voice=""):
    w = ok(tech.post("/api/logs", json={"period": "week", "log_date": DAY}))
    return ok(tech.post(f"/api/logs/{w['id']}/draft", json={"voice_text": voice}))


def change(tech, lid, **changes):
    url = f"/api/logs/{lid}"
    day = ok(tech.get(url))
    day["content"]["progress"][0].update(changes)
    return ok(tech.put(url, json={"content": day["content"], "version": day["version"]}))


def submit(tech, w, decisions=CHOOSE):
    payload = {"version": w["version"]}
    if decisions is not None:
        payload["decisions"] = decisions
    return tech.post(f"/api/logs/{w['id']}/submit", json=payload)


@pytest.fixture
def case(env, request):
    _weekly_project(env)
    _add(env, "eng", "eng_sup", "工程主管")
    tech, eng = login("tech1"), login("eng")
    plan(eng)
    raw = book(day=DAY, original=getattr(request, "param", 2))
    data, res = excel(tech, raw=raw)
    data["test_raw"] = raw
    lid = ok(res)["log_id"]
    conn = db.connect()
    try:
        yield tech, eng, conn, lid, data
    finally:
        conn.close()


def revise(tech, data, qty):
    url = f"/api/logs/xlsx/{data['import_id']}"
    choices = [{"i": 0, "action": "p6", "activity_code": CODE, "qty": qty, "reason": "实测回单"},
               *({"i": n, "action": "skip"} for n in range(1, 4))]
    return tech.post(url + "/confirm", json={"log_date": DAY, "decisions": choices,
                                              "revision": ok(tech.get(url))["revision"]})


@pytest.mark.parametrize("case", [10], indirect=True)
@pytest.mark.parametrize("reason", ["edit", "replace", "add", "batch", "legacy"])
def test_week_draft_cannot_submit_stale_basis(case, reason):
    tech, eng, conn, lid, data = case
    w = draft(tech)
    if reason == "batch":
        plan(eng)  # 作业编码不变，计划已换批
    elif reason == "add":
        ok(excel(tech, 1, (LAST_MON + timedelta(days=1)).isoformat())[1])
    elif reason == "replace":
        assert excel(tech, 3, raw=data["test_raw"])[1].status_code == 409
        ok(revise(tech, data, 3))
    else:
        change(tech, lid, qty=3)
    stale = submit(tech, w, None if reason == "legacy" else CHOOSE)
    assert stale.status_code == 409 and "重新汇总" in stale.text
    assert not db.all_(conn, "SELECT * FROM log_progress")
    assert logs.get_log(conn, lid)["status"] == "draft"
    fresh = draft(tech)
    result = submit(tech, fresh)
    if reason == "batch":
        # 已换计划，重新汇总也不能自动把原 Excel 批次算进新计划。
        assert result.status_code == 409 and "计划已更新" in result.text
        assert not logs.progress_rows_of(conn, w["id"])["active"]
        assert logs.get_log(conn, lid)["status"] == "draft"
        return
    assert ok(result)["status"] == "submitted"
    assert [x["qty"] for x in logs.progress_rows_of(conn, w["id"])["active"]] == [3]


def test_week_rejects_late_model_response(case, monkeypatch):
    tech, eng, conn, lid, _ = case
    original = log_agent.mock_week

    def delayed(ctx):
        change(tech, lid, qty=5)
        return original(ctx)

    monkeypatch.setattr(log_agent, "mock_week", delayed)
    w = ok(tech.post("/api/logs", json={"period": "week", "log_date": DAY}))
    result = tech.post(f"/api/logs/{w['id']}/draft", json={"voice_text": ""})
    assert result.status_code == 409 and "重新汇总" in result.text
    assert not logs.get_log(conn, w["id"])["ai_draft_json"]


def test_unrelated_supplement_does_not_validate_excel_ratio(case, monkeypatch):
    tech, eng, conn, lid, _ = case
    original = log_agent.mock_week

    def mixed(ctx):
        answer = original(ctx)
        answer["progress"][0].update(sources=["V", "D1"], pct=62.5)
        return answer

    monkeypatch.setattr(log_agent, "mock_week", mixed)
    w = draft(tech, "今天工人12人，机械2台。")
    assert w["week_review"]["rows"][0]["pct"] is None
    ok(submit(tech, w))
    assert logs.progress_rows_of(conn, w["id"])["active"][0]["pct"] is None


def test_reimport_must_not_erase_manual_completion_or_duplicate_a_remapped_row(case):
    tech, eng, conn, lid, data = case
    raw = data["test_raw"]
    change(tech, lid, pct=25)
    ok(excel(tech, raw=raw)[1])
    current = ok(tech.get(f"/api/logs/{lid}"))["content"]["progress"]
    assert [(p["qty"], p["pct"]) for p in current] == [(2, 25)]
    assert excel(tech, code="A1020", raw=raw)[1].status_code == 409
    assert excel(tech, qty=4, raw=raw)[1].status_code == 409
    assert excel(tech, day=END, raw=raw)[1].status_code == 409
    assert not db.one(conn, "SELECT 1 FROM logs WHERE log_date=?", (END,))
    assert ok(tech.get(f"/api/logs/{lid}"))["content"]["progress"] == current


def test_report_tolerates_activity_with_missing_planned_dates(case, env):
    tech, eng, conn, lid, _ = case
    ok(submit(tech, draft(tech)))
    conn.execute("UPDATE activities SET early_finish=NULL WHERE code=?", (CODE,))
    row = reports.build_facts(conn, env["project_id"], DAY, END)["progress"][0]
    assert row["plan_pct"] is None and row["end_pct"] is None and row["gap"] is None


def test_excel_to_approval_alert_return_report_and_p6(case, env):
    tech, eng, conn, lid, data = case
    pm = login("pm")
    pid = env["project_id"]
    bid = db.insert(conn, "boq_items", dict(project_id=pid, code="B1", name="桩基", unit="根", unit_price=100, currency="USD"))
    db.insert(conn, "boq_map", dict(project_id=pid, activity_code=CODE, boq_id=bid, status="confirmed", updated_at=db.now_iso()))

    def current():
        return next(r for r in ok(eng.get("/api/p6/activities"))["items"] if r["code"] == CODE)

    def amount():
        a = output.compute(conn, pid, DAY, END)
        return a["total"], a["self_total"], a["approved_total"]

    def export(client):
        response = client.get("/api/p6/export-progress")
        assert response.status_code == 200
        return next((r for r in load_workbook(BytesIO(response.content))["TASK"].rows if r[0].value == CODE), None)

    def create_report():
        return ok(eng.post("/api/reports", json={"kind": "week", "ref_date": DAY}))

    def publish(r):
        return pm.put(f"/api/reports/{r['id']}", json={"status": "published", "narrative": r["narrative"], "verified": r["number_check"]})

    change(tech, lid, pct=25)
    w = draft(tech)
    url = f"/api/logs/{w['id']}"
    ref = f"Excel #{data['import_id']} 第{data['parsed']['rows'][0]['excel_row']}行"
    assert ref in w["week_review"]["rows"][0]["evidence"][0]["text"]
    assert current()["log_qty"] is None and export(eng) is None
    ok(submit(tech, w))
    assert submit(tech, w).status_code in (400, 409)
    a = current()
    assert (a["log_qty_self"], a["log_qty_approved"], a["log_pct"], a["level"]) == (2, None, 25, "red")
    assert amount() == (200, 200, 0)
    alert = db.one(conn, "SELECT * FROM alerts WHERE activity_code=? AND rule='behind' AND status='open'", (CODE,))
    detail = ok(eng.get(f"/api/alerts/{alert['id']}"))
    assert detail["detail"]["actual_pct"] == 25 and detail["detail"]["milestones"]
    assert any(d["log_id"] == lid for d in detail["logs"])
    assert detail["notifications"]
    assert export(pm)[6].comment is None
    assert ref in export(eng)[6].comment.text
    before = create_report()
    assert before["facts"]["progress"][0]["end_pct"] == 25
    assert "个百分点" in before["narrative"]["progress"] and "A10103#" not in before["narrative"]["progress"]
    assert pm.post(url + "/review", json={"action": "approve"}).status_code == 403
    ok(eng.post(url + "/review", json={"action": "return", "note": "请核对原表和现场实测"}))
    assert current()["log_qty"] is None and export(eng) is None
    assert amount() == (0, 0, 0)
    assert db.one(conn, "SELECT status FROM alerts WHERE id=?", (alert["id"],))["status"] == "closed"
    assert publish(before).status_code == 409
    change(tech, lid, qty=3, pct=100)
    assert submit(tech, ok(tech.get(url))).status_code == 409
    w = draft(tech)
    assert w["week_review"]["rows"][0]["saved"] is None
    assert db.one(conn, "SELECT 1 FROM events WHERE kind='log.week_history' AND ref_id=?", (w["id"],))
    resubmitted = ok(submit(tech, w))
    assert amount() == (300, 300, 0)
    pending = create_report()
    assert eng.post(url + "/review", json={"action": "approve"}).status_code == 409
    ok(eng.post(url + "/review", json={"action": "approve", "version": resubmitted["version"]}))
    assert publish(pending).status_code == 409
    assert amount() == (300, 0, 300)
    a = current()
    assert (a["log_qty_approved"], a["log_pct"], a["level"], a["reports"]) == (3, 100, None, 1)
    rows = logs.progress_rows_of(conn, w["id"])
    assert [r["qty"] for r in rows["voided"]] == [2]
    assert [r["qty"] for r in rows["active"]] == [3]
    exported = export(eng)
    assert (exported[4].value, exported[6].value, exported[10].value) == (100, 3, 3)
    assert ref in exported[6].comment.text and "核定 3根" in exported[6].comment.text and "原表当日量 2根" in exported[6].comment.text
    report = create_report()
    progress = report["facts"]["progress"][0]
    assert progress["end_pct"] == 100 and progress["qty"][0]["approved"] == 3
    assert report["facts"]["output"]["approved_total"] == 300
    linked = [x["text"] for x in report["facts"]["works"] if x.get("code") == CODE]
    assert len(linked) == 1 and "当日完成 3根" in linked[0]
    prompt = report_agent.build_prompt(reports.build_facts(conn, pid, DAY, END))
    assert "3根" in prompt and "桩基钻孔 2 根" not in prompt
    ok(publish(report))
    published = ok(pm.get(f"/api/reports/{report['id']}"))
    assert "log_ids_approved" not in published["facts"]["progress"][0]
    assert published["facts"]["progress"][0]["qty"][0]["qty"] == 3
    plan(eng)
    assert ok(pm.get(f"/api/reports/{report['id']}"))["facts"]["progress"] == published["facts"]["progress"]


def test_qty_without_rate_and_without_boq_cannot_create_pct_or_value(case, env):
    tech, eng, conn, lid, data = case
    w = draft(tech)
    ok(submit(tech, w))
    a = next(r for r in ok(eng.get("/api/p6/activities"))["items"] if r["code"] == CODE)
    assert a["log_pct"] is None and a["log_qty"] == 2 and a["level"] is None
    facts = reports.build_facts(conn, env["project_id"], DAY, END)
    assert facts["progress"][0]["end_pct"] is None and facts["progress"][0]["gap"] is None
    assert facts["output"]["total"] is None
    narrative = ok(eng.post("/api/reports", json={"kind": "week", "ref_date": DAY}))["narrative"]
    assert "无法判断" in narrative["progress"] and "按计划推进" not in narrative["progress"]
    assert not db.one(conn, "SELECT 1 FROM alerts WHERE activity_code=? AND rule='behind'", (CODE,))


def test_week_day_summary_includes_excel_but_not_empty_log(case):
    tech, _, conn, lid, _ = case
    ok(tech.post("/api/logs", json={"period": "day", "log_date": END}))
    days = ok(tech.post("/api/logs", json={"period": "week", "log_date": DAY}))["days"]
    assert days[0]["log_id"] == lid and "作业进度 1 条" in days[0]["summary"]
    assert not days[-1]["summary"]
    assert not logs._day_summary({"works": [{}], "progress": [{"qty": None}]})
    assert logs._day_summary({"progress": [{"qty": 0}]})
    assert logs._day_summary({"works": [{"desc": "只记施工内容"}]})


def test_missing_progress_is_not_proof_of_progress_on_schedule():
    for rows in ([], [{"gap": None}], [{"gap": 2}, {"gap": None}]):
        narrative = {"progress": "各作业基本按计划推进。", "safety": "安全检查按计划开展。"}
        assert report_agent.stance_fix(narrative, {"progress": rows, "alerts": []})
        assert "无法判断" in narrative["progress"] and "滞后作业" not in narrative["progress"]
        assert narrative["safety"] == "安全检查按计划开展。"


def test_week_pct_needs_unambiguous_activity_and_value():
    row = {"activity_code": CODE, "pct": 32, "sources": ["V"]}
    ctx = {"all_codes": {CODE: {"name": "3#墩施工"}, "A1020": {"name": "承台"}}}
    for text in ("作业A1010累计完成32%", "3#墩施工，完成率为32％", "A1010 progress: 32%"):
        assert logs._spoken_week_pct(row, dict(ctx, voice_text=text))
    for text in ("A1010人力32人", "A1010累计完成31%", "A1010施工，A1020完成32%", "A10101完成32%"):
        assert not logs._spoken_week_pct(row, dict(ctx, voice_text=text))


def test_week_changes_quantity_without_rewriting_raw_evidence(case):
    tech, eng, conn, lid, data = case
    w = draft(tech)
    ok(submit(tech, w, [{"key": CODE, "decision": "modify", "final": 4}]))
    report = ok(eng.post("/api/reports", json={"kind": "week", "ref_date": DAY}))
    assert report["facts"]["progress"][0]["qty"][0]["qty"] == 4
    text = report_agent.build_prompt(report["facts"])
    assert "4根" in text and "当日完成 2根" not in text and "桩基钻孔 2 根" not in text
    assert ok(tech.get(f"/api/logs/{lid}"))["content"]["progress"][0]["qty"] == 2


@pytest.mark.parametrize("case", [10], indirect=True)
def test_rejected_qty_has_no_progress_or_value_and_reimport_same_code_keeps_one_work(case):
    tech, eng, conn, lid, data = case
    assert excel(tech, qty=4, raw=data["test_raw"])[1].status_code == 409
    ok(revise(tech, data, 4))
    day = ok(tech.get(f"/api/logs/{lid}"))
    assert [w["desc"] for w in day["content"]["works"] if w["activity_code"] == CODE] == ["LOT1 桩基钻孔（3#墩），当日完成 4根"]
    w = draft(tech)
    ok(submit(tech, w, [{"key": CODE, "decision": "unknown"}]))
    assert not logs.progress_rows_of(conn, w["id"])["active"]
    assert not ok(eng.post("/api/reports", json={"kind": "week", "ref_date": DAY}))["facts"]["progress"]


@pytest.mark.parametrize("case", [10], indirect=True)
def test_review_uses_daily_evidence_and_prior_comparable_weeks(case, env):
    from app.services import site_agents
    from test_site import _mklog

    tech, eng, conn, lid, data = case
    assert excel(tech, qty=9, raw=data["test_raw"])[1].status_code == 409
    ok(revise(tech, data, 9))
    w = draft(tech)
    ok(submit(tech, w))
    week = logs.get_log(conn, w["id"])

    def checks():
        return [x["message"] for x in site_agents._dq_checks(conn, week)]

    for i in (1, 2, 3):
        _mklog(conn, env, "tech1", (LAST_MON - timedelta(days=i)).isoformat(), {}, progress=[(CODE, 1, "根", None)])
    wrong_period = checks()
    assert not any("3倍" in m for m in wrong_period)
    assert not any("回忆" in m for m in wrong_period)
    assert any("1 天" in m and "Excel" in m for m in wrong_period)

    def historical_week(offset, author="tech1"):
        day = LAST_MON - timedelta(weeks=offset)
        num = _mklog(conn, env, author, day.isoformat(), {}, progress=[(CODE, 1, "根", None)])
        conn.execute("UPDATE logs SET period='week', period_end=? WHERE id=?",
                     ((day + timedelta(days=6)).isoformat(), num))
        return num
    historical_week(1)
    historical_week(2)
    historical_week(3, "tech2")
    historical_week(-1)
    assert not any("3倍" in m for m in checks())
    third = historical_week(4)
    assert any("本周" in m and "3倍" in m for m in checks())
    logs.void_progress(conn, third, "撤回")
    assert not any("3倍" in m for m in checks())
