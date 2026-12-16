"""在线预警来源隔离。只用合成 XER、临时库与离线模型。"""
import csv
import io
from contextlib import closing

import pytest
import time_machine
from fastapi.testclient import TestClient

import conftest as cf
import test_warning_evidence as we
from app import db, team_login
from app.services.metric_sources import Ledger
from test_metric_sources import mark, run


@pytest.fixture
def project(env, monkeypatch):
    we.team(env)
    with closing(db.connect()) as c:
        c.execute("UPDATE projects SET config_json=? WHERE id=?",
                  (db.dumps({"cadence": "day"}), env["project_id"]))
    monkeypatch.setenv("ZB_PROFILE", "real")
    monkeypatch.setenv("ZB_DEV_LOGIN", "local")
    monkeypatch.setattr(cf.settings, "host", "127.0.0.1")
    monkeypatch.setattr(we.alerts, "_send_webhook", lambda *_: "skipped")
    monkeypatch.setattr(we.alerts, "_send_email", lambda *_: "skipped")
    return env


def restricted(project, monkeypatch, name, mode):
    if mode == "demo":
        with monkeypatch.context() as patch:
            patch.setenv("ZB_DEMO_USERS", name)
            client = cf.login(name)
    else:
        client = TestClient(cf.app)
        client.headers["x-zb"] = "1"
        client.cookies.set("zb_token", team_login.login(project["users"][name], "synthetic"))
    # 演示名单移除后，旧会话不能直接升格。
    access = client.get("/api/me").json()["warning_access"]
    assert access["source"] == ("trial" if mode == "trial" else "simulation")
    assert access["message"]
    return client


def field(c, project, iid, pcts=None):
    pid = project["project_id"]
    lid = we.field(c, pid, project["users"]["tech1"], iid, pcts or {"A1": 23, "A2": 23, "A3": 74, "A4": 74})
    rid = run(c, project, "log.draft", http_calls=1, log_id=lid)
    c.execute("UPDATE logs SET ai_run_id=?,ai_draft_json=? WHERE id=?",
              (rid, db.dumps({"summary": "隔离用合成底稿"}), lid))
    mark(c, project, "run", rid)
    mark(c, project, "log", lid)
    return lid


def import_file(c, project, n):
    return we.p6.import_schedule(c, project["project_id"], project["users"]["eng"],
                                 "base.xer", we.xer(n))["import_id"]


def report(client):
    response = client.get("/api/warnings")
    assert response.is_success, response.text
    return response.json()


