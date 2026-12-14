from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import settings
from app.main import app
from conftest import PW


def _client():
    c = TestClient(app)
    c.headers.update({"x-zb": "1"})
    return c


def test_dev_login_off_by_default(env, monkeypatch):
    monkeypatch.delenv("ZB_DEV_LOGIN", raising=False)
    c = _client()
    assert c.get("/api/dev/accounts").json() == []
    assert c.post("/api/dev/login", json={"user_id": env["users"]["admin"]}).status_code == 404
    assert c.get("/api/me").status_code == 401


def test_dev_login_when_enabled(env, monkeypatch):
    monkeypatch.setenv("ZB_DEV_LOGIN", "1")
    c = _client()
    accounts = c.get("/api/dev/accounts").json()
    assert {a["username"] for a in accounts} == {"admin", "pm", "tech1", "tech2"}
    assert "password_hash" not in accounts[0]
    r = c.post("/api/dev/login", json={"user_id": env["users"]["pm"]})
    assert r.status_code == 200 and r.json()["role"] == "manager"
    assert c.get("/api/me").json()["user"]["username"] == "pm"


def test_dev_login_project_filter(env, monkeypatch):
    """ZB_DEV_PROJECT 只列该项目编码下的账号；库里没有该项目的账号时照常列全部。"""
    monkeypatch.setenv("ZB_DEV_LOGIN", "1")
    monkeypatch.setenv("ZB_DEV_PROJECT", "T1")
    c = _client()
    assert {a["project_code"] for a in c.get("/api/dev/accounts").json()} == {"T1"}
    monkeypatch.setenv("ZB_DEV_PROJECT", "NOPE")
    assert {a["username"] for a in c.get("/api/dev/accounts").json()} == {"admin", "pm", "tech1", "tech2"}


@pytest.fixture
def local_login(monkeypatch):
    monkeypatch.setenv("ZB_PROFILE", "real")
    monkeypatch.setenv("ZB_DEV_LOGIN", "local")
    monkeypatch.setattr(settings, "host", "127.0.0.1")
    return f"http://127.0.0.1:{settings.port}"


def test_real_local_click_login(env, local_login):
    c = TestClient(app, base_url=local_login, client=("127.0.0.1", 50000),
                   headers={"x-zb": "1", "sec-fetch-site": "same-origin"})
    accounts = c.get("/api/dev/accounts")
    assert accounts.headers["X-ZB-Login-Mode"] == "local"
    assert accounts.headers["Cache-Control"] == "no-store"
    assert c.get("/").headers["X-Frame-Options"] == "DENY"
    assert c.get("/api/me").status_code == 401
    account = next(a for a in accounts.json() if a["username"] == "pm")
    assert c.post("/api/dev/login", json={"user_id": account["id"]}).status_code == 200
    assert c.get("/api/me").json()["user"]["id"] == account["id"]


def test_real_login_excludes_simulation_accounts(env, local_login, monkeypatch):
    with closing(db.connect()) as conn, db.tx(conn):
        sim_project = db.insert(conn, "projects", {
            "name": "仿真项目", "code": "SIM-ROAD",
            "config_json": db.dumps({"simulation": True}), "created_at": db.now_iso(),
        })
        conn.execute("UPDATE users SET project_id=? WHERE id=?", (sim_project, env["users"]["tech1"]))
        conn.execute("UPDATE users SET project_id=NULL WHERE id=?", (env["users"]["tech2"],))

    real = TestClient(app, base_url=local_login, client=("127.0.0.1", 50000),
                      headers={"x-zb": "1", "sec-fetch-site": "same-origin"})
    credentials = {"username": "tech1", "password": PW}
    with monkeypatch.context() as dev_env:
        dev_env.delenv("ZB_PROFILE")
        dev_env.setenv("ZB_DEV_LOGIN", "1")
        dev_env.setenv("ZB_DEV_PROJECT", "SIM-ROAD")
        assert {a["username"] for a in real.get("/api/dev/accounts").json()} == {"tech1"}
        assert real.post("/api/login", json=credentials).status_code == 200

    assert real.get("/api/me").status_code == 401
    assert {a["username"] for a in real.get("/api/dev/accounts").json()} == {"admin", "pm"}
    for name in ("tech1", "tech2"):
        assert real.post("/api/dev/login", json={"user_id": env["users"][name]}).status_code == 404
        assert real.post("/api/login", json={"username": name, "password": PW}).status_code == 401

    assert real.post("/api/login", json={"username": "admin", "password": PW}).status_code == 200
    assert {p["id"] for p in real.get("/api/me").json()["projects"]} == {env["project_id"]}
    assert real.put("/api/me/project", json={"project_id": sim_project}).status_code == 404
    assert real.get("/api/me").json()["user"]["project_id"] == env["project_id"]


@pytest.mark.parametrize("peer, extra_headers", [
    ("192.168.0.10", {}),
    ("127.0.0.1", {"host": "other.example"}),
    ("127.0.0.1", {"sec-fetch-site": "same-site"}),
    ("127.0.0.1", {"sec-fetch-site": "cross-site"}),
    ("127.0.0.1", {"sec-fetch-site": ""}),
    ("127.0.0.1", {"x-forwarded-for": "192.168.0.10"}),
])
def test_real_local_login_rejects_other_sources(env, local_login, peer, extra_headers):
    headers = {"x-zb": "1", "sec-fetch-site": "same-origin", **extra_headers}
    c = TestClient(app, base_url=local_login, client=(peer, 50000), headers=headers)
    assert c.get("/api/dev/accounts").json() == []
    assert c.post("/api/dev/login", json={"user_id": env["users"]["pm"]}).status_code == 404
