"""在隔离项目里验证账号交接与运维提示；不发送外部请求。"""
import pytest

from conftest import login
from app import db
from app.ai.client import call_json, AIError


def test_reactivation_and_role_change_do_not_reuse_previous_session(env):
    admin, a, b = login("admin"), login("tech1"), login("tech1")
    uid = env["users"]["tech1"]
    path = f"/api/users/{uid}"
    body = {"name": "甲", "username": "tech1", "role": "tech", "wbs_scope": "3#墩", "company": "甲"}
    for active in (False, True):
        assert admin.put(path, json={**body, "active": active}).is_success
        assert all(x.get("/api/me").status_code == 401 for x in (a, b))
    a = login("tech1")
    stale = str(a.get("/api/me").json()["session_version"])
    assert admin.put(path, json={**body, "role": "eng_sup", "active": True}).is_success
    assert a.get("/api/me").status_code == 401
    fresh = login("tech1")
    assert fresh.get("/api/me").json()["user"]["role"] == "eng_sup"
    assert fresh.get("/api/notifications", headers={"x-zb-session":stale}).status_code == 409


def test_operational_failures_are_sanitized_and_resolved_per_task(env):
    pid = env["project_id"]
    admin = login("admin")
    def fail():
        raise AIError("内部原文待隐藏", "timeout")
    def run(kind, mock):
        return call_json(kind, system="离线", user="测试", prompt_version="test", project_id=pid, mock=mock)
    for _ in range(2):
        with pytest.raises(AIError):
            run("report", fail)
    first = admin.get("/api/notifications").json()
    assert len(first) == 1 and "请求超时" in first[0]["title"]
    rid = first[0]["link"]["params"]["run"]
    run("brief", lambda: {"ok":True})
    assert not admin.get("/api/notifications").json()[0]["state"]
    run("report", lambda: {"ok":True})
    assert admin.get("/api/notifications").json()[0]["state"] == "cleared"
    assert not login("pm").get("/api/notifications").json()
    check = admin.get("/api/admin/overview").json()
    assert "内部原文待隐藏" not in str(check) and check["ai"]["recent_failures"][0]["success"]
    detail = admin.get(f"/api/ai/runs?run={rid}").json()
    assert len(detail) == 1 and detail[0]["error"] == "请求超时" and "内部原文待隐藏" not in str(detail)
    first_ok = admin.get("/api/ai/runs").json()[0]
    assert first_ok["ok"] and first_ok["kind"] == "report"
    assert detail[0]["recovery"] == {"id": first_ok["id"], "created_at": first_ok["created_at"]}
    run("report", lambda: {"ok":True})
    assert admin.get(f"/api/ai/runs?run={rid}").json()[0]["recovery"] == detail[0]["recovery"]
    assert login("pm").get(f"/api/ai/runs?run={rid}").status_code == 403


def test_alert_schema_upgrade_idempotent_in_memory():
    import sqlite3
    from app import routers
    with sqlite3.connect(":memory:", isolation_level=None) as c:
        c.row_factory = db._dict_factory
        c.execute("PRAGMA user_version=11")
        c.execute("CREATE TABLE alerts(id INTEGER PRIMARY KEY, title TEXT)")
        c.execute("INSERT INTO alerts(title) VALUES ('历史原件')")
        c.execute("CREATE TABLE users(id INTEGER PRIMARY KEY, name TEXT)")
        c.execute("INSERT INTO users(name) VALUES ('历史账号')")
        for _ in range(2):
            db._migrate(c)
        assert db.one(c,"SELECT * FROM alerts") == {"id":1,"title":"历史原件","review_round":1}
        assert db.one(c,"SELECT * FROM users") == {"id":1,"name":"历史账号","session_version":0}
