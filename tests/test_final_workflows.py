"""决赛计划 1、4 交叉验证。临时数据库，全部为合成样本。"""
from datetime import date, timedelta

import pytest
from conftest import login
from test_doc_debt import _finish_a1010
from test_site import D, _mklog, _world
from test_weekly import LAST_MON, _weekly_project
from test_xlsx_daily import DAY, _p6, _upload, book

from app import db
from app.services import conceal, gate, logs, metrics, output, p6, qa, reports, role_views, sub_profile


@pytest.fixture
def conn(env):
    c = db.connect()
    try:
        yield c
    finally:
        c.close()


def test_log_time_keeps_report_baseline_separate(env, conn):
    from test_metric_sources import mark, pair, note

    _weekly_project(env)
    pid = env["project_id"]
    for i in range(3):
        day = (LAST_MON - timedelta(weeks=i)).isoformat()
        mid, _, _ = pair(conn, env, day, period="week", seconds=600)
        conn.execute("UPDATE logs SET edit_seconds=1200 WHERE id=?", (mid,))
        mark(conn, env, "log", mid)
        mark(conn, env, "note", note(conn, env, day, 600, text="合成"))
    db.event(conn, "baseline.report_week", project_id=pid, user_id=env["users"]["admin"], value=60)
    mark(conn, env, "event", db.one(conn, "SELECT MAX(id) i FROM events")["i"])
    m = metrics.summary(conn, pid)
    assert m["daily_log"]["baseline_week_minutes"] == 120
    assert m["daily_log"]["time_saving"] == 0.8333
    assert m["reports"]["baseline_week_minutes"] == 60
    assert m["daily_log"]["baseline_report_minutes"] is None
    conn.execute("UPDATE notes SET seconds=NULL")
    assert metrics.summary(conn, pid)["daily_log"]["time_saving"] is None
    for n in db.all_(conn, "SELECT id FROM notes"):
        mark(conn, env, "note", n["id"])
    assert metrics.summary(conn, pid)["daily_log"]["time_saving"] is None


def test_latest_progress_controls_gate_and_patrol(env, conn):
    _p6()
    pid = env["project_id"]
    _mklog(conn, env, "tech1", D(1), {}, progress=[("A1010", 2, "根", 100)])
    _mklog(conn, env, "tech1", D(0), {}, progress=[("A1010", 4, "m", 85)])
    acts = p6.current_activities(conn, pid)
    ctx = gate.Ctx(conn, pid, acts, date.today())
    assert not gate._finished(ctx, ctx.by_code["A1010"])
    assert role_views._log_stats(conn, pid, D(4))[0]["A1010"] == 85
    st = logs.progress_state(conn, pid, p6.current_import(conn, pid))["A1010"]
    assert st["qty"] is None and st["pct"] == 85
    assert len(st["quantities"]) == 2
    assert login("pm").get("/api/p6/export-progress").status_code == 200


@pytest.mark.parametrize("unit,total", [("m³", 6), ("根", None)])
def test_week_uses_compatible_units_only(env, conn, unit, total):
    _weekly_project(env)
    user = db.one(conn, "SELECT * FROM users WHERE username='tech1'")
    for i, u in enumerate(["m3", unit]):
        _mklog(conn, env, "tech1", (LAST_MON + timedelta(days=i)).isoformat(),
               {"summary": "本周施工", "progress": [{"activity_code": "A", "qty": 3, "unit": u}]}, status="draft")
    week = logs.ensure_log(conn, user, LAST_MON.isoformat(), period="week")
    drafted = logs.draft_week(conn, week, user)
    row = logs.week_review(conn, drafted, user)["rows"][0]
    assert row["daily_sum"] == total and row["ai_value"] == total
    if total is None:
        assert "单位" in row["flag"]
        with pytest.raises(logs.LogError, match="单位"):
            logs.submit(conn, drafted, user, drafted["version"], decisions=[{"key": "A", "decision": "confirm"}])
        logs.submit(conn, drafted, user, drafted["version"], decisions=[{"key": "A", "decision": "unknown"}])
        assert not db.all_(conn, "SELECT * FROM log_progress")


