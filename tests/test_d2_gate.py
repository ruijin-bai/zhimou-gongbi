"""D2 开工依据、历史归属和已核实借调方案。均使用隔离合成夹具。"""
from contextlib import closing

import pytest
from app import db
from app.services import recovery_memory
from conftest import login
from test_gate import world, _cond
from test_tickets import _receipt, D
from test_daily_chain import ok
from test_node_transfer import pair
from test_recovery_offer import sample, track, confirm, case


def receipt(t, e, part="3#墩承台", lot="D2", result="pass"):
    r = _receipt(t, material="钢筋", part=part, batch_no=lot, qty=5, issued_at=D(0))
    bid = r["batch_id"]
    ok(e.put(f"/api/batches/{bid}/retest", json=dict(status=result, report_no="R-"+lot)))
    return r


def item(e, code="A1030", key="material"):
    g = ok(e.get(f"/api/gate/{code}"))
    return _cond(g, key), g["import_id"]


def review(e, version, note, state="ready", code="A1030", key="material"):
    _, batch = item(e, code, key)
    return e.put(f"/api/gate/{code}/items/{key}", json=dict(
        state=state, batch=batch, note=note, evidence_version=version))


def test_revoked_receipt_cannot_be_cleared_by_reset_or_replaying_old_note(world):
    e, t = login("eng"), login("tech1")
    r = receipt(t,e)
    first = item(e)[0]
    assert first["effective"] == "ready"
    ok(review(e,first["evidence_version"],"现场核对第一批钢筋"))
    prior = item(e)[0]
    assert prior["checks"][0]["origin"] == "records"
    ok(e.post(f"/api/tickets/{r['id']}/void",json=dict(reason="合成单号错误")))
    current = item(e)[0]
    assert current["recheck"] and current["effective"]=="unknown" and current["conflict"]
    assert current["checks"][0]["refs"][0]["tickets"] == [r["id"]]
    for state in ("ready","na","pending","blocked"):
        assert review(e,prior["evidence_version"],"旧窗错误",state).status_code==409
    assert review(e,None,"无版本").status_code==409
    assert review(e,current["evidence_version"],"").status_code==400
    ok(review(e,current["evidence_version"],"","pending"))
    still = item(e)[0]
    assert still["recheck"] and still["effective"]=="unknown"
    with closing(db.connect()) as c:
        assert recovery_memory.holds(c,world["project_id"],[{"activity_code":"A1030"}])
    ok(review(e,still["evidence_version"],"3号墩现场核实，监理收料凭证 D2-07"))
    fresh = item(e)[0]
    assert fresh["effective"]=="ready" and not fresh["recheck"]
    assert [i["origin"] for i in fresh["checks"]]==["records","field","field"]
    assert fresh["checks"][0]["note"]=="现场核对第一批钢筋"


@pytest.mark.parametrize("old", [False,True])
def test_scope_changes_do_not_erase_pending_material(world,old):
    e, t = login("eng"), login("tech1")
    pid=world["project_id"]
    with closing(db.connect()) as c:
        c.execute("UPDATE users SET wbs_scope='3#墩' WHERE username='tech1'")
        c.execute("UPDATE users SET wbs_scope='路基' WHERE username='tech2'")
        _receipt(t,material="钢筋",qty=5,part="3#墩承台",batch_no="D2",issued_at=D(0))
        receipt(login("tech2"), e, lot="D2")
        if old:
            c.execute("DELETE FROM gate_batch_assignment")
        assert item(e)[0]["locked"]
        c.execute("UPDATE users SET company='乙' WHERE username='tech1'")
        assert item(e)[0]["locked"]
        assert recovery_memory.holds(c,pid,[dict(activity_code="A1030")])


def test_multi_pier_is_not_positive_proof_and_same_result_retest_expires(world):
    e, t = login("eng"), login("tech1")
    a = receipt(t,e,part="3#墩、4#墩")
    assert item(e)[0]["effective"]=="unknown"
    ok(e.post(f"/api/tickets/{a['id']}/void",json=dict(reason="拆分后复核")))
    b = receipt(t,e,lot="D2-2")
    ok(review(e,item(e)[0]["evidence_version"],"已核第二批"))
    retest = next(x for x in ok(e.get("/api/batches"))["items"] if x["id"]==b["batch_id"])
    ok(e.put(f"/api/batches/{b['batch_id']}/retest",json=dict(
        version=retest["version"],status="pass",report_no="更正后 03")))
    assert item(e)[0]["recheck"]
    ok(review(e,item(e)[0]["evidence_version"],"按更正后的第三份复试确认"))
    assert item(e)[0]["effective"]=="ready"


@pytest.mark.parametrize("code,part", [("A100","CH2+140"),("D100","CH3+300")])
def test_verified_transfer_invalidated_on_both_sides(pair,env,code,part):
    c,_,iid,_ = pair
    c.execute("UPDATE activities SET wbs_path=wbs_path||' / 混凝土浇筑' WHERE code IN ('A100','D100','H100')")
    _,pid,e,pm,cid,_,uid,_ = sample.__wrapped__(pair,env)
    r = receipt(login("tech1"),e,part=part)
    check = item(e,code)[0]
    assert check["effective"]=="ready", check
    ok(review(e,check["evidence_version"],"据当前进场单与复试复核",code=code))
    ok(track(e,cid,1,"verify",people=4,machines=1))
    assert "link" in case(pm,cid)["transfer"]["actions"]
    ok(e.post(f"/api/tickets/{r['id']}/void",json=dict(reason="撤回错单")))
    changed = case(pm,cid)
    assert any(code in x for x in changed["current_holds"])
    assert "link" not in changed["transfer"]["actions"]
    assert confirm(pm,cid,uid,2).status_code==400
    assert not db.one(c,"SELECT id FROM meeting_items")
    ok(review(e,item(e,code)[0]["evidence_version"],"该段已核实另有独立复试收料单",code=code))
    assert "link" not in case(pm,cid)["transfer"]["actions"]
    ok(track(e,cid,2,"verify",people=4,machines=1))
    ok(confirm(pm,cid,uid,3))
    assert db.one(c,"SELECT COUNT(*) AS n FROM meeting_items")["n"]==1
    print(code,part,"撤回后",changed["current_holds"],"重新核实后行动项 1")

def test_same_pier_component_and_relocated_ticket(world):
    e, t = login("eng"), login("tech1")
    r = receipt(t, e, part="3#墩身", lot="D2-4")
    assert item(e)[0]["effective"] == "unknown"
    b = receipt(t, e, part="3#墩承台", lot="D2-5")
    current = item(e)[0]
    assert current["effective"] == "ready"
    ok(review(e,current["evidence_version"],"据 D2-5 核对"))
    ok(e.put(f"/api/tickets/{b['id']}",json=dict(fields=dict(part="4#墩承台"))))
    changed = item(e)[0]
    assert changed["conflict"] and changed["effective"]=="unknown"
    assert changed["checks"][0]["refs"][0]["tickets"]==[b["id"]]
    assert ok(t.get(f"/api/tickets/{r['id']}"))["status"]=="confirmed"
