"""决赛岗位演练中的断点复验。只使用隔离项目及合成图片。"""
from io import BytesIO

import pytest
from docx import Document

from conftest import login
from test_review_table import _week_ready, _submitted_log_with_dq
from test_roles import _team
from test_site import _world, D

from app import db
from app.services import site_agents, logs


@pytest.fixture
def conn(env):
    connection = db.connect()
    try:
        yield connection
    finally:
        connection.close()


def _word(client, url):
    r = client.get(url + "/docx")
    assert r.status_code == 200
    return "\n".join(p.text for p in Document(BytesIO(r.content)).paragraphs)


def test_resubmission_review_is_new_but_previous_decision_is_auditable(env, conn):
    lid = _submitted_log_with_dq(env)
    eng, tech = login("eng"), login("tech1")
    url = f"/api/logs/{lid}"
    old = logs.get_log(conn, lid)
    choices = [{"key": f"c{i}", "decision": "true"} for i in range(3)]
    returned = eng.post(url + "/review", json={"action": "return", "note": "核实数量", "decisions": choices})
    assert returned.status_code == 200
    resubmit = tech.post(url + "/submit", json={"version": returned.json()["version"]})
    assert resubmit.status_code == 200
    current = eng.get(url).json()
    assert current["status"] == "submitted" and not current["reviewed_at"] and not current["review_note"]
    assert current["dq_review"] and all(r["saved"] is None for r in current["dq_review"]["rows"])
    history = db.one(conn, "SELECT data_json FROM events WHERE kind='log.review_history' AND ref_id=?", (lid,))
    assert len(db.loads(history["data_json"])["decisions"]) == 3
    with pytest.raises(logs.Conflict):
        logs.review(conn, old, db.one(conn, "SELECT * FROM users WHERE username='eng'"), "approve")


def test_late_dq_does_not_overwrite_a_newer_version(env, conn, monkeypatch):
    lid = _submitted_log_with_dq(env)
    original = site_agents.call_json

    def change(*a, **kw):
        conn.execute("UPDATE logs SET dq_json=NULL, version=version+1 WHERE id=?", (lid,))
        return original(*a, **kw)

    monkeypatch.setattr(site_agents, "call_json", change)
    site_agents.dq_review(conn, lid, env["users"]["tech1"])
    assert logs.get_log(conn, lid)["dq_json"] is None


def test_return_daily_invalidates_parent_until_resubmitted(env, conn):
    _team(env)
    tech, w = _week_ready(env)
    eng = login("eng")
    url = f"/api/logs/{w['id']}"
    assert tech.post(url + "/submit", json={"version": w["version"]}).status_code == 200
    day = next(day["log_id"] for day in w["days"] if day["log_id"])
    assert eng.post(f"/api/logs/{day}/review", json={"action": "return", "note": "核实根数"}).status_code == 200
    returned = tech.get(url).json()
    assert returned["status"] == "returned" and "核实根数" in returned["review_note"]
    assert not logs.progress_rows_of(conn, w["id"])["active"]
    assert eng.post(url + "/review", json={"action": "approve"}).status_code == 400
    assert tech.post(url + "/submit", json={"version": returned["version"],
                       "decisions": [{"key": "A1010", "decision": "modify", "final": 7}]}).status_code == 200
    assert not logs.get_log(conn, day)["reviewed_at"]
    assert eng.post(url + "/review", json={"action": "approve"}).status_code == 409
    current = eng.get(url).json()
    assert current["version"] > returned["version"]
    assert eng.post(url + "/review", json={"action": "approve", "version": current["version"]}).status_code == 200
    rows = logs.progress_rows_of(conn, w["id"])
    assert [r["qty"] for r in rows["active"]] == [7]
    assert [r["qty"] for r in rows["voided"]] == [6]


def test_report_photo_refs_freeze_and_origin_matches_status(env, conn):
    ids = _world(env)
    conn.execute("UPDATE media SET log_id=? WHERE id=?", (ids["e1"], ids["p_b"]))
    eng, pm, boss = login("eng"), login("pm"), login("boss")
    d = eng.post("/api/reports", json={"kind": "week", "ref_date": D(4)}).json()
    url = f"/api/reports/{d['id']}"
    assert len(d["photos"]) == d["facts"]["photos"] > 0
    assert {p["id"] for p in d["photos"]} == {ids["p_log"], ids["p_b"]}
    for p in d["photos"]:
        assert set(p) == {"id", "time", "caption", "url", "thumb"}
        assert pm.get(p["thumb"]).status_code == 200 and pm.get(p["url"]).status_code == 200
    assert boss.get(url).status_code == 404 and login("tech2").get(url).status_code == 403
    text = _word(pm, url)
    assert "离线模拟" in text and "尚未发布" in text and "交融" not in text
    assert pm.put(url, json={"narrative": d["narrative"], "verified": d["number_check"], "status": "published"}).status_code == 200
    conn.execute("UPDATE media SET log_id=? WHERE id=?", (ids["e1"], ids["p_note"]))
    assert boss.get(url).json()["photos"] == d["photos"]
    assert "已审核发布" in _word(boss, url)


