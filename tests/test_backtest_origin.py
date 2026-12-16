"""D1，四期合成计划。来源在运行和采用两个时点分别核对。"""
from contextlib import closing
from io import BytesIO

import pytest
from docx import Document
from fastapi.testclient import TestClient

from app import db, team_login
from app.main import app
from app.security import hash_password
from app.services import backtest, progress
from conftest import PW, login
from test_warning_evidence import periods


@pytest.fixture
def team(env, monkeypatch):
    monkeypatch.setenv("ZB_PROFILE", "real")
    monkeypatch.setenv("ZB_DEV_LOGIN", "local")
    monkeypatch.setattr(db.settings, "host", "127.0.0.1")
    with closing(db.connect()) as conn:
        for name in ("eng", "other"):
            env["users"][name] = db.insert(conn, "users", dict(
                project_id=env["project_id"], role="eng_sup", name=name, username=name,
                password_hash=hash_password(PW), created_at=db.now_iso()))
    trial = TestClient(app, headers={"x-zb": "1"})
    trial.cookies.set("zb_token", team_login.login(env["users"]["eng"], "synthetic"))
    return login("eng"), login("other"), trial


def _run(c, source="real"):
    files = [("files", (name, data, "application/octet-stream")) for name, data in periods()]
    return c.post("/api/backtest/run", files=files, data={"source": source, "origin": "business"})


def _adopt(c, bid, red=2):
    return c.post(f"/api/backtest/{bid}/adopt", json={"red_slip_days": red, "tolerance_days": 3})


def _word(c, bid):
    r = c.get(f"/api/backtest/{bid}/docx")
    assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
    return next(p.text for p in Document(BytesIO(r.content)).paragraphs if p.text.startswith("数据来源"))


def test_two_sessions_two_supervisors_and_demo(env, team, monkeypatch):
    regular, other, trial = team
    real = _run(regular).json()
    bid = real["id"]
    assert real["source"] == "real" and real["can_adopt"] and real["origin"] == "business"
    for client, mode in ((trial, "trial"), (regular, "simulation")):
        if mode == "simulation":
            monkeypatch.setenv("ZB_DEMO_USERS", "eng")
        assert _run(client, "真实项目数据").status_code == 409
        assert not client.get(f"/api/backtest/{bid}").json()["can_adopt"]
        assert _adopt(client, bid).status_code == 409
        test = _run(client, "test").json()
        assert test["source"] == "test" and not test["can_adopt"] and test["origin"] == mode
        assert _adopt(other, test["id"]).status_code == 409
        assert "仿真/测试数据" in _word(other, test["id"])
    monkeypatch.delenv("ZB_DEMO_USERS")
    assert login("admin").get("/api/metrics").json()["backtest"]["id"] == bid
    assert login("eng").get("/api/backtest/latest?source=test").json()["origin"] == "simulation"
    assert _adopt(login("eng"), test["id"]).status_code == 409
    with closing(db.connect()) as conn:
        assert progress.thresholds(conn, env["project_id"])["red_slip_days"] == 1
        assert db.one(conn, "SELECT count(*) n FROM backtests")["n"] == 3
        assert not db.one(conn, "SELECT 1 FROM audit WHERE action='backtest.adopt'")
    adopted = _adopt(other, bid).json()
    assert adopted["source"] == "real" and adopted["adopted"]["previous_red_slip_days"] == 1
    assert adopted["summary"] == real["summary"] and adopted["sensitivity"] == real["sensitivity"]
    assert _adopt(login("other"), bid).json()["adopted"] == adopted["adopted"]
    assert "真实项目数据" in _word(other, bid)
    with closing(db.connect()) as conn:
        assert progress.thresholds(conn, env["project_id"])["red_slip_days"] == 2
        assert db.one(conn, "SELECT count(*) n FROM audit WHERE action='backtest.adopt'")["n"] == 1


@pytest.mark.parametrize("case", ["legacy", "no_audit", "audit", "trial.source", "metrics.source", "historical.source", "changed"])
def test_pending_read_only_and_previous_valid_kept(env, team, case):
    eng, other, _ = team
    first, second = _run(eng).json(), _run(eng).json()
    bid, pid = second["id"], env["project_id"]
    with closing(db.connect()) as c:
        stale = backtest.get(c, pid, bid)
        if case == "legacy":
            c.execute("UPDATE backtests SET params_json=json_remove(params_json,'$.origin') WHERE id=?", (bid,))
        elif case == "no_audit":
            c.execute("UPDATE audit SET detail='source=real' WHERE action='backtest.run' AND target=?", (f"backtest:{bid}",))
        elif case == "audit":
            db.audit(c, None, "historical.backfill", f"backtest:{bid}")
        elif case == "changed":
            c.execute("UPDATE backtests SET sensitivity_json='[]' WHERE id=?", (bid,))
        else:
            mark = dict(kind="backtest", source="trial" if case == "trial.source" else "historical")
            db.event(c, case, project_id=pid, ref_id=bid, data=mark)
        # 同号随手记及不同项目不影响旧版。
        db.event(c, "historical.source", project_id=pid, ref_id=first["id"], data={"kind": "note"})
        db.event(c, "historical.source", project_id=pid + 1, ref_id=first["id"], data={"kind": "backtest"})
        with pytest.raises(backtest.BacktestError) as exc:
            backtest.adopt(c, db.one(c, "SELECT * FROM users WHERE username='eng'"), stale, 2, 3)
        assert exc.value.status == 409
    assert _adopt(other, bid).status_code == 409
    detail = other.get(f"/api/backtest/{bid}").json()
    assert not detail["can_adopt"] and detail["source"] == "pending" and detail["summary"] == second["summary"]
    assert "来源待核" in _word(other, bid)
    assert other.get("/api/backtest/latest?source=pending").json()["id"] == bid
    assert other.get("/api/backtest/latest?source=real").json()["id"] == first["id"]
    assert login("admin").get("/api/metrics").json()["backtest"]["id"] == first["id"]
    assert _run(eng, "pending").status_code == 400
    with closing(db.connect()) as c:
        assert progress.thresholds(c, pid)["red_slip_days"] == 1
        assert db.one(c, "SELECT count(*) n FROM backtests")["n"] == 2


