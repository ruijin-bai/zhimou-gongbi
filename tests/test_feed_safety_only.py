"""安全主管、安全员的现场圈只看安全相关动态（RJ 10-11）。"""
from app import db as dbmod
from conftest import login
from test_safewatch import _add


def test_safety_roles_see_safety_posts_only(env):
    _add(env, "sa", "safety_sup")
    t1 = login("tech1")
    t1.post("/api/notes", json={"text": "路基碾压第二遍完成"})
    t1.post("/api/notes", json={"text": "CH2+100 临边未设防护栏，已提醒班组"})
    pm_texts = [p["text"] for p in login("pm").get("/api/feed").json()["posts"]]
    sa_texts = [p["text"] for p in login("sa").get("/api/feed").json()["posts"]]
    assert "路基碾压第二遍完成" in pm_texts and "路基碾压第二遍完成" not in sa_texts
    assert "CH2+100 临边未设防护栏，已提醒班组" in sa_texts
