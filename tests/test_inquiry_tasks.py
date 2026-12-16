"""调查任务从建单到结束的闭环、证据边界、额度和并发去重。"""

from conftest import login
from test_daily_chain import case, ok  # noqa: F401
from test_joint_review import site, ask  # noqa: F401
from test_agent_patrol import watch, counts
from test_patrol_inquiry import RUN, seed, replace_model
from test_roles import _add
from test_recovery_memory import GOAL, record, share, NOTE

from app.db import one, insert, now_iso
from app.services import patrol_inquiry

URL = "/api/investigation-tasks"


def task(who):
    return ok(who.get(URL))["items"][0]


def vote(who, t, area="progress", outcome="verified", measure="", evidence=NOTE):
    return who.post(f"{URL}/{t['id']}", json=dict(area=area, revision=t["revision"], outcome=outcome,
                    measure=measure, evidence=evidence))


def test_lifecycle_and_scope(site, env, monkeypatch):
    eng, c, *_ = site
    _add(env, "ss", "safety_sup", "安全主管")
    ss, pm = login("ss"), login("pm")
    seed(site)
    before = counts(c)
    watch(monkeypatch)
    t = task(eng)
    assert t["state"] == "waiting" and t["source"] == "离线模拟"
    assert [s["area"] for s in t["checks"]] == ["progress", "safety", "quality"]
    assert counts(c)[0] == before[0]+5
    assert login("admin").get(URL).status_code == login("tech1").get(URL).status_code == 403
    assert vote(pm, t, "", "close").status_code == 400
    assert vote(ss, t, "progress").status_code == vote(eng, t, "safety").status_code == 403
    assert vote(ss, t, "safety", evidence="日报填报率待核").status_code == 400
    assert vote(eng, t, "progress", "ineffective").status_code == 400
    ok(vote(ss, t, "safety", "gap"))
    assert vote(pm, t).status_code == 400
    assert task(eng)["state"] == "gap"
    ok(vote(eng, task(eng), "quality"))
    ok(vote(eng, task(eng), "progress"))
    assert task(pm)["state"] == "gap"
    ok(vote(ss, task(ss), "safety"))
    t = task(pm)
    assert t["state"] == "close" and t["can_close"] and not task(ss)["can_close"]
    assert vote(eng, t, "", "close").status_code == 403
    ok(vote(pm, t, "", "close"))
    assert task(eng)["state"] == "closed" and len(task(eng)["events"]) == 5
    assert vote(eng, task(eng)).status_code == 400
    ok(eng.post(RUN))
    assert len(ok(eng.get(URL))["items"]) == 1
    assert "0 项未结束" in ask(pm, "查看调查任务")["answer"]
    assert counts(c)[0] == before[0]+5
    assert not one(c, "SELECT 1 FROM audit WHERE action LIKE 'cmd.%'")


def test_new_failure_one_call_no_raw_notes_and_no_duplicate(site, env, monkeypatch):
    eng, c, *_ = site
    seed(site)
    watch(monkeypatch)
    old = task(eng)
    ok(vote(eng, old, "progress", "ineffective", "crew"))
    assert task(eng)["state"] == "review"
    calls = []

    def inspect(kind, data, payload):
        calls.append(kind)
        assert kind == "qa.reassess" and "crew" not in payload["候选方法"]
        assert NOTE not in str(payload) and not c.in_transaction
        patrol_inquiry.run(c, env["project_id"], now_iso())

    replace_model(monkeypatch, inspect)
    ok(eng.post(RUN))
    t = task(eng)
    assert t["state"] == "suggest" and t["alternative"]["label"] == "分段组织"
    assert "分段" in t["alternative"]["proposal"]
    assert vote(eng, t, "progress", "ineffective", "crew").status_code == 400
    ok(vote(eng, t, "progress", "ineffective", "crew", "补写同一种条件"))
    ok(eng.post(RUN))
    assert calls == ["qa.reassess"]
    ok(vote(eng, task(eng), "progress"))
    assert not task(eng)["alternative"] and task(eng)["state"] == "waiting"
    c.execute("UPDATE activities SET phys_pct=62 WHERE code='A3020'")
    assert task(eng)["state"] == "check"
    [stale] = [r for r in ok(eng.get("/api/todo"))["items"] if r["source"] == "investigation"]
    assert stale["id"] == "investigation:refresh" and stale["action_route"] == "agents?tab=agents"
    assert "路基填筑" in stale["reason"] and "立即巡查" in stale["reason"]
    assert task(eng)["source"] == "历史" and task(eng)["question"] != old["question"]
    assert vote(eng, task(eng)).status_code == 400
    c.execute("UPDATE activities SET name='另一项作业' WHERE code='A3020'")
    assert not ok(eng.get(URL))["items"]


