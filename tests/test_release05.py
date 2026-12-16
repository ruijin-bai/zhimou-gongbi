"""05 工序验收、原单补正和材料证据的隔离反例。"""
from contextlib import closing

from conftest import login, sample_xer, jpeg
from test_gate import world, _cond
from test_conceal import _up
from test_tickets import _receipt, D
from test_site import _mklog
from app import db
from app.services import p6, parts, recovery_memory


def test_missing_evidence_correction_roundtrip(world):
    e, t, ss = login("eng"), login("tech1"), login("ss")
    base = "/api/conceal"
    body = dict(part="3#墩", activity_code="A1030", template_key="rebar")
    rid = t.post(base, json=body).json()["id"]
    url = f"{base}/{rid}"
    def source():
        return e.get(url).json()
    def write(op):
        return url+"/"+op+"?version="+source()["version"]
    def blocked():
        assert _cond(e.get("/api/gate/A1030").json(), "rebar_conceal")["locked"]
        with closing(db.connect()) as c:
            assert recovery_memory.holds(c,world["project_id"],[{"activity_code":"A1030"}])
    _up(t, rid, shot="overview")
    assert t.post(write("ready"), json={"note":"仅登记"}).is_success
    assert t.post(write("submit"),json={}).is_success
    assert e.post(write("result"),json=dict(result="passed",note="原登记")).is_success
    first = source()
    blocked()
    reopen = write("correct")
    for client in (t, ss):
        assert client.post(reopen, json=dict(reason="缺照")).status_code == 403
    assert e.post(reopen, json=dict(reason="  ")).status_code == 400
    assert e.post(reopen, json=dict(reason="缺照")).is_success
    assert e.post(reopen, json=dict(reason="重复")).status_code == 409
    assert e.delete(url+"?version="+source()["version"]).status_code == 409
    assert t.post(write("ready"),json=dict(note="仍缺")).status_code == 400
    assert t.post(write("photos"), data=dict(shot="spacing",place="4#墩"),files={"files":("x.jpg",jpeg((65,84,25)))}).status_code == 400
    tpl=first["template"]
    new_tpl=dict(tpl,name="修订版")
    assert e.put(base+"/templates/rebar",json=new_tpl).is_success
    assert source()["template"]["name"]==tpl["name"]
    for i,s in enumerate(tpl["shots"]):
        if s["key"]!="overview":
            assert t.post(write("photos"),data=dict(shot=s["key"],place="3#墩"),
                          files={"files":("proof.jpg", jpeg((45,i*25,110)))}).is_success
    fields={x["key"]:{"value": x.get("min",1) if x["type"]=="number" else "演练"} for x in tpl["items"]}
    assert t.put(write("fields"),json=dict(fields=fields)).is_success
    assert t.post(write("ready"),json={}).is_success
    assert t.post(write("submit"),json={}).is_success
    old = write("result")
    blocked()
    assert e.post(old,json=dict(result="passed")).status_code==400
    assert e.post(old,json=dict(result="rejected",note="核角度")).is_success
    assert t.post(write("reopen")).is_success
    assert t.post(write("ready"),json={}).is_success
    assert t.post(write("submit"),json={}).is_success
    assert e.post(old,json=dict(result="passed",note="误办")).status_code==409
    assert e.post(url+"/result",json=dict(result="passed",note="无版本")).status_code==409
    assert e.post(write("result"),json=dict(result="passed",note="复核无缺")).is_success
    final=source()
    assert [r["result"] for r in final["versions"]]==["原登记","核角度","复核无缺"]
    assert final["versions"][0]["photos"][0]["media_id"]==first["photos"][0]["media_id"]
    assert len(final["versions"][-1]["photos"])==len(tpl["shots"])
    assert _cond(e.get("/api/gate/A1030").json(),"rebar_conceal")["effective"]=="ready"
    assert e.post(write("correct"),json=dict(reason="重复")).status_code==409
    from app.services import reports
    with closing(db.connect()) as c:
        def inspection():
            return reports.build_facts(c,world["project_id"],D(0),D(0))["quality"]["inspections"][0]
        assert inspection()["label"]=="补正复核通过"
        c.execute("UPDATE conceal_records SET photos_json='[]' WHERE id=?",(rid,))
        assert not inspection()["complete"]
        assert source()["can"]["correct"]
        blocked()


