"""自主拟案、专业异议、同版复算与权限边界。"""
import json
import pytest

from conftest import login
from test_daily_chain import case  # noqa: F401
from test_joint_review import site, ask, current  # noqa: F401

from app.db import one
from app.ai import recovery_review as ai
from app.ai.client import AIError, AIResult
from app.services import findings, recovery_review, schedule

GOAL = "请围绕 A1010 自主提出赶工方案，目标是让项目整体提前。请进度、安全、质量分别质疑，必要时修订或撤回。"


def proposal(result):
    return result["review"]["investigation"]["proposal"]


def inject(monkeypatch, modify):
    def call(kind, **kw):
        data = kw["mock"]()
        modify(kind, data, json.loads(kw["user"]))
        return AIResult(data, 101, "stub", "stub", 1)
    monkeypatch.setattr(ai, "call_json", call)


def test_round_trip_and_no_side_effects(site):
    eng, c, s, q = site
    start = ask(eng)
    assert "自主提出赶工方案" in start["review"]["proposal_query"]
    result = ask(eng, "自主拟案", previous_id=start["history_id"])
    assert result["continued"] and result["review"]["repeat_query"] == start["review"]["proposal_query"]
    p = proposal(result)
    assert p["status"] == "verify" and p["draft"]["provider"] == "mock"
    assert len(p["rounds"]) == 2 and p["revision"]["data"]["decision"] == "revise"
    runs = [r["run_id"] for i in p["rounds"] for r in i["reviews"].values()]
    assert len(set(runs)) == 6
    assert all(i["trial"]["measures"][0]["activity_code"] != "A1010" for i in p["rounds"])
    assert set(result["review"]["investigation"]["holds"]) == {f"F{s}", f"F{q}"}
    n = one(c, "SELECT COUNT(*) n FROM ai_runs")
    for question in ("初稿和修订稿改了什么？", "哪些是智能体自主判断的，哪些还依赖预设规则？"):
        follow = ask(eng, question, previous_id=result["history_id"])
        assert follow["continued"] and "离线模拟" in follow["answer"] and "修订稿" in follow["answer"]
    assert "程序要求必查" in follow["answer"] and "1% 至 50%" in follow["answer"]
    assert n == one(c, "SELECT COUNT(*) n FROM ai_runs")
    assert not one(c, "SELECT 1 FROM audit WHERE action LIKE 'cmd.%'")
    assert current(eng, result)["investigation"]["proposal"] == p
    assert login("pm").get(f"/api/agent-reviews/{result['history_id']}").status_code == 400
    c.execute("UPDATE activities SET remain_dur_d=33 WHERE code='A3020'")
    assert current(eng, result)["investigation"]["stale"]
    assert "依据已变化" in ask(eng, "改了什么？", previous_id=result["history_id"])["answer"]


def test_follow_up_rechecks_and_calendar_change(site):
    eng, c, s, q = site
    result = ask(eng, GOAL)
    n = one(c, "SELECT COUNT(*) n FROM ai_runs")
    review = ask(eng, "二次复核还有哪些疑点？", previous_id=result["history_id"])
    assert "起草人答复" in review["answer"] and "还需核实" in review["answer"]
    assert n == one(c, "SELECT COUNT(*) n FROM ai_runs")
    c.execute("INSERT INTO p6_calendars(import_id,clndr_id) SELECT id,'new-calendar' FROM p6_imports WHERE is_current=1")
    assert current(eng, result)["investigation"]["stale"]


def test_independent_objections_and_numeric_tradeoff(site, env, monkeypatch):
    eng, c, s, q = site
    inputs = []
    def choose(kind, data, payload):
        if kind == "progress.propose":
            data["measures"] = [dict(data["measures"][0], activity_code=code, cut=cut)
                                for code, cut in (("A3010", 20), ("A3020", 15), ("A4010", 15))]
        if kind.endswith(".challenge"):
            inputs.append(payload)
            assert "临边防护缺失" not in json.dumps(payload, ensure_ascii=False)
            assert "独立质询" not in payload
        if kind == "qa.revise":
            assert set(payload["独立质询"]) == {"safety", "quality", "progress"}
            data["responses"]["progress"] = "移除A4010并重新试算"
            data["measures"] = [dict(data["measures"][0], activity_code=k, cut=v)
                                for k, v in (("A3010", 20), ("A3020", 15))]
    inject(monkeypatch, choose)
    result = ask(eng, GOAL)
    p = proposal(result)
    first, second = [r["trial"] for r in p["rounds"]]
    assert len(inputs) == 6 and sum("本专业上轮意见及起草人答复" in v for v in inputs) == 3
    assert "主桥合龙节点" in second["tradeoff"] and "不提前" in result["review"]["decision"]
    assert "移除梁板预制" in p["changes"]
    assert first["measures"][2]["single"] == 0 and first["measures"][2]["marginal"] > 0
    assert first["measures"][2]["node_losses"] == [{"name": "主桥合龙节点", "days": 4.5}]
    with pytest.raises(ValueError):
        ai._node_claim("梁板预制对总工期及主桥合龙节点无贡献", first["measures"])
    ai._node_claim("梁板预制单项对总工期无贡献，但影响节点。", first["measures"])
    assert second["project"]["gain_days"] < sum(m["single"] for m in second["measures"])
    for trial in (first, second):
        calc = schedule.what_if(c, env["project_id"], [
            {"activity_code": m["activity_code"], "duration_factor": 1-m["cut"]/100} for m in trial["measures"]])
        assert trial["project"] == calc["project_finish"]