def test_excel_retry_does_not_duplicate_work_or_plan(env, conn):
    _p6()
    tech, raw = login("tech1"), book()
    decisions = [{"i": 0, "action": "p6", "activity_code": "A1010"}] + [{"i": i, "action": "skip"} for i in range(1, 4)]
    def upload():
        iid = _upload(tech, raw).json()["import_id"]
        ret = tech.post(f"/api/logs/xlsx/{iid}/confirm", json={"log_date": DAY, "decisions": decisions})
        assert ret.status_code == 200
        return tech.get(f"/api/logs/{ret.json()['log_id']}").json()["content"]
    assert upload() == upload()


def test_record_priority_and_currency_separation(env, conn):
    pid = env["project_id"]
    def add(d, amount, cur, source="record"):
        db.insert(conn, "output_records", dict(project_id=pid, period_start=d, period_end=(date.fromisoformat(d)+timedelta(days=6)).isoformat(),
                                              actual=amount, source=source, currency=cur))
    add("2026-01-05", 100, "USD")
    add("2026-01-05", 800, "NGN", "sim")
    today = date(2026, 1, 12)
    w = output.weekly_series(conn, pid, 2, today)[0]
    assert w["source"] == "record" and w["record_actual"] == 100
    output.save_plan_config(conn, pid, env["users"]["admin"], None, boq_total=1000)
    assert output.report_kpis(conn, pid, today=today)["cumulative"]["pct"] == 10
    fact = reports.build_facts(conn, pid, "2026-01-05", "2026-01-11")["output"]
    assert fact["record_actual"] == 100 and fact["total"] is None and fact["currency"] == "USD"
    add("2026-01-12", 200, "NGN")
    k = output.report_kpis(conn, pid, today=date(2026, 1, 19))
    assert k["cumulative"]["actual"] is None and k["year"]["actual"] is None
    assert "币种" in k["cumulative"]["pct_why"]


def test_no_outdated_debt_notice_after_correction(env, conn):
    _world(env)
    _finish_a1010(env)
    eng = login("eng")
    doc = eng.post("/api/gongbi/docs", json={"kind": "docdebt_notice", "ref": "A1010|甲"}).json()
    conn.execute("UPDATE material_batches SET retest_status='pass'")
    res = eng.put(f"/api/gongbi/docs/{doc['id']}", json={"narrative": doc["narrative"], "confirm": True})
    assert res.status_code == 400 and "重新" in res.json()["detail"]
    assert login("tech1").get("/api/gongbi/letters").json() == []


def test_wrong_part_and_rejected_record_do_not_release(env, conn):
    _world(env)
    _finish_a1010(env, batch=False)
    pid = env["project_id"]
    eng = login("eng")
    def record(part, status):
        db.insert(conn, "conceal_records", dict(project_id=pid, activity_code="A1010", part=part,
                  title="检查", template_key="pile", status=status, inspection_date=D(0), created_at=db.now_iso()))
    def state():
        acts = p6.current_activities(conn, pid)
        ctx = gate.Ctx(conn, pid, acts, date.today())
        return gate.chk_conceal(ctx, ctx.by_code["A1010"], "hole")["state"]
    record("4#墩", "passed")
    assert not conceal.covered(conn, pid, "A1010")
    assert state() == "unknown"
    record("3#墩", "passed")
    assert state() == "ok"
    record("3#墩", "rejected")
    assert state() == "missing"
    assert any(i["code"] == "A1010" for i in eng.get("/api/doc-debt").json()["items"])


def test_only_current_drafts_and_published_reports_in_qa(env, conn):
    pm, pid = login("pm"), env["project_id"]
    _mklog(conn, env, "tech1", D(0), {"summary": "试验记录"})
    drafts = [pm.post("/api/reports", json={"kind": "week", "ref_date": D(0)}).json() for _ in range(2)]
    assert all(d.get("id") for d in drafts)
    assert qa._report_facts(conn, pid, "leader") == []
    rows = qa._report_facts(conn, pid, "eng_sup")
    assert len(rows) == 1 and rows[0].startswith(f"[R{drafts[1]['id']}]")
    assert login("admin").post("/api/ask", json={"question": "进度", "agent": "unknown-agent"}).status_code == 403


