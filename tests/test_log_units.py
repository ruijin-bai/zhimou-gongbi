"""施工单位按原单版本核查，权限、离线回执与业务归属分别判断。"""
from contextlib import closing
from datetime import timedelta

from app import db
from conftest import TODAY, jpeg, login
from test_daily_chain import ok
from test_roles import _team


def move(company, role="tech"):
    with closing(db.connect()) as c:
        c.execute("UPDATE users SET company=?,role=?,session_version=session_version+1 WHERE username='tech1'",
                  (company,role))


def create(tech, offset=0, period="day"):
    return ok(tech.post("/api/logs", json={"log_date": str(TODAY + timedelta(days=offset)), "period": period}))


def submit(tech, row):
    path = "/api/logs/" + str(row["id"])
    body = dict(row["content"], summary="原始施工记录")
    row = ok(tech.put(path, json=dict(content=body, version=row["version"])))
    return ok(tech.post(path + "/submit", json={"version": row["version"]}))


def test_submitted_owner_does_not_grant_access_even_after_audited_correction(env):
    _team(env)
    tech, eng = login("tech1"), login("eng")
    row = submit(tech, create(tech))
    path = "/api/logs/" + str(row["id"])
    move("乙")
    assert tech.get(path).status_code == 401
    moved = login("tech1")
    assert moved.get(path).status_code == 403
    assert moved.get("/api/field-handoff", params={"log_id":row["id"]}).status_code == 404
    original = ok(eng.post(path + "/review", json=dict(version=row["version"],action="approve")))
    meta = original["attribution"]
    assert meta["company"] == "甲" and meta["version"] == row["version"]
    body = dict(company="乙",evidence="合成原件第一号",version=original["version"],seq=meta["seq"])
    assert login("pm").post(path+"/unit",json=body).status_code == 403
    assert eng.post(path+"/unit",json=dict(body,company="外项目")).status_code == 400
    assert eng.post(path+"/unit",json=dict(body,evidence=" ")).status_code == 400
    updated = ok(eng.post(path+"/unit",json=body))
    assert [x["company"] for x in updated["attribution"]["history"]] == ["甲","乙"]
    assert updated["attribution"]["history"][-1]["evidence"] == body["evidence"]
    assert updated["version"] == original["version"] and updated["content"] == original["content"]
    assert eng.post(path+"/unit",json=body).status_code == 409
    assert moved.get(path).status_code == 403
    assert create(moved)["id"] != row["id"]
    move("甲")
    assert ok(login("tech1").get(path))["attribution"]["company"] == "乙"


def test_return_resubmit_is_new_snapshot_not_reassignment(env):
    _team(env)
    tech, eng = login("tech1"), login("eng")
    draft = create(tech, -1)
    row = submit(tech, create(tech))
    path = "/api/logs/" + str(row["id"])
    returned = ok(eng.post(path + "/review", json=dict(version=row["version"],action="return",note="补正")))
    move("乙")
    moved = login("tech1")
    assert moved.get("/api/logs").json() == []
    assert moved.post(path+"/submit",json=dict(version=returned["version"])).status_code == 403
    assert create(moved,-1)["id"] != draft["id"]
    move("甲")
    second = submit(login("tech1"),returned)
    history = ok(eng.get(path))["attribution"]["history"]
    assert [(x["version"],x["company"]) for x in history] == [(row["version"],"甲"),(second["version"],"甲")]


