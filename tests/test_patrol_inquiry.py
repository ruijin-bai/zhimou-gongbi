"""无人提问时的立题、复审、跟踪、失效、限次及隔离。"""
import json
from datetime import datetime, timedelta

import pytest

from conftest import login
from test_daily_chain import case, ok  # noqa: F401
from test_joint_review import site, ask  # noqa: F401
from test_agent_patrol import watch, counts, stored
from test_recovery_memory import NOTE, GOAL, share, record
from test_roles import _add

from app import main
from app.ai import patrol_inquiry as bot
from app.ai.client import AIError, AIResult
from app.db import one, insert, now_iso
from app.services import agent_patrol
from app.services import patrol_inquiry as inquiry

RUN = "/api/agent-patrol/run"


def switch(value=True):
    ok(login("admin").put("/api/project", json=dict(name="测试项目", patrol_ai=value)))


def seed(site):
    eng = site[0]
    cid = ok(share(eng, ask(eng, GOAL)))["id"]
    ok(record(eng, cid, "missing", days=2, code="A3020", resource="班组"))
    ok(record(eng, cid, "missing", 2, days=1, code="A3020", resource="班组"))
    switch()
    return cid


def active(eng):
    return ok(eng.get("/api/agent-reviews"))["inquiry"]


def test_project_scope_single_review_no_chat_or_command(site, env, monkeypatch):
    eng, c, *_ = site
    _add(env, "ss", "safety_sup", "安全主管")
    ss, pm = login("ss"), login("pm")
    assert eng.put("/api/project", json=dict(name="项目", patrol_ai=True)).status_code == 403
    assert login("admin").put("/api/project", json=dict(name="项目", patrol_ai=1)).status_code == 422
    assert active(eng) is None
    seed(site)
    assert active(eng)["status"] == "waiting"
    before = counts(c)
    # 同秒重试保持原结果。跨秒人工巡查只更新核查时间，不能重复调查或新增调用。
    later = datetime.fromisoformat(now_iso())
    stamp = (later - timedelta(seconds=1)).isoformat()
    monkeypatch.setattr(agent_patrol, "now_iso", lambda: stamp)
    watch(monkeypatch)
    result = active(eng)
    assert result == active(ss) == active(pm)
    assert result["status"] == "ready" and result["source"] == "离线模拟"
    assert result["code"] == "A3020" and result["issues"] == 0
    assert {r["area"] for r in result["reviews"]} == {"进度", "安全", "质量"}
    assert "2 个日期" in result["evidence"][0]["text"]
    assert NOTE not in json.dumps(result, ensure_ascii=False)
    assert counts(c) == [before[0]+5, *before[1:]]
    assert one(c, "SELECT count(*) n FROM agent_inquiries")["n"] == 1
    assert not one(c, "SELECT 1 FROM ai_runs WHERE kind LIKE '%.inquiry' AND created_by IS NOT NULL")
    assert not one(c, "SELECT 1 FROM audit WHERE action LIKE 'cmd.%'")
    main._agent_patrol()
    ok(eng.post(RUN))
    assert active(eng) == result
    assert len(result["tracking"]) == 1 and result["tracking"][0]["checked_at"] == stamp
    stamp = later.isoformat()
    ok(eng.post(RUN))
    assert active(eng) == {**result, "tracking": [{**result["tracking"][0], "checked_at": stamp}]}
    # 两次手动巡查各写一条操作审计，不能带来通知、对话、会审或隐患记录。
    assert counts(c) == [before[0]+5, before[1], before[2]+2, *before[3:]]
    assert one(c, "SELECT count(*) n FROM audit WHERE action='agent.patrol'")["n"] == 2
    assert one(c, "SELECT count(*) n FROM agent_inquiries")["n"] == 1
    for q in ["查看主动调查", "主动发现了什么？", "查看后台巡查清单"]:
        ans = ask(pm, q)
        assert "主动调查" in ans["answer"] and "路基填筑" in ans["answer"] and not ans["action_target"]
    assert counts(c)[0] == before[0]+5
    assert login("tech1").post("/api/ask", json={"question": "主动调查"}).status_code == 403
    other = insert(c, "projects", dict(name="另一个项目", code="other", created_at=now_iso(), config_json='{"patrol_ai":true}'))
    assert inquiry.read(c, {"role": "manager", "project_id": other})["status"] == "waiting"
    switch(False)
    assert not active(eng)
    assert "未启用主动调查" in ask(pm, "主动调查")["answer"]


def test_progress_feedback_recheck_without_new_model_selection(site, monkeypatch):
    eng, c, *_ = site
    cid = seed(site)
    watch(monkeypatch)
    old = active(eng)
    assert len(old["tracking"]) == 1
    ok(record(eng, cid, "available", 3, code="A3020", resource="班组"))
    stale = active(eng)
    assert stale["status"] == "stale" and "reviews" not in stale and not stale["tracking"][0]["history"]
    c.execute("UPDATE agent_patrols SET auto_at=NULL")
    main._agent_patrol()
    updated = active(eng)
    assert updated["status"] == "none" and len(updated["tracking"]) == 1
    track = updated["tracking"][0]
    assert "资源已到位" in track["note"] and len(track["history"]) == 2
    c.execute("UPDATE activities SET phys_pct=51 WHERE code='A3020'")
    ok(eng.post(RUN))
    assert "51%" in active(eng)["tracking"][0]["note"]
    c.execute("UPDATE activities SET name='同编码另项' WHERE code='A3020'")
    assert active(eng)["tracking"] == [] and active(eng)["status"] == "stale"


