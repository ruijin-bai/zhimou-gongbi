"""后台巡查不依赖浏览器，按岗位隔离，旧建议失效，不执行任何处置。"""
from datetime import datetime, timedelta

import pytest

from conftest import login
from test_daily_chain import case, ok, plan  # noqa: F401
from test_joint_review import site, ask  # noqa: F401

from app import main
from app.db import all_, one, loads, now_iso, insert
from app.services import agent_patrol as patrol, findings, jobs


def radar(client):
    return ok(client.get("/api/agent-reviews"))["patrol"]


def stored(c, role="eng_sup"):
    return one(c, "SELECT * FROM agent_patrols WHERE role=?", (role,))


def watch(monkeypatch):
    monkeypatch.setenv("ZB_SCHEDULER", "1")
    monkeypatch.delenv("ZB_PROFILE", raising=False)
    main._agent_patrol()


@pytest.mark.parametrize("hours", [6, 12, 24, 48])
def test_admin_cadence_manual_refresh_does_not_move_clock(site, monkeypatch, hours):
    eng, c, s, _ = site
    admin = login("admin")
    assert ok(admin.get("/api/agent-patrol/settings")) == {"hours": 24, "scheduler": False}
    ok(admin.put("/api/project", json={"name": "施工现场", "patrol_hours": hours}))
    ok(admin.put("/api/project", json={"name": "施工现场"}))
    assert ok(admin.get("/api/agent-patrol/settings"))["hours"] == hours
    base = datetime.now().astimezone().replace(microsecond=0)
    clock = [base]
    monkeypatch.setattr(patrol, "now_iso", lambda: clock[0].isoformat())
    watch(monkeypatch)
    first = stored(c)
    assert radar(eng)["next_at"] == (base + timedelta(hours=hours)).isoformat()
    c.execute("UPDATE findings SET status='rectifying' WHERE id=?", (s,))
    clock[0] += timedelta(hours=hours, minutes=-1)
    main._agent_patrol()
    assert radar(eng)["status"] == "ready" and stored(c) == first
    ok(eng.post("/api/agent-patrol/run"))
    assert stored(c)["manual"] and stored(c)["auto_at"] == first["auto_at"]
    assert radar(eng)["latest"]["change"] == "待复核"
    assert stored(c,"manager")["scanned_at"] == first["scanned_at"]
    clock[0] += timedelta(minutes=1)
    main._agent_patrol()
    assert not stored(c)["manual"] and stored(c)["scanned_at"] == clock[0].isoformat()
    assert stored(c,"manager")["auto_at"] == clock[0].isoformat()


def test_manual_only_without_scheduler_and_permission_limits(site, monkeypatch):
    eng, c, *_ = site
    admin = login("admin")
    for bad in (1, -1, 47, 49, True, "24", 0.5):
        assert admin.put("/api/project", json={"name": "测试", "patrol_hours": bad}).status_code == 422
    ok(admin.put("/api/project", json={"name": "测试", "patrol_hours": 0}))
    watch(monkeypatch)
    assert not stored(c) and radar(eng)["status"] == "off"
    assert eng.put("/api/project", json={"name": "测试", "patrol_hours": 6}).status_code == 403
    for client in (admin, login("tech1")):
        assert client.post("/api/agent-patrol/run").status_code == 403
    monkeypatch.setenv("ZB_SCHEDULER", "0")
    ok(eng.post("/api/agent-patrol/run"))
    assert stored(c)["auto_at"] is None and not stored(c,"manager")
    assert "手动巡查" in ask(eng, "巡查清单")["answer"]
    assert one(c, "SELECT COUNT(*) n FROM audit WHERE action='agent.patrol'")["n"] == 1


def counts(c):
    return [one(c, "SELECT COUNT(*) n FROM " + name)["n"] for name in
            ("ai_runs", "notifications", "audit", "ask_history", "joint_reviews", "findings")]


def test_without_browser_and_repeated_scans_are_read_only(site, monkeypatch):
    eng, c, s, q = site
    before = counts(c)
    main._agent_patrol()
    assert not stored(c) and radar(eng)["status"] == "off"
    monkeypatch.setenv("ZB_SCHEDULER", "1")
    assert radar(eng)["status"] == "waiting"
    main._agent_patrol()
    data = stored(c)
    assert data and "临边" not in str(data) and "验收" not in str(data)
    plan1 = loads(data["plans_json"])[0]
    assert len(plan1["refs"]) == 3 and "赶工" in plan1["decision"]
    assert {f"F{s}", f"F{q}"} <= set(plan1["refs"])
    assert radar(eng)["change_count"] == 0
    main._agent_patrol()
    assert stored(c)["marks_json"] == data["marks_json"]
    assert counts(c) == before
    report = ask(eng, "查看后台巡查清单")
    assert "后台巡查" in report["answer"] and "候选" not in report["answer"]
    assert report["choices"][0]["ref"] == plan1["refs"][0]
    assert not report["action_target"] and counts(c)[0] == before[0]
    assert len(ask(eng, "协同研判 " + report["choices"][0]["ref"])["topics"]) == 3


