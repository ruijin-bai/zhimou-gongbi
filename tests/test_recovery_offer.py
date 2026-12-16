"""同一借调试算的报价版本、条件变化、原件权限和跨期核对。只用合成计划。"""
from contextlib import closing
import sqlite3

import pytest
from time_machine import travel

from app import db
from app.services import recovery_tracking, warning_interventions, gongbi_more
from conftest import login
from test_daily_chain import ok
from test_joint_review import ask
from test_node_transfer import pair, TRIAL, day  # noqa: F401
from test_roles import _add

ROOT = "/api/recovery-experience"
OFFER = "/api/recovery-offers"
EVIDENCE = "合成设备检验、两端移交及余量核实单"


@pytest.fixture()
def sample(pair,env):
    uid = _add(env,"eng","eng_sup","工程主管")
    _add(env,"ss","safety_sup","安全主管")
    eng, pm = login("eng"),login("pm")
    first = ask(eng,"M100 设备晚到三天，等、借人机还是改施工顺序？")
    trial = ask(eng,TRIAL,previous_id=first["history_id"])
    q = ask(eng,"预算4000元，每人每天50元，每台每天200元，转场费100元",previous_id=trial["history_id"])
    proposal = dict(history_id=q["history_id"],ordinal=1,trade="护坡工",machine="一台泵车合格",
                    source="左侧作业队核算表",evidence=EVIDENCE)
    cid = ok(eng.post(OFFER,json=proposal))["id"]
    o = q["node"]["calc"]["transfer"]["options"][0]
    assert o["cost"]["subtotal"]=="3300" and o["donor_loss"]==1.6 and o["ok"]
    return pair[0],env["project_id"],eng,pm,cid,proposal,uid,o


def case(actor,cid):
    return next(r for r in ok(actor.get(ROOT))["items"] if r["id"]==cid)


def track(actor,cid,revision,action,item=None,**kw):
    return actor.post(f"{ROOT}/{cid}/track",json=dict(revision=revision,action=action,
                      item_id=item,evidence=EVIDENCE,**kw))


def confirm(pm,cid,uid,rev):
    return pm.post(f"/api/meetings/recovery/{cid}",json=dict(revision=rev,owner_id=uid,
                   due_date=day(20),title="合成节点协调",note="核实两段交接再评估"))


def test_requote_keeps_original_and_requires_fresh_verification(sample):
    c,_,eng,pm,cid,body,uid,o = sample
    assert not db.one(c,"SELECT id FROM meeting_items")
    ok(track(eng,cid,1,"verify",people=4,machines=1))
    assert ok(eng.post(OFFER,json=body))["duplicate"]
    assert pm.post(OFFER,json=body).status_code==400
    assert eng.post(OFFER,json={**body,"amount":0}).status_code==422
    assert login("tech1").get(ROOT).status_code==403
    assert not case(login("ss"),cid)["transfer"]["actions"]
    def reprice(q,rev):
        a = ask(eng,q,previous_id=body["history_id"])
        return dict(body,history_id=a["history_id"],case_id=cid,revision=rev)
    low = reprice("预算改为2000元，其他不变",2)
    assert ok(eng.get(f"{OFFER}/{low['history_id']}/1"))[0]["revision"]==2
    assert ok(eng.post(OFFER,json=low))["id"]==cid
    assert confirm(pm,cid,uid,2).status_code==400
    ok(track(eng,cid,3,"verify",people=5,machines=2))
    assert confirm(pm,cid,uid,4).status_code==400
    high = reprice("预算改为3500元，其他不变",4)
    ok(eng.post(OFFER,json=high))
    tr = case(pm,cid)["transfer"]
    assert tr["version"]==3 and tr["proposal"]["option"]["cost"]["limit"]=="3500"
    assert [v["proposal"]["option"]["cost"]["limit"] for v in tr["previous"]]==["4000","2000"]
    assert "link" not in tr["actions"] and len(tr["history"])==2
    ok(track(eng,cid,5,"verify",people=4,machines=1))
    ok(confirm(pm,cid,uid,6))
    assert eng.post(OFFER,json=reprice("预算提高到5000元",7)).status_code==400
    assert db.one(c,"SELECT count(*) n FROM recovery_offer_versions")["n"]==3


def test_downstream_date_and_resources_rechecked_in_original_transaction(sample):
    c,_,eng,pm,cid,_,uid,o = sample
    ok(track(eng,cid,1,"verify",people=4,machines=0))
    assert confirm(pm,cid,uid,2).status_code==400
    ok(track(eng,cid,2,"verify",people=4,machines=1))
    ok(track(pm,cid,3,"challenge"))
    assert confirm(pm,cid,uid,4).status_code==400
    ok(track(eng,cid,4,"verify",people=4,machines=1))
    m = ok(confirm(pm,cid,uid,5))
    c.execute("UPDATE activities SET early_finish=? WHERE code='M200'",(day(22),))
    assert track(pm,cid,6,"link",m["item_id"]).status_code==400
    assert not case(pm,cid)["choices"]
    assert track(pm,cid,6,"cancel",m["item_id"]+1).status_code==400
    ok(track(pm,cid,6,"cancel",m["item_id"]))
    assert pm.delete(f"{ROOT}/{cid}?revision=7").status_code==400
    assert not db.one(c,"SELECT case_id FROM recovery_links")


