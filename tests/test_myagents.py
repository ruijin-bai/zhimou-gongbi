"""自定义智能体（RJ 10-11）：只属于本人；基于的专业智能体须在本岗位可提问范围；提问带上回答要求。"""
from conftest import login


def test_custom_agent_crud_scope_and_ask(env):
    pm, t1 = login("pm"), login("tech1")
    r = pm.post("/api/my-agents", json={"name": "进度速报", "descr": "三句话说清进度", "base": "progress", "instructions": "先给结论，再列三条依据"})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    assert [x["name"] for x in pm.get("/api/my-agents").json()["items"]] == ["进度速报"]
    assert pm.post("/api/my-agents", json={"name": "x", "base": "nope"}).status_code == 400          # 不存在的专业智能体
    assert pm.put(f"/api/my-agents/{cid}", json={"name": "进度速报2", "base": "progress", "instructions": "只说结论"}).json()["name"] == "进度速报2"

    a = pm.post("/api/ask", json={"question": "最近进度怎么样", "custom": cid})
    assert a.status_code == 200, a.text and a.json()["agent"] == "progress"
    assert pm.post("/api/ask", json={"question": "最近进度怎么样", "custom": 9999}).status_code == 404
    assert t1.post("/api/ask", json={"question": "x", "custom": cid}).status_code in (403, 404)      # 别人的自定义智能体用不了

    assert pm.delete(f"/api/my-agents/{cid}").status_code == 200
    assert pm.get("/api/my-agents").json()["items"] == []


def test_ask_history_mine_only(env):
    pm, t1 = login("pm"), login("tech1")
    pm.post("/api/chat", json={"message": "混凝土养护要几天"})
    pm.post("/api/ask", json={"question": "最近进度怎么样"})
    h = pm.get("/api/my-asks").json()["items"]
    assert [x["mode"] for x in h] == ["ask", "chat"] and h[1]["question"] == "混凝土养护要几天" and h[1]["answer"]
    assert t1.get("/api/my-asks").json()["items"] == []
    assert pm.delete(f"/api/my-asks/{h[0]['id']}").status_code == 200
    assert len(pm.get("/api/my-asks").json()["items"]) == 1