def test_same_project_cross_user_and_foreign_id(site, env, monkeypatch):
    eng, c, *_ = site
    seed(site)
    watch(monkeypatch)
    old = task(eng)
    other = insert(c, "projects", dict(name="其他项目", code="Q3", created_at=now_iso()))
    c.execute("UPDATE users SET project_id=? WHERE username='pm'", (other,))
    pm = login("pm")
    assert not ok(pm.get(URL))["items"] and vote(pm, old).status_code == 400


def test_prior_ineffective_uses_existing_feedback_without_retyping(site, monkeypatch):
    eng, c, *_ = site
    cid = ok(share(eng, ask(eng, GOAL)))["id"]
    e = ok(record(eng, cid, "ineffective", code="A3020"))
    ok(login("admin").put("/api/project", json={"name":"测试", "patrol_ai":True}))
    watch(monkeypatch)
    assert task(eng)["previous"] == ["E"+str(e["id"])]
    n = counts(c)[0]
    ok(eng.post(RUN))
    assert task(eng)["state"] == "suggest"
    assert task(eng)["alternative"]["label"] == "补充检验或复查"
    assert counts(c)[0] == n+1
    ok(eng.post(RUN))
    assert counts(c)[0] == n+1


def test_failure_unauthorized_advice_and_edited_midcall(site, monkeypatch):
    eng, c, *_ = site
    seed(site)
    watch(monkeypatch)
    ok(vote(eng, task(eng), "progress", "ineffective", "crew"))

    def bogus(kind, data, payload):
        data["proposal"] = "是否可以立即施工并跳过验收？"

    replace_model(monkeypatch, bogus)
    ok(eng.post(RUN))
    assert task(eng)["state"] == "failed" and not task(eng)["alternative"]
    ok(vote(eng, task(eng), "progress", "ineffective", "sequence"))
    replace_model(monkeypatch, lambda *args: ok(vote(eng, task(eng), "progress")))
    ok(eng.post(RUN))
    assert task(eng)["state"] == "waiting" and not task(eng)["alternative"]
    assert not one(c, "SELECT 1 FROM inquiry_reassessments WHERE status='suggest'")


def test_repeated_failures_do_not_cycle_or_repeat_on_edited_text(site, monkeypatch):
    eng, c, *_ = site
    seed(site)
    watch(monkeypatch)
    n = counts(c)[0]
    for measure, expected in (("crew", "分段组织"), ("section", "补充检验或复查"), ("crew", "补充检验或复查")):
        ok(vote(eng, task(eng), "progress", "ineffective", measure))
        ok(eng.post(RUN))
        assert task(eng)["alternative"]["label"] == expected
    assert counts(c)[0] == n + 2
    old = task(eng)
    c.execute("UPDATE activities SET phys_pct=62 WHERE code='A3020'")
    ok(eng.post(RUN))
    new = task(eng)
    assert old["id"] == new["id"] and old["inquiry"] < new["inquiry"]
    assert not new["alternative"] and all(e["historical"] for e in new["events"])


def test_no_reanalysis_for_wall_clock_alone(site, env, monkeypatch):
    eng, c, *_ = site
    seed(site)
    watch(monkeypatch)
    n = counts(c)[0]
    stable = one(c, "SELECT * FROM agent_inquiries ORDER BY id DESC LIMIT 1")
    c.execute("UPDATE agent_inquiries SET signature='different-day-same-facts' WHERE id=?", (stable["id"],))
    patrol_inquiry.run(c, env["project_id"], now_iso())
    assert counts(c)[0] == n
    assert one(c, "SELECT count(*) n FROM inquiry_tasks")["n"] == 1
    assert one(c, "SELECT signature FROM agent_inquiries")["signature"] == stable["signature"]


def test_pending_handoff_between_roles(site, env, monkeypatch):
    eng, c, *_ = site
    _add(env, "ss", "safety_sup", "安全主管")
    ss, pm = login("ss"), login("pm")
    seed(site)
    watch(monkeypatch)

    def queue(client):
        return [r for r in ok(client.get("/api/todo"))["items"] if r["source"] == "investigation"]

    t = task(eng)
    assert len(queue(eng)) == len(queue(ss)) == 1 and not queue(pm)
    assert queue(ss)[0]["action_route"] == f"sdash?investigation={t['id']}"
    ok(vote(ss, t, "safety", "gap"))
    assert queue(ss)
    ok(vote(ss, task(ss), "safety"))
    assert not queue(ss) and queue(eng)
    ok(vote(eng, task(eng), "progress"))
    assert queue(eng)[0]["module"] == "quality"
    ok(vote(eng, task(eng), "quality"))
    assert not queue(eng) and not queue(ss)
    assert bool(queue(pm)) == task(pm)["can_close"]