def test_dismissed_finding_is_not_a_business_issue(env, conn):
    from test_sub_letters import _hazard_to_sub
    fid = _hazard_to_sub(env, _world(env))
    pid = env["project_id"]
    def count():
        return sub_profile._find_stats(conn, pid, "甲", "safety", D(3), D(0))["n"]
    before = count()
    assert before >= 1
    conn.execute("UPDATE findings SET status='dismissed' WHERE id=?", (fid,))
    assert count() == before - 1
    assert not any(f"[F{fid}]" in r for r in qa._findings_facts(conn, pid, "safety", []))


def test_publish_rolls_back_if_snapshot_fails(env, conn, monkeypatch):
    pm = login("pm")
    _mklog(conn, env, "tech1", D(0), {"summary": "试验记录"})
    draft = pm.post("/api/reports", json={"kind": "week", "ref_date": D(0)}).json()
    assert draft.get("id")

    def fail(*args):
        raise RuntimeError("snapshot unavailable")
    monkeypatch.setattr(output, "snapshot_report", fail)
    with pytest.raises(RuntimeError, match="snapshot unavailable"):
        pm.put(f"/api/reports/{draft['id']}", json={"narrative": draft["narrative"], "status": "published",
                                                   "verified": draft["number_check"]})
    assert db.one(conn, "SELECT status FROM reports WHERE id=?", (draft["id"],))["status"] == "draft"


def test_all_document_kinds_can_generate_confirm_and_export(env, conn):
    """逐一用有权岗位起草、确认、导出，验证 DOCX 容器及正文可解析。"""
    from io import BytesIO
    from docx import Document
    from test_gongbi_docs import _eq_key
    from test_sub_letters import _hazard_to_sub

    ids = _world(env)
    _finish_a1010(env)
    fid = _hazard_to_sub(env, ids)
    conn.execute("UPDATE activities SET name='3#墩预制梁吊装' WHERE code='A1030'")
    pm, eng, ss = login("pm"), login("eng"), login("ss")
    key = _eq_key(pm)
    cases = {
        "weekly_en": (eng, pm, D(3)), "monthly_en": (eng, pm, D(3)),
        "notice_of_claim": (eng, pm, key), "delay_brief": (eng, pm, key),
        "work_contact": (ss, ss, f"finding:{fid}"), "letter_to_sub": (ss, pm, "甲|safety"),
        "meeting_pack": (pm, pm, D(0)), "three_week_plan": (pm, pm, D(0)), "monthly_review": (pm, pm, D(0)),
        "precontrol_notice": (ss, ss, "A1030|甲"), "docdebt_notice": (eng, eng, "A1010|甲"),
    }
    assert set(cases) | {"week", "month"} == {t["kind"] for t in pm.get("/api/gongbi/types").json()["types"]}

    def check_word(client, url):
        exported = client.get(url + "/docx")
        assert exported.status_code == 200, url
        assert any(p.text.strip() for p in Document(BytesIO(exported.content)).paragraphs)

    for kind in ("week", "month"):
        d = eng.post("/api/reports", json={"kind": kind, "ref_date": D(3)}).json()
        url = f"/api/reports/{d['id']}"
        pub = pm.put(url, json={"status": "published", "narrative": d["narrative"], "verified": d["number_check"]})
        assert pub.status_code == 200 and pub.json()["status"] == "published", kind
        check_word(pm, url)
    for kind, (writer, reviewer, ref) in cases.items():
        result = writer.post("/api/gongbi/docs", json={"kind": kind, "ref": ref})
        assert result.status_code == 200, (kind, result.text[:160])
        d = result.json()
        url = f"/api/gongbi/docs/{d['id']}"
        pub = reviewer.put(url, json={"confirm": True, "narrative": d["narrative"], "verified": d["check"]})
        assert pub.status_code == 200 and pub.json()["status"] == "confirmed", (kind, pub.text[:160])
        check_word(reviewer, url)


def test_late_forecast_and_log_return(env, conn):
    from app.services import schedule
    from test_pm_scope import _submitted_report
    pm, _ = _submitted_report(env)
    pid = env["project_id"]
    first = schedule.latest_forecast(conn, pid)
    assert first
    conn.execute("UPDATE forecasts SET import_id=import_id+1")
    assert pm.get("/api/schedule/forecast").json()["stale_p6"]
    assert schedule.latest_forecast(conn, pid) is None
    assert not reports.build_facts(conn, pid, D(6), D(0))["milestones"]
    lid = db.one(conn, "SELECT id FROM logs WHERE status='submitted'")["id"]
    assert login("admin").post(f"/api/logs/{lid}/review", json={"action": "return", "note": "核对"}).status_code == 200
    assert schedule.latest_forecast(conn, pid)["import_id"] == first["import_id"]
    assert not db.all_(conn, "SELECT * FROM log_progress WHERE voided_at IS NULL")


