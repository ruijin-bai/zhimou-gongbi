"""隔离试用的来源与版本核验。"""
from contextlib import closing

import pytest
from fastapi.testclient import TestClient
from app import db, team_login
from app.ai import docs_registry
from app.main import app
from app.services import gongbi_docs, metric_sources, metrics
from conftest import login
from test_metric_sources import mark, pair, run


def test_team_note_cannot_be_certified_even_after_regular_login(env, monkeypatch):
    monkeypatch.setenv("ZB_PROFILE", "real")
    monkeypatch.setenv("ZB_DEV_LOGIN", "local")
    monkeypatch.setattr(db.settings, "host", "127.0.0.1")
    team = TestClient(app)
    team.headers["x-zb"] = "1"
    team.cookies.set("zb_token", team_login.login(env["users"]["tech1"], "synthetic"))
    regular = login("tech1")
    ids = [cli.post("/api/notes", json={"text": "合成记录", "seconds": 12}).json()["id"]
           for cli in (team, regular, team)]
    with closing(db.connect()) as c:
        for i in (ids[0], ids[2]):
            with pytest.raises(ValueError):
                mark(c, env, "note", i)
        mark(c, env, "note", ids[1])
        ledger = metric_sources.Ledger(c, env["project_id"])
        assert [ledger.check("note", i)[0] for i in ids] == ["trial", "field", "trial"]
        assert len(ledger.rows["note"]) == 3 and len(ledger.eligible("note")) == 1


@pytest.mark.parametrize("origin", ["event", "plan", "answer"])
def test_qa_trial_and_outlet_fallback(env, origin):
    pid = env["project_id"]
    with closing(db.connect()) as c:
        rid = run(c, env, "qa.answer", http_calls=1)
        plan = run(c, env, "qa.plan", http_calls=1)
        db.event(c, "qa.ask", project_id=pid, user_id=env["users"]["tech2"],
                 data={"run_id": rid, "degraded": True})
        assert not metric_sources.Ledger(c, pid).item("run", rid)["degraded"]
        db.event(c, "qa.ask", project_id=pid, user_id=env["users"]["tech1"],
                 data={"run_id": rid, "plan_run_id": plan, "degraded": True})
        eid = db.one(c, "SELECT max(id) i FROM events")["i"]
        mark(c, env, "run", rid)
        assert metric_sources.Ledger(c, pid).item("run", rid)["degraded"] is True
        with pytest.raises(ValueError):
            mark(c, env, "event", eid)
        source = {"event": ("event", eid), "plan": ("run", plan), "answer": ("run", rid)}
        mark(c, env, *source[origin], source="trial")
        with pytest.raises(ValueError):
            mark(c, env, "run", plan)
        with pytest.raises(ValueError):
            mark(c, env, "run", rid)
        result = metrics.summary(c, pid)
        assert not result["ai_adoption"]["agents"]
        assert result["operations"]["ai_adoption"]["agents"][0]["degraded"] == 1


@pytest.mark.parametrize("cadence", ["day", "week"])
def test_unpaired_periods_have_no_saving(env, cadence):
    pid = env["project_id"]
    with closing(db.connect()) as c:
        c.execute("UPDATE projects SET config_json=?", (db.dumps({"cadence": cadence}),))
        for day in ("02", "09", "16", "23"):
            mid, lid, _ = pair(c, env, "2026-03-" + day, period=cadence)
        assert metrics.summary(c, pid)["daily_log"]["time_saving"] is not None
        c.execute("UPDATE logs SET log_date='2026-04-30' WHERE id=?", (mid,))
        mark(c, env, "log", mid)
        assert metrics.summary(c, pid)["daily_log"]["time_saving"] is None


@pytest.mark.parametrize("prefix", [29, 39, 120])
def test_contact_subject_keeps_quantity_or_uses_reference(prefix):
    facts = dict(src_type="finding", area="quality", src_id=7, date="2026-12-16",
                 title="甲"*prefix + "13 根", desc="核定 13 根", photos=[], area_name="质量",
                 requirement="核对原单", basis="合成", company="合成甲", project="合成")
    content = docs_registry.rule("work_contact", facts)
    assert len(content["subject"]) <= 50
    assert "13 根" in content["subject"] or "[Q7]" in content["subject"]
    assert "13 根" in content["fact"] and facts["title"] in gongbi_docs._title("work_contact", facts)


def test_trial_voice_survives_retry_and_id_reuse(env, monkeypatch):
    from test_offline_sync import _voice, _row, _fail_asr
    monkeypatch.setenv("ZB_PROFILE", "real")
    monkeypatch.setenv("ZB_DEV_LOGIN", "local")
    monkeypatch.setattr(db.settings, "host", "127.0.0.1")
    team = TestClient(app)
    team.headers["x-zb"] = "1"
    team.cookies.set("zb_token", team_login.login(env["users"]["tech1"], "synthetic"))
    regular = login("tech1")
    with monkeypatch.context() as patch:
        _fail_asr(patch)
        pid = _voice(team, "trial-retry-0701").json()["pending_id"]
        discarded = _voice(team, "trial-retry-0702").json()["pending_id"]
        assert regular.post(f"/api/quick/voice/{discarded}/discard").is_success
    assert regular.post(f"/api/quick/voice/{pid}/retry").is_success
    new = _voice(regular, "regular-retry-0703").json()["pending_id"]
    assert new == discarded
    with closing(db.connect()) as c:
        with pytest.raises(ValueError):
            mark(c, env, "note", _row(pid)["note_id"])
        mark(c, env, "note", _row(new)["note_id"])
