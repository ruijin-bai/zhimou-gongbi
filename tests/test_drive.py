"""项目资料网盘（RJ 10-11）：全周期文件夹、上传下载、可见范围与删除权限、系统归档只给港湾岗位。"""
from app import db as dbmod
from conftest import login


def _companies(env, **by_user):
    conn = dbmod.connect()
    for u, c in by_user.items():
        conn.execute("UPDATE users SET company=? WHERE id=?", (c, env["users"][u]))
    conn.close()


def test_folders_upload_download_delete(env):
    _companies(env, tech1="甲分包", tech2="乙分包")
    pm, t1, t2 = login("pm"), login("tech1"), login("tech2")

    fs = pm.get("/api/drive/folders").json()["folders"]
    assert [f["id"] for f in fs] == [f"{i:02d}" for i in range(1, 11)] and fs[0]["name"] == "项目策划与前期"

    r = t1.post("/api/drive/folders/05/files", files=[("files", ("../../试验报告<1>.pdf", b"%PDF-1.4 x", "application/pdf"))])
    assert r.status_code == 200, r.text
    fid = r.json()["saved"][0]["id"]
    assert r.json()["saved"][0]["name"] == "试验报告_1_.pdf"            # 路径与非法字符去掉

    items = pm.get("/api/drive/folders/05").json()["items"]
    assert [x["name"] for x in items] == ["试验报告_1_.pdf"] and items[0]["can_delete"]   # 港湾看全部；项目经理可删
    assert t2.get("/api/drive/folders/05").json()["items"] == []        # 别的分包单位看不到
    assert t2.get(f"/api/drive/files/{fid}").status_code == 404

    d = t1.get(f"/api/drive/files/{fid}")
    assert d.status_code == 200 and d.content == b"%PDF-1.4 x" and d.headers["content-disposition"].startswith("attachment")
    assert pm.get(f"/api/drive/files/{fid}?inline=1").headers["content-disposition"].startswith("inline")
    h = t1.post("/api/drive/folders/05/files", files=[("files", ("x.html", b"<script>1</script>", "text/html"))]).json()["saved"][0]["id"]
    hd = t1.get(f"/api/drive/files/{h}?inline=1")                      # 网页文件不允许在站内打开
    assert hd.headers["content-disposition"].startswith("attachment") and hd.headers["content-type"].startswith("application/octet-stream")

    assert pm.post("/api/drive/folders/99/files", files=[("files", ("a.txt", b"a", "text/plain"))]).status_code == 404
    assert t1.post("/api/drive/folders/05/files", files=[("files", ("e.txt", b"", "text/plain"))]).status_code == 400

    p = pm.post("/api/drive/folders/01/files", files=[("files", ("策划.docx", b"doc", "application/octet-stream"))]).json()["saved"][0]["id"]
    assert t1.delete(f"/api/drive/files/{p}").status_code == 404        # 分包看不到港湾上传的文件，更删不了
    assert pm.delete(f"/api/drive/files/{fid}").status_code == 200      # 项目经理可删别人的
    assert pm.get("/api/drive/folders/05").json()["items"][0]["name"] == "x.html"
    assert t1.delete(f"/api/drive/files/{h}").status_code == 200        # 上传人删自己的
    assert login("admin").get("/api/drive/folders").status_code == 403


def test_system_archive_only_for_harbour(env):
    pm, t1 = login("pm"), login("tech1")
    conn = dbmod.connect()
    dbmod.insert(conn, "meetings", {"project_id": env["project_id"], "title": "第 3 次生产例会", "meeting_date": "2026-10-09", "summary_json": "{}",
                                    "source_text": "", "created_by": env["users"]["pm"], "created_at": dbmod.now_iso()})
    conn.close()
    items = pm.get("/api/drive/folders/08").json()["items"]
    assert any(x["src"] == "system" and x["name"] == "第 3 次生产例会" and x["route"]["name"] == "meetings" for x in items)
    assert t1.get("/api/drive/folders/08").status_code == 404           # 技术员看不到“报表与会议”文件夹（RJ 10-11 按专业分）
    assert t1.get("/api/drive/folders/07").json()["items"] == [] or all(x["src"] == "upload" for x in t1.get("/api/drive/folders/07").json()["items"])   # 分包不列系统归档
    assert pm.get("/api/drive/folders").json()["folders"][7]["system"] >= 1


def test_sub_roles_see_their_folders_only(env):
    from test_safewatch import _add
    _add(env, "ss", "sub_safety")
    t1, ss = login("tech1"), login("ss")
    assert [f["id"] for f in t1.get("/api/drive/folders").json()["folders"]] == ["03", "04", "05", "07"]
    assert [f["id"] for f in ss.get("/api/drive/folders").json()["folders"]] == ["06", "07"]
    assert t1.get("/api/drive/folders/06").status_code == 404
    assert ss.post("/api/drive/folders/03/files", files=[("files", ("a.pdf", b"x", "application/pdf"))]).status_code == 404
    assert len(login("pm").get("/api/drive/folders").json()["folders"]) == 10

