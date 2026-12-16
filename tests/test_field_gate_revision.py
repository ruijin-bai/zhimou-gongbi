"""开工条件与两期工效。全部在隔离项目合成，无需上传计划原件。"""
from contextlib import closing
from datetime import date, timedelta

from app import db
from app.services import field_efficiency, p6
from conftest import login, sample_xer
from test_field_efficiency import entry, site
from test_gate import world, _cond

ROOT = "/api/gate/A1030"
FIELD = "/api/field-efficiency"


def test_site_periods_and_missing_quantity_are_not_zero(site):
    c, pid, a, b, start = site
    entry(c, pid, b, start + timedelta(days=2), 4, 1, 24, 20, "根")
    entry(c, pid, b, start + timedelta(days=9), 4, 1, 0, 20, "立方")
    entry(c, pid, b, start + timedelta(days=10), 4, 1, 38, 22, "米", status="submitted")
    entry(c, pid, a, start + timedelta(days=10), 5, 1, 22, 22, "立方",
          extra={"works":[{"activity_code":"A2010"}]})
    eng, pm = login("eng"), login("pm")
    payload = eng.get(FIELD).json()
    rows = {(r["team"], r["unit"]): r for r in payload["rows"]}
    assert payload["windows"] == [list(w) for w in field_efficiency.periods(date.today())]
    first = rows["甲分包", "米"]
    assert first["old"]["rate"] == 3 and first["now"]["rate"] == 2
    assert "增投人日但单位产出下降" in first["flags"]
    for d in (first["old"], first["now"]):
        assert sum(x["qty"] for x in d["daily"]) == d["approved"]
        assert sum(x["people"] for x in d["daily"]) == d["people"]
        for sample in d["daily"]:
            ref = pm.get(f'/api/logs/{sample["id"]}').json()
            assert ref["version"] == d["versions"][str(sample["id"])] and ref["dq_review"] is None
    absent = rows["乙分包", "根"]
    assert absent["old"]["approved"] == 24 and absent["now"]["approved"] is None
    assert absent["now"]["rate"] is None and not absent["peers"] and not absent["now"]["refs"]
    assert rows["乙分包", "立方"]["now"]["rate"] == 0
    mixed = rows["乙分包", "米"]["now"]
    assert (mixed["approved"], mixed["reported"], mixed["rate"]) == (30, 38, None)
    shared = rows["甲分包", "立方"]["now"]
    assert shared["rate"] is None and shared["daily"] == [] and "多作业或归属不清" in shared["reasons"]
    assert pm.get(FIELD).json()["rows"] == payload["rows"]
    assert "skipped" not in pm.get(FIELD).json()
    assert login("tech1").get(FIELD).status_code == 403
    assert login("safe").get(FIELD).status_code == 403
    assert eng.get(FIELD+"?current=true").json()["windows"][1][1] == str(date.today())


def test_same_second_plan_cannot_take_previous_progress(site):
    c, pid, a, b, start = site
    prior = p6.current_import(c, pid)
    c.execute("INSERT OR REPLACE INTO log_plan_basis(log_id,import_id) SELECT id,? FROM logs WHERE author_id=?", (prior["id"], a))
    client = login("eng")
    assert client.get(FIELD).json()["rows"]
    new = p6.import_schedule(c, pid, a, "s.xer", sample_xer())["import_id"]
    c.execute("UPDATE p6_imports SET imported_at=? WHERE id=?", (prior["imported_at"],new))
    assert not client.get(FIELD).json()["rows"]
    assert not client.post("/api/ask", json={"question":"分包工效"}).json()["resource"]["rows"]
    lid = entry(c, pid, a, start+timedelta(days=9), 4, 1, 44, 21)
    c.execute("INSERT OR REPLACE INTO log_plan_basis(log_id,import_id) VALUES (?,?)", (lid, new))
    data = client.get(FIELD).json()
    assert data["batch"] == new and len(data["rows"]) == 1
    assert data["rows"][0]["now"]["approved"] == 44 and data["rows"][0]["old"] is None
    assert data["rows"][0]["now"]["refs"] == [lid]


