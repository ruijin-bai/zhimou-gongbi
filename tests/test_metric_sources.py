"""隔离库合成来源链。只构造请求留痕，不访问任何模型或业务附件。"""
import csv
import io
from types import SimpleNamespace

import pytest
from conftest import login
from app import db
from app.services import metrics, metric_sources as src, reports


@pytest.fixture
def c(env):
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


def mark(c, env, kind, i, source="field", batch="LOT-UNIT-01"):
    pid = env["project_id"]
    item = src.Ledger(c, pid).item(kind, i)
    body = SimpleNamespace(kind=kind, id=i, source=source, revision=item["revision"],
                           batch=batch, evidence=f"fixture-{kind}-{i}")
    src.review(c, {"id": env["users"]["admin"], "project_id": pid}, body)


def run(c, env, kind, provider="jiaorong", ok=True, **meta):
    return db.insert(c, "ai_runs", dict(project_id=env["project_id"], created_by=env["users"]["tech1"],
        kind=kind, provider=provider, model="fixture", prompt_version="fixture-v1", latency_ms=25,
        input_meta_json=db.dumps(meta), ok=ok, created_at=db.now_iso()))


def note(c, env, day, seconds=None, **extra):
    return db.insert(c, "notes", dict(project_id=env["project_id"], author_id=env["users"]["tech1"],
        note_date=day, seconds=seconds, created_at=db.now_iso(), **extra))


def pair(c, env, day, period="day", seconds=60, provider="jiaorong", verify=True):
    pid, uid = env["project_id"], env["users"]["tech1"]
    common = dict(project_id=pid, author_id=uid, log_date=day, status="submitted", started_at=day, submitted_at=day)
    mid = db.insert(c, "logs", dict(common, mode="manual", period="day", edit_seconds=600))
    lid = db.insert(c, "logs", dict(common, mode="ai", period=period, edit_seconds=seconds,
                                  ai_draft_json='{"summary":"A1010"}', edit_ratio=0.1))
    rid = run(c, env, "log.draft" if period == "day" else "log.week", provider, http_calls=int(provider != "mock"), log_id=lid)
    c.execute("UPDATE logs SET ai_run_id=? WHERE id=?", (rid, lid))
    db.event(c, "log.submit", project_id=pid, user_id=uid, ref_id=lid)
    if verify:
        mark(c, env, "log", mid)
        mark(c, env, "run", rid)
        mark(c, env, "log", lid)
    return mid, lid, rid


def decision(c, env, i, decision, source="field"):
    pid, uid = env["project_id"], env["users"]["tech1"]
    nid = note(c, env, f"2026-04-{i:02}", 4)
    mark(c, env, "note", nid, source)
    rid = run(c, env, "note.classify", http_calls=1, note=nid)
    db.insert(c, "note_classify", dict(note_id=nid, project_id=pid, user_id=uid, vision_status="done",
        vision_kind="ticket", vision_run_id=rid, decision=decision, decided_kind="ticket", decided_at=db.now_iso(), created_at=db.now_iso()))
    db.event(c, "classify.source", project_id=pid, user_id=uid, ref_id=nid,
             data=dict(source="vision", run_id=rid, decision=decision))
    if source == "field":
        mark(c, env, "run", rid)
        mark(c, env, "classify", nid)
    return nid


def qualified(c, env):
    for i in range(1, 4):
        pair(c, env, f"2026-03-{i:02}")
    for i in range(1, 6):
        decision(c, env, i, "accepted" if i < 5 else "dismissed")


def scribe(summary):
    return next(r for r in summary["ai_adoption"]["agents"] if r["key"] == "scribe")


def test_only_mock_and_plain_provider_label_never_qualify(c, env):
    for i in range(1, 4):
        mid, lid, rid = pair(c, env, f"2026-03-{i:02}", provider="mock", verify=False)
        mark(c, env, "log", mid)
        with pytest.raises(ValueError):
            mark(c, env, "run", rid)
    m = metrics.summary(c, env["project_id"])
    assert m["operations"]["daily_log"]["week_minutes"]["n"] == 3
    assert m["daily_log"]["time_saving"] is None and m["daily_log"]["week_minutes"]["n"] == 0
    assert m["usage"]["active_users"] == 0 and m["operations"]["usage"]["active_users"] == 1
    c.execute("UPDATE ai_runs SET provider='jiaorong'")
    with pytest.raises(ValueError):
        mark(c, env, "run", rid)
    assert metrics.summary(c, env["project_id"])["daily_log"]["time_saving"] is None