def test_leader_cannot_change_project_files(env):
    from test_roles import _add
    _add(env, "boss", "leader", "领导")
    leader = login("boss")
    assert leader.post("/api/drive/folders/01/files", files={"files": ("a.txt", b"sample")}).status_code == 403
    item = login("pm").post("/api/drive/folders/01/files", files={"files": ("b.txt", b"sample")}).json()["saved"][0]
    row = leader.get("/api/drive/folders/01").json()["items"][0]
    assert not row["can_delete"]
    assert leader.delete(f"/api/drive/files/{item['id']}").status_code == 403


def test_archived_log_month_search_and_paging(env):
    from test_roles import _add
    from datetime import date, timedelta
    _add(env, "eng", "eng_sup", "工程主管")
    conn = dbmod.connect()
    try:
        for i in range(302):
            dbmod.insert(conn, "logs", {
                "project_id": env["project_id"], "author_id": env["users"]["tech1"],
                "log_date": (date(2025, 1, 1) + timedelta(days=i)).isoformat(),
                "status": "approved" if i != 1 else "draft", "started_at": dbmod.now_iso(),
                "content_json": dbmod.dumps({"summary": "A段压实" if not i else "现场施工"})})
    finally:
        conn.close()
    eng = login("eng")
    row = next(x for x in eng.get("/api/drive/folders/07").json()["items"] if x["key"] == "logs:2025-01")
    assert row["route"]["params"] == {"month": "2025-01"}
    assert len(eng.get("/api/logs?month=2025-01&archived=true").json()) == 30
    assert len(eng.get("/api/logs?offset=300").json()) == 2
    assert len(eng.get("/api/logs?q=张工&month=2025-01").json()) == 31
    assert eng.get("/api/logs?q=a段").json()[0]["log_date"] == "2025-01-01"
    assert login("tech2").get("/api/logs?q=张工&month=2025-01").json() == []
    assert login("pm").get("/api/logs?archived=true").status_code == 403

def test_search_published_report_by_visible_title_week_and_status(env):
    from test_roles import _add
    _add(env, "boss", "leader", "领导")
    conn = dbmod.connect()
    for state in ("published", "draft"):
        dbmod.insert(conn, "reports", {"project_id":env["project_id"], "kind":"week", "period_start":"2026-10-05",
                                      "period_end":"2026-10-11", "status":state, "facts_json":"{}", "narrative_json":"{}",
                                      "created_at":dbmod.now_iso()})
    conn.close()
    def matches(who, q):
        return login(who).get("/api/drive/search", params={"q":q}).json()["items"]
    items = matches("boss", "施工周报 第41周 已发布")
    assert len(items) == 1 and items[0]["route"]["name"] == "report"
    assert len(matches("pm", "施工周报 2026-10-05")) == 2
    assert not matches("boss", "施工周报 草稿")
    assert not matches("tech1", "施工周报")


def test_upload_retries_bind_batch_and_actor(env):
    _companies(env, tech1="甲分包", tech2="乙分包")
    owner, other = login("tech1"), login("tech2")
    scope = dict(expected_user=env["users"]["tech1"], expected_project=env["project_id"],
                 expected_team="甲分包", client_id="drive-repeat-01")

    def send(who=owner, folder="05", content=b"first", **overrides):
        files = [("files", ("原单.txt", content)), ("files", ("原单.txt", b"second"))]
        return who.post(f"/api/drive/folders/{folder}/files", files=files, data={**scope, **overrides})

    assert send(other).status_code == 409
    assert send(expected_project=env["project_id"]+1).status_code == 409
    assert send(expected_team="乙分包").status_code == 409
    first = send().json()["saved"]
    assert send().json()["saved"] == first
    assert send(content=b"changed").status_code == 409
    assert send(folder="07").status_code == 409
    assert [owner.get(f"/api/drive/files/{x['id']}").content for x in first] == [b"first", b"second"]
    again = send(client_id="drive-repeat-02").json()["saved"]
    assert len({x["id"] for x in first + again}) == 4
    assert owner.delete(f"/api/drive/files/{first[0]['id']}").status_code == 200
    assert send().status_code == 404
    assert len(owner.get("/api/drive/folders/05").json()["items"]) == 3


def test_parallel_upload_retries_accept_one_batch(env):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from app.config import settings

    _companies(env, tech1="甲分包")
    clients = [login("tech1") for _ in range(3)]
    gate = Barrier(len(clients))

    def submit(client):
        gate.wait(timeout=10)
        r = client.post("/api/drive/folders/05/files", files={"files": ("同名.txt", b"content")},
                        data=dict(expected_user=env["users"]["tech1"], expected_project=env["project_id"],
                                  expected_team="甲分包", client_id="drive-concurrent"))
        assert r.status_code == 200
        return r.json()["saved"][0]["id"]

    base = settings.data_dir / "drive" / str(env["project_id"])
    before = set(base.glob("*"))
    with ThreadPoolExecutor(max_workers=len(clients)) as pool:
        assert len(set(pool.map(submit, clients))) == 1
    assert len(clients[0].get("/api/drive/folders/05").json()["items"]) == 1
    assert len(set(base.glob("*")) - before) == 1
