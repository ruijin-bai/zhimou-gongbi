"""深度研判的动态调用、独立核对、对话和个人关注。"""
import json
import pytest
from conftest import login
from test_daily_chain import case, ok  # noqa: F401
from test_joint_review import site, ask, current  # noqa: F401

from app.ai import joint_review as ai
from app.ai.client import AIResult
from app.db import one, all_, now_iso
from app.services import review_tools, schedule, findings


QUESTION = "深度研判 A1010，交叉核对进度、安全和质量。剩余工期分别缩短10%和20%，能否赶工？"


def test_plan_validate_and_trace_to_sources(site, env):
    eng, c, s, q = site
    pid = env["project_id"]
    schedule.forecast(c, pid, iterations=10)
    n = one(c, "SELECT MAX(id) n FROM ai_runs")["n"]
    result = ask(eng, QUESTION)
    run = result["review"]["investigation"]
    assert run["planner"]["provider"] == run["merge"]["provider"] == "mock"
    assert set(run["holds"]) == {f"F{s}", f"F{q}"} and "不建议直接赶工" in run["decision"]
    assert "signature" not in run and not run["degraded"]
    steps = {r["tool"]: r for r in run["steps"]}
    assert len(steps) == 8 and steps["actual"]["status"] == "ok"
    assert steps["forecast"]["status"] == "ok" and "追加" in steps["forecast"]["reason"]
    assert "梁板预制" in steps["bottleneck"]["detail"] and "路基填筑" in result["answer"]
    assert [r["cut"] for r in run["scenarios"]] == [10, 20]
    assert "10%和20%" in result["review"]["repeat_query"]
    assert "没有额外收益" in result["answer"]
    for row in run["scenarios"]:
        test = schedule.what_if(c, pid, [{"activity_code": "A1010", "duration_factor": 1-row["cut"]/100}])
        assert row["after"] == test["project_finish"]["after"] and row["gain"] == 0
    follow = ask(eng, "为什么没有提前？", previous_id=result["history_id"])
    assert "梁板预制" in follow["answer"] and follow["continued"]
    assert current(eng, result)["investigation"] == run
    assert {r["kind"] for r in all_(c, "SELECT kind FROM ai_runs WHERE id>?", (n,))} == {
        "qa.review_plan", "qa.review_next", "qa.review_merge", "progress.joint", "safety.joint", "quality.joint"}
    assert not one(c, "SELECT 1 FROM audit WHERE action LIKE 'cmd.%'")
    c.execute("UPDATE relations SET lag_d=lag_d+1")
    old = current(eng, result)
    assert old["investigation"]["stale"] and not old["can_watch"]
    assert "重新研判" in ask(eng, "为什么没有提前？", previous_id=follow["history_id"])["answer"]


def test_plan_chooses_optional_and_cannot_skip_required(site, monkeypatch):
    eng, c, s, q = site
    real = ai.call_json
    def plan(kind, **kw):
        if kind == "qa.review_plan":
            return AIResult({"tools": ["experience"]}, 1001, "stub", "stub", 1)
        return real(kind, **kw)
    monkeypatch.setattr(ai, "call_json", plan)
    run = ask(eng, "深度研判 A1010")["review"]["investigation"]
    assert run["steps"][0]["tool"] == "experience"
    assert any(s["tool"] == "remedy" and "补齐" in s["reason"] for s in run["steps"])
    assert not run["scenarios"]