def test_archive_does_not_erase_or_inflate_same_day(c, env):
    pid = env["project_id"]
    for i in range(1, 4):
        pair(c, env, f"2026-03-{i:02}")
    def daily():
        return metrics.summary(c, pid)["daily_log"]
    assert daily()["time_saving"] == .9
    for origin in ("audit", "event", "trial", "unknown"):
        nid = note(c, env, "2026-03-01", text="A1010 合成无前缀")
        if origin == "audit":
            db.audit(c, None, "historical.backfill", f"note:{nid}", "batch-1")
        elif origin == "event":
            db.event(c, "historical.source", project_id=pid, ref_id=nid, data={"batch": "batch-2"})
        elif origin == "trial":
            mark(c, env, "note", nid, "trial")
        if origin != "unknown":
            with pytest.raises(ValueError):
                mark(c, env, "note", nid)
        assert daily()["week_minutes"]["n"] == 3 and daily()["time_saving"] == .9
    mark(c, env, "note", nid)
    assert daily()["week_minutes"]["n"] == 2 and daily()["time_saving"] is None
    c.execute("UPDATE notes SET seconds=0 WHERE id=?", (nid,))
    assert src.Ledger(c, pid).check("note", nid)[0] == "unknown"
    mark(c, env, "note", nid)
    assert daily()["week_minutes"]["n"] == 3 and daily()["time_saving"] == .9
    assert db.one(c, "SELECT COUNT(*) n FROM notes")["n"] == 4


def test_four_plus_mock_and_archive_dont_make_five(c, env):
    pid = env["project_id"]
    for i in range(1, 5):
        decision(c, env, i, "accepted" if i < 4 else "dismissed")
    c.execute("UPDATE ai_runs SET ok=0 WHERE id=4")
    mark(c, env, "run", 4)
    # 失败的运行不能当作视觉建议，恢复成功状态并重新核验后再查第4个处置样本。
    assert scribe(metrics.summary(c, pid))["adoption"]["n"] == 3
    c.execute("UPDATE ai_runs SET ok=1 WHERE id=4")
    mark(c, env, "run", 4)
    run(c, env, "log.draft", provider="mock")
    nid = note(c, env, "2026-04-05", text="合成")
    db.audit(c, None, "historical.backfill", f"note:{nid}")
    db.insert(c, "note_classify", dict(note_id=nid, project_id=pid, user_id=env["users"]["tech1"],
        decision="accepted", decided_at=db.now_iso(), created_at=db.now_iso()))
    m = metrics.summary(c, pid)
    assert scribe(m["operations"])["calls"] == scribe(m["operations"])["adoption"]["n"] == 5
    assert scribe(m)["success"] == {"k": 4, "n": 4, "rate": None}
    assert scribe(m)["adoption"] == {"k": 3, "n": 4, "rate": None}
    decision(c, env, 6, "accepted")
    row = scribe(metrics.summary(c, pid))
    assert row["success"] == {"k": 5, "n": 5, "rate": 1.0}
    assert row["adoption"] == {"k": 4, "n": 5, "rate": .8}
    db.audit(c, env["users"]["tech1"], "note.classify", "note:1", "manual:ticket")
    assert scribe(metrics.summary(c, pid))["adoption"]["n"] == 4


def test_four_calls_with_failure_and_fifth_valid(c, env):
    lid = db.insert(c, "logs", dict(project_id=env["project_id"], author_id=env["users"]["tech1"],
        log_date="2026-03-01", started_at=db.now_iso()))
    for i in range(4):
        mark(c, env, "run", run(c, env, "log.draft", ok=i != 3, http_calls=1, log_id=lid))
    run(c, env, "log.draft", provider="mock")
    def stats():
        return scribe(metrics.summary(c, env["project_id"]))["success"]
    assert stats() == {"k": 3, "n": 4, "rate": None}
    mark(c, env, "run", run(c, env, "log.draft", http_calls=1, log_id=lid))
    assert stats() == {"k": 4, "n": 5, "rate": .8}