def test_photo_change_blocks_publish_even_if_count_unchanged(env, conn):
    ids = _world(env)
    pm = login("pm")
    d = pm.post("/api/reports", json={"kind": "week", "ref_date": D(4)}).json()
    conn.execute("UPDATE media SET log_id=NULL WHERE id=?", (ids["p_log"],))
    conn.execute("UPDATE media SET log_id=? WHERE id=?", (ids["e1"], ids["p_note"]))
    assert pm.put(f"/api/reports/{d['id']}", json={"narrative": d["narrative"], "verified": d["number_check"], "status": "published"}).status_code == 409


@pytest.mark.parametrize("kind", ["weekly_en", "meeting_pack"])
def test_word_rule_origin_is_not_real_model_or_fictitious_approval(env, conn, kind):
    _world(env)
    pm = login("pm")
    d = pm.post("/api/gongbi/docs", json={"kind": kind, "ref": D(3)}).json()
    url = f"/api/gongbi/docs/{d['id']}"
    text = _word(pm, url)
    assert "交融" not in text
    assert ("Offline simulation" in text and "awaiting confirmation" in text) if kind == "weekly_en" else ("离线模拟" in text and "尚未确认" in text)


def test_part_progress_follows_weekly_return_and_scope(env, conn):
    _team(env)
    tech, w = _week_ready(env)
    eng = login("eng")
    url = f"/api/logs/{w['id']}"
    assert tech.post(url + "/submit", json={"version": w["version"]}).status_code == 200
    details = eng.get("/api/sites/detail", params={"part": "3#墩"}).json()
    assert details["stats"]["log_days"] == 3
    assert next(a for a in details["stats"]["activities"] if a["code"] == "A1010")["qty"] == [{"qty": 6, "unit": "根"}]
    week = [i for i in details["items"] if i.get("period") == "week"]
    assert len(week) == 1 and week[0]["date"] == w["period_end"] and not week[0]["works"]
    assert login("tech2").get("/api/sites/detail", params={"part": "3#墩"}).status_code == 400
    assert eng.post(url + "/review", json={"action": "return", "note": "待复核"}).status_code == 200
    updated = eng.get("/api/sites/detail", params={"part": "3#墩"}).json()
    assert not any(i.get("period") == "week" for i in updated["items"])


def test_claim_baseline_requires_distinct_days_and_same_company(env, conn):
    from app.services import claims
    from test_site import _mklog

    ids = _world(env)
    pid = env["project_id"]
    _mklog(conn, env, "tech2", D(1), {}, progress=[("A1010", 100, "根", 90)])
    ev = next(ev for ev in claims.all_events(conn, pid) if ev["date_from"] == D(4))
    assert claims._impact(conn, pid, ev, {})["est_loss_days"] == 1.4
    conn.execute("UPDATE log_progress SET log_date=? WHERE log_id=?", (D(5), ids[D(6)]))
    impact = claims._impact(conn, pid, ev, {})
    assert impact["activities"][0]["baseline_days"] == 2 and impact["est_loss_days"] is None
    conn.execute("UPDATE findings SET status='dismissed' WHERE id=?", (ids["hz"],))
    snap = login("eng").get("/api/sites/detail", params={"part": "3#墩"}).json()
    assert snap["stats"]["hazards"] == 0


def test_oa_register_tracks_recipient_correction_and_same_title(env, conn):
    _team(env)
    pm, a, b = login("pm"), login("tech1"), login("tech2")

    def ingest(lines):
        data = "收发文,类型,标题,文档编码,发信方编码,收文单位,发文单位\n"
        data += "".join(f"发文,联系单,桩基资料复核,{code},N/A,{dest},CHEC\n" for code, dest in lines)
        r = pm.post("/api/doc-register/import", files={"file": ("test.csv", data.encode(), "text/csv")})
        assert r.status_code == 200

    def codes(client):
        return sorted(x["code"] for x in client.get("/api/doc-register").json()["items"])

    ingest([("A1", "甲"), ("B1", "乙"), ("C1", "SC")])
    assert codes(a) == ["A1", "C1"] and codes(b) == ["B1", "C1"]
    ingest([("A1", "乙")])
    assert codes(a) == ["C1"] and codes(b) == ["A1", "B1", "C1"]
    conn.execute("UPDATE users SET company='CHEC' WHERE username='tech1'")
    assert codes(a) == ["C1"]


def test_forecast_recalculation_retires_old_action_in_detail_and_todo(env, conn):
    from app.services import schedule, todo
    _world(env)
    pm = login("pm")
    pid = env["project_id"]
    assert pm.post("/api/schedule/recovery").status_code == 200
    assert pm.get("/api/schedule/recovery").json()["verified"]["measures"]
    assert todo.crash_plan(conn, pid)
    schedule.forecast(conn, pid)
    assert pm.get("/api/schedule/recovery").json() == {"none": True}
    assert todo.crash_plan(conn, pid) is None


def test_english_report_does_not_confirm_with_returned_sources(env, conn):
    ids = _world(env)
    pm = login("pm")
    d = pm.post("/api/gongbi/docs", json={"kind": "weekly_en", "ref": D(4)}).json()
    conn.execute("UPDATE logs SET status='returned' WHERE id=?", (ids["e1"],))
    result = pm.put(f"/api/gongbi/docs/{d['id']}", json={"narrative": d["narrative"], "confirm": True, "verified": d["check"]})
    assert result.status_code in (400, 409) and "依据已变化" in result.json()["detail"]
    assert pm.get(f"/api/gongbi/docs/{d['id']}").json()["status"] == "draft"