def test_patrol_focus_follows_the_same_person_and_rereads_the_whole_group(site, env, monkeypatch):
    eng, c, s, q = site
    watch(monkeypatch)
    c.execute("UPDATE findings SET due_date='2000-01-01', assignee_id=? WHERE id=?", (env["users"]["tech1"], s))
    c.execute("UPDATE findings SET status='rectifying' WHERE id=?", (q,))
    for i in range(7):
        findings.create(c, env["project_id"], "safety", "reported", "high", f"防护核查 {i}", {}, activity_code="A1010")
    ok(eng.post("/api/agent-patrol/run"))
    n = counts(c)[0]
    start = ask(eng, "查看后台巡查清单")
    assert "本组展示各专业重点" in start["answer"] and f"F{q}" in start["refs"]
    late = ask(eng, "那哪些逾期了？", previous_id=start["history_id"])
    assert late["continued"] and late["refs"] == [f"F{s}"] and "张工" in late["answer"]
    waiting = ask(eng, "待复核的呢？", previous_id=late["history_id"])
    assert waiting["refs"] == [f"F{q}"] and not waiting["action_target"]
    assert counts(c)[0] == n
    c.execute("UPDATE findings SET status='resolved' WHERE id=?", (q,))
    changed = ask(eng, "哪些待复核？", previous_id=start["history_id"])
    assert not changed["refs"] and "已隐藏" in changed["answer"]
    ok(eng.post("/api/agent-patrol/run"))
    changes = ask(eng, "后台巡查有哪些变化？")
    assert "已闭环" in changes["answer"] and "本组展示" not in changes["answer"]
    assert not ask(login("pm"), "哪些待复核？", previous_id=start["history_id"])["continued"]


def test_night_scheduler_requires_lock_and_survives_daily_failure(site, monkeypatch):
    _, c, _, _ = site
    monkeypatch.setenv("ZB_SCHEDULER", "1")
    monkeypatch.setattr(main, "_scheduled_jobs", lambda now: 1 / 0)
    monkeypatch.setattr(main, "_ai_retries", lambda: None)

    class Stop(Exception):
        pass

    def sleep(seconds):
        raise Stop

    monkeypatch.setattr(main.time, "sleep", sleep)
    for held in (False, True):
        monkeypatch.setattr(jobs, "hold_scheduler", lambda: held)
        with pytest.raises(Stop):
            main._scheduler()
        assert bool(stored(c)) is held


def test_assignment_review_rejection_closure_reopen_and_retention(site, env, monkeypatch):
    eng, c, s, _ = site
    watch(monkeypatch)
    c.execute("UPDATE findings SET assignee_id=? WHERE id=?", (env["users"]["tech1"], s))
    assert "已隐藏" in radar(eng)["summary"]
    assert f"F{s}" not in ask(eng, "最近一次巡查结果")["refs"]
    ok(eng.post("/api/agent-patrol/run"))
    assert radar(eng)["latest"]["change"] == "已派单"
    for status, label in (("rectifying", "待复核"), ("rejected", "复核未通过"), ("resolved", "已闭环"),
                          ("open", "重新打开"), ("resolved", "已闭环")):
        c.execute("UPDATE findings SET status=? WHERE id=?", (status, s))
        ok(eng.post("/api/agent-patrol/run"))
        info = radar(eng)
        assert info["latest"]["change"] == label and info["change_count"] == 1
        assert info["latest"]["active"] == (status != "resolved")
    future = datetime.now().astimezone() + timedelta(days=8)
    monkeypatch.setattr(patrol, "now_iso", future.isoformat)
    ok(eng.post("/api/agent-patrol/run"))
    assert radar(eng)["change_count"] == 0 and f"F{s}" not in loads(stored(c)["marks_json"])