def test_failed_batch_and_feedback_cannot_clear_material(world):
    e, s = login("eng"), login("ss")
    batch = e.get(ROOT).json()["import_id"]
    path = ROOT+"/items/material"
    version = _cond(e.get(ROOT).json(), "material")["evidence_version"]
    assert e.put(path, json=dict(state="ready", batch=batch, evidence_version=version, note="现场核实进场验收记录")).status_code == 200
    with closing(db.connect()) as c:
        bid = db.insert(c, "material_batches", dict(project_id=world["project_id"], category="rebar", name="钢筋",
                qty=5, unit="t", retest_status="fail", arrived_at=str(date.today()), created_at=db.now_iso()))
    def status():
        return _cond(e.get(ROOT).json(), "material")
    assert status()["effective"] == "missing" and status()["conflict"] and status()["locked"]
    assert e.put(path+"/owner", json=dict(owner_id=world["users"]["ss"],batch=batch)).status_code == 200
    assert s.put(path, json=dict(state="ready",batch=batch)).status_code == 403
    for _ in range(2):
        assert s.post(path+"/feedback", json=dict(note="已签收",batch=batch)).status_code == 200
    assert status()["feedback"]["pending"] and status()["effective"] == "missing"
    with closing(db.connect()) as c:
        assert db.one(c, "SELECT COUNT(*) n FROM gate_feedback")["n"] == 1
    for state in ("ready", "na"):
        assert e.put(path, json=dict(state=state,note="人工",batch=batch)).status_code == 400
    assert e.put(f"/api/batches/{bid}/retest",json=dict(status="pass",report_no="复试-2")).status_code == 200
    assert status()["effective"] != "ready" and status()["recheck"] and not status()["locked"]
    assert e.put(path, json=dict(state="ready", batch=batch, evidence_version=status()["evidence_version"],
                                 note="现场复查部位与复试-2")).status_code == 200
    assert status()["effective"] == "ready" and not status()["locked"]


def test_incomplete_conceal_keeps_gate_locked_even_with_result(world):
    e, t = login("eng"), login("tech1")
    rid = t.post("/api/conceal", json=dict(activity_code="A1030", template_key="rebar", part="3#墩承台")).json()["id"]
    from test_conceal import _up
    _up(t, rid, 1, "overview")
    path = f"/api/conceal/{rid}"
    def check():
        r = _cond(e.get(ROOT).json(), "rebar_conceal")
        assert r["effective"] == "missing" and "缺照片" in r["auto_text"] and r["locked"]
        assert r["sources"][0]["params"]["id"] == rid
        assert e.put(ROOT+"/items/rebar_conceal", json=dict(state="ready")).status_code == 400
    check()
    assert t.post(path+"/ready",json=dict(note="缺项反例")).status_code == 200
    assert t.post(path+"/submit",json={}).status_code == 200
    assert e.post(path+"/result",json=dict(result="passed")).status_code == 200
    check()


def test_legacy_approval_without_snapshot_and_unverified_progress_do_not_auto_release(world):
    e = login("eng")
    with closing(db.connect()) as c:
        pid = world["project_id"]
        entry(c,pid,world["users"]["tech1"],date.today(),8,1,15,100,status="submitted")
        db.insert(c, "conceal_records", dict(project_id=pid, activity_code="A1030", template_key="rebar",
                  part="3#墩承台", title="旧验收", status="passed", created_at=db.now_iso()))
    prev = _cond(e.get("/api/gate/A1020").json(), "prev_done")
    assert prev["effective"] != "ready"
    old = _cond(e.get(ROOT).json(), "rebar_conceal")
    assert old["auto_state"] == "ok" and old["effective"] == "unknown" and "快照" in old["auto_text"]
    assert old["locked"]
    assert e.put(ROOT+"/items/rebar_conceal", json=dict(state="ready", note="只有旧登记",
                 evidence_version=old["evidence_version"])).status_code == 400


def test_gate_same_code_stale_read_and_all_mutations(world):
    e = login("eng")
    old = e.get(ROOT).json()["import_id"]
    path = ROOT+"/items/drawing"
    assert e.put(path,json=dict(state="ready",batch=old)).status_code == 200
    assert e.put(path+"/owner",json=dict(owner_id=world["users"]["ss"],batch=old)).status_code == 200
    key = next(c["key"] for c in e.post(ROOT+"/items",json=dict(label="现场量测",batch=old)).json()["conditions"] if c["custom"])
    with closing(db.connect()) as c:
        new = p6.import_schedule(c, world["project_id"], world["users"]["eng"], "x.xer", sample_xer(shift={"A1030":1}))["import_id"]
    assert e.get(ROOT+f"?batch={old}").status_code == 409
    assert e.put(path,json=dict(state="ready",batch=old)).status_code == 409
    assert e.put(path,json=dict(state="ready")).status_code == 409
    assert e.put(path+"/owner",json=dict(owner_id=None,batch=old)).status_code == 409
    assert e.post(ROOT+"/items",json=dict(label="新条件",batch=old)).status_code == 409
    assert e.delete(ROOT+f"/items/{key}?batch={old}").status_code == 409
    assert e.post(f"/api/gate/notify?batch={old}").status_code == 409
    d = e.get(ROOT+f"?batch={new}").json()
    assert _cond(d, "drawing")["manual"] is None and _cond(d, "drawing")["owner"] is None
    assert not any(c["custom"] for c in d["conditions"])
    result = e.put(path,json=dict(state="blocked",note="图纸待补",batch=new)).json()
    assert _cond(result,"drawing")["effective"] == "blocked" and _cond(result,"drawing")["owner"] is None
    with closing(db.connect()) as c:
        archived = db.one(c, "SELECT * FROM gate_item_history WHERE import_id=?", (old,))
        assert db.loads(archived["item_json"])["manual_state"] == "ready"
