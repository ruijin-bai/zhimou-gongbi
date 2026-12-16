"""B2。用临时合成同码计划验证提交主体、换岗、批次、期间和原单权限。"""
from contextlib import closing
from datetime import date, timedelta

import pytest
from time_machine import travel

from app import db
from app.services import claims, field_efficiency as fe, role_views, sub_profile
from conftest import login
from test_daily_chain import ok
from test_field_efficiency import entry
from test_node_transfer import pair, history, ask, tr
from test_roles import _add


def _batch(c, pid, name="三号墩桩基"):
    c.execute("UPDATE p6_imports SET is_current=0 WHERE project_id=?", (pid,))
    batch = db.insert(c, "p6_imports", dict(project_id=pid, file_name="synthetic.xer", sha256=name,
          data_date="2026-11-30", imported_at="2026-11-30T07:00:00", is_current=1, activity_count=1, relation_count=0))
    db.insert(c, "activities", dict(import_id=batch, task_id="1", code="A1", name=name, wbs_path="主桥 / 3#墩",
              early_start="2026-11-30", early_finish="2026-12-20", phys_pct=0))
    return batch


@pytest.fixture
def site(env):
    with closing(db.connect()) as c, travel("2026-12-16 12:00:00", tick=False):
        pid, users = env["project_id"], env["users"]
        for uid, name in [(users["tech1"],"甲"), (users["tech2"],"乙")]:
            c.execute("UPDATE users SET company=?,wbs_scope='3#墩' WHERE id=?", (name,uid))
        _add(env, "eng", "eng_sup", "工程主管")
        yield c, pid, users, _batch(c,pid)


def _enter(site, day, people, qty, who="tech1", **kw):
    c,pid,u,batch = site
    at = str(kw.get("end") or day)+" 10:00:00"
    with travel(at, tick=False):
        lid = entry(c,pid,u[who],day,people,1,qty,20,code="A1",**kw)
        db.insert(c,"log_plan_basis",dict(log_id=lid,import_id=batch))
        return lid


def _alert(site):
    c,pid,_,batch = site
    now = "2026-12-09T11:00:00"
    return db.insert(c, "alerts", dict(project_id=pid, import_id=batch, fingerprint="synthetic",
         activity_code="A1", activity_name="三号墩桩基", level="red", rule="behind", title="三号墩进度落后",
         detail_json="{}", first_detected=now, last_detected=now, as_of=now[:10], status="open"))


def _collect(site):
    return fe.collect(site[0],site[1],fe.periods(date.today()),include_previous=True)


def _move(site, name="乙", active=1):
    site[0].execute("UPDATE users SET company=?,active=? WHERE id=?", (name,active,site[2]["tech1"]))


def test_original_progress_owner_survives_transfer_disable_rehire_and_later_new_work(site):
    c,pid,u,_ = site
    _enter(site,"2026-12-01",8,24)
    lid = _enter(site,"2026-12-08",16,32)
    aid = _alert(site)
    eng,pm = login("eng"),login("pm")
    initial, samples = _collect(site)
    for name, active in [("乙",1),("乙",0),("乙",1)]:
        _move(site,name,active)
        assert _collect(site) == (initial,samples)
        for client in (eng,pm):
            row, = ok(client.get("/api/field-efficiency"))["rows"]
            assert row["team"] == "甲" and (row["old"]["rate"],row["now"]["rate"]) == (3,2)
            assert "增投人日但单位产出下降" in row["flags"]
            profiles = {p["company"]:p for p in ok(client.get("/api/sub-profiles"))["items"]}
            assert profiles["甲"]["progress"]["alerts"] == 1 and profiles["乙"]["progress"]["alerts"] == 0
            summary = profiles["甲"]["evidence"][str(aid)]["samples"][0]["now"]
            assert (summary["rate"],summary["people"]) == (2,16)
            assert ("logs" in profiles["甲"]) == ("refs" in summary) == (client is eng)
        teams = {p["company"]:p for p in role_views.company_rollup(c,pid,date(2026,12,8))}
        assert teams["甲"]["people_today"] == 16 and teams["乙"]["people_today"] == 0
    assert [x["team"] for x in samples["A1","米"]] == ["甲","甲"]
    assert login("tech1").get(f"/api/logs/{lid}").status_code in (403,404)
    assert pm.post(f"/api/logs/{lid}/review", json={"action":"approve"}).status_code == 403
    _enter(site,"2026-12-10",3,12)
    rows = {r["team"]:r for r in _collect(site)[0]["rows"]}
    assert rows["乙"]["now"]["rate"] == 4 and rows["乙"]["old"] is None
    assert not sub_profile.profile(c,pid,"乙",False)["progress"]["alerts"]
    assert sub_profile.profile(c,pid,"甲",False)["progress"]["alerts"] == 1
    _batch(c,pid,"同码新作业")
    assert not _collect(site)[0]["rows"] and not _collect(site)[1]
    assert not sub_profile.profile(c,pid,"甲",False)["progress"]["alerts"]


