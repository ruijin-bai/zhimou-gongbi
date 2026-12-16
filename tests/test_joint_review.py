"""协同研判：项目内关联、独立取证、人工处置、历史与当前分离。"""
import pytest

from conftest import login
from test_daily_chain import case, change, draft, ok, submit  # noqa: F401

from app.ai.client import AIError
from app.services import findings
from app.db import all_, one


@pytest.fixture
def site(case, env):
    tech, eng, c, lid, _ = case
    change(tech, lid, pct=25)
    ok(submit(tech, draft(tech)))
    pid = env["project_id"]
    s = findings.create(c, pid, "safety", "reported", "high", "3#墩临边防护缺失", {}, activity_code="A1010", due_days=2)
    q = findings.create(c, pid, "quality", "reported", "medium", "3#墩钢筋验收记录待补", {}, activity_code="A1010", due_days=3)
    findings.create(c, pid, "quality", "reported", "high", "未关联作业的同名3#墩", {})
    findings.create(c, pid, "safety", "reported", "high", "13#墩临边防护缺失", {})
    findings.create(c, pid, "safety", "reported", "high", "待认领候选", {}, activity_code="A1010", candidate=True)
    return eng, c, s, q


def ask(user, text="请协同研判 A1010，拆解处置任务", **kw):
    return ok(user.post("/api/ask", json={"question": text, **kw}))


def current(user, result):
    return ok(user.get("/api/agent-reviews/" + str(result["history_id"])))


def action(user, result, fid):
    t = next(x for x in current(user, result)["tasks"] if x["ref"] == f"F{fid}")
    return dict(text="", review_id=result["history_id"], ref=t["ref"], review_version=t["review_version"])


def card(user, result, fid):
    p = action(user, result, fid)
    view = ok(user.post("/api/cmd/parse", json=p))["card"]
    return dict(**p, type=view["type"], finding_id=view["finding_id"], revision=view["finding"]["revision"])


def test_proactive_scan_read_only_then_independent_agents(site):
    eng, c, s, q = site
    count = lambda: one(c, "SELECT COUNT(*) n FROM ai_runs")["n"]
    n = count()
    hot = ok(eng.get("/api/agent-reviews"))["hot"][0]
    assert set(hot["areas"]) == {"进度", "安全", "质量"} and count() == n
    result = ask(eng, "协同研判 " + hot["ref"])
    view = result["review"]
    assert "赶工" in view["decision"] and not view["complete"] and not view["changed"]
    assert set(result["topics"]) == {"safety", "progress", "quality"} and result["action_target"] is None
    assert {ref for ref in result["refs"] if ref.startswith("F")} == {f"F{s}", f"F{q}"}
    assert all(t["check"] for t in view["tasks"])
    assert "13#墩" not in result["answer"] and "候选" not in result["answer"]
    runs = all_(c, "SELECT id,kind FROM ai_runs WHERE kind LIKE '%.joint'")
    assert {r["kind"] for r in runs} == {"safety.joint", "progress.joint", "quality.joint"}
    assert {r["id"] for r in runs} == {a["run_id"] for a in view["specialists"]}
    assert n + 3 == count()
    for _ in range(2):
        assert current(eng, result)["changed"] == 0
        assert ok(eng.get("/api/agent-reviews"))["tracked"][0]["history_id"] == result["history_id"]
    assert n + 3 == count()
    assert not one(c, "SELECT 1 FROM audit WHERE action='cmd.assign'")


def test_tracking_verified_across_assignment_review_and_closure(site, env):
    eng, c, s, q = site
    answer = ask(eng)
    body = card(eng, answer, q)
    assert body["type"] == "assign" and not one(c, "SELECT assignee_id FROM findings WHERE id=?", (q,))["assignee_id"]
    body.update(assignee_id=env["users"]["tech1"])
    ok(eng.post("/api/cmd/execute", json=body))
    assert eng.post("/api/cmd/execute", json=body).status_code == 400
    changed = current(eng, answer)
    assert changed["changed"] == 1 and changed["finished"] == 0 and not changed["complete"]
    task = next(x for x in changed["tasks"] if x["ref"] == f"F{q}")
    assert task["owner"] == "张工" and task["previous"].startswith("待派单") and not task["check"]
    nudge = card(eng, answer, q)
    ok(eng.post("/api/cmd/execute", json=nudge))
    assert eng.post("/api/cmd/execute", json=nudge).status_code == 400
    assert one(c, "SELECT COUNT(*) n FROM audit WHERE action='cmd.nudge'")["n"] == 1
    url = f"/api/findings/{q}/status"
    ok(login("tech1").post(url, json={"revision": eng.get(f"/api/findings/{q}").json()["revision"], "status": "rectifying", "note": "已补交资料"}))
    t = next(x for x in current(eng, answer)["tasks"] if x["ref"] == f"F{q}")
    assert not t["action"] and t["state"] == "待复核" and t["nudged_at"]
    ok(eng.post(url, json={"revision": eng.get(f"/api/findings/{q}").json()["revision"], "status": "resolved", "note": "复核通过"}))
    assert current(eng, answer)["finished"] == 1
    assert not current(eng, answer)["complete"]
    assert ok(eng.get("/api/my-asks"))["items"][0]["answer"] == answer["answer"]
    assert "未指定" in answer["answer"]