@pytest.mark.parametrize("mode", ["trial", "demo"])
def test_same_account_cannot_reserve_reviews_or_sign_for_others(project, monkeypatch, mode):
    pid = project["project_id"]
    with time_machine.travel(we.day(7)+" 12:00:00", tick=False), closing(db.connect()) as c:
        bad = restricted(project, monkeypatch, "eng", mode)
        pm = restricted(project, monkeypatch, "pm", mode)
        assert team_login.login(project["users"]["admin"], "synthetic") is None
        assert bad.put("/api/project", json={"name": "合成", "thresholds": {}}).status_code == 403
        with monkeypatch.context() as patch:
            patch.setenv("ZB_DEMO_DAY", we.day(7))
            assert cf.login("admin").put("/api/project", json={"name": "合成", "thresholds": {}}).status_code == 409
        assert bad.post("/api/p6/preview", files={"file": ("base.xer", we.xer(1))}).is_success
        eng = cf.login("eng")
        iid = import_file(c, project, 1)
        body = dict(import_id=iid, reference="合成批准-甲")
        assert bad.post("/api/warnings/target", json=body).status_code == 409
        assert eng.post("/api/warnings/target", json=body).is_success
        lid = field(c, project, iid)
        assert bad.post("/api/alerts/detect", json={}).status_code == 409
        assert eng.post("/api/alerts/detect", json={}).json()["new"] == 2
        assert eng.post("/api/alerts/detect", json={}).json()["new"] == 0
        initial = next(r for r in report(eng)["rows"] if r["code"] == "M1")
        aid = initial["alerts"][0]
        path = f"/api/alerts/{aid}"
        assert bad.post(path+"/notify").status_code == 409
        assert bad.post(path+"/explain").status_code == 409
        assert eng.post(path+"/notify").is_success
        notice = db.one(c, "SELECT id FROM notifications WHERE user_id=? AND alert_id=?",
                        (project["users"]["eng"], aid))["id"]
        read = f"/api/notifications/{notice}/read"
        assert bad.post(read).status_code == 409
        assert bad.post("/api/notifications/read").is_success
        assert not db.one(c, "SELECT read_at FROM notifications WHERE id=?", (notice,))["read_at"]
        assert eng.post(read).is_success
        assert bad.post(path+"/feedback", json={"status": "confirmed"}).status_code == 409
        assert eng.post(path+"/feedback", json={"status": "confirmed"}).is_success
        decide = f"/api/todo/alerts/{aid}/crash-decision"
        assert pm.post(decide, json={"decision": "defer"}).status_code == 409
        assert cf.login("pm").post(decide, json={"decision": "defer"}).is_success
        mark(c, project, "alert", aid, batch="NOTICE-01")
        assert Ledger(c, pid).check("alert", aid)[0] == "field"
        for source in ("trial", "historical"):
            c.execute("SAVEPOINT log_test")
            db.event(c, "metrics.source", project_id=pid, user_id=project["users"]["admin"],
                     ref_id=lid, data={"kind": "log", "source": source})
            assert Ledger(c, pid).check("alert", aid)[0] == source
            c.execute("ROLLBACK TO log_test")
            c.execute("RELEASE log_test")
    with time_machine.travel(we.day(24)+" 12:00:00", tick=False), closing(db.connect()) as c:
        bad = restricted(project, monkeypatch, "eng", mode)
        eng = cf.login("eng")
        files = {"file": ("result.xer", we.xer(24, actual=True))}
        assert bad.post("/api/p6/import", files=files).status_code == 409
        outcome = eng.post("/api/p6/import", files=files).json()["import_id"]
        available = [r for r in report(eng)["rows"] if r["can_verify"]]
        assert len(available) == 8
        for r in available:
            body = dict(check_id=r["check_id"], kind=r["kind"], code=r["code"], outcome_import=outcome,
                        reason="verified", reference="独立合成原件-"+r["code"])
            assert bad.post("/api/warnings/review", json=body).status_code == 409
            assert eng.post("/api/warnings/review", json=body).is_success
        result = report(eng)
        we.matrix(result)
        content = eng.get("/api/warnings/export.csv").content.decode("utf-8-sig")
        exported = list(csv.DictReader(io.StringIO(content)))
        assert {(x["编码"], x["结果"]) for x in exported} == {(r["code"], r["outcome"]) for r in result["rows"]}
        assert all(x["来源核对"] == "已留痕" for x in exported if x["结果"] != "unknown")
        # 对每一环分别补标历史。原单不删除，不得继续算入实测。
        m1 = next(r for r in result["rows"] if r["code"] == "M1")
        indices = dict(target=m1["target_id"], check=m1["check_id"], import_id=outcome,
                       notification=notice, receipt=notice, alert=aid, review=m1["review"]["id"],
                       feedback=db.one(c, "SELECT id FROM audit WHERE action='alert.feedback'")["id"],
                       decision=db.one(c, "SELECT id FROM alert_decisions")["id"])
        for kind, ref in indices.items():
            c.execute("SAVEPOINT history_test")
            kind = "import" if kind == "import_id" else kind
            db.audit(c, None, "historical.backfill", f"{kind}:{ref}")
            amended = we.we.read(c, pid)
            first = next(r for r in amended["rows"] if r["code"] == "M1")
            assert first["outcome"] == "unknown" and first["source_issue"], kind
            assert first["review"]["id"] == m1["review"]["id"]
            if kind in ("import", "check", "target"):
                assert not amended["summary"]["node"]["samples"]
            c.execute("ROLLBACK TO history_test")
            c.execute("RELEASE history_test")
        we.matrix(we.we.read(c, pid))


@pytest.mark.parametrize("reason", ["middle", "target", "threshold", "check"])
def test_legacy_reentry_needs_fresh_batch_and_reference(project, reason):
    pid = project["project_id"]
    with time_machine.travel(we.day(7)+" 12:00:00", tick=False), closing(db.connect()) as c:
        client = cf.login("eng")
        first = import_file(c, project, 1)
        def freeze(iid, ref):
            return client.post("/api/warnings/target", json=dict(import_id=iid, reference=ref))
        old = freeze(first, "原批准号").json()["target_id"]
        field(c, project, first)
        assert client.post("/api/alerts/detect", json={}).is_success
        middle = import_file(c, project, 2)
        assert freeze(middle, "新批准号").status_code == 400
        if reason == "middle":
            db.audit(c, None, "historical.backfill", f"import:{middle}")
        elif reason == "threshold":
            c.execute("""UPDATE events SET data_json=json_set(data_json,'$.threshold.backtest_id',99)
                      WHERE kind='warning.source' AND json_extract(data_json,'$.kind')='target'""")
        else:
            c.execute("DELETE FROM events WHERE kind='warning.source' AND json_extract(data_json,'$.kind')=?", (reason,))
        assert freeze(first, "新批准号").status_code == 400
        new = import_file(c, project, 3)
        assert freeze(new, "原批准号").status_code == 400
        assert freeze(new, "新批准号").json()["target_id"] > old
        assert freeze(import_file(c, project, 4), "重复批准号").status_code == 400
        assert all(r["source_issue"] for r in report(client)["rows"] if r["target_id"] == old)
        assert db.one(c, "SELECT COUNT(*) AS n FROM warning_targets WHERE project_id=?", (pid,))["n"] == 2