def test_unknown_unit_is_not_a_worker_pool_and_historical_correction_is_scoped(site,env):
    c,pid,_,_ = site
    lid = _enter(site,"2026-12-08",8,24)
    c.execute("""UPDATE logs SET unit_company=NULL,unit_scope=NULL,unit_role=NULL,unit_owner=NULL,
              unit_source=NULL,unit_version=NULL WHERE id=?""", (lid,))
    _move(site)
    data,samples = _collect(site)
    row, = data["rows"]
    assert row["team"] == "分包待核" and row["now"]["rate"] is None and not samples
    assert row["now"]["approved"] == 24 and row["now"]["people"] is None and not row["flags"]
    body = dict(company="甲",version=1,seq=0,evidence="合成工日签证甲一号")
    url = f"/api/logs/{lid}/unit"
    assert login("pm").post(url,json=body).status_code == 403
    eng = login("eng")
    assert eng.post(url,json=body).status_code == 400  # 未在本项目名录或原单见过的单位
    _add(env, "sa", "sub_safety", "甲安全员", "甲")
    ok(eng.post(url,json=body))
    fixed, = _collect(site)[0]["rows"]
    assert fixed["team"] == "甲" and fixed["now"]["rate"] == 3
    assert login("tech1").get(f"/api/logs/{lid}").status_code in (403,404)


def test_same_day_two_units_week_and_daily_do_not_share_inputs(site):
    c,pid,u,_ = site
    monday,sunday = "2026-12-07","2026-12-13"
    def week(qty,n):
        day = _enter(site,"2026-12-08",n,qty)
        c.execute("DELETE FROM log_progress WHERE log_id=?", (day,))
        wid = _enter(site,monday,0,qty,period="week",end=sunday)
        return day,wid
    a,wa = week(24,8)
    _move(site)
    b,wb = week(32,16)
    rows = {r["team"]:r["now"] for r in _collect(site)[0]["rows"]}
    assert (rows["甲"]["rate"],rows["乙"]["rate"]) == (3,2)
    assert rows["甲"]["refs"] == [a,wa] and rows["乙"]["refs"] == [b,wb]
    assert sub_profile.profile(c,pid,"甲",True)["logs"]["weeks"] == 1
    assert sub_profile.profile(c,pid,"乙",True)["logs"]["weeks"] == 1
    c.execute("UPDATE logs SET unit_company='乙',unit_source='主管核正' WHERE id=?", (a,))
    rows = {r["team"]:r["now"] for r in _collect(site)[0]["rows"]}
    assert rows["甲"]["rate"] is None and "日明细单位归属待核" in rows["甲"]["reasons"]
    assert rows["乙"]["rate"] == 2 and rows["乙"]["refs"] == [b,wb]
    c.execute("UPDATE logs SET status='returned',review_note='原单位甲退回凭据' WHERE id=?", (wa,))
    tech = login("tech1")
    assert "原单位甲退回凭据" not in tech.get("/api/todo").text
    _move(site,"甲")
    assert "原单位甲退回凭据" in login("tech1").get("/api/todo").text


def test_multiteam_progress_not_transferred_to_current_wbs(site):
    c,pid,u,_ = site
    _enter(site,"2026-12-08",8,24)
    _enter(site,"2026-12-08",16,32,who="tech2")
    _alert(site)
    _move(site)
    for team in ("甲","乙"):
        p = sub_profile.profile(c,pid,team,True)
        assert p["progress"]["acts"] == 1 and p["progress"]["alerts"] == 0
    assert all(x["alerts_red"] == 0 for x in role_views.company_rollup(c,pid))
    assert role_views.production_overview(c,pid)["critical"][0]["companies"] == []


def test_single_segment_daily_hours_preserved_after_new_personal_record(site):
    c,pid,u,_ = site
    a = _enter(site,"2026-12-08",8,24,status="submitted")
    _move(site)
    b = _enter(site,"2026-12-08",16,32,status="approved")
    rows = {r["team"]:r["now"] for r in _collect(site)[0]["rows"]}
    assert rows["甲"]["reported"] == 24 and rows["甲"]["rate"] is None
    assert rows["乙"]["refs"] == [b] and rows["乙"]["rate"] == 2
    eng = login("eng")
    item = next(r for r in ok(eng.get("/api/eng/overview"))["review"]["items"] if r["id"] == a)
    assert item["company"] == "甲"
    assert any("（甲）" in i["title"] for i in ok(eng.get("/api/todo"))["items"] if i["source"] == "log_review")
    assert "log_review" not in {i["source"] for i in ok(login("pm").get("/api/todo"))["items"]}


def test_claim_baseline_and_event_do_not_move_or_use_other_unit(site):
    c,pid,_,_ = site
    for day in ("01","02","03"):
        _enter(site,"2026-12-"+day,8,24)
    issue = dict(type="设备", desc="设备故障停工", activity_code="A1")
    _enter(site,"2026-12-08",8,12,extra={"issues":[issue]})
    original, = claims.all_events(c,pid)
    _move(site)
    _enter(site,"2026-12-09",12,100)
    after, = claims.all_events(c,pid)
    assert original == after and after["company"] == "甲"
    act, = claims._impact(c,pid,after,{})["activities"]
    assert act["baseline_days"] == 3 and act["baseline"] == 24 and act["loss_days"] == 0.5
    _batch(c,pid,"另一工序")
    assert claims._impact(c,pid,after,{})["est_loss_days"] is None


def test_two_crew_configurations_do_not_mix_companies(pair):
    c,user,batch,uid = pair
    history(pair)
    c.execute("UPDATE users SET company='乙',active=0 WHERE id=?", (uid,))
    opt = tr(ask(pair))["options"][0]
    assert opt["sample_team"] == "示例护坡队" and opt["sample_batch"] == batch
    assert all(len(row["days"]) == 2 for row in opt["samples"])
    c.execute("UPDATE logs SET unit_company='乙',unit_source='主管核正' WHERE log_date>=?",
              (str(date.today()-timedelta(days=6)),))
    assert not tr(ask(pair))["options"]