@pytest.mark.parametrize("duration", [15, 0, None])
def test_reports_count_vs_timed_and_csv(c, env, duration):
    pid = env["project_id"]
    for i in range(3):
        start, end = f"2026-0{i+1}-01", f"2026-0{i+1}-07"
        rid = run(c, env, "report.week", period=[start, end], http_calls=1)
        _, lid, _ = pair(c, env, start)
        idx = {}
        facts = reports.build_facts(c, pid, start, end, field_index=idx)
        assert facts["logs"]["ids"] == [lid]
        facts.update(draft_provider="jiaorong", field_index=idx)
        if i == 1:
            facts["backfill_batch"] = "archive"
        r = db.insert(c, "reports", dict(project_id=pid, kind="week", period_start=start, period_end=end,
            gen_seconds=duration if not i else None, ai_run_id=rid, created_by=env["users"]["tech1"],
            created_at=db.now_iso(), facts_json=db.dumps(facts)))
        if not i:
            mark(c, env, "run", rid)
            mark(c, env, "report", r)
        elif i == 1:
            with pytest.raises(ValueError):
                mark(c, env, "report", r)
    adm = login("admin")
    m = adm.get("/api/metrics").json()
    assert m["reports"]["count"] == 3 and m["reports"]["verified_count"] == 1
    assert m["reports"]["gen_seconds"]["n"] == int(duration is not None)
    assert m["reports"]["gen_seconds"]["median"] == duration
    rows = list(csv.reader(io.StringIO(adm.get("/api/metrics/export.csv").content.decode("utf-8-sig"))))
    assert next(r for r in rows if r[4] == "报表总量")[6] == "3"
    time = next(r for r in rows if r[4] == "生成用时")
    assert time[8] == time[11] == str(int(duration is not None))
    assert time[9] == "—" if duration is None else float(time[9]) == duration


def test_review_permissions_version_and_project_scope(c, env):
    adm = login("admin")
    pid = env["project_id"]
    nid = note(c, env, "2026-01-01", 3, text="不导出的合成正文")
    path = "/api/metrics/sources"
    def item():
        return adm.get(path, params={"kind":"note", "id":nid}).json()["items"][0]
    body = dict(kind="note", id=nid, revision=item()["revision"], source="field", batch="P1", evidence="R1")
    for name in ("tech1", "pm"):
        client = login(name)
        assert client.get("/api/metrics").status_code == 403
        assert client.get(path + "?kind=note").status_code == 403
        assert client.post(path, json=body).status_code == 403
        assert client.get("/api/metrics/export.csv").status_code == 403
    assert adm.post(path, json=body).status_code == 200
    assert adm.post(path, json=body).status_code == 409
    assert item()["source"] == "field" and item()["reviewed_by"] == env["users"]["admin"]
    assert "合成正文" not in str(item()) and "合成正文" not in adm.get("/api/metrics/export.csv").text
    assert adm.post(path, json={**body, "revision":item()["revision"], "source":"unknown"}).is_success
    assert item()["source"] == "unknown" and db.one(c, "SELECT COUNT(*) n FROM events WHERE kind='metrics.source'")["n"] == 2
    other = db.insert(c, "projects", dict(name="隔离二", code="T2", created_at=db.now_iso()))
    assert adm.put("/api/me/project", json={"project_id":other}).is_success
    assert adm.get(path+"?kind=note").json()["total"] == 0
    assert adm.post(path, json=body).status_code == 404
    assert adm.get("/api/metrics").json()["operations"]["daily_log"]["notes"] == 0
    assert adm.put("/api/me/project", json={"project_id":pid}).is_success
    assert item()["business_date"] == "2026-01-01"


def test_simulation_excludes_verified_records_and_csv(c, env):
    qualified(c, env)
    c.execute("UPDATE projects SET config_json=?", (db.dumps({"simulation":True, "cadence":"day"}),))
    m = metrics.summary(c, env["project_id"])
    assert not m["ai_adoption"]["agents"] and m["daily_log"]["time_saving"] is None
    assert m["operations"]["daily_log"]["submitted"] == 3
    assert all(x["total"] == x["simulation"] for x in m["sources"])
    assert "仿真项目" in login("admin").get("/api/metrics/export.csv").text