def test_new_work_invalidates_group_and_overdue_is_not_repeated(site, env, monkeypatch):
    eng, c, s, q = site
    watch(monkeypatch)
    f = findings.create(c, env["project_id"], "quality", "reported", "medium", "新增质量问题", {}, activity_code="A1010")
    result = ask(eng, "后台巡查发现了什么？")
    assert "已隐藏" in result["answer"] and not {f"F{s}", f"F{q}"} & set(result["refs"])
    ok(eng.post("/api/agent-patrol/run"))
    assert radar(eng)["latest"]["change"] == "新纳入"
    c.execute("UPDATE findings SET due_date='2000-01-01' WHERE id=?", (f,))
    ok(eng.post("/api/agent-patrol/run"))
    a = radar(eng)
    assert "1 项逾期" in a["summary"] and a["latest"]["change"] == "转为逾期"
    ok(eng.post("/api/agent-patrol/run"))
    assert radar(eng)["latest"] == a["latest"]
    assert f"F{f}" in ask(eng, "后台巡查有哪些变化？")["refs"]


def test_switched_plan_and_withdrawn_record_are_not_closure(site, monkeypatch):
    eng, c, s, q = site
    watch(monkeypatch)
    plan(eng)
    assert "已隐藏" in radar(eng)["summary"]
    assert f"F{s}" not in ask(eng, "巡查结果")["refs"]
    c.execute("UPDATE findings SET status='dismissed' WHERE id=?", (q,))
    ok(eng.post("/api/agent-patrol/run"))
    result = ask(eng, "后台巡查清单")
    assert f"F{q}" not in result["refs"] and "已闭环" not in result["answer"]


def test_disabled_stale_future_and_restart_do_not_serve_old_advice(site, monkeypatch):
    eng, c, _, _ = site
    watch(monkeypatch)
    for shift in (-24*60-31, 60):
        stamp = (datetime.now().astimezone() + timedelta(minutes=shift)).isoformat()
        c.execute("UPDATE agent_patrols SET scanned_at=?, auto_at=?", (stamp, stamp))
        assert radar(eng)["status"] == "stale" and not ask(eng, "巡查结果")["refs"]
    main._agent_patrol()
    assert radar(eng)["status"] == "ready"
    monkeypatch.setenv("ZB_SCHEDULER", "0")
    assert radar(eng)["status"] == "off" and not ask(eng, "巡查结果")["refs"]


def test_roles_project_isolation_and_realtime_permissions(site, env, monkeypatch):
    eng, c, s, _ = site
    pid = env["project_id"]
    other = insert(c, "projects", dict(name="其他", code="Z2", created_at=now_iso(), config_json='{"simulation":true}'))
    findings.create(c, other, "safety", "reported", "high", "其他项目事项", {})
    private = findings.create(c, pid, "quality", "reported", "high", "日志填报率异常", {})
    watch(monkeypatch)
    assert f"F{private}" in ask(eng, "后台巡查报告")["refs"]
    pm = login("pm")
    answer = ask(pm, "后台巡查结果")
    assert "其他项目" not in answer["answer"] and f"F{private}" not in answer["refs"]
    c.execute("UPDATE findings SET title='数据审核' WHERE id=?", (s,))
    assert f"F{s}" not in ask(pm, "后台巡查结果")["refs"]
    for role in ("tech1", "admin"):
        assert login(role).post("/api/ask", json={"question": "后台巡查报告"}).status_code == 403
    assert not one(c, "SELECT * FROM agent_patrols WHERE project_id=?", (other,))
    assert not patrol.QUESTION.fullmatch("安全员巡查3号墩了吗")
    assert not patrol.QUESTION.fullmatch("巡查后把F1派给张工")


def test_failure_rolls_back_and_other_projects_still_run(site, env, monkeypatch):
    eng, c, _, _ = site
    watch(monkeypatch)
    c.execute("UPDATE agent_patrols SET auto_at=NULL")
    old = all_(c, "SELECT * FROM agent_patrols ORDER BY role")
    other = insert(c, "projects", dict(name="仿真", code="Z3", created_at=now_iso(), config_json='{"simulation":true}'))
    c.execute("UPDATE users SET project_id=?, role='manager' WHERE username='tech2'", (other,))
    collect = patrol.review._collect

    def broken(conn, user, keep=()):
        if user["role"] == "manager" and user["project_id"] == env["project_id"]:
            raise ValueError("巡查故障")
        return collect(conn, user, keep)

    monkeypatch.setattr(patrol.review, "_collect", broken)
    c.execute("UPDATE findings SET level='low'")
    main._agent_patrol()
    assert old == all_(c, "SELECT * FROM agent_patrols WHERE project_id=? ORDER BY role", (env["project_id"],))
    assert one(c, "SELECT * FROM agent_patrols WHERE project_id=?", (other,))
    monkeypatch.setenv("ZB_PROFILE", "real")
    c.execute("DELETE FROM agent_patrols WHERE project_id=?", (other,))
    main._agent_patrol()
    assert not one(c, "SELECT * FROM agent_patrols WHERE project_id=?", (other,))