def test_recovery_failure_preserves_verified_result_and_calendar_assumptions(env, conn, monkeypatch):
    from app.ai.client import AIError
    from app.services import progress_agent, schedule
    _p6()
    pid = env["project_id"]
    rec = progress_agent.recovery(conn, pid, env["users"]["pm"])
    assert "模拟" in rec["note"] and rec["provider"] == "mock"
    factors = rec["verified"]["measures"]
    assert factors and rec["verified"]["assumption"]
    # 路基与主桥平行且同时完工。单压梁板只能提前合龙，双线一起压缩才能提前全线完工。
    def trial(code, factor):
        return schedule.what_if(conn, pid, [{"activity_code": code, "duration_factor": factor}])

    base = trial("A3020", 1)
    road = trial("A3020", 0.6)
    bridge = trial("A4010", 0.6)
    assert base["project_finish"]["gain_days"] == 0
    assert road["project_finish"]["gain_days"] == bridge["project_finish"]["gain_days"] == 0
    combined = schedule.what_if(conn, pid, [{"activity_code": code, "duration_factor": 0.6} for code in ("A3020", "A4010")])
    assert all(m["gain_at_risk_days"] == 2 and m["without_measure"]["gain_days"] == 0 for m in combined["measures"])
    assert combined["project_finish"]["gain_days"] == 2
    assert all(t["gain_days"] == 0 for t in road["targets"])
    assert any(t["gain_days"] > 0 for t in bridge["targets"])

    def unavailable(*args, **kwargs):
        raise AIError("test offline")

    monkeypatch.setattr(progress_agent, "call_json", unavailable)
    with pytest.raises(AIError, match="test offline"):
        progress_agent.recovery(conn, pid, env["users"]["pm"])
    saved = db.one(conn, "SELECT value_json FROM knowledge WHERE project_id=? AND kind='recovery' AND key='latest'", (pid,))
    assert db.loads(saved["value_json"]) == rec


def test_batch_and_receipt_follow_company_scope(env, conn):
    from test_tickets import _receipt

    _world(env)
    _finish_a1010(env, batch=False)
    pid = env["project_id"]

    def receipt(who, number):
        row = _receipt(login(who), material="HRB400 钢筋", batch_no=number, part="3#墩桩基", qty=5, issued_at=D(8))
        return row["batch_id"]

    bid = receipt("tech2", "B-01")
    eng = login("eng")

    def check():
        debt = eng.get("/api/doc-debt").json()
        row = next(i for i in debt["items"] if i["code"] == "A1010")
        acts = p6.current_activities(conn, pid)
        ctx = gate.Ctx(conn, pid, acts, date.today())
        return (any(d.get("batch_id") == bid for d in row["debts"]),
                gate.chk_material(ctx, ctx.by_code["A1010"], "pile")["state"])
    assert check() == (False, "unknown")
    conn.execute("UPDATE users SET company='甲' WHERE id=?", (env["users"]["tech2"],))
    assert check() == (False, "unknown")  # 原单仍为乙，不能随上传人换单位。
    bid = receipt("tech1", "B-02")
    assert check() == (True, "missing")


def test_mixed_currency_does_not_become_a_single_amount(env, conn):
    _p6()
    pid = env["project_id"]
    for code, cur in (("A1010", "USD"), ("A2010", "NGN")):
        bid = db.insert(conn, "boq_items", dict(project_id=pid, code=code, name=code, unit="m3", unit_price=100, currency=cur))
        db.insert(conn, "boq_map", dict(project_id=pid, activity_code=code, boq_id=bid, status="confirmed", updated_at=db.now_iso()))
    _mklog(conn, env, "tech1", D(0), {}, progress=[("A1010", 0, "方", None), ("A2010", 4, "m3", None)])
    c = output.compute(conn, pid, D(0), D(0))
    assert c["currency_conflict"] and c["total"] is None and c["by_day"] == []
    assert {a["currency"] for a in c["by_activity"]} == {"NGN", "USD"}
    conn.execute("UPDATE boq_map SET status='rejected' WHERE activity_code='A2010'")
    assert output.weekly_series(conn, pid, 1)[0]["system"] == 0
    assert logs.progress_state(conn, pid, p6.current_import(conn, pid))["A1010"]["qty"] == 0