def test_derived_calls_do_not_launder_backfill_or_other_projects(c, env):
    pid, uid = env["project_id"], env["users"]["tech1"]
    other = db.insert(c, "projects", dict(name="隔离二", code="T2", created_at=db.now_iso()))
    foreign = db.insert(c, "logs", dict(project_id=other, author_id=uid, log_date="2026-01-06", started_at=db.now_iso()))
    mid = db.insert(c, "media", dict(project_id=pid, uploader_id=uid, uploaded_at=db.now_iso(),
        sha256="fake", file="fake", ai_file="fake", thumb="fake"))
    n = note(c, env, "2026-01-06", media_json=db.dumps([mid]))
    db.event(c, "historical.source", project_id=pid, ref_id=n, data={"batch": "old"})
    for kind, meta in (("log.draft", dict(log_id=foreign)), ("safety.scan", dict(media=[mid]))):
        with pytest.raises(ValueError):
            mark(c, env, "run", run(c, env, kind, http_calls=1, **meta))
    assert not metrics.summary(c, pid)["ai_adoption"]["agents"]
    assert src.Ledger(c, pid).item("media", mid)["source"] == "historical"


def test_report_references_include_week_and_frozen_versions(c, env):
    day, end = "2026-03-02", "2026-03-08"
    pid = env["project_id"]
    _, lid, _ = pair(c, env, day)
    _, week, _ = pair(c, env, "2026-03-03", period="week")
    db.audit(c, None, "historical.backfill", f"log:{week}")
    for mixed in (False, True):
        idx = {"days": [{"id": lid, "version": 1}], "entries": [{"log_id": week, "version": 1}] if mixed else []}
        rid = run(c, env, "report.week", period=[day, end], http_calls=1)
        r = db.insert(c, "reports", dict(project_id=pid, kind="week", period_start=day, period_end=end,
            gen_seconds=0, ai_run_id=rid, created_by=env["users"]["tech1"], created_at=db.now_iso(),
            facts_json=db.dumps(dict(reports.build_facts(c, pid, day, end), draft_provider="jiaorong", field_index=idx))))
        for kind, i in (("run", rid), ("report", r)):
            if mixed:
                with pytest.raises(ValueError):
                    mark(c, env, kind, i)
            else:
                mark(c, env, kind, i)
    assert metrics.summary(c, pid)["reports"]["gen_seconds"]["n"] == 1
    c.execute("UPDATE logs SET version=2 WHERE id=?", (lid,))
    mark(c, env, "log", lid)
    assert metrics.summary(c, pid)["reports"]["gen_seconds"]["n"] == 0


def test_deleted_note_id_and_duplicate_classification(c, env):
    client = login("tech1")
    def post(text):
        return client.post("/api/notes", json={"text": text, "seconds": 3}).json()["id"]
    first = post("合成试填")
    mark(c, env, "note", first, "trial")
    assert client.delete(f"/api/notes/{first}").is_success
    second = post("合成现场")
    assert first != second
    mark(c, env, "note", second)
    path = f"/api/notes/{second}/classify/dismiss"
    assert client.post(path).is_success and client.post(path).is_success
    assert db.one(c, "SELECT COUNT(*) n FROM events WHERE kind='classify.source'")["n"] == 1
    accepted = decision(c, env, 1, "accepted")
    assert client.post(f"/api/notes/{accepted}/classify/dismiss").status_code == 409


def test_switch_does_not_reassign_manual_baseline(c, env):
    pid = env["project_id"]
    adm = login("admin")
    assert adm.post("/api/metrics/baseline", json={"kind":"report_week", "minutes":45}).is_success
    mark(c, env, "event", adm.get("/api/metrics").json()["baselines"][0]["id"])
    other = db.insert(c, "projects", dict(name="隔离二", code="T2", created_at=db.now_iso()))
    assert adm.put("/api/me/project", json={"project_id":other}).is_success
    assert adm.get("/api/metrics").json()["reports"]["baseline_week_minutes"] is None
    assert metrics.summary(c, pid)["reports"]["baseline_week_minutes"] == 45


