"""阶段 05：综合函、资料和原隐患的跨岗边界。"""
from conftest import login, TODAY, jpeg
from test_sub_letters import _hazard_to_sub
from test_site import _world
from app import db
from app.services import reports
from datetime import timedelta


def _issue(env):
    hz = _hazard_to_sub(env, _world(env))
    lead, owner = login("ss"), login("sa_a")
    d = lead.post("/api/gongbi/docs", json={"kind":"letter_to_sub", "ref":"甲|safety"}).json()
    issued = login("pm").put(f"/api/gongbi/docs/{d['id']}", json={"confirm":True}).json()
    url = f"/api/gongbi/letters/{issued['letter']['id']}"
    return hz, lead, owner, url


def test_changed_address(env):
    _, _, _, url = _issue(env)
    c = db.connect()
    c.execute("UPDATE users SET company='乙' WHERE username='sa_a'")
    c.close()
    sub = login("sa_a")
    assert sub.get(url).status_code == 404
    assert sub.get("/api/gongbi/letters").json() == []
    assert sub.post(url+"/ack").status_code == 404
    assert any(x["title"] == "函件已不可见" and not x["body"] and not x["link"] for x in sub.get("/api/notifications").json())
    assert not any(r["key"] == "乙|safety" for r in login("ss").get("/api/gongbi/refs?kind=letter_to_sub").json())
    assert all(x.get("source") != "letter" for x in sub.get("/api/todo").json()["items"])


def test_review_version_and_history(env):
    hz, lead, owner, url = _issue(env)
    assert owner.post(url+"/ack").json()["can_reply"]
    assert owner.post(url+"/reply",json={"text":"无版本的回复"}).status_code == 409
    acked = owner.get(url).json()["revision"]
    first = owner.post(url+"/reply", json={"text":"第一份凭证 A-1","expected_revision":acked}).json()
    assert first["status"] == "replied"
    assert lead.post(url+"/review", json={"accept":False,"reason":"补交旁站记录","expected_revision":first["revision"]}).json()["status"] == "returned"
    assert owner.post(url+"/reply",json={"text":"旧单延迟重试","expected_revision":acked}).status_code == 409
    second = owner.post(url+"/reply", json={"text":"第二份凭证 A-2","expected_revision":owner.get(url).json()["revision"]}).json()
    assert second["status"] == "replied"
    assert lead.post(url+"/review", json={"accept":True}).status_code == 409
    assert lead.post(url+"/review", json={"accept":True, "expected_revision":first["revision"]}).status_code == 409
    assert lead.post(url+"/review", json={"accept":True, "expected_revision":second["revision"]}).json()["status"] == "closed"
    saved = owner.get(url).json()
    assert [i["text"] for i in saved["history"]] == ["第一份凭证 A-1","补交旁站记录","第二份凭证 A-2","接受回复"]
    assert saved["problems"][0]["id"] == hz and saved["problems"][0]["status"] == "open"


def test_atomic_upload_and_empty_company(env):
    _world(env)
    s = login("sa_a")
    url = "/api/drive/folders/06"
    batch = [("files", ("附件.jpg", jpeg(), "image/jpeg")), ("files", ("空件.jpg", b"", "image/jpeg"))]
    assert s.post(url+"/files", files=batch).status_code == 400
    assert not s.get(url).json()["items"]


def test_unassigned_uploads_private(env):
    _world(env)
    url = "/api/drive/folders/06"
    fid = login("ss").post(url+"/files", files={"files": ("主管.jpg",jpeg(),"image/jpeg")}).json()["saved"][0]["id"]
    c = db.connect()
    c.execute("UPDATE users SET company='' WHERE username='sa_a'")
    c.close()
    s = login("sa_a")
    assert s.get(f"/api/drive/files/{fid}?inline=1").status_code == 404
    assert s.get("/api/drive/search?q=主管.jpg").json()["items"] == []


def test_meeting_wrong_address(env):
    hz, lead, _, _ = _issue(env)
    c = db.connect()
    mid = db.insert(c,"meetings",dict(project_id=env["project_id"], title="周会", meeting_date=str(TODAY), created_at=db.now_iso()))
    c.close()
    url = f"/api/meetings/{mid}/items"
    payload = dict(idx=0, text="跟进临边", finding_id=hz,owner_id=env["users"]["sa_b"])
    assert lead.post(url, json=payload).status_code == 400
    payload["owner_id"] = env["users"]["sa_a"]
    assert lead.post(url, json=payload).json()["finding"]["id"] == hz


def test_report_evidence_period(env):
    hz, _, _, _ = _issue(env)
    c = db.connect()
    old = reports.build_facts(c, env["project_id"], str(TODAY-timedelta(days=30)), str(TODAY-timedelta(days=10)))
    assert not old["safety"]["open_high"]
    current = reports.build_facts(c, env["project_id"], str(TODAY), str(TODAY))
    issue = next(r for r in current["safety"]["records"] if r["id"] == hz)
    assert issue["before"] and issue["status"] == "open"
    c.close()

def test_receipt_scope_replacement_and_withdrawal(env):
    _, lead, owner, url = _issue(env)
    def upload(who, folder, name):
        return who.post(f"/api/drive/folders/{folder}/files",files={"files":(name, jpeg(), "image/jpeg")}).json()["saved"][0]["id"]
    original = upload(owner,"06","原凭证.jpg")
    another = upload(login("sa_b"),"06","乙队凭证.jpg")
    wrong_folder = upload(owner,"07","现场记录.jpg")
    view = owner.post(url+"/ack").json()
    assert [f["id"] for f in view["receipts"]] == [original]
    def send(revision, fid):
        return owner.post(url+"/reply",json={"expected_revision":revision,"text":"责任人和整改安排","receipt_id":fid})
    for fid in [another, wrong_folder]:
        assert send(view["revision"], fid).status_code == 400
    assert send(view["revision"], original).status_code == 200
    submitted = lead.get(url).json()
    assert submitted["latest_receipt"]["id"] == original
    copy = login("tech1").get(url)
    assert copy.json()["latest_receipt"] == {"unavailable":True} and "原凭证.jpg" not in copy.text
    assert owner.delete(f"/api/drive/files/{original}").status_code==200
    decision = {"expected_revision":submitted["revision"],"accept":True}
    assert lead.post(url+"/review",json=decision).status_code==400
    ret = lead.post(url+"/review",json={**decision,"accept":False,"reason":"原件撤下，请补交"}).json()
    replacement = upload(owner,"06","新凭证.jpg")
    assert send(ret["revision"],original).status_code==400
    assert send(ret["revision"],replacement).status_code==200
    assert lead.post(url+"/review",json=decision).status_code==409
    result = lead.post(url+"/review",json={"expected_revision":lead.get(url).json()["revision"],"accept":True}).json()
    assert result["status"]=="closed" and result["latest_receipt"]["id"]==replacement
    assert result["history"][0]["receipt"]=={"unavailable":True}