def test_simulation_rehearsal_only(env, team, monkeypatch):
    eng, _, _ = team
    bid = _run(eng).json()["id"]
    monkeypatch.setenv("ZB_PROFILE", "dev")
    with closing(db.connect()) as c:
        c.execute("UPDATE projects SET config_json=? WHERE id=?", (db.dumps({"simulation": True}), env["project_id"]))
    assert _run(eng).status_code == 409
    assert eng.get("/api/backtest/latest?source=real").json() is None
    assert eng.get(f"/api/backtest/{bid}").json()["source"] == "test"
    assert _adopt(eng, bid).status_code == 409
    assert "仿真/测试数据" in _word(eng, bid)
    assert _run(eng, "test").json()["origin"] == "simulation"
    assert login("admin").get("/api/metrics").json()["backtest"] is None


def test_threshold_proof_recheck_and_recovery(env, team):
    eng, other, _ = team
    admin = login("admin")
    pid = env["project_id"]
    with closing(db.connect()) as conn:
        def source():
            return backtest.threshold_origin(conn, pid)

        def config():
            return db.loads(db.one(conn, "SELECT config_json FROM projects WHERE id=?", (pid,))["config_json"])

        assert source()["source"] == "default"
        first, second = _run(eng).json()["id"], _run(eng).json()["id"]
        assert _adopt(other, first, 2).is_success
        assert source() == dict(source="business", backtest_id=first, reason="")
        assert _adopt(other, second, 3).is_success
        assert source()["backtest_id"] == second and backtest.qualified(conn, pid, first)
        assert not backtest.qualified(conn, pid + 1, first)
        db.audit(conn, None, "historical.backfill", f"backtest:{first}")
        assert not backtest.qualified(conn, pid, first)
        assert source()["backtest_id"] == second
        db.event(conn, "trial.source", project_id=pid, ref_id=second, data={"kind": "backtest", "source": "trial"})
        assert source()["source"] == "unknown" and source()["reason"]
        assert progress.thresholds(conn, pid)["red_slip_days"] == 3
        assert "来源待核" in _word(eng, second)
        # 升级前即使恰巧采用了默认值，丢失出处时也不能被识别为初始默认值。
        conn.execute("UPDATE projects SET config_json='{}' WHERE id=?", (pid,))
        conn.execute("UPDATE backtests SET params_json='{}' WHERE id=?", (second,))
        assert source()["source"] == "unknown" and "来源待核" in _word(eng, second)
        assert admin.put("/api/project", json={"name": "合成", "thresholds": {"orange_min_days": 4}}).is_success
        assert source()["source"] == "business" and source()["backtest_id"] is None
        bid = _run(eng).json()["id"]
        assert _adopt(other, bid).is_success
        assert source()["backtest_id"] == bid and "threshold_manual" not in config()
        assert config()["thresholds"]["orange_min_days"] == 4
        # 未重新核定的变动不能继承上一版的出处。
        conn.execute("UPDATE projects SET config_json=json_set(config_json,'$.thresholds.orange_min_days',5) WHERE id=?", (pid,))
        assert source()["source"] == "unknown"


def test_custom_thresholds_without_proof_cannot_be_upgraded_by_red_only(env, team):
    eng, _, _ = team
    pid = env["project_id"]
    with closing(db.connect()) as c:
        bid = _run(eng).json()["id"]
        c.execute("UPDATE projects SET config_json=? WHERE id=?", (db.dumps({"thresholds": {"orange_min_days": 3}}), pid))
        assert backtest.threshold_origin(c, pid)["source"] == "unknown"
        assert _adopt(eng, bid).status_code == _run(eng).status_code == 409
        assert not eng.get(f"/api/backtest/{bid}").json()["can_adopt"]
        assert _run(eng, "test").is_success
        assert backtest.threshold_origin(c, pid)["source"] == "unknown"