def test_missing_times_do_not_make_unrelated_batches_comparable(c, env):
    for i in range(1, 5):
        mid, lid, rid = pair(c, env, f"2026-03-{i:02}", seconds=None if i == 4 else 60)
        if i < 4:
            mark(c, env, "log", mid, batch="other")
        else:
            c.execute("UPDATE logs SET edit_seconds=NULL WHERE id=?", (mid,))
            mark(c, env, "log", mid)
            mark(c, env, "run", rid, batch="other")
            mark(c, env, "log", lid, batch="other")
    dl = metrics.summary(c, env["project_id"])["daily_log"]
    assert dl["week_minutes"]["n"] == dl["manual_minutes"]["n"] == 3
    assert dl["time_saving"] is None and "批次" in dl["time_saving_note"]


def test_historical_log_still_visible_in_report_search_and_question(c, env):
    from conftest import TODAY
    from test_flow import _import
    from test_site import _mklog
    pm, adm = login("pm"), login("admin")
    _import(pm)
    day = TODAY.isoformat()
    content = {"summary":"3#墩桩基进展", "works":[{"part":"3#墩", "process":"桩基",
                "activity_code":"A1010", "desc":"3#墩桩基成孔核查"}]}
    lid = _mklog(c, env, "tech1", day, content, progress=[("A1010", 2, "根", 20)])
    db.audit(c, None, "historical.backfill", f"log:{lid}", "synthetic")
    db.event(c, "log.submit", project_id=env["project_id"], user_id=env["users"]["tech1"], ref_id=lid)
    for source in ("trial", "field"):
        mark(c, env, "note", note(c, env, day, seconds=8, text="A1010 桩基成孔"), source)
    view = adm.get(f"/api/logs/{lid}").json()
    # 有 P6 导入时，展示接口还应补上对应的作业简称，原单保持原样。
    assert view["content"]["works"][0].pop("activity_short")
    assert view["content"] == content and "资料代录" not in str(view)
    assert db.loads(db.one(c, "SELECT content_json FROM logs WHERE id=?", (lid,))["content_json"]) == content
    assert any(x["id"] == lid for x in adm.get(f"/api/logs?date_from={day}&date_to={day}&q=桩基").json())
    report = pm.post("/api/reports", json={"kind":"week","ref_date":day}).json()
    assert report["facts"]["logs"]["ids"] == [lid]
    assert pm.get("/api/reports").json()[0]["missing_snapshot"] is False
    assert any(p["code"]=="A1010" for p in report["facts"]["progress"])
    answer = adm.post("/api/ask", json={"question":"3#墩桩基施工最近有什么问题？","agent":"scribe"}).json()
    assert answer["facts_count"] and f"L{lid}" in answer["refs"]
    result = adm.get("/api/metrics").json()
    assert result["operations"]["daily_log"]["submitted"] == 1 and result["daily_log"]["submitted"] == 0
    assert result["operations"]["daily_log"]["notes"] == 2 and result["daily_log"]["notes"] == 1
    assert result["operations"]["usage"]["active_users"] == 3 and result["usage"]["active_users"] == 0
    assert result["reports"]["count"] == 1 and result["reports"]["verified_count"] == 0
    assert not result["ai_adoption"]["agents"]


