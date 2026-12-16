"""项目复盘来源、撤回、跨人复用、结论冲突与人工边界。"""
from datetime import date, timedelta
import json

import pytest

from conftest import login
from test_daily_chain import case, ok  # noqa: F401
from test_joint_review import site, ask, current  # noqa: F401
from test_recovery_review import GOAL, proposal, inject
from test_roles import _add
from app.ai import recovery_review as ai
from app.db import one
from app.services import recovery_memory as memory, p6

URL = "/api/recovery-experience"
NOTE = "仅供项目管理岗核对的原始凭证"
MULTI = GOAL + "比较两套备选方案。"


def share(eng, result, plan="draft"):
    return eng.post(f"/api/agent-reviews/{result['history_id']}/share-plan", json={"plan": plan})


def record(who, cid, kind, rev=1, days=0, **fields):
    event = dict(kind=kind, revision=rev, day=str(date.today()-timedelta(days=days)), evidence=NOTE)
    event.update(fields)
    return who.post(f"{URL}/{cid}", json=event)


def test_project_consent_access_history_retention_and_revoke(site, env):
    eng, c, *_ = site
    _add(env, "ss", "safety_sup", "安全主管")
    pm, ss = login("pm"), login("ss")
    original = ask(eng, GOAL)
    assert not ok(pm.get(URL))["items"] and "experience" not in proposal(original)
    assert login("tech1").get(URL).status_code == login("admin").get(URL).status_code == 403
    assert share(pm, original).status_code == share(eng, original, "B").status_code == 400
    cid = ok(share(eng, original))["id"]
    assert ok(share(eng, original)) == dict(id=cid, duplicate=True)
    assert record(eng, cid, "reject", reason="resource").status_code == 403
    assert record(ss, cid, "effective", code="A3020").status_code == 403
    assert record(pm, cid, "reject", reason="other").status_code == 400
    event = ok(record(pm, cid, "reject", reason="resource"))
    assert current(eng, original)["investigation"]["stale"]
    assert share(eng, original, "revision").status_code == 400
    assert record(eng, cid, "effective", 2, code="A3020").status_code == 400
    ok(eng.delete(f"/api/my-asks/{original['history_id']}"))
    item = ok(ss.get(URL))["items"][0]
    assert not item["can_archive"] and not item["entries"][0]["can_revoke"]
    assert item["entries"][0]["evidence"] == NOTE and "source_hid" not in item
    assert "资源不足" in ask(eng, "项目经理否决过哪些方案？")["answer"]
    learned = ask(eng, GOAL)
    assert "经理否决过的整案" in proposal(learned)["rounds"][0]["trial"]["feedback_checks"][0]
    original_item = proposal(learned)["experience"]["items"][0]
    assert "比例也相同" in original_item["comparison"]
    assert "20% → 10%" in memory.compare_draft(original_item, proposal(learned)["rounds"][1]["trial"]["measures"])
    assert NOTE not in json.dumps(learned, ensure_ascii=False)
    path = f"{URL}/{cid}/entries/{event['id']}?revision="
    assert pm.delete(f"{URL}/{cid}?revision=2").status_code == 400
    assert eng.delete(path+"2").status_code == 403 and pm.delete(path+"1").status_code == 400
    ok(pm.delete(path+"2"))
    assert current(eng, learned)["investigation"]["stale"]
    assert "experience" not in proposal(ask(eng, GOAL))
    ok(eng.delete(f"{URL}/{cid}?revision=3"))
    assert not ok(pm.get(URL))["items"]
    assert one(c, "SELECT count(*) n FROM audit WHERE action LIKE 'recovery.%'")["n"] == 4