def test_revoked_threshold_blocks_descendants_not_independent_baseline(env, team):
    eng, other, trial = team
    pid = env["project_id"]
    fallback = _run(eng).json()["id"]
    parent = _run(eng).json()["id"]
    assert _adopt(other, parent, 2).is_success
    child = _run(eng).json()
    assert child["params"]["threshold_origin"]["backtest_id"] == parent
    assert child["params"]["thresholds"]["red_slip_days"] == 2
    # 改采另一组阈值不改变先前已按 2 天算出的版本及其出处。
    assert _adopt(other, parent, 1).is_success
    assert _adopt(other, child["id"], 3).is_success
    last = _run(eng).json()["id"]
    assert login("admin").get("/api/metrics").json()["backtest"]["id"] == last
    with closing(db.connect()) as conn:
        db.event(conn, "historical.source", project_id=pid, ref_id=parent, data={"kind": "backtest"})
        assert backtest.threshold_origin(conn, pid)["source"] == "unknown"
        assert not backtest.qualified(conn, pid, last)
        assert progress.thresholds(conn, pid)["red_slip_days"] == 3
    admin, fresh = login("admin"), login("eng")
    for bid in (parent, child["id"], last):
        assert fresh.get(f"/api/backtest/{bid}").json()["source"] == "pending"
        assert _adopt(fresh, bid).status_code == 409
    assert "待核" in _word(fresh, last)
    assert admin.get("/api/metrics").json()["backtest"]["id"] == fallback
    assert fresh.get("/api/backtest/latest?source=real").json()["id"] == fallback
    blocked = _run(fresh)
    assert blocked.status_code == 409 and "管理员" in blocked.json()["detail"]
    assert _run(fresh, "test").is_success
    assert _adopt(fresh, fallback).status_code == 409
    # 管理员明确按原值核定，重登录可以新办，不追认失去依据的旧版本。
    assert admin.put("/api/project", json={"name": "合成", "thresholds": {"red_slip_days": 3}}).is_success
    assert _run(trial).status_code == 409
    rerun = _run(login("other")).json()
    assert rerun["source"] == "real" and rerun["params"]["threshold_origin"]["backtest_id"] is None
    assert rerun["params"]["thresholds"]["red_slip_days"] == 3
    assert admin.get("/api/metrics").json()["backtest"]["id"] == rerun["id"]
    assert fresh.get(f"/api/backtest/{last}").json()["source"] == "pending"
    assert _adopt(fresh, last).status_code == 409
    assert _adopt(fresh, rerun["id"]).is_success


def test_threshold_changed_during_calculation_discards_stale_result(env, team, monkeypatch):
    eng, other, _ = team
    original = _run(eng).json()["id"]
    run = backtest.run

    def change_after_calculation(*args):
        result = run(*args)
        # 实际数值不变，依据从默认变成采用回测。
        assert _adopt(other, original, 1).is_success
        return result

    monkeypatch.setattr(backtest, "run", change_after_calculation)
    blocked = _run(eng)
    assert blocked.status_code == 409 and "变更" in blocked.json()["detail"]
    with closing(db.connect()) as conn:
        assert db.one(conn, "SELECT count(*) n FROM backtests")["n"] == 1
        assert backtest.threshold_origin(conn, env["project_id"])["backtest_id"] == original


def _marked(c, label, location, source):
    files = []
    for name, blob in periods():
        if location == "filename":
            name = f"{label}-{name}"
        if location == "short":
            blob = blob.replace(b"BRG-03", f"BRG-{label}".encode())
        if location == "full":
            blob = blob.replace(b"proj_short_name", b"proj_short_name\tproj_name")
            blob = blob.replace(b"BRG-03", f"BRG-03\tBRG-{label}".encode())
        files.append(("files", (name, blob, "application/octet-stream")))
    return c.post("/api/backtest/run", files=files, data={"source": source})


@pytest.mark.parametrize("location", ["filename", "short", "full"])
def test_explicit_synthetic_names_cannot_be_real(team, location):
    eng, _, _ = team
    for marker in ("反推", "模拟", "仿真", "历史回放", "BackCast", "SIM", "replay"):
        blocked = _marked(eng, marker, location, "real")
        assert blocked.status_code == 400 and "仿真" in blocked.json()["detail"]
        accepted = _marked(eng, marker, location, "test")
        assert accepted.is_success and accepted.json()["source"] == "test"
        assert all(p["derived"] for p in accepted.json()["periods_report"])
    assert eng.get("/api/backtest/latest?source=real").json() is None
    assert _marked(eng, "SIMPLE", location, "real").is_success  # 英文单词中的 SIM 不误伤


def test_legacy_selection_with_replay_marker_becomes_pending(team, monkeypatch):
    from app.services import warning_evidence
    eng, other, _ = team
    good = _run(eng).json()["id"]
    with monkeypatch.context() as old:
        # 模拟旧版漏掉文件名回放标记，运行审计仍与当时的结果一致。
        old.setattr(warning_evidence, "synthetic", lambda row: False)
        bid = _marked(eng, "replay", "filename", "real").json()["id"]
    assert other.get(f"/api/backtest/{bid}").json()["source"] == "pending"
    assert "待核" in _word(other, bid)
    assert _adopt(other, bid).status_code == 409
    assert login("admin").get("/api/metrics").json()["backtest"]["id"] == good
