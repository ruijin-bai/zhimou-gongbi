"""工效偏低 / 滞后原因诊断：程序统计日志信号（天数 + 日志编号），AI 只写一句归因并经核对。合成数据、离线模拟模型。"""
from conftest import login
from test_site import D, _world

from app import db as dbmod
from app.services import progress_agent
from app.services import slow_diag as svc


def _alert(env, code="A1010"):
    conn = dbmod.connect()
    imp = dbmod.one(conn, "SELECT id FROM p6_imports WHERE project_id=? ORDER BY id DESC LIMIT 1", (env["project_id"],))
    aid = dbmod.insert(conn, "alerts", {"project_id": env["project_id"], "import_id": imp["id"], "fingerprint": "t:sd", "activity_code": code, "activity_name": "3#墩桩基施工",
                                        "level": "red", "rule": "behind", "title": "滞后", "detail_json": "{}", "status": "confirmed", "first_detected": D(1),
                                        "last_detected": D(1), "as_of": D(1)})
    conn.close()
    return aid


def test_signals_equipment_is_main(env):
    ids = _world(env)
    conn = dbmod.connect()
    s = svc.signals(conn, env["project_id"], "A1010")
    conn.close()
    eq = next(x for x in s["signals"] if x["type"] == "equipment")
    assert s["main"] == "equipment" and eq["days"] == 2 and set(eq["refs"]) == {ids["e1"], ids["e2"]}
    assert all(x["type"] != "weather" for x in s["signals"])          # 乙的暴雨停工挂在 A3010，不算到 A1010
    assert s["avg_labor"] == 18                                          # 钢筋工 12 + 普工 6
    t = svc.rule_text(s)
    assert t.startswith("主因：设备（近 14 天有 2 天日志提到") and f"[L{ids['e1']}]" in t


def test_as_of_and_returned_logs_are_respected(env):
    from datetime import date
    from test_site import _mklog
    from app.services import progress

    ids = _world(env)
    aid = _alert(env)
    conn = dbmod.connect()
    pid = env["project_id"]
    conn.execute("UPDATE alerts SET as_of=? WHERE id=?", (D(4), aid))
    conn.execute("UPDATE logs SET status='returned' WHERE id=?", (ids["e1"],))
    item = {"progress": [{"activity_code": "A1010", "qty": 0, "unit": "根", "pct": None}], "labor": [{"count": 0}]}
    zero = _mklog(conn, env, "tech1", D(17), item)
    _mklog(conn, env, "tech1", D(18), item)
    logs = progress.related_logs(conn, pid, "A1010", D(4))
    assert [r["log_id"] for r in logs] == [ids[D(5)], ids[D(6)], zero]
    assert logs[-1]["items"] == ["进度：0根"]
    assert not progress.risk_signals(conn, pid, date.fromisoformat(D(4)), 7)
    conn.close()
    d = login("pm").get(f"/api/alerts/{aid}/slow-diag").json()
    assert d["until"] == D(4) and d["since"] == D(17) and d["avg_labor"] == 12
    assert not d["signals"] and d["logs"] == 3


def test_mixed_work_and_missing_resources_are_not_assigned(env):
    from test_site import _mklog
    conn = dbmod.connect()
    item = {"works": [{"activity_code": "A"}, {"activity_code": "B"}], "labor": [{"count": 23}],
            "issues": [{"type": "设备", "desc": "故障"}], "machinery": [{"count": 3, "status": "故障"}]}
    shared = _mklog(conn, env, "tech1", D(1), item)
    _mklog(conn, env, "tech1", D(2), {"works": [{"activity_code": "A"}],
                                     "labor": [{"count": 10, "sources": ["Y"]}], "machinery": [{"count": None}]})
    d = svc.signals(conn, env["project_id"], "A")
    assert not d["signals"] and d["shared_log_ids"] == [shared]
    assert d["avg_labor"] is None and d["avg_machinery"] is None
    conn.close()


def test_no_logs_no_guess(env):
    _world(env)
    conn = dbmod.connect()
    s = svc.signals(conn, env["project_id"], "A2010")
    conn.close()
    assert s["signals"] == [] and "无法判断" in svc.rule_text(s)


def test_guard():
    s = {"signals": [{"type": "equipment", "name": "设备", "days": 2, "refs": [7, 8], "samples": []}], "log_ids": [7, 8], "logs": 2}
    assert svc.guard("主因是设备故障，2 天日志提到[L7][L8]", s) == []
    assert svc.guard("主因是设备故障，5 天日志提到[L9]", s) == ["引用L9不在统计里", "数字5无出处"]
    assert svc.guard("故障持续7天[L7]", s) == ["数字7无出处"]
    assert svc.guard("2天设备故障，日均7人[L7]", s)
    assert not svc.guard("2天设备故障，日均7人[L7]", {**s, "avg_labor": 7})
    assert svc.resource_count([{"count": 2.0}, {"count": "3.0"}, {"count": 0}]) == 5
    assert svc.resource_count([{"count": 2.1}]) is None


def test_api_and_roles(env):
    ids = _world(env)
    aid = _alert(env)
    d0 = login("pm").get(f"/api/alerts/{aid}/slow-diag").json()   # 打开详情不调用模型：系统统计句 + 可点“AI 归因”（验收 I9）
    assert d0["source"] == "rule" and d0["can_ai"] and d0["main"] == "equipment"
    d = login("pm").get(f"/api/alerts/{aid}/slow-diag?run=1").json()
    assert d["main"] == "equipment" and d["source"] == "mock" and f"[L{ids['e1']}]" in d["text"]
    assert login("tech1").get(f"/api/alerts/{aid}/slow-diag").status_code == 403


def test_recovery_prompt_includes_causes(env, monkeypatch):
    _world(env)
    seen = {}
    real = progress_agent.call_json

    def spy(kind, **kw):
        seen["user"] = kw["user"]
        return real(kind, **kw)
    monkeypatch.setattr(progress_agent, "call_json", spy)
    conn = dbmod.connect()
    progress_agent.recovery(conn, env["project_id"], None)
    conn.close()
    assert "【工效偏低原因（系统按日志统计）】" in seen["user"]