def test_target_isolation_current_plan_and_no_auto_choice(site):
    eng, c, s, _ = site
    for bad in ("联合研判 A10101", "协同研判 F99999", "联合研判 33#墩", "联合研判 F1 和 F99999", "联合研判西侧临时便道"):
        assert not ask(eng, bad)["refs"]
    assert ask(eng, "今天先处理什么？")["review"]["pending"] == 3
    assert ask(eng, "协同研判3#墩桩基施工")["review"]["pending"] == 3
    assert len(ask(eng, "协同研判3#墩")["choices"]) >= 2
    result = ask(eng)
    c.execute("UPDATE p6_imports SET is_current=0")
    view = current(eng, result)
    assert view["missing"] and not view["complete"] and not view["tasks"]
    assert not ask(eng, "联合研判 A1010")["refs"]
    assert not any(x["agent"] == "progress" for x in ask(eng, f"联合研判 F{s}")["review"]["tasks"])


def test_permissions_scope_and_delete(site):
    eng, c, s, q = site
    result = ask(eng)
    pm = login("pm")
    assert pm.get("/api/agent-reviews/" + str(result["history_id"])).status_code == 400
    assert login("tech1").get("/api/agent-reviews").status_code == 403
    assert login("admin").get("/api/agent-reviews").status_code == 403
    assert not ask(pm, "协同研判 A1010，查未填报的日志")["refs"]
    assert not ask(eng, "协同研判 A1010", agent="safety").get("review")
    assert ask(pm, "联合研判 A1010")["review"]["pending"]
    pre = action(eng, result, s)
    ok(eng.delete("/api/my-asks/" + str(result["history_id"])))
    assert not ok(eng.get("/api/agent-reviews"))["tracked"]
    assert eng.post("/api/cmd/parse", json=pre).status_code == 400


def test_specialist_failure_does_not_hide_other_tasks(site, monkeypatch):
    from app.ai import joint_review as ai
    eng, c, s, q = site
    real = ai.call_json

    def fail_one(kind, **kwargs):
        if kind == "quality.joint":
            raise AIError("timeout")
        if kind == "safety.joint":
            assert "钢筋验收" not in kwargs["user"] and "临边防护" in kwargs["user"]
        return real(kind, **kwargs)

    monkeypatch.setattr(ai, "call_json", fail_one)
    result = ask(eng)
    assert result["degraded"] and f"F{q}" in result["refs"]
    assert {r["agent"] for r in result["review"]["specialists"] if r["provider"] == "rule"} == {"quality"}


def test_new_work_reopening_and_replaced_source_not_misreported_as_closed(site, env):
    eng, c, s, q = site
    result = ask(eng)
    c.execute("UPDATE findings SET status='resolved' WHERE id IN (?,?)", (s, q))
    c.execute("UPDATE alerts SET status='closed' WHERE activity_code='A1010'")
    assert current(eng, result)["complete"]
    c.execute("UPDATE findings SET status='open' WHERE id=?", (s,))
    assert not current(eng, result)["complete"]
    c.execute("UPDATE findings SET status='resolved' WHERE id=?", (s,))
    findings.create(c, env["project_id"], "quality", "reported", "medium", "新发现问题", {}, activity_code="A1010")
    now = current(eng, result)
    assert now["extra"] == 1 and not now["complete"]
    c.execute("UPDATE findings SET status='dismissed' WHERE id=?", (q,))
    assert f"F{q}" in current(eng, result)["missing"]


