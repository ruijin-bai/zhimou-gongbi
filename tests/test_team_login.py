import pytest
from contextlib import closing
from fastapi.testclient import TestClient
from app import db, team_login
from app.main import app
from app.config import settings


def test_team_login(env, monkeypatch):
    monkeypatch.setenv("ZB_PROFILE", "real")
    monkeypatch.setenv("ZB_DEV_LOGIN", "local")
    monkeypatch.setattr(settings, "host", "127.0.0.1")
    users = env["users"]
    rows = team_login.accounts()
    assert {r["username"] for r in rows} == {"pm", "tech1", "tech2"}
    assert all("password_hash" not in r for r in rows)
    for invalid in (users["admin"], None, True, 2**65, "1"):
        assert team_login.login(invalid, "test") is None
    c = TestClient(app)
    c.cookies.set("zb_token", team_login.login(users["pm"], "test"))
    assert c.get("/api/me").json()["user"]["id"] == users["pm"]
    with closing(db.connect()) as conn:
        conn.execute("UPDATE users SET active=0 WHERE id=?", (users["pm"],))
        conn.execute("UPDATE projects SET config_json=? WHERE id=(SELECT project_id FROM users WHERE id=?)",
                     ('{"simulation":true}', users["tech1"]))
    for name in ("pm", "tech1"):
        assert team_login.login(users[name], "test") is None
    monkeypatch.setenv("ZB_PROFILE", "demo")
    with pytest.raises(PermissionError):
        team_login.accounts()