def replace_model(monkeypatch, change):
    def call(kind, **kwargs):
        payload = json.loads(kwargs["user"])
        assert NOTE not in kwargs["user"] and "张工" not in kwargs["user"]
        data = kwargs["mock"]()
        change(kind, data, payload)
        return AIResult(data, 88, "stub", "stub", 1)
    monkeypatch.setattr(bot, "call_json", call)


@pytest.mark.parametrize("mode", ["no_history", "unknown", "foreign", "dispatch", "fake_tool", "bad_basis", "no_expert"])
def test_empty_or_invalid_output_does_not_invent_consultation(site, monkeypatch, mode):
    eng, c, *_ = site
    if mode == "no_history":
        switch()
    else:
        seed(site)

    def change(kind, data, payload):
        if kind == "qa.discover":
            if mode == "unknown":
                data["target"] = "C999"
            if mode == "foreign":
                data["target"] = next(k for k, v in payload["候选"].items() if not v["反馈"])
            if mode == "dispatch":
                data["question"] = "准予立即开工？"
            if mode == "fake_tool":
                data["tools"] += ["cmd.assign"]
        if kind == "safety.inquiry":
            if mode == "bad_basis":
                data["basis"] = ["E999"]
            if mode == "no_expert":
                raise AIError("timeout")

    replace_model(monkeypatch, change)
    watch(monkeypatch)
    assert stored(c)["auto_at"]
    result = active(eng)
    assert result["status"] == ("none" if mode == "no_history" else "failed")
    assert "reviews" not in result and not result["tracking"]
    assert not one(c, "SELECT 1 FROM audit WHERE action LIKE 'cmd.%'")


def test_model_can_choose_other_work_and_order_tools_without_issue(site, monkeypatch):
    eng, c, *_ = site
    seed(site)
    received = []

    def change(kind, data, payload):
        if kind == "qa.discover":
            target = next(k for k, v in payload["候选"].items() if "墩身" in v["作业"])
            data.update(target=target, refs=[], tools=["path", "issues"], question="后续节点与当前计划的衔接条件是否具备？")
        elif kind != "qa.inquiry":
            assert "专业意见" not in payload
            received.append(list(payload["取证结果"]))

    replace_model(monkeypatch, change)
    watch(monkeypatch)
    assert active(eng)["code"] == "A1040" and received == [["path", "issues"]]*3


def test_new_facts_and_parallel_attempt_during_call(site, env, monkeypatch):
    eng, c, *_ = site
    cid = seed(site)
    seen = []

    def change(kind, data, payload):
        seen.append(kind)
        if kind == "qa.discover":
            assert not c.in_transaction
            inquiry.run(c, env["project_id"], now_iso())
            ok(record(eng, cid, "available", 3, code="A3020", resource="班组"))

    replace_model(monkeypatch, change)
    watch(monkeypatch)
    assert seen == ["qa.discover"]
    assert active(eng)["status"] == "stale" and not active(eng)["tracking"]
    assert one(c, "SELECT count(*) n FROM agent_inquiries")["n"] == 1


def test_source_attribution_and_resource_scope():
    item = {"进度来源": "未知"}
    parents = [{"进度来源": "自报进度", "作业": "路基土方开挖"}]
    bot._check_source("前置作业自报进度是否可核？", item, parents)
    with pytest.raises(ValueError):
        bot._check_source("路基填筑自报进度是否可核？", item, parents)
    with pytest.raises(ValueError):
        bot._question("挖掘机已到位后工序如何衔接？", "")
    assert "有到位反馈" in bot._question("挖掘机已到位后工序如何衔接？", "", ["挖掘机"])
    assert bot._question("3#墩施工条件是否具备？", "3#墩桩基")
    with pytest.raises(ValueError):
        bot._question("4#墩施工是否能提前8天？", "3#墩桩基")


def test_two_day_cadence_keeps_original_selection_but_checks_new_data(site, monkeypatch):
    from datetime import datetime, timedelta
    eng, c, *_ = site
    seed(site)
    ok(login("admin").put("/api/project", json=dict(name="测试项目", patrol_hours=48)))
    watch(monkeypatch)
    stamp = datetime.fromisoformat(active(eng)["at"])

    class Clock(datetime):
        hours = 25

        @classmethod
        def now(cls, tz=None):
            return stamp + timedelta(hours=cls.hours)

    monkeypatch.setattr(inquiry, "datetime", Clock)
    assert active(eng)["status"] == "ready"
    Clock.hours = 49
    assert active(eng)["status"] == "stale"
    Clock.hours = 25
    c.execute("UPDATE activities SET phys_pct=70 WHERE code='A3020'")
    assert active(eng)["status"] == "stale"


def test_disable_during_selection_skips_consultation(site, monkeypatch):
    eng, c, *_ = site
    seed(site)
    calls = []

    def cancel(kind, data, payload):
        calls.append(kind)
        switch(False)

    replace_model(monkeypatch, cancel)
    watch(monkeypatch)
    assert calls == ["qa.discover"] and not active(eng)
    assert one(c, "SELECT status FROM agent_inquiries")["status"] == "stale"
    assert stored(c) and not one(c, "SELECT 1 FROM agent_observations")