def test_first_alert_feedback_is_not_model_adoption(c, env):
    pid, pm = env["project_id"], login("pm")
    now = db.now_iso()
    from app.services.warning_origin import seal
    imp = db.insert(c, "p6_imports", dict(project_id=pid, imported_by=env["users"]["admin"], file_name="synthetic", sha256="fake",
        data_date="2026-04-01", activity_count=6, relation_count=0, is_current=1, imported_at=now))
    seal(c, pid, "import", imp)
    # 仅计划可判定的应开未开不需引入额外模型调用，实际日报首报另在来源链集成测试。
    for i in range(6):
        aid = db.insert(c, "alerts", dict(project_id=pid, import_id=imp, fingerprint=f"QA-{i}",
            activity_code=f"A{i}", activity_name="合成", level="red", rule="late_start", title="核查", detail_json="{}",
            first_detected=now, last_detected=now, as_of="2026-04-01"))
        seal(c, pid, "alert", aid, threshold={"source":"default"}, logs=[])
        path = f"/api/alerts/{aid}/feedback"
        feedback = {"status":"confirmed","note":"合成"}
        if not i:
            original = pm.get(f"/api/alerts/{aid}").json()["revision"]
            assert pm.post(path,json={"status":"false_alarm","note":"合成"}).is_success
            assert pm.post(path,json={**feedback,"revision":original}).status_code == 409
            assert pm.post(path,json=feedback).status_code == 409
            feedback.update(revision=pm.get(f"/api/alerts/{aid}").json()["revision"], note="复核合成原单")
        assert pm.post(path, json=feedback).is_success
        if i == 5:
            db.insert(c, "alert_tags", dict(alert_id=aid, tag="replay", created_at=now))
            with pytest.raises(ValueError):
                mark(c, env, "alert", aid)
        else:
            mark(c, env, "alert", aid)
    m = metrics.summary(c, pid)
    assert m["alerts"]["confirmed"] == 4 and m["alerts"]["feedback_precision"] == .8
    assert m["operations"]["alerts"]["confirmed"] == 5 and m["alerts"]["replay_excluded"] == 1
    assert not m["ai_adoption"]["agents"]



@pytest.mark.parametrize("raw", ["{}", '{"logs":{}}', "invalid"])
def test_missing_report_snapshot_is_preserved_but_not_published(c, env, raw):
    pid = env["project_id"]
    db.insert(c, "users", dict(project_id=pid, username="leader", role="leader", name="合成领导", active=1,
        password_hash=db.one(c, "SELECT password_hash FROM users WHERE id=?", (env["users"]["pm"],))["password_hash"],
        created_at=db.now_iso()))
    rid = db.insert(c, "reports", dict(project_id=pid, kind="week", period_start="2026-03-02",
        period_end="2026-03-08", facts_json=raw, gen_seconds=15, created_at=db.now_iso()))
    pm = login("pm")
    path = f"/api/reports/{rid}"
    listing = pm.get("/api/reports").json()[0]
    assert listing["id"] == rid and listing["missing_snapshot"] is True
    assert login("leader").get(path).status_code == 404
    for response in (pm.get(path), pm.get(path + "/docx"), pm.post(path + "/docx", json={"photo_ids": []}),
                     pm.put(path, json={"narrative": {"overview": "合成复测"}, "status": "published"})):
        assert response.status_code == 409 and "事实底稿" in response.json()["detail"]
    assert db.one(c, "SELECT status, facts_json FROM reports WHERE id=?", (rid,)) == {"status": "draft", "facts_json": raw}
    m = metrics.summary(c, pid)
    assert m["operations"]["reports"]["gen_seconds"]["n"] == 1
    assert m["reports"]["count"] == 1 and m["reports"]["verified_count"] == 0


@pytest.mark.parametrize("missing", ["version", "entries", "logs", "wrong_ids"])
def test_report_needs_frozen_ids_and_versions(c, env, missing):
    day, end = "2026-03-02", "2026-03-08"
    _, lid, _ = pair(c, env, day)
    idx = {"days": [{"id": lid, "version": 1}], "entries": []}
    facts = dict(reports.build_facts(c, env["project_id"], day, end), draft_provider="jiaorong", field_index=idx)
    if missing == "version":
        del idx["days"][0]["version"]
    elif missing == "entries":
        del idx["entries"]
    elif missing == "logs":
        del facts["logs"]
    else:
        facts["logs"]["ids"] = [lid + 1]
    rid = run(c, env, "report.week", period=[day, end], http_calls=1, day_ids=[lid])
    rep = db.insert(c, "reports", dict(project_id=env["project_id"], kind="week", period_start=day, period_end=end,
        gen_seconds=15, ai_run_id=rid, created_by=env["users"]["tech1"], created_at=db.now_iso(),
        facts_json=db.dumps(facts)))
    for kind, i in (("run", rid), ("report", rep)):
        with pytest.raises(ValueError):
            mark(c, env, kind, i)
    assert metrics.summary(c, env["project_id"])["reports"]["verified_count"] == 0

