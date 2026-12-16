"""智能体从创建、点名、追问到固定与指令预览的端到端约束。"""
from datetime import date, timedelta

import pytest

from app.services import cmd, findings
from conftest import login
from test_daily_chain import case, change, draft, ok, submit  # noqa: F401


@pytest.fixture
def world(case, env):
    tech, eng, conn, lid, _ = case
    change(tech, lid, pct=25)
    ok(submit(tech, draft(tech)))
    fid = findings.create(conn, env["project_id"], "safety", "reported", "high", "3#墩通道临边防护缺失",
                          {"measure": "补齐护栏"}, activity_code="A1010", due_days=2)
    other = findings.create(conn, env["project_id"], "safety", "reported", "low", "13#墩通道临边防护缺失", {})
    return eng, conn, fid, other


def ask(eng, text, **kw):
    return ok(eng.post("/api/ask", json={"question": text, **kw}))


def test_edit_conflict_and_effective_base(world):
    eng, _, fid, _ = world
    assert eng.post("/api/my-agents", json={"name": "    "}).status_code == 400
    a = ok(eng.post("/api/my-agents", json={"name": "项目速报", "base": "analyst", "instructions": "先给结论，再列三条依据"}))
    first = ask(eng, "@项目速报 3#墩进度和安全隐患，影响哪些节点？")
    assert first["custom"] == a["id"] and first["topics"] == ["progress", "safety"]
    assert "结论" in first["answer"] and "25%" in first["answer"] and "下游节点" in first["answer"] and f"F{fid}" in first["refs"]
    url = f"/api/my-agents/{a['id']}"
    updated = ok(eng.put(url, json={**a, "base": "safety", "instructions": "只列一条，先说责任人和期限", "name": "安全速报"}))
    assert updated["revision"] != a["revision"] and eng.put(url, json=a).status_code == 409
    assert ok(eng.get("/api/my-agents"))["items"] == [updated]
    ans = ask(eng, "3#墩进度和安全", custom=a["id"])
    assert ans["agent_name"] == "安全速报" and ans["refs"] == [f"F{fid}"] and "责任人未指定，期限" in ans["answer"]
    assert "25%" not in ans["answer"] and not ans["continued"]
    assert eng.post("/api/ask", json={"question": "@项目速报 进度"}).status_code == 400


def test_card_code_and_clickable_plan_reference_survive_display_filters(world):
    eng, _, _, _ = world
    body = {"name": "A1010速查", "base": "progress", "instructions": "先列A1010的进度和预警"}
    a = ok(eng.post("/api/my-agents", json=body))
    assert a["name"] == body["name"] and a["instructions"] == body["instructions"]
    assert ok(eng.get("/api/my-agents"))["items"] == [a]
    assert ok(eng.put(f"/api/my-agents/{a['id']}", json=a)) == a
    answer = ask(eng, "@A1010速查 A1010完成了多少？")
    assert "A1010" in answer["refs"] and "[A1010]" in answer["answer"]
    assert answer["agent_name"] == a["name"] and answer["effective_question"] == "A1010完成了多少？"
    h = ok(eng.get("/api/my-asks"))["items"][0]
    assert "[A1010]" in h["answer"] and h["agent_name"] == a["name"]


def test_followup_is_retrieved_again_in_same_scope(world):
    eng, conn, fid, other = world
    first = ask(eng, f"@安全Agent：查F{fid}的隐患")
    conn.execute("UPDATE findings SET due_date='2027-01-01' WHERE id=?", (fid,))
    second = ask(eng, "责任人和期限呢？", previous_id=first["history_id"], agent="safety")
    assert second["continued"] and second["refs"] == [f"F{fid}"] and "2027-01-01" in second["answer"]
    assert not ask(eng, f"那F{other}呢", previous_id=second["history_id"], agent="safety")["continued"]
    assert not ask(eng, "影响哪些节点？", previous_id=first["history_id"], agent="progress")["continued"]
    assert not ask(login("pm"), "谁负责", previous_id=first["history_id"], agent="safety")["continued"]
    ok(eng.delete(f"/api/my-asks/{first['history_id']}"))
    assert not ask(eng, "谁负责", previous_id=first["history_id"], agent="safety")["continued"]