def test_post_trial_choice_uses_independent_baselines_and_reports_origins(site, env, monkeypatch):
    eng, c, _, _ = site
    call = ai.call_json
    seen = []

    def pick(kind, **kw):
        body = json.loads(kw["user"])
        if kind == "qa.review_plan":
            assert "必查" not in body
        if kind == "qa.review_next":
            assert "项目完工未提前" in body["已核查"]["复算剩余工期"]
            menu = body["可追加"]
            seen.append(menu)
            if len(seen) == 1:
                return AIResult({"tools": []}, 101, "stub", "stub", 1)
            keys = [k for k, v in menu.items() if "路基填筑" in v or "梁板预制" in v]
            assert len(keys) == 2
            return AIResult({"tools": keys}, 102, "stub", "stub", 1)
        if kind == "qa.review_merge" and len(seen) == 2:
            target = next(k for k,v in body["进度复核候选"].items() if "路基填筑" in v)
            return AIResult({**kw["mock"](), "focus": target}, 103, "stub", "stub", 1)
        if kind.endswith(".joint"):
            assert set(body["输出键"]) == set(body["本专业记录"]) and "A1010" not in body["输出键"]
        return call(kind, **kw)

    monkeypatch.setattr(ai, "call_json", pick)
    first = ask(eng, QUESTION)
    run = first["review"]["investigation"]
    assert run["followup"]["selected"] == [] and not run["comparisons"]
    assert "bottleneck" not in {s["tool"] for s in run["steps"]}
    second = ask(eng, "如果想让整个项目提前，还该核查哪个作业？请用试算验证。", previous_id=first["history_id"])
    assert second["continued"] and "10%和20%" in second["effective_question"]
    run = second["review"]["investigation"]
    assert len(run["comparisons"]) == 2
    assert run["work"]["focus"] in run["comparisons"]
    assert "模型建议优先核实路基填筑" in second["answer"]
    assert all(row["gain"] == 0 for row in run["scenarios"])
    for row in run["comparisons"].values():
        code = {"路基填筑": "A3020", "梁板预制": "A4010"}[row["name"]]
        other = schedule.what_if(c, env["project_id"], [{"activity_code": code, "duration_factor": .8}])
        assert row["gain"] == other["project_finish"]["gain_days"]
        assert row["base"] == run["scenarios"][0]["base"]
    count = one(c, "SELECT COUNT(*) n FROM ai_runs")["n"]
    audit = ask(eng, "哪些是智能体自主判断的，哪些还依赖预设规则？", previous_id=second["history_id"])
    assert "由模型决定" in audit["answer"] and "程序必查" in audit["answer"]
    assert "路基填筑" in audit["answer"] and "离线模拟" in audit["answer"]
    assert one(c, "SELECT COUNT(*) n FROM ai_runs")["n"] == count
    assert not one(c, "SELECT 1 FROM audit WHERE action LIKE 'cmd.%'")
    c.execute("UPDATE activities SET remain_dur_d=33 WHERE code='A3020'")
    assert current(eng, second)["investigation"]["stale"]
    assert "路基填筑" not in ask(eng, "哪些是自主判断？", previous_id=audit["history_id"])["answer"]


@pytest.mark.parametrize("proposal", [
    {"tools": ["cmd.assign"]}, {"tools": ["compare1", "compare1"]},
    {"tools": ["compare1"], "cut": 99}, {"tools": ["compare999"]},
    {"tools": ["compare1", "compare2", "compare3", "bottleneck"]},
])
def test_reject_unapproved_followup_and_unverified_focus(site, monkeypatch, proposal):
    eng, _, _, _ = site
    call = ai.call_json
    def bad(kind, **kw):
        if kind == "qa.review_next":
            return AIResult(proposal, 101, "stub", "stub", 1)
        if kind == "qa.review_merge":
            return AIResult({**kw["mock"](), "focus": "compare1"}, 102, "stub", "stub", 1)
        return call(kind, **kw)
    monkeypatch.setattr(ai, "call_json", bad)
    result = ask(eng, QUESTION)
    run = result["review"]["investigation"]
    assert result["degraded"] and run["merge"]["provider"] == run["followup"]["provider"] == "rule"
    assert run["followup"]["selected"] == ["bottleneck"] and not run["comparisons"]
    assert run["work"]["focus"] == "scenario" and "模型建议优先" not in result["answer"]


def test_wrong_ref_never_maps_to_professional_record_and_conflict_stops_followup(site, monkeypatch):
    eng, c, _, _ = site
    call = ai.call_json
    def wrong(kind, **kw):
        if kind == "safety.joint":
            return AIResult({"A1010": "area"}, 42, "stub", "stub", 1)
        if kind == "qa.review_next":
            pytest.fail("证据冲突时不得发起追加试算")
        return call(kind, **kw)
    monkeypatch.setattr(ai, "call_json", wrong)
    c.execute("UPDATE log_progress SET pct=51 WHERE activity_code='A1010' AND pct IS NOT NULL")
    r = ask(eng, QUESTION)
    run = r["review"]["investigation"]
    assert run["followup"] is None and not run["comparisons"] and not run["scenarios"]
    assert r["degraded"] and "冲突" in run["confidence"]
    source = ask(eng, "哪些是模型自主选择的？", previous_id=r["history_id"])
    assert "安全核查建议由规则回退" in source["answer"]
    assert source["degraded"]


def test_invalid_model_cannot_authorize_writes_or_invent_refs(site, monkeypatch):
    eng, c, s, q = site
    real = ai.call_json
    def invalid(kind, **kw):
        if kind.startswith("qa.review"):
            return AIResult({"tools": ["cmd.assign"]} if kind.endswith("plan") else
                            {"first": "F999", "parallel": []}, 102, "stub", "stub", 1)
        return real(kind, **kw)
    monkeypatch.setattr(ai, "call_json", invalid)
    result = ask(eng, QUESTION)
    run = result["review"]["investigation"]
    assert run["planner"]["provider"] == run["merge"]["provider"] == "rule"
    assert result["degraded"] and run["work"]["first"] in result["refs"]
    assert "F999" not in result["answer"] and "cmd.assign" not in result["answer"]
    assert not one(c, "SELECT assignee_id FROM findings WHERE id=?", (s,))["assignee_id"]


