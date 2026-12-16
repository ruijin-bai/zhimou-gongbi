"""工作入口与原记录之间保持一一对应，并沿用原可见范围。"""
from app import db as dbmod
from conftest import login
from test_roles import _team


def test_notification_opens_original_only(env):
    _team(env)
    tech, eng, safety = login("tech1"), login("eng"), login("sa_a")
    note = tech.post("/api/notes", json={"text": "3号墩完成浇筑"}).json()
    key = f"note:{note['id']}"
    tech.post("/api/notes", json={"text": "后续新记录"})
    assert eng.post("/api/feed/comments", json={"key": key, "text": "请补充完成量"}).status_code == 200
    data = tech.get("/api/feed", params={"key": key}).json()
    assert [item["key"] for item in data["posts"]] == [key]
    assert data["posts"][0]["comments"] and data["next"] is None
    assert safety.get("/api/feed", params={"key": key}).json()["posts"] == []
    # 现场圈按项目共享，技术员跨单位可读，安全员仍只看安全内容。
    assert [p["key"] for p in login("tech2").get("/api/feed", params={"key": key}).json()["posts"]] == [key]
    conn = dbmod.connect()
    pid = dbmod.insert(conn, "projects", {"name": "另一项目", "code": "T2", "created_at": dbmod.now_iso()})
    conn.execute("UPDATE notes SET project_id=? WHERE id=?", (pid, note["id"]))
    conn.close()
    assert eng.get("/api/feed", params={"key": key}).json()["posts"] == []
    for bad in ("", "note:0", "note:9999999999999999999", "unknown:5", "snap:12345678"):
        assert eng.get("/api/feed", params={"key": bad}).json()["posts"] == []
    assert login("admin").get("/api/feed", params={"key": key}).status_code == 403


def test_drive_search_matches_folder_visibility(env):
    conn = dbmod.connect()
    for u, c in (("tech1", "甲分包"), ("tech2", "乙分包")):
        conn.execute("UPDATE users SET company=? WHERE id=?", (c, env["users"][u]))
    conn.close()
    tech, pm, other = login("tech1"), login("pm"), login("tech2")
    for client, folder in ((tech, "05"), (pm, "09")):
        r = client.post(f"/api/drive/folders/{folder}/files", files=[("files", ("试验记录A.pdf", b"%PDF-1", "application/pdf"))])
        assert r.status_code == 200
    def find(who):
        return who.get("/api/drive/search", params={"q": "试验 a.PDF"}).json()["items"]
    assert {x["folder"] for x in find(pm)} == {"05", "09"}
    assert [x["folder"] for x in find(tech)] == ["05"]
    assert not find(other)
    assert not tech.get("/api/drive/search", params={"q": " "}).json()["items"]
    assert tech.delete(find(tech)[0]["download"]).status_code == 200
    assert not find(tech)