def test_pin_is_scoped_to_card_and_fails_closed_on_delete(world):
    eng, _, fid, _ = world
    a = ok(eng.post("/api/my-agents", json={"name": "督办", "base": "safety"}))
    q = "3#墩进度和安全"
    pins = "/api/nudge/pins"
    p = ok(eng.post(pins, json={"question": q, "custom": a["id"], "schedule": "daily"}))
    assert p["answer"]["refs"] == [f"F{fid}"]
    assert ok(eng.post(pins, json={"question": q}))["id"] != p["id"]
    assert login("pm").post(pins, json={"question": q, "custom": a["id"]}).status_code == 400
    url = f"/api/my-agents/{a['id']}"
    ok(eng.put(url, json={**a, "base": "progress", "name": "进度督办"}))
    refresh = f"{pins}/{p['id']}/refresh"
    updated = ok(eng.post(refresh))
    assert updated["answer"]["agent_name"] == "进度督办" and "25%" in updated["answer"]["answer"]
    ok(eng.delete(url))
    failed = ok(eng.post(refresh))
    assert not failed["ok"] and failed["answer"] == updated["answer"] and "删除" in failed["last_error"]


def test_explicit_targets_and_permissions(world):
    eng, _, _, _ = world
    assert not ask(eng, "A10101进度和安全")["refs"]
    assert not ask(eng, "F99999安全隐患")["refs"]
    assert not ask(eng, "33#墩的安全隐患")["refs"]
    assert login("pm").post("/api/ask", json={"question": "@数据审核 预审情况"}).status_code == 403
    assert ask(eng, "哪些开工条件还缺，隐蔽验收缺什么资料")["topics"] == ["records", "gate"]
    for _ in range(2):
        ok(eng.post("/api/my-agents", json={"name": "例行督办"}))
    assert eng.post("/api/ask", json={"question": "@例行督办 情况"}).status_code == 400


def test_handoff_exact_target_preview_no_mutation(world):
    eng, conn, fid, other = world
    def parse(text):
        return ok(eng.post("/api/cmd/parse", json={"text": text}))["card"]
    card = parse(f"把F{fid}派给张工，明天完成")
    assert card["finding_id"] == fid and card["ready"] and card["due_date"] == (date.today() + timedelta(days=1)).isoformat()
    assert not parse(f"催办F{other}和F{fid}")["ready"]
    assert not parse("催办F9999 3#墩通道临边防护缺失")["finding_id"]
    assert not parse("把这条派给张工")["finding_id"]
    assert conn.execute("SELECT assignee_id FROM findings WHERE id=?", (fid,)).fetchone()["assignee_id"] is None


def test_multiple_matches_never_infer_one_target_from_short_answer(world):
    eng, _, fid, _ = world
    a = ok(eng.post("/api/my-agents", json={"name": "重点", "base": "safety", "instructions": "只列一条"}))
    many = ask(eng, "有哪些安全隐患", custom=a["id"])
    assert len(many["refs"]) == 1 and many["facts_count"] == 2 and not many["action_target"]
    single = ask(eng, "有哪些高风险的未闭环隐患", custom=a["id"])
    assert single["action_target"] == f"F{fid}"
    prior = ok(eng.get("/api/my-asks"))["items"][0]
    assert prior["action_target"] == single["action_target"]
    follow = ask(eng, "谁负责？", custom=a["id"], previous_id=prior["id"])
    assert follow["continued"] and follow["refs"] == [f"F{fid}"]


def test_model_receives_current_instructions_and_only_allowed_sources(world, monkeypatch):
    from app.services import qa
    from app.ai.client import AIResult
    eng, _, fid, _ = world
    card = ok(eng.post("/api/my-agents", json={"name": "安全", "base": "safety", "instructions": "先说责任人"}))
    captured = []

    def model(kind, **kw):
        if kind == "qa.plan":
            data = {"need": ["plan", "logs"], "activity_codes": [], "keywords": [], "date_from": None, "date_to": None}
        else:
            captured.append(kw)
            data = {"answer": "已全部整改 [F99999]", "refs": ["F99999"]}
        return AIResult(data, 1, "stub", "stub", 1)

    monkeypatch.setattr(qa, "call_json", model)
    result = ask(eng, f"F{fid}整改进度", custom=card["id"])
    assert "安全Agent" in captured[0]["system"] and "先说责任人" in captured[0]["user"]
    assert "防护缺失" in captured[0]["user"] and "日报最新累计" not in captured[0]["user"]
    assert result["degraded"] and "已全部整改" not in result["answer"] and not result["action_target"]


@pytest.mark.parametrize("text", ["F23派给谁了？", "请列出已催办的隐患", "上周例会安排了哪些任务？", "3#墩\n进度\n质量\n影响哪些节点？", "请分析" + "进度" * 80])
def test_query_is_not_minutes_or_dispatch(text):
    result = cmd.intent_rules(text)
    assert result["confident"] and result["intent"] == "ask"