def test_conflict_and_tool_failure_hold_schedule(site, monkeypatch):
    eng, c, s, q = site
    def fail(_):
        raise ValueError("禁止输出内部信息")
    monkeypatch.setitem(review_tools._REGISTRY, "actual", fail)
    broken = ask(eng, QUESTION)
    assert broken["degraded"] and not broken["review"]["investigation"]["scenarios"]
    assert "禁止输出内部信息" not in broken["answer"]
    monkeypatch.undo()
    c.execute("UPDATE log_progress SET pct=51 WHERE activity_code='A1010' AND pct IS NOT NULL")
    run = ask(eng, QUESTION)["review"]["investigation"]
    assert "冲突" in run["confidence"] and not run["scenarios"]
    assert any(s["tool"] == "scenario" and s["status"] == "hold" for s in run["steps"])


@pytest.mark.parametrize("text", ["0%", "100%", "11.5%", "10%和10%", "10%和20%和30%", "10%至30%", "-10%", "20天"])
def test_no_invented_scenario_ratios(text):
    assert not review_tools.reductions("剩余工期缩短" + text)


def test_follow_choices_and_identity(site):
    eng, c, s, q = site
    assert len(ask(eng, "能否赶工？")["choices"]) > 1
    choices = ask(eng, "深度研判3#墩，剩余工期缩短10%和20%")["choices"]
    assert len(choices) >= 2 and all("10%和20%" in i["query"] for i in choices)
    hid = ask(eng)["history_id"]
    deep = ask(eng, "那剩余工期缩短20%呢？", previous_id=hid)
    assert deep["continued"] and deep["review"]["investigation"]["scenarios"][0]["cut"] == 20
    changed = ask(eng, "那改成15%呢？", previous_id=deep["history_id"])
    assert changed["continued"] and "A1010" in changed["effective_question"]
    assert [s["cut"] for s in changed["review"]["investigation"]["scenarios"]] == [15]
    assert eng.post("/api/ask", json={"question": "那改成0%呢？", "previous_id": deep["history_id"]}).status_code == 400
    assert "review" not in ask(eng, "那西侧便道能否赶工？", previous_id=hid)
    pm = login("pm")
    result = ask(pm, "深度研判 A1010，能否赶工？", previous_id=hid)
    assert "inspection" not in {s["tool"] for s in result["review"]["investigation"]["steps"]}
    assert "日报" not in result["answer"] and "隐蔽验收台账" not in result["answer"]
    assert pm.get(f"/api/agent-reviews/{hid}").status_code == 400
    c.execute("UPDATE p6_imports SET is_current=0")
    assert eng.post("/api/ask", json={"question": "能否赶工？", "previous_id": hid}).status_code == 400
    assert eng.post("/api/ask", json={"question": "那改成15%呢？", "previous_id": deep["history_id"]}).status_code == 400


def test_watches_are_personal_persistent_and_revocable(site, env):
    eng, c, s, q = site
    result = ask(eng, QUESTION)
    hid = result["history_id"]
    path = f"/api/agent-reviews/{hid}/watch"
    body = {"note": "仅本人可见的核对提醒", "revision": ""}
    rev = ok(eng.put(path, json=body))["revision"]
    assert eng.put(path, json=body).status_code == 400
    same = ask(eng)
    assert same["review"]["watched_from"] == hid and not same["review"]["can_watch"]
    assert body["note"] not in str(same["review"])
    assert eng.put(f"/api/agent-reviews/{same['history_id']}/watch", json=body).status_code == 400
    assert login("pm").put(path, json=body).status_code == 400
    assert not ok(login("pm").get("/api/agent-reviews"))["watches"]
    findings.create(c, env["project_id"], "quality", "reported", "medium", "新增一项", {}, activity_code="A1010")
    c.execute("UPDATE findings SET status='resolved',resolved_at=? WHERE id=?", (now_iso(), s))
    again = login("eng")
    changes = ask(again, "我关注的作业有什么变化？")
    item = changes["watches"][0]
    assert item["extra"] == 1 and item["finished"] == 1 and item["note"] == body["note"]
    assert body["note"] not in changes["answer"]
    assert current(again, result)["watch"]["revision"] == rev
    assert ok(again.get(f"/api/my-asks?history_id={hid}"))["items"][0]["id"] == hid
    assert again.delete(path + "?revision=stale").status_code == 400
    ok(again.delete(path + "?revision=" + rev))
    assert not ok(again.get("/api/agent-reviews"))["watches"]
    new = ask(eng, "深度研判 A1010，以往同类问题有哪些？")
    assert f"F{s}（" in new["answer"]
    ok(again.put(f"/api/agent-reviews/{new['history_id']}/watch", json=body))
    ok(again.delete(f"/api/my-asks/{new['history_id']}"))
    assert not ok(again.get("/api/agent-reviews"))["watches"]