def test_plan_marked_only_in_long_name_and_legacy_threshold(project):
    with time_machine.travel(we.day(7)+" 12:00:00", tick=False), closing(db.connect()) as c:
        pid = project["project_id"]
        eng = cf.login("eng")
        raw = we.xer(1).replace(b"proj_short_name", b"proj_short_name\tproj_name").replace(
            b"BRG-03", "BRG-03\t回放批次".encode())
        iid = we.p6.import_schedule(c, pid, project["users"]["eng"], "ok.xer", raw)["import_id"]
        assert eng.post("/api/warnings/target", json=dict(import_id=iid, reference="旧号")).status_code == 400
        current = import_file(c, project, 2)
        body = dict(import_id=current, reference="新号")
        th = {"red_slip_days": 2}
        c.execute("UPDATE projects SET config_json=? WHERE id=?", (db.dumps({"thresholds": th}), pid))
        assert eng.get("/api/project/thresholds").json()["source_issue"]
        assert eng.post("/api/warnings/target", json=body).status_code == 400
        assert cf.login("admin").put("/api/project", json={"name": "合成", "thresholds": th}).is_success
        assert not eng.get("/api/project/thresholds").json()["source_issue"]
        assert eng.post("/api/warnings/target", json=body).is_success


@pytest.mark.parametrize("case", ["trial_first", "trial_upgrade", "ordinary_upgrade"])
def test_alert_reuse_tracks_each_risk_version(project, case):
    """保持预警单号，复查同一单后续使用的新风险，普通同题仍能核验。"""
    pid = project["project_id"]
    with time_machine.travel(we.day(7)+" 12:00:00", tick=False), closing(db.connect()) as c:
        eng = cf.login("eng")
        iid = import_file(c, project, 1)
        assert eng.post("/api/warnings/target", json=dict(import_id=iid, reference="批复一")).is_success

        def add(name, severity, progress):
            uid = project["users"][name]
            lid = we.field(c, pid, uid, iid, progress)
            rid = run(c, project, "log.draft", http_calls=1, log_id=lid)
            c.execute("UPDATE ai_runs SET created_by=? WHERE id=?", (uid, rid))
            issues = [dict(type="设备", activity_code=code, severity=severity, desc="合成异常")
                      for code in (["A3"] if severity == "中" else ["A3", "A1"])]
            c.execute("""UPDATE logs SET ai_run_id=?,ai_draft_json=?,
                       content_json=json_set(content_json,'$.issues',json(?)) WHERE id=?""",
                      (rid, db.dumps({"summary": "隔离合成"}), db.dumps(issues), lid))
            if case.startswith("trial") and name == "tech2":
                db.event(c, "trial.source", user_id=uid, project_id=pid, ref_id=lid,
                         data={"kind":"log", "source":"trial"})
            else:
                mark(c, project, "run", rid)
                mark(c, project, "log", lid)
            return lid

        def detect():
            assert eng.post("/api/alerts/detect", json={}).is_success
            return {r["activity_code"]: r for r in db.all_(c, "SELECT * FROM alerts WHERE status='open'")}

        add("tech1", "中", {"A1":23, "A2":23, "A3":74, "A4":74})
        if case != "trial_first":
            old = detect()
            assert old["A3"]["level"] == "orange"
        lid = add("tech2", "高", {})
        new = detect()
        assert new["A3"]["level"] == "red"
        if case != "trial_first":
            assert old["A3"]["id"] == new["A3"]["id"]
        assert detect()["A3"]["id"] == new["A3"]["id"]
        n = db.one(c, "SELECT COUNT(*) n FROM events WHERE kind='warning.followup' AND ref_id=?",
                   (new["A3"]["id"],))["n"]
        assert n == (0 if case == "trial_first" else 1)
        for code in ("A1", "A2", "A3"):
            aid = new[code]["id"]
            assert eng.post(f"/api/alerts/{aid}/feedback", json={"status":"confirmed"}).is_success
            if code == "A2" or case == "ordinary_upgrade":
                mark(c, project, "alert", aid)
            else:
                with pytest.raises(ValueError):
                    mark(c, project, "alert", aid)
        assert len(Ledger(c, pid).eligible("alert")) == (3 if case == "ordinary_upgrade" else 1)
        if case == "ordinary_upgrade":
            mark(c, project, "log", lid, source="historical")
        assert [x["activity_code"] for x in Ledger(c, pid).eligible("alert")] == ["A2"]
        nodes = {r["code"]:r for r in report(eng)["rows"] if r["kind"] == "node"}
        assert nodes["M1"]["source_issue"] and not nodes["M2"]["source_issue"]
        aid = new["A2"]["id"]
        assert eng.post(f"/api/alerts/{aid}/feedback", json={"status":"closed"}).is_success
        assert eng.get("/api/notifications").is_success
        notice = db.one(c, "SELECT id FROM notifications WHERE user_id=? AND alert_id=?",
                        (project["users"]["eng"], aid))["id"]
        def receipt():
            return next(n for n in eng.get(f"/api/alerts/{aid}").json()["notifications"] if n["id"] == notice)
        assert receipt()["settled_at"] and not receipt()["read_at"]
        c.execute("""UPDATE events SET data_json=json_set(data_json,'$.automatic',0)
                     WHERE kind='warning.source' AND ref_id=? AND json_extract(data_json,'$.kind')='receipt'""",
                  (notice,))
        assert receipt()["receipt_pending"] and not receipt()["read_at"]