def test_qa_count_is_not_a_source_for_quantities():
    from app.ai import qa_agent
    facts = "[L91] 桩基施工\n[L92] 挖土"
    _, problems = qa_agent.verify_answer({"answer": "完成 2 m³ [L91]", "refs": ["L91"]}, facts, "完成多少", 2)
    assert problems
    _, problems = qa_agent.verify_answer({"answer": "共 2 条记录", "refs": []}, facts, "几条", 2)
    assert not problems


def test_correction_blocks_old_report_and_qa(env, conn):
    from test_pm_scope import _submitted_report
    pm, report = _submitted_report(env)
    lid = db.one(conn, "SELECT id FROM logs WHERE status='submitted'")["id"]
    assert login("admin").post(f"/api/logs/{lid}/review", json={"action": "return", "note": "数量更正"}).status_code == 200
    res = pm.put(f"/api/reports/{report['id']}", json={"status": "published", "verified": report["number_check"],
                                                     "narrative": report["narrative"]})
    assert res.status_code == 409 and "重新生成" in res.json()["detail"]
    assert not qa._report_facts(conn, env["project_id"], "eng_sup")


def test_excel_note_ratio_is_not_p6_completion(env, conn, monkeypatch):
    from app.ai import log_agent
    _weekly_project(env)
    _p6()
    tech = login("tech1")
    imported = _upload(tech).json()
    decisions = [{"i": 0, "action": "p6", "activity_code": "A1010"}] + [{"i": i, "action": "skip"} for i in range(1, 4)]
    r = tech.post(f"/api/logs/xlsx/{imported['import_id']}/confirm", json={"log_date": DAY, "decisions": decisions})
    assert r.status_code == 200
    original = log_agent.mock_week

    def incorrect(ctx):
        response = original(ctx)
        response["progress"][0]["pct"] = 62.5
        return response

    monkeypatch.setattr(log_agent, "mock_week", incorrect)
    week = tech.post("/api/logs", json={"period": "week", "log_date": DAY}).json()
    drafted = tech.post(f"/api/logs/{week['id']}/draft", json={"voice_text": ""}).json()
    row = drafted["content"]["progress"][0]
    assert row["qty"] == 2 and row["pct"] is None


def test_quality_review_cannot_be_self_approved(env, conn):
    from app.services import findings
    _world(env)
    eng = db.one(conn, "SELECT * FROM users WHERE username='eng'")
    fid = findings.create(conn, env["project_id"], "quality", "reported", "medium", "试验不合格",
                          assignee_id=eng["id"], fingerprint="test-self", confirmed_by=eng["id"])
    submitted = findings.set_status(conn, fid, eng, "rectifying", "已处理", expected=findings.revision(db.one(conn, "SELECT * FROM findings WHERE id=?", (fid,))))
    with pytest.raises(ValueError, match="自己"):
        findings.set_status(conn, fid, eng, "resolved", expected=submitted["revision"])
    pm = db.one(conn, "SELECT * FROM users WHERE username='pm'")
    findings.set_status(conn, fid, pm, "resolved", expected=submitted["revision"])
    assert db.one(conn, "SELECT status FROM findings WHERE id=?", (fid,))["status"] == "resolved"


def test_all_agents_registered_and_role_queries_agree(env, conn):
    from app.agents import AGENTS
    from test_roles import _team
    _team(env)
    keys = {ag["key"] for ag in AGENTS}
    assert len(keys) == 16
    eng = login("eng")
    cards = eng.get("/api/agents").json()["agents"]
    assert {c["key"] for c in cards} == keys
    for card in cards:
        res = eng.post("/api/ask", json={"question": "有哪些有据可查的事项", "agent": card["key"]})
        assert res.status_code == (200 if card["askable"] else 403), card["key"]
    assert {row["provider"] for row in db.all_(conn, "SELECT provider FROM ai_runs")} == {"mock"}
