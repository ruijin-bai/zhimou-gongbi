"""从零候选人工拟办例会，原复盘与待选事项之间必须一一对应。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from time_machine import travel

from app import db
from app.services import recovery_meeting
from conftest import login
from test_daily_chain import case, ok  # noqa: F401
from test_joint_review import ask, site  # noqa: F401
from test_recovery_memory import MULTI, share
from test_node_transfer import pair, TRIAL  # noqa: F401
from test_roles import _add


def _counts(c):
    return tuple(db.one(c, "SELECT count(*) n FROM "+table)["n"] for table in
                 ("meetings", "meeting_items", "recovery_meeting_items", "recovery_links", "notifications"))


def _body(uid):
    return dict(revision=1, owner_id=uid, due_date=date.today().isoformat(),
                title="交面核实例会", note="核对作业条件和现场人机余量")


def _track(pm, cid, iid, rev=2, action="link"):
    return pm.post(f"/api/recovery-experience/{cid}/track",
                   json=dict(action=action, revision=rev, item_id=iid, evidence="核对同一事项内容及期限"))


def test_empty_preview_ab_distinct_same_owner_and_due(site, env):
    eng, c, *_ = site
    pm = login("pm")
    review = ask(eng, MULTI)
    cases = [ok(share(eng, review, k))["id"] for k in ("A", "B")]
    before = _counts(c)
    assert before[:4] == (0, 0, 0, 0)
    previews = [ok(pm.get(f"/api/meetings/recovery/{cid}")) for cid in cases]
    owner = env["users"]["eng"]
    assert _counts(c) == before
    created = []
    for cid, draft in zip(cases, previews):
        path = f"/api/meetings/recovery/{cid}"
        assert draft["owners"] == [dict(id=owner, name="工程主管")]
        assert draft["revision"] == 1 and f"复盘#{cid}" in draft["raw"] and "A3020" in draft["raw"]
        body = _body(owner)
        result = ok(pm.post(path, json=body))
        assert result["case_id"] == cid and result["revision"] == 2
        iid = result["item_id"]
        created.append(iid)
        assert recovery_meeting.bound(c, cid) == iid
        assert pm.post(path, json=body).status_code == 400
        assert pm.post(path, json={**body, "revision": 2}).status_code == 400
        actual = ok(pm.get("/api/meetings/review", params={"meeting_id":result["meeting_id"]}))
        assert actual["meeting"]["topics"][0]["conclusion"] == actual["meeting"]["raw"] == body["note"]
        assert actual["meeting"]["title"] == body["title"] and actual["stats"]["open"] == 1
        item = actual["open_items"][0]
        assert item["recovery_case"] == cid and item["recovery_locked"] and not item["adjustable"]
        assert eng.post(f"/api/meetings/items/{iid}/done", json=dict(revision=1)).status_code == 400
        assert pm.put(f"/api/meetings/items/{iid}", json=dict(revision=1, reason="调整措施",
                      owner_id=env["users"]["tech1"], due_date=body["due_date"])).status_code == 400
        again = dict(text=draft["raw"]+" 补充核实", owner_id=owner, due_date=body["due_date"])
        assert pm.post(f"/api/meetings/{result['meeting_id']}/items", json=again).status_code == 400
    assert _counts(c) == (2, 2, 2, 0, before[4]+2)
    assert created[0] != created[1]
    notices = db.all_(c,"SELECT link_json FROM notifications WHERE user_id=? AND title LIKE '例会行动项%' ORDER BY id", (owner,))
    assert [db.loads(r["link_json"])["params"]["ledger"] for r in notices] == list(map(str,cases))
    listed = ok(pm.get("/api/recovery-experience"))["items"]
    for case_id, iid in zip(cases, created):
        choices = next(z["choices"] for z in listed if z["id"] == case_id)
        assert [x["id"] for x in choices] == [iid] and f"复盘#{case_id}" in choices[0]["text"]
        assert _track(pm,case_id,iid,1).status_code == 400
        assert _track(pm,case_id,next(n for n in created if n!=iid)).status_code == 400
        ok(_track(pm,case_id,iid))
        assert _track(pm,case_id,iid).status_code == 400
    assert _counts(c) == (2, 2, 2, 2, before[4]+2)


def test_rejects_bad_role_project_owner_date_stale_before_any_dispatch(site, env):
    eng, c, *_ = site
    pm = login("pm")
    cid = ok(share(eng, ask(eng,MULTI), "A"))["id"]
    path = f"/api/meetings/recovery/{cid}"
    pid = db.insert(c, "projects", dict(name="异项目", code="OTHER", created_at=db.now_iso()))
    other = dict(project_id=pid,users={})
    _add(other, "otherpm", "manager", "经理")
    foreign = _add(other,"othereng","eng_sup","工程主管")
    outsider = login("otherpm")
    uid = env["users"]["eng"]
    body = _body(uid)
    before = _counts(c)
    for client, code in [(eng,403),(login("tech1"),403),(outsider,400)]:
        assert client.get(path).status_code == client.post(path,json=body).status_code == code
    for bad in (dict(owner_id=foreign), dict(owner_id=env["users"]["tech1"]), dict(revision=2),
                dict(title=" "), dict(note="    "), dict(note="改成复盘#999 审批"),
                dict(due_date=str(date.today()-timedelta(days=1))), dict(due_date="2027-99-99")):
        assert pm.post(path,json={**body,**bad}).status_code == 400
    for bad in (dict(owner_id=True),dict(text="复盘#1 A0000 伪造作业"),dict(owner_id=2**64)):
        assert pm.post(path,json={**body,**bad}).status_code == 422
    ok(pm.get(path))
    c.execute("UPDATE users SET active=0 WHERE id=?", (uid,))
    assert not ok(pm.get(path))["owners"] and pm.post(path,json=body).status_code == 400
    c.execute("UPDATE users SET active=1 WHERE id=?", (uid,))
    c.execute("UPDATE p6_imports SET is_current=0")
    assert pm.get(path).status_code == pm.post(path,json=body).status_code == 400
    assert _counts(c) == before


def test_two_confirmations_and_failure_after_notification(site, env, monkeypatch):
    eng, c, *_ = site
    pm = login("pm")
    cid = ok(share(eng,ask(eng,MULTI),"A"))["id"]
    path = f"/api/meetings/recovery/{cid}"
    body = _body(env["users"]["eng"])
    before = _counts(c)
    def fail(*args,**kwargs):
        raise ValueError("模拟确认末步失败")
    with monkeypatch.context() as m:
        m.setattr(recovery_meeting,"event",fail)
        failure = pm.post(path,json=body)
        assert failure.status_code == 400 and "模拟确认末步失败" in failure.text
    assert _counts(c) == before and ok(pm.get(path))["revision"] == 1
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda _: pm.post(path,json=body), range(2)))
    assert sorted(r.status_code for r in replies) == [200,400]
    assert _counts(c) == (1,1,1,0,before[4]+1)


def test_unconfirmed_or_modified_item_cannot_bind_and_old_batch_is_readonly(site,env):
    eng, c, *_ = site
    pm = login("pm")
    cid = ok(share(eng,ask(eng,MULTI),"A"))["id"]
    body = _body(env["users"]["eng"])
    mid = ok(pm.post("/api/cmd/minutes",json=dict(text="本次会议核对施工段交接情况。")))["meeting"]["id"]
    item = dict(owner_id=body["owner_id"],due_date=body["due_date"],text=f"复盘#{cid} A30201 同名交接")
    wrong = ok(pm.post(f"/api/meetings/{mid}/items",json=item))["id"]
    result = ok(pm.post(f"/api/meetings/recovery/{cid}",json=body))
    iid = result["item_id"]
    assert _track(pm,cid,wrong).status_code == 400
    for sql in ("UPDATE meetings SET confirmed_at=NULL WHERE id="+str(result["meeting_id"]),
                "UPDATE meeting_items SET owner_id=1 WHERE id="+str(iid),
                "UPDATE meeting_items SET due_date='2040-01-01' WHERE id="+str(iid),
                "UPDATE meeting_items SET text=text||' 修改' WHERE id="+str(iid)):
        c.execute("SAVEPOINT test")
        c.execute(sql)
        assert recovery_meeting.bound(c,cid)==-1
        c.execute("ROLLBACK TO test")
        c.execute("RELEASE test")
        assert recovery_meeting.bound(c,cid)==iid
    c.execute("UPDATE meetings SET confirmed_at=NULL WHERE id=?", (result["meeting_id"],))
    assert _track(pm,cid,iid).status_code == 400
    c.execute("UPDATE meetings SET confirmed_at=(SELECT confirmed_at FROM recovery_meeting_items WHERE case_id=?) WHERE id=?",
              (cid,result["meeting_id"]))
    c.execute("UPDATE p6_imports SET is_current=0")
    past = ok(pm.get("/api/meetings/review",params={"meeting_id": result["meeting_id"]}))
    assert not past["open_items"] and past["readonly_items"][0]["id"]==iid
    assert _track(pm,cid,iid).status_code == 400
    assert eng.post(f"/api/meetings/items/{iid}/done",json=dict(revision=1)).status_code == 400


@pytest.mark.parametrize("executed", [False, True])
def test_transfer_meeting_does_not_imply_execution_or_return(pair, env, executed):
    c, *_ = pair
    uid = _add(env, "eng", "eng_sup", "工程主管")
    pm, eng = login("pm"), login("eng")
    root = ask(eng, "M100 设备晚到三天，怎么保节点？")
    trial = ask(eng, TRIAL, previous_id=root["history_id"])
    quote = ask(eng, "预算4000元，每人每天50元，每台每天200元，转场费100元", previous_id=trial["history_id"])
    offer = dict(history_id=quote["history_id"],ordinal=1,trade="护坡班组",machine="挖机状态待核",
                 source="调出班组核查",evidence="比价记录一号")
    cid = ok(eng.post("/api/recovery-offers",json=offer))["id"]
    def action(client, rev, verb, **values):
        return client.post(f"/api/recovery-experience/{cid}/track",
                           json=dict(revision=rev,action=verb,evidence="合成复核凭据",**values))
    path = f"/api/meetings/recovery/{cid}"
    assert pm.get(path).status_code==400
    rev = ok(action(eng,1,"verify",people=4,machines=1))["revision"]
    preview = ok(pm.get(path))
    assert all(s in preview["raw"] for s in (f"复盘#{cid}","调入 A100","调出 D100","核对两段"))
    assert all(s not in preview["raw"] for s in ("3300","4000","比价记录一号"))
    body = {**_body(uid), "revision":rev}
    meeting = ok(pm.post(path,json=body))
    iid = meeting["item_id"]
    rev = ok(_track(pm,cid,iid,meeting["revision"]))["revision"]
    rev = ok(action(eng,rev,"ack",item_id=iid))["revision"]
    endpoint = f"/api/meetings/items/{iid}/done"
    for role in [eng,pm]:
        assert role.post(endpoint,json=dict(revision=1)).status_code==400
    if executed:
        start = quote["node"]["calc"]["transfer"]["options"][0]["start"]
        with travel(start+" 12:00:00", tick=False):
            pm, eng = login("pm"), login("eng")
            rev = ok(action(eng,rev,"execute",item_id=iid,day=start,people=3,machines=1,
                            incoming=39,outgoing=20,amount=2900))["revision"]
            rev = ok(action(eng,rev,"unreturned",item_id=iid))["revision"]
            current = ok(pm.get("/api/meetings/review"))["open_items"][0]
            assert current["id"] == iid and "未归还" in current["recovery_state"]
            assert pm.post(endpoint,json=dict(revision=1)).status_code == 400
            rev = ok(eng.post(f"/api/recovery-experience/{cid}",json=dict(
                kind="ineffective", day=start, code="A100", revision=rev, evidence="试段未达目标产能")))["revision"]
            rev = ok(action(eng,rev,"returned",day=start,item_id=iid))["revision"]
            ok(action(pm,rev,"review",item_id=iid))
        pm = login("pm")
    else:
        rev = ok(action(eng,rev,"absent",item_id=iid))["revision"]
        ok(action(pm,rev,"review",item_id=iid))
    done = ok(pm.get("/api/meetings/review"))["done_items"][0]
    assert done["id"]==iid and done["recovery_locked"] and not done["adjustable"]
    assert "已复评" in done["recovery_state"]
    if executed:
        assert "已归还" in done["recovery_state"] and "未达预期" in done["recovery_state"]
    else:
        assert "未执行" in done["recovery_state"]
    assert pm.post(endpoint,json=dict(done=False,revision=done["revision"])).status_code == 400
    assert bool(db.one(c,"SELECT executed_at FROM recovery_links WHERE item_id=?", (iid,))["executed_at"]) == executed
    c.execute("UPDATE users SET role='tech' WHERE id=?", (uid,))
    assert not ok(login("eng").get("/api/meetings/mine"))