def test_batch_scope_and_old_window(world):
    e,t=login("eng"),login("tech1")
    def mat():
        return _cond(e.get("/api/gate/A1030").json(),"material")
    for n in (7,3):
        row=_receipt(t,part=f"{n}#墩承台",material="钢筋",qty=5,issued_at=D(0),batch_no=f"RB{n}")
        path="/api/batches/%d/retest"%row["batch_id"]
        if n==3:
            assert mat()["locked"]
        fail=e.put(path,json=dict(status="fail",report_no="R1")).json()
        assert mat()["locked"]==(n==3)
        new=dict(status="pass",report_no="R2",version=fail["version"])
        r=e.put(path,json=new)
        assert r.is_success and len(r.json()["history"])==2
        assert e.put(path,json=new).status_code==409
        assert (mat()["effective"]=="ready")==(n==3)
    create=dict(activity_code="A1030",part="3#墩",template_key="rebar")
    x=t.post("/api/conceal",json=create).json()
    url="/api/conceal/"+str(x["id"])
    assert t.delete(url).is_success
    y=t.post("/api/conceal",json=create).json()
    assert y["id"]!=x["id"]
    url="/api/conceal/"+str(y["id"])
    with closing(db.connect()) as c:
        p6.import_schedule(c,world["project_id"],world["users"]["eng"],"synth.xer",sample_xer(shift={"A1030":2}))
    assert mat()["effective"]!="ready"
    assert not e.get(url).json()["current"]
    assert t.post(url+"/ready",json=dict(note="旧页")).status_code==409
    assert t.post("/api/conceal",json=dict(create,batch=x["batch"])).status_code==409


def test_station_and_reversible_alias(world):
    e=login("eng")
    assert parts.conflicts("1#涵 CH1+015","1#涵 K1+105")
    with closing(db.connect()) as c:
        for n,label in enumerate(["桥东","1#涵 K1+015","1#涵 K1+105"]):
            _mklog(c,world,"tech1",D(n),dict(works=[dict(part=label,desc="演练")]))
    def index():
        return e.get("/api/sites").json()
    def alias(old,new):
        return e.put("/api/sites/alias",json=dict(label="桥东",expected=old,target=new))
    x,y="1#涵 K1+015","1#涵 K1+105"
    assert {x,y}<={r["name"] for r in index()["parts"]}
    assert alias("",x).is_success and index()["aliases"]["桥东"]==x
    assert alias("",y).status_code==409
    assert alias(x,"").is_success and "桥东" in index()["unresolved_labels"]
    assert alias("",y).is_success


def test_quality_reminder_follows_import_and_preserves_old_result(world,monkeypatch):
    from app.services import site_agents
    monkeypatch.setattr(site_agents,"qc_points",lambda conn,pid,names,user_id: {
        n:[dict(stage="开工前",item="合成核对")] for n in names})
    e = login("eng")
    pid=world["project_id"]
    with closing(db.connect()) as c:
        assert site_agents.quality_reminders(c,pid,horizon=6)>0
        assert not site_agents.quality_reminders(c,pid,horizon=6)
        old=db.one(c,"SELECT id FROM findings WHERE kind='qc_reminder' AND activity_code='A1030'")["id"]
        c.execute("UPDATE findings SET status='resolved' WHERE id=?",(old,))
        assert _cond(e.get("/api/gate/A1030").json(),"qc_points")["effective"]=="ready"
        p6.import_schedule(c,pid,world["users"]["eng"],"synth.xer",sample_xer(shift={"A1030":1}))
        assert _cond(e.get("/api/gate/A1030").json(),"qc_points")["effective"]=="unknown"
        assert site_agents.quality_reminders(c,pid,horizon=6)>0
        assert _cond(e.get("/api/gate/A1030").json(),"qc_points")["locked"]
        assert db.one(c,"SELECT status FROM findings WHERE id=?",(old,))["status"]=="resolved"


def test_same_lot_number_different_parts_requires_independent_evidence(world):
    from test_tickets import _draft, _confirm
    e,t=login("eng"),login("tech1")
    def receipt(pier):
        return _receipt(t,qty=8,issued_at=D(1),material="钢筋",batch_no="B01",part=f"{pier}#墩承台")
    other=receipt(4)
    assert e.put(f"/api/batches/{other['batch_id']}/retest",json=dict(status="pass",report_no="04")).is_success
    local=receipt(3)
    assert local["batch_id"]!=other["batch_id"]
    gate=_cond(e.get("/api/gate/A1030").json(),"material")
    assert gate["locked"] and gate["sources"][0]["params"]["ids"]==str(local["batch_id"])
    cert=_draft(t,"cert")
    assert not _confirm(t,cert["id"],fields=dict(batch_no="B01"))["batch_id"]
    assert sum(x["qty"] for x in e.get("/api/batches").json()["items"])==16


def test_unrelated_custom_template_cannot_satisfy_rebar(world):
    e,t=login("eng"),login("tech1")
    tpl=dict(name="排水盲管",group="排水",keywords=["排水"],shots=[dict(key="pipe",label="接头",required=True)])
    assert e.put("/api/conceal/templates/drain",json=tpl).is_success
    rid=t.post("/api/conceal",json=dict(part="3#墩钢筋旁",activity_code="A1030",template_key="drain")).json()["id"]
    _up(t,rid,shot="pipe")
    for actor,op,data in [(t,"ready",{}),(t,"submit",{}),(e,"result",dict(result="passed"))]:
        assert actor.post(f"/api/conceal/{rid}/{op}",json=data).is_success
    gate=_cond(e.get("/api/gate/A1030").json(),"rebar_conceal")
    assert gate["effective"]=="unknown" and gate["sources"][0]["params"]["new"]==1