def test_week_never_absorbs_another_identity_or_a_historical_note(env):
    _team(env)
    with closing(db.connect()) as c:
        c.execute("UPDATE projects SET config_json=?", ('{"cadence":"week"}',))
    tech = login("tech1")
    ok(tech.post("/api/notes",json=dict(text="甲队原记")))
    day,week = create(tech),create(tech,period="week")
    move("乙")
    moved=login("tech1")
    assert ok(moved.get("/api/tech/home"))["notes"] == []
    week2=create(moved,period="week")
    assert week2["id"] != week["id"] and all(not d.get("id") for d in week2["days"])
    note=ok(moved.post("/api/notes",json=dict(text="有历史标记的原始记录")))
    with closing(db.connect()) as c:
        db.audit(c,None,"historical.backfill",f"note:{note['id']}")
    day2=create(moved)
    confirmed=submit(moved,week2)
    assert confirmed["attribution"]["company"] == "归属待核"
    with closing(db.connect()) as c:
        for old in (week,day):
            assert db.one(c,"SELECT status FROM logs WHERE id=?",(old["id"],))["status"] == "draft"
        r=db.one(c,"SELECT * FROM logs WHERE id=?",(day2["id"],))
        assert r["status"] == "submitted" and r["unit_source"] == "历史补录" and not r["unit_company"]


def test_same_upload_and_offline_receipt_cannot_mutate_previous_team(env):
    _team(env)
    tech=login("tech1")
    url="/api/quick/sync/media"
    raw=jpeg()
    def photo(t,cid,**kw):
        return t.post(url,data={"client_id":cid,"scan":"0",**kw},files={"file":("a.jpg",raw,"image/jpeg")})
    cid="unit-proof-cid-0001"
    lg=create(tech)
    ok(photo(tech,cid,log_id=lg["id"],geo_lat=20,geo_lon=101))
    move("乙")
    moved=login("tech1")
    assert photo(moved,cid).status_code==409
    ok(photo(moved,cid+"-new"))
    with closing(db.connect()) as c:
        a,b=db.all_(c,"SELECT * FROM media ORDER BY id")
        assert a["log_id"]==lg["id"] and a["unit_company"]=="甲" and a["geo_lat"]==20
        assert b["log_id"] is None and b["unit_company"]=="乙" and b["geo_lat"] is None
    for u in (moved,login("sa_b")):
        assert u.get(f"/api/media/{a['id']}/file").status_code==403
    move("",role="eng_sup")
    assert login("tech1").get(f"/api/media/{a['id']}/file").status_code==403
    assert login("eng").get(f"/api/media/{a['id']}/file").status_code==200



def test_offline_records_keep_owner_and_never_fall_back_to_next_login():
    from test_offline_front import run_app
    out=run_app("""
const loginAs = (company,session) => {
  store.me = {user:{id:7,role:"tech",company},project:{id:3},session_version:session};
};
loginAs("甲",1);
const rec={cid:"old",kind:"note",uid:7,project:3,unit:qUnit(),seq:1,status:"pending",
           body:{text:"甲记",media_ids:[]},created:"2026-12-08T10:00:00"};
await qPut(rec);
let ready,fail;
const waiting=new Promise(resolve=>ready=resolve);
fetch=async()=>new Promise((resolve,reject)=>{fail=reject;ready()});
const send=api("POST","/api/notes",{client_id:"in-flight",text:"甲发送中"}).catch(e=>e.code);
await waiting; loginAs("乙",2); fail(new TypeError("offline"));
const code=await send;
await qRefresh();
const seen=QQ.items.map(r=>r.cid);
await qSyncCore(true);
loginAs("甲",3);
await qRefresh();
return {code,seen,returned:QQ.items.map(r=>r.cid)};
""")
    assert out == {"code":"context_changed","seen":[],"returned":["old"]}


def test_late_backfill_marker_keeps_submission_but_excludes_unverified_team(env):
    _team(env)
    tech,eng=login("tech1"),login("eng")
    row=submit(tech,create(tech))
    url=f"/api/logs/{row['id']}"
    ok(eng.post(url+"/review",json=dict(version=row["version"],action="approve")))
    with closing(db.connect()) as c:
        db.audit(c,None,"historical.backfill",f"log:{row['id']}","来源事后核明为历史资料")
    read=ok(eng.get(url))["attribution"]
    assert read["company"]=="归属待核" and read["source"]=="历史补录"
    assert read["history"][0]["company"]=="甲"