def test_dated_actual_and_receipt_have_different_effects(sample):
    c,pid,eng,pm,cid,_,uid,o = sample
    ok(track(eng,cid,1,"verify",people=4,machines=1))
    iid = ok(confirm(pm,cid,uid,2))["item_id"]
    ok(track(pm,cid,3,"link",iid))
    ok(track(eng,cid,4,"ack",iid))
    assert not warning_interventions._events(c,pid)
    actual = dict(day=o["start"],people=4,machines=1,incoming=38,outgoing=22)
    assert track(eng,cid,5,"execute",iid,**actual).status_code==400
    with travel(o["start"]+" 12:00:00",tick=False):
        ok(track(eng,cid,5,"execute",iid,**actual))
        assert set(warning_interventions._events(c,pid))=={"A100","D100"}
        assert "effective" not in case(eng,cid)["transfer"]["actions"]
        assert "费用待核" in case(pm,cid)["transfer"]["status"]
        assert "执行" not in str(recovery_tracking.changes(c,pid,day(-5),day(-5))[0]["events"])
    with travel(o["return_on"]+" 12:00:00",tick=False):
        eng,pm = login("eng"),login("pm")
        r = recovery_tracking.changes(c,pid,day(-1),day(0))[0]
        assert r["events"][0]["kind"]=="carry" and "前期登记" in r["status"]
        ok(track(eng,cid,6,"unreturned",iid))
        ok(track(pm,cid,7,"review",iid))
        assert not case(pm,cid)["transfer"]["closed"]
        assert db.one(c,"SELECT status FROM meeting_items WHERE id=?",(iid,))["status"]=="open"
        data=dict(day=day(0),code="A100",evidence=EVIDENCE,kind="ineffective",revision=8)
        assert pm.post(f"{ROOT}/{cid}",json=data).status_code==400
        ok(eng.post(f"{ROOT}/{cid}",json=data))
        ok(track(eng,cid,9,"returned",iid,day=day(0)))
        ok(track(pm,cid,10,"review",iid))
        state = case(pm,cid)
        assert state["transfer"]["closed"] and not state["transfer"]["actions"]
        assert "收益另核" in recovery_tracking.changes(c,pid,day(0),day(0))[0]["status"]
        prior = gongbi_more._prior_tracking(c,dict(id=state["batch"],project_id=pid),day(-30),day(-2),day(1))
        assert len(prior)==1 and "未达预期" in str(prior) and "已归还" in str(prior)


def test_first_quote_rebuilt_without_changing_prior_verification(sample):
    c,_,eng,pm,cid,body,_,_ = sample
    ok(track(eng,cid,1,"verify",people=4,machines=1))
    original = case(pm,cid)
    c.execute("DROP TABLE recovery_offer_versions")
    c.execute("UPDATE recovery_trials SET summary_json=json_remove(summary_json,'$.transfer.version') WHERE case_id=?",(cid,))
    for _ in range(2):
        db._initialized=False
        db.init_db()
    assert db.all_(c,"SELECT revision,version FROM recovery_offer_versions")==[dict(revision=1,version=1)]
    assert case(pm,cid)==original
    assert ok(eng.post(OFFER,json=body))["duplicate"]


def test_upgrade_v15_preserves_existing_cases_and_creates_backup(env):
    from app.config import settings
    with closing(db.connect()) as c:
        c.execute("INSERT INTO recovery_cases(project_id,batch,source_hid,plan,fingerprint,measures_json,created_by,created_at) VALUES(?,10,27,'A','history','[]',?,?)",
                  (env["project_id"],env["users"]["pm"],db.now_iso()))
        for name in ("recovery_offer_versions","recovery_events","recovery_meeting_items"):
            c.execute("DROP TABLE "+name)
        c.execute("PRAGMA user_version=15")
    db._initialized=False
    db.init_db()
    db._initialized=False
    db.init_db()
    backups=list(settings.db_path.parent.glob(settings.db_path.name+f".v15-before-v{db.SCHEMA_VERSION}-*.bak"))
    assert len(backups)==1
    with closing(sqlite3.connect(backups[0])) as old:
        assert old.execute("PRAGMA user_version").fetchone()[0]==15
        assert old.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    with closing(db.connect()) as c:
        assert db.one(c,"PRAGMA user_version")["user_version"]==db.SCHEMA_VERSION>=17
        assert db.one(c,"SELECT source_hid FROM recovery_cases WHERE plan='A'")["source_hid"]==27
        assert not db.all_(c,"PRAGMA foreign_key_check")
        assert not db.all_(c,"SELECT * FROM recovery_offer_versions")