@pytest.mark.parametrize("mode,expected", [("withdraw", "withdraw"), ("retain", "disputed"),
    ("invalid", "incomplete"), ("absent", "incomplete"), ("timeout", "incomplete"), ("empty", "none")])
def test_do_not_invent_resolution(site, monkeypatch, mode, expected):
    def change(kind, data, payload):
        if kind == "progress.propose" and mode == "empty":
            data["measures"] = []
        if kind == "safety.challenge":
            data["stance"] = "oppose"
            if mode == "absent" or mode == "timeout" and "本专业上轮意见及起草人答复" in payload:
                raise AIError("timeout")
        if kind == "qa.revise":
            if mode in ("withdraw", "retain"):
                data.update(decision=mode, measures=[])
            if mode == "invalid":
                m = payload["初稿复算"]["measures"][0]
                data["measures"] = [{k: m[k] for k in data["measures"][0]}]
    inject(monkeypatch, change)
    result = ask(site[0], GOAL)
    p = proposal(result)
    assert p["status"] == expected and result["degraded"] == (expected == "incomplete")
    assert len(p["rounds"]) == (0 if mode == "empty" else 2 if mode == "timeout" else 1)
    if mode == "absent":
        assert "revision" not in p and p["rounds"][0]["reviews"]["safety"]["provider"] == "unavailable"


@pytest.mark.parametrize("change", [{"activity_code": "A9999"}, {"cut": 0}, {"cut": 51}, {"cut": True},
    {"action": "直接放行"}, {"risk": "跳过安全检查"}, {"needs": "增加50万元"}, {"action": "取消A9999检查"},
    {"needs": "新增一个班组，缩短90%"}, {"action": "核查F1进度"}, {"gain_days": 90}])
def test_strict_outputs(change):
    m = dict(activity_code="A1010", cut=12, action="分段施工", needs="增配一个班组", risk="核对交接条件")
    with pytest.raises(ValueError):
        ai._measures({"role": "eng_sup"}, [{**m, **change}], {"A1010"})
    with pytest.raises(ValueError):
        ai._measures({"role": "eng_sup"}, [m, dict(m)], {"A1010"})


def test_exact_unique_target_only(monkeypatch):
    def named(kind, data, payload):
        data.update(activity_code="填筑", issue="记录未载明资源已落实")
    inject(monkeypatch, named)
    facts = {k: {} for k in ai.LABEL}
    listed = [{"name": "填筑", "activity_code": "A3000"}]
    user = {"project_id": 1, "id": 1, "role": "eng_sup"}
    reviews = ai.challenge(user, {"measures": listed}, facts)
    assert all(r["matched_by_name"] and r["data"]["activity_code"] == "A3000" for r in reviews.values())
    listed.append({"name": "填筑", "activity_code": "A3001"})
    assert all(not r["data"] for r in ai.challenge(user, {"measures": listed}, facts).values())
    with pytest.raises(ValueError):
        ai._text(user, "资源已落实", set())


def test_other_activity_issue_and_freshness(site, env, monkeypatch):
    eng, c, s, q = site
    extra = findings.create(c, env["project_id"], "safety", "reported", "high", "填筑区隔离待核", {}, activity_code="A3020")
    result = ask(eng, GOAL)
    assert proposal(result)["status"] == "disputed" and f"F{extra}" in result["review"]["decision"]
    c.execute("UPDATE findings SET title='记录变更' WHERE id=?", (extra,))
    assert current(eng, result)["investigation"]["stale"]
    def drift(kind, data, payload):
        if kind == "qa.revise":
            c.execute("UPDATE activities SET remain_dur_d=34 WHERE code='A3020'")
    inject(monkeypatch, drift)
    stale = ask(eng, GOAL)
    assert stale["degraded"] and stale["review"]["investigation"]["stale"]
    assert "复算" not in stale["answer"]


def test_preflight_conflict_and_pm_boundary(site):
    eng, c, s, q = site
    pm = ask(login("pm"), GOAL)
    assert proposal(pm)["rounds"] and "日报" not in pm["answer"] and "隐蔽验收台账" not in pm["answer"]
    c.execute("UPDATE log_progress SET pct=51 WHERE activity_code='A1010' AND pct IS NOT NULL")
    p = proposal(ask(eng, GOAL))
    assert p["status"] == "blocked" and not p["rounds"] and "draft" not in p
    assert not recovery_review.requested("不要自主拟案")
    assert not recovery_review.requested("深度研判 A1010，剩余工期缩短20%")
