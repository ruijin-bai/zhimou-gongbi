"""阶段 05。临时项目，独立核对原图、整改轮次、单位、扫码回执和预控批次。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from threading import Barrier, Event

from app import db
from app.services import inquiry_tasks, patrol_inquiry, quick, site_agents
from test_daily_chain import case  # noqa: F401
from test_joint_review import site  # noqa: F401
from conftest import login, sample_xer
from test_precontrol import _world
from test_quick import _qr, _shot, _submit, anon
from test_rectify_review import _dispatched, _photo
from test_roles import _team


def test_evidence_and_round_are_bound_to_original(env):
    tech, ss, fid = _dispatched(env)
    url = f"/api/findings/{fid}"
    f = ss.get(url).json()
    before = f["revision"]
    assert ss.post(url + "/status", json={"revision": before, "status": "resolved"}).status_code == 400
    for role, media in (("tech1", f["ref_id"]), ("tech1", _photo(login("tech2"))["id"]), ("eng", _photo(login("eng"))["id"])):
        assert login(role).post(url + "/rectify", json={"revision": before, "media_id": media}).status_code == 400
    mid = _photo(tech)["id"]
    body = {"client_id": "QA05-duplicate", "revision": before, "finding_id": fid, "media_id": mid}
    x = tech.post("/api/quick/sync/rectify", json=body)
    assert x.status_code == 200
    assert tech.post("/api/quick/sync/rectify", json=body).json() == x.json()
    assert tech.post("/api/quick/sync/rectify", json={**body, "finding_id": fid + 1}).status_code == 409
    first = ss.get(url).json()["revision"]
    assert ss.put(url + "/assignee", json={"assignee_id":env["users"]["sa_b"], "revision":first}).status_code == 400
    assert ss.post(url + "/status", json={"status":"open", "revision": first, "note":"补右侧"}).status_code == 200
    second = tech.get(url).json()["revision"]
    assert tech.post(url + "/rectify", json={"revision": second, "media_id": mid}).status_code == 400
    m2 = _photo(tech)["id"]
    assert tech.post(url + "/rectify", json={"revision": before, "media_id": m2}).status_code == 400
    assert tech.post(url + "/rectify", json={"revision": second, "media_id": m2}).status_code == 200
    fresh = ss.get(url).json()
    assert [r["photo"] for r in fresh["handling"] if r.get("photo")] == [f"/api/media/{m}/file" for m in (mid, m2)]
    assert any(r["note"] == "补右侧" for r in tech.get(url).json()["handling"])
    for stale in (first, None, f"{fid+1}:" + fresh["revision"].split(":")[1]):
        assert ss.post(url + "/status", json={"status":"resolved", "revision": stale}).status_code == 400
    assert ss.post(url + "/status", json={"status":"resolved", "revision":fresh["revision"]}).status_code == 200
    done = tech.get(url).json()
    assert done["status"] == "resolved" and done["rectification_times"]["returns"] == 1
    assert ss.post(url + "/status", json={"status":"open", "note":"重开", "revision":done["revision"]}).status_code == 200
    reopened = tech.get(url).json()
    assert reopened["reopened"] and not reopened["returned"] and reopened["status_name"] == "已重开"
    assert tech.post(url + "/rectify", json={"revision": reopened["revision"], "media_id": mid}).status_code == 400


def test_single_claim_and_unit_change(env, monkeypatch):
    _team(env)
    a, b, supervisor = login("sa_a"), login("sa_b"), login("ss")
    qr = _qr(a)
    resp = _submit(anon(), qr, cid="A05-123-unique").json()
    q = "/api/quick/submissions?receipt=" + resp["receipt"].lower()
    s, = a.get(q).json()
    url = f"/api/quick/submissions/{s['id']}/claim"
    assert b.post(url).status_code == 404 and b.get(q).json() == []
    barrier, read = Barrier(2), quick._submission_in_scope

    def together(conn, *args):
        hit = read(conn, *args)
        if not conn.in_transaction:
            barrier.wait(8)
        return hit

    monkeypatch.setattr(quick, "_submission_in_scope", together)
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda who: who.post(url).status_code, (a, supervisor))) == [200, 400]
    with closing(db.connect()) as conn:
        assert db.one(conn, "SELECT COUNT(*) n FROM audit WHERE action='quick.claim'")["n"] == 1
        conn.execute("UPDATE users SET company='乙' WHERE id=?", (env["users"]["sa_a"],))
    assert anon().get(qr["path"]).status_code == 404
    assert b.get("/api/findings?candidates=only").json() == []
    assert b.get("/api/safety/home").json()["candidate_count"] == 0
    assert b.get(s["photos"][0]["url"]).status_code == 403
    assert b.get("/api/findings/" + str(s["findings"][0]["id"])).status_code == 404
    assert not any(x["source"] == "candidate" for x in b.get("/api/todo").json()["items"])


def test_duplicate_qr_photo_cannot_replace_another_receipt(env):
    _team(env)
    owner, worker = login("sa_a"), anon()
    x, y = _qr(owner, "甲墩"), _qr(owner, "乙墩")
    req = worker.post(x["path"] + "/submit", files=[_shot()], data={"cid": "origin-1001", "note": "甲墩"})
    assert req.status_code == 200
    for n in range(2):
        files = [_shot((75, 30, 12))] * n + [_shot()]
        r = worker.post(y["path"] + "/submit", files=files, data={"cid": f"duplicate-{n}", "note": "乙墩"})
        assert r.status_code == 400 and "重复" in r.json()["detail"]
    s, = owner.get("/api/quick/submissions").json()
    original = owner.get("/api/findings/" + str(s["findings"][0]["id"])).json()
    assert original["candidate"] and original["body"]["report_note"] == "甲墩"
    with closing(db.connect()) as conn:
        assert db.one(conn, "SELECT COUNT(*) n FROM media")["n"] == 1


def test_invalid_during_scan_no_late_candidate(env, monkeypatch):
    _team(env)
    owner, worker = login("sa_a"), anon()
    qr = _qr(owner)
    run, started, release = site_agents.safety_scan, Event(), Event()

    def delayed(*args, **kwargs):
        started.set()
        assert release.wait(8)
        return run(*args, **kwargs)

    monkeypatch.setattr(site_agents, "safety_scan", delayed)
    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(worker.post, qr["path"] + "/submit", files=[_shot()], data={"cid": "late-1001"})
        try:
            assert started.wait(8)
            s, = owner.get("/api/quick/submissions").json()
            assert s["scan"] == "pending" and login("sa_b").get("/api/feed").json()["posts"] == []
            assert owner.post(f"/api/quick/submissions/{s['id']}/invalid").status_code == 200
        finally:
            release.set()
        assert job.result().status_code == 200
    assert owner.get("/api/findings?candidates=only").json() == []


def test_investigation_exact_issue_links_on_current_batch(site, env):
    eng, conn, safety, quality = site
    pid, code = env["project_id"], "A1010"
    snap = patrol_inquiry._snapshot(conn, pid, date.today())
    stamp = db.now_iso()
    rec = dict(code=code, subject=snap["rows"][code]["name"], merge={"data": {"priority": "safety"}},
               choice={"provider": "mock", "data": {"question": "本次临边防护待核"}},
               reviews={k: {"data": {"question": label + "核实依据"}} for k, label in inquiry_tasks.LABEL.items()})
    iid = db.insert(conn, "agent_inquiries", dict(project_id=pid, batch=snap["batch"], started=stamp,
                    signature=snap["signature"], status="fixture", result_json=db.dumps(rec)))
    inquiry_tasks.create(conn, pid, snap, iid, rec, stamp)
    tasks = "/api/investigation-tasks"
    t, = eng.get(tasks).json()["items"]
    assert {r["id"] for r in t["findings"]} == {safety, quality}
    assert login("tech1").get(tasks).status_code == 403
    assert eng.post("/api/p6/import", files={"file":("next.xer", sample_xer(), "application/octet-stream")}).status_code == 200
    assert eng.get(tasks).json()["items"] == []


def test_precontrol_same_activity_new_import(env):
    _world(env)
    ss = login("ss")
    ref = {"kind":"precontrol_notice", "ref":"A1030|甲"}
    draft = ss.post("/api/gongbi/docs", json=ref).json()
    eng = login("eng")
    assert eng.post("/api/p6/import", files={"file":("new.xer", sample_xer(), "application/octet-stream")}).status_code == 200
    with closing(db.connect()) as conn:
        conn.execute("UPDATE activities SET name='3#墩预制梁吊装' WHERE code='A1030'")
        conn.execute("UPDATE activities SET name='路基段夜间交通导改' WHERE code='A3020'")
    card = next(x for x in ss.get("/api/precontrol").json()["items"] if x["code"] == "A1030")
    assert card["notice"] is None
    assert ss.put(f"/api/gongbi/docs/{draft['id']}", json={"narrative":draft["narrative"],"confirm":True}).status_code == 400
    assert ss.post("/api/gongbi/docs", json=ref).json()["id"] != draft["id"]
