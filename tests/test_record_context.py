"""本地合成。核对来源变动、同编号重报和不同标签页切换身份。"""
from contextlib import closing

from conftest import dbmod, login
from test_field_handoff import _case


def test_context_mismatch_does_not_consume_pending_record(env):
    tech, other = login("tech1"), login("tech2")
    uid, pid = env["users"]["tech1"], env["project_id"]
    headers = {"x-zb-user": str(uid), "x-zb-project": str(pid)}
    payload = {"client_id": "offline-test-34567", "text": "A1010 现场15根"}
    url = "/api/quick/sync/note"
    for c, h in [(other, headers), (tech, {**headers, "x-zb-project": str(pid + 1)})]:
        r = c.post(url, headers=h, json=payload)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "context_changed"
        assert c.get("/api/tech/home", headers=h).status_code == 409
    assert not other.get("/api/tech/home").json()["notes"]
    for _ in range(2):
        assert tech.post(url, headers=headers, json=payload).is_success
    assert len(tech.get("/api/tech/home").json()["notes"]) == 1


def test_replaced_evidence_invalidates_week_until_rechecked(env):
    eng, tech, day, week, url = _case(env)
    assert eng.post(url+"/review", json={"action":"return","note":"重核照片"}).is_success
    draft = tech.get(url).json()
    src = f"/api/logs/{day['id']}"
    original = tech.get(src).json()
    changed = tech.delete(src+f"/photos/{day['photos'][0]['id']}").json()
    assert changed["version"] > original["version"] and not changed["photos"]
    assert tech.post(url+"/submit", json={"version":draft["version"]}).status_code == 409
    assert tech.post(src+"/draft", json={"version":original["version"],"voice_text":"旧页"}).status_code == 409
    updated = tech.post(url+"/draft", json={"version":draft["version"]}).json()
    assert tech.post(url+"/submit", json={"version":updated["version"]}).is_success


def test_review_and_bulk_cannot_approve_new_submission_from_old_page(env):
    eng, tech, day, week, url = _case(env)
    old = eng.get(url).json()
    returned = eng.post(url+"/review",json={"action":"return","note":"重新实测","version":old["version"]}).json()
    choice = {"key":"A1010","decision":"modify","final":1.5,"reason":"复测"}
    submitted = tech.post(url+"/submit",json={"version":returned["version"],"decisions":[choice]}).json()
    with closing(dbmod.connect()) as db:
        db.execute("UPDATE logs SET dq_json=? WHERE id=?", ('{"risk":"low","checks":[]}',week["id"]))
    target = "/api/logs/batch-approve"
    for wrong in [None, old["version"]]:
        assert eng.post(url+"/review",json={"action":"approve","version":wrong}).status_code == 409
        payload = {"ids":[week["id"]]}
        if wrong:
            payload["versions"] = {week["id"]:wrong}
        assert eng.post(target,json=payload).json() == {"approved":0,"skipped":1}
    item = next(x for x in eng.get("/api/todo").json()["items"] if x["source"]=="log_low")
    body = item["quick"][0]["api"]["body"]
    assert body["versions"][str(week["id"])] == submitted["version"]
    assert eng.post(target,json=body).json() == {"approved":1,"skipped":0}
    assert eng.get(url).json()["week_choices"]["A1010"]["correction_reason"] == "复测"
