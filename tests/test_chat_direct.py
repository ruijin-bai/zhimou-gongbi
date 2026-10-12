"""智能体页大提问栏直接对话（RJ 10-11）：走交融大模型（测试为离线模拟），带最近几轮上下文，不检索项目记录。"""
from conftest import login


def test_direct_chat(env):
    pm = login("pm")
    r = pm.post("/api/chat", json={"message": "混凝土养护要几天", "history": [{"q": "你好", "a": "你好"}]})
    assert r.status_code == 200, r.text
    assert "混凝土养护要几天" in r.json()["answer"]
    assert pm.post("/api/chat", json={"message": ""}).status_code == 422
    assert login("admin").post("/api/chat", json={"message": "x"}).status_code == 403
