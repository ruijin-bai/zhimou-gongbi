"""安全主管首页 · 安全态势（RJ 10-11）：风险地图初值与修改、无事故天数、重大风险警示的增删与权限。"""
from datetime import date, timedelta

from app import db as dbmod
from conftest import login


def _add(env, username, role):
    from app.security import hash_password
    from conftest import PW
    conn = dbmod.connect()
    dbmod.insert(conn, "users", {"username": username, "name": "安全主管", "role": role, "password_hash": hash_password(PW), "project_id": env["project_id"],
                                 "wbs_scope": "", "email": "", "active": 1, "created_at": dbmod.now_iso()})
    conn.close()


def test_safety_watch(env):
    _add(env, "sa", "safety_sup")
    sa, t1 = login("sa"), login("tech1")
    b = sa.get("/api/safety/watch").json()
    assert b["no_accident"]["days"] is None and b["risk_map"]["default"] and len(b["risk_map"]["states"]) == 37
    assert next(s for s in b["risk_map"]["states"] if s["key"] == "Lagos")["project"]
    assert t1.get("/api/safety/watch").status_code == 403

    d = (date.today() - timedelta(days=128)).isoformat()
    assert sa.put("/api/safety/watch/accident", json={"last": d}).json()["no_accident"]["days"] == 128
    assert sa.put("/api/safety/watch/accident", json={"last": (date.today() + timedelta(days=1)).isoformat()}).status_code == 400

    m = sa.put("/api/safety/watch/map", json={"states": {"Lagos": 2}, "source": "公司安保部 10 月通报"}).json()["risk_map"]
    assert not m["default"] and next(s for s in m["states"] if s["key"] == "Lagos")["level"] == 2
    assert sa.put("/api/safety/watch/map", json={"states": {"Atlantis": 2}}).status_code == 400

    a = sa.post("/api/safety/watch/alerts", json={"scope": "国外", "level": "红", "title": "拉各斯部分路段示威", "date": date.today().isoformat()}).json()["alerts"]
    assert a[0]["title"] == "拉各斯部分路段示威"
    assert login("pm").delete(f"/api/safety/watch/alerts/{a[0]['id']}").json()["alerts"] == []