def test_tracking_dialog_follows_live_records_without_new_model_calls(site, env):
    eng, c, s, q = site
    result = ask(eng)
    n = one(c, "SELECT COUNT(*) n FROM ai_runs")["n"]
    t = next(i for i in result["review"]["tasks"] if i["agent"] == "progress")
    assert set(t["cross_checks"]) == {f"F{s}", f"F{q}"} and "日报确认" in t["basis"]
    c.execute("UPDATE findings SET status='resolved' WHERE id=?", (q,))
    c.execute("UPDATE findings SET assignee_id=? WHERE id=?", (env["users"]["tech1"], s))
    first = ask(eng, "还剩几项未闭环？", previous_id=result["history_id"])
    assert first["continued"] and "2 项待处理" in first["answer"] and f"F{q}" not in first["refs"]
    second = ask(eng, "那安全谁负责？", previous_id=first["history_id"])
    assert second["tracking_id"] == result["history_id"] and "张工" in second["answer"] and second["refs"] == [f"F{s}"]
    third = ask(eng, "影响哪些节点？", previous_id=second["history_id"])
    assert "主桥合龙" in third["answer"] and all(r.startswith("W") for r in third["refs"])
    assert one(c, "SELECT COUNT(*) n FROM ai_runs")["n"] == n
    assert not ask(login("pm"), "谁负责？", previous_id=result["history_id"]).get("tracking_id")
    assert not ask(eng, "13#墩谁负责？", previous_id=third["history_id"]).get("tracking_id")
    ok(eng.delete("/api/my-asks/" + str(result["history_id"])))
    assert not ask(eng, "谁负责？", previous_id=second["history_id"]).get("tracking_id")


def test_during_review_refresh_rejects_old_card_and_stale_advice(site, env, monkeypatch):
    from app.ai import joint_review as ai
    eng, c, s, q = site
    original = ai.consult

    def changed(items, user, question):
        output = original(items, user, question)
        c.execute("UPDATE findings SET assignee_id=? WHERE id=?", (env["users"]["tech1"], s))
        return output

    monkeypatch.setattr(ai, "consult", changed)
    result = ask(eng)
    item = next(t for t in result["review"]["tasks"] if t["ref"] == f"F{s}")
    assert item["owner"] == "张工" and item["changed"] and not item["check"]
    old = action(eng, result, q)
    c.execute("UPDATE findings SET status='resolved' WHERE id=?", (q,))
    assert eng.post("/api/cmd/parse", json=old).status_code == 400
    old.update(ref=f"F{s}")
    assert eng.post("/api/cmd/parse", json=old).status_code == 400


def test_analyst_and_stale_professional_limits(site):
    eng, c, s, q = site
    a = ok(eng.post("/api/my-agents", json={"name": "工程会审", "base": "analyst"}))
    answer = ask(eng, "@工程会审 联合研判 A1010")
    assert answer["custom"] == a["id"] and answer["review"]["pending"] == 3
    assert ask(eng, "还剩几项？", previous_id=answer["history_id"], custom=a["id"])["tracking_id"] == answer["history_id"]
    ok(eng.put(f"/api/my-agents/{a['id']}", json={**a, "base": "quality"}))
    updated = ask(eng, "还有哪些未闭环", previous_id=answer["history_id"], custom=a["id"])
    assert not updated.get("tracking_id") and f"F{s}" not in updated["refs"]


def test_malformed_model_selection_preserves_all_references(site, monkeypatch):
    from app.ai import joint_review as ai
    from app.ai.client import AIResult
    eng, c, s, q = site
    monkeypatch.setattr(ai, "call_json", lambda *args, **kwargs: AIResult({"F999": "override"}, 1, "stub", "stub", 1))
    result = ask(eng)
    assert result["degraded"] and len(result["refs"]) == 3
    assert "F999" not in str(result) and all(x["provider"] == "rule" for x in result["review"]["specialists"])
    assert all(t["check"] for t in result["review"]["tasks"])


def test_natural_priority_request_is_distinct_from_simple_lookup(site):
    eng, c, s, q = site
    first = ask(eng, "A1010进度滞后还有安全隐患，质量也有问题，先处理哪个？")
    assert first["review"]["pending"] == 3
    assert not ask(eng, "A1010的安全和质量各有什么问题？").get("review")
    assert not ask(eng, "A1010的安全和质量怎么处理？", agent="quality").get("review")
    assert ok(eng.get("/api/agent-reviews"))["tracked"][0]["history_id"] == first["history_id"]