def test_resources_latest_state_distinct_dates_across_plans_and_hold(site, monkeypatch):
    eng, c, *_ = site
    result = ask(eng, GOAL)
    a, b = (ok(share(eng, result, k))["id"] for k in ("draft", "revision"))
    kw = dict(code="A3020", resource="班组")
    for changes in (dict(code="A3010"), dict(resource="挖掘机"), dict(evidence="日报填报率不适用"),
                    dict(days=-1), dict(day="无日期"), dict(reason="resource")):
        assert record(eng, a, "missing", **{**kw, **changes}).status_code == 400
    ok(record(eng, a, "missing", days=2, **kw))
    assert record(eng, b, "available", days=2, **kw).status_code == 400
    assert record(eng, a, "missing", days=1, **kw).status_code == 400
    ok(record(eng, b, "missing", days=1, **kw))
    assert "2 个日期" in ask(eng, "哪些资源经常无法落实？")["answer"]
    payloads = []
    inject(monkeypatch, lambda k, data, payload: payloads.append(payload))
    learned = ask(eng, MULTI)
    p = proposal(learned)
    assert p["experience"]["total"] == 1 and p["negotiation"]["pick"] == "hold"
    assert all(o["trial"]["feedback_checks"] for o in p["negotiation"]["options"].values())
    assert payloads[0]["项目人工复盘"][0]["未落实日期数"] == 2
    assert NOTE not in json.dumps(payloads, ensure_ascii=False)
    n = len(payloads)
    follow = ask(eng, "这次借鉴了哪些历史经验？", previous_id=learned["history_id"])
    assert "初稿明确引用 1 组" in follow["answer"] and len(payloads) == n
    available = ok(record(eng, a, "available", 2, **kw))
    assert "最近已到位" in ask(eng, "哪些资源经常未落实？")["answer"]
    next_plan = proposal(ask(eng, MULTI))
    assert next_plan["negotiation"]["pick"] == "A"
    ok(eng.delete(f"{URL}/{a}/entries/{available['id']}?revision=3"))
    assert "最近未落实" in ask(eng, "哪些资源经常未落实？")["answer"]
    assert not one(c, "SELECT 1 FROM audit WHERE action LIKE 'cmd.%'")


def test_match_project_name_batch_outcome_and_no_automatic_gain(site, env):
    eng, c, *_ = site
    pid = env["project_id"]
    batch = p6.current_import(c, pid)["id"]
    original = ask(eng, GOAL)
    cid = ok(share(eng, original))["id"]
    m = proposal(original)["rounds"][0]["trial"]["measures"][0]
    code = m["activity_code"]
    names = {code: m["name"]}
    ok(record(eng, cid, "effective", days=1, code=code))
    assert record(eng, cid, "ineffective", 2, days=1, code=code).status_code == 400
    assert record(login("pm"), cid, "reject", 2, reason="quality").status_code == 400
    assert m["action"] in ask(eng, "哪些措施实际有效？")["answer"]
    assert not memory.recall(c, pid+1, batch, names)
    assert not memory.recall(c, pid, batch, {code: "编码复用的新作业"})
    learned = proposal(ask(eng, GOAL))
    assert learned["rounds"][0]["trial"]["project"] == proposal(original)["rounds"][0]["trial"]["project"]
    ok(record(eng, cid, "ineffective", 2, code=code))
    assert "匹配 0 组" in ask(eng, "哪些措施实际有效？")["answer"]
    assert memory.cautions(memory.recall(c, pid, batch, names), [m])
    prior = memory.recall(c, pid, batch+1, names)
    assert not prior[0]["same_batch"] and not memory.cautions(prior, [m])


@pytest.mark.parametrize("mode", ["fake", "false", "duplicate", "late"])
def test_invalid_reference_or_new_fact_while_thinking(site, monkeypatch, mode):
    eng, c, *_ = site
    cid = ok(share(eng, ask(eng, GOAL)))["id"]
    ok(record(eng, cid, "missing", days=1, code="A3020", resource="班组"))

    def modify(kind, data, payload):
        if kind != "progress.propose":
            return
        if mode == "late":
            ok(record(eng, cid, "available", 2, code="A3020", resource="班组"))
        elif mode == "fake":
            data["lessons"][0]["ref"] = "E999"
        elif mode == "false":
            data["lessons"][0]["reason"] = "原作业因班组未落实被否决"
        else:
            data["lessons"] *= 2
    inject(monkeypatch, modify)
    answer = ask(eng, GOAL)
    if mode == "late":
        assert current(eng, answer)["investigation"]["stale"]
    else:
        assert answer["degraded"] and proposal(answer)["status"] == "incomplete"
        assert share(eng, answer).status_code == 400


def test_negative_qualifications_are_not_release():
    user = dict(role="eng_sup")
    for phrase in ("无法确认条件已落实", "等待取样，不跳过验收。"):
        assert ai._text(user, phrase, {}) == phrase
        with pytest.raises(ValueError):
            ai._text(user, phrase+"，其他设备已到位，跳过验收", {})


def test_manager_forecast_and_task_retire_on_feedback(site, env):
    from app.services import todo
    eng, conn, *_ = site
    pm, pid = login("pm"), env["project_id"]
    cid = ok(share(eng, ask(eng, GOAL)))["id"]
    forecast = "/api/schedule/recovery"
    ok(pm.post(forecast))
    assert todo.crash_plan(conn, pid)
    ok(record(pm, cid, "reject", reason="quality"))
    assert ok(pm.get(forecast)) == {"none": True}
    assert not todo.crash_plan(conn, pid)
    assert ok(pm.post(forecast))["experience_version"]
    assert todo.crash_plan(conn, pid)