@pytest.mark.parametrize("mode,execute", [("trial", False), ("demo", True)])
def test_cross_period_interventions_keep_the_original_owner(project, monkeypatch, mode, execute):
    """同一业务项目内，换身份不能代签、代执行或抢占经理选定的版次。"""
    import test_warning_interventions as wi
    pid, users = project["project_id"], project["users"]
    with time_machine.travel(we.day(7)+" 09:00:00", tick=False), closing(db.connect()) as c:
        eng, pm = cf.login("eng"), cf.login("pm")
        guest = restricted(project, monkeypatch, "eng", mode)
        guest_pm = restricted(project, monkeypatch, "pm", mode)
        iid = we.p6.import_schedule(c, pid, users["eng"], "base.xer", wi.plan(1))["import_id"]
        wi.ok(eng.post("/api/warnings/target", json={"import_id": iid, "reference":"合成批准-干预"}))
        field(c, project, iid, {"A1":23,"A2":80,"A3":80,"A4":80,"A5":80})
        wi.ok(eng.post("/api/alerts/detect", json={}))
        first = wi.getrows(eng)["M1"]
        aid = first["alerts"][0]
        wi.ok(eng.post(f"/api/alerts/{aid}/feedback", json={"status":"confirmed"}))
        answer = wi.ask(eng, wi.MULTI.replace("A1010", "甲段开挖"))
        assert wi.share(guest, answer, "A").status_code == 409
        case = wi.ok(wi.share(eng, answer, "A"))["id"]
        mid = wi.ok(pm.post("/api/cmd/minutes", json={"text":"工程主管核实甲段作业面，明天复查。"}))["meeting"]["id"]
        item = wi.ok(pm.post(f"/api/meetings/{mid}/items", json=dict(
            text=f"复盘#{case} A1 交接", owner_id=users["eng"], due_date=we.day(9))))["id"]

        def act(client, action, rev):
            return client.post(f"/api/recovery-experience/{case}/track", json=dict(
                action=action, revision=rev, item_id=item, evidence="合成核实凭证"))

        assert act(guest_pm, "link", 1).status_code == 409
        wi.ok(act(pm, "link", 1))
        assert act(guest, "ack", 2).status_code == 409
        wi.ok(act(eng, "ack", 2))
        assert act(guest, "execute", 3).status_code == 409
        assert wi.getrows(eng)["M1"]["intervention"] == "none"
        if execute:
            wi.ok(act(eng, "execute", 3))
            assert wi.record(guest, case, "ineffective", 4, code="A1").status_code == 409
            wi.ok(wi.record(eng, case, "ineffective", 4, code="A1"))
    with time_machine.travel(we.day(9)+" 12:00:00", tick=False), closing(db.connect()) as c:
        we.p6.import_schedule(c, pid, users["eng"], "later.xer", wi.plan(9))
        assert act(cf.login("eng"), "execute", 5 if execute else 3).status_code == 400
    with time_machine.travel(we.day(24)+" 12:00:00", tick=False), closing(db.connect()) as c:
        eng = cf.login("eng")
        end = we.p6.import_schedule(c, pid, users["eng"], "actual.xer", wi.plan(24))["import_id"]
        row = wi.getrows(eng)["M1"]
        assert row["signature"] == first["signature"]
        assert wi.verify(eng, row, end).status_code == (400 if execute else 200)
        value = wi.getrows(eng)["M1"]
        assert value["outcome"] == ("unknown" if execute else "TP")
        assert value["intervention"] == ("executed" if execute else "none")
        items = csv.DictReader(io.StringIO(eng.get("/api/warnings/export.csv").content.decode("utf-8-sig")))
        exported = next(r for r in items if r["编码"] == "M1")
        assert exported["结果"] == value["outcome"] and exported["干预"] == ("是" if execute else "无")
