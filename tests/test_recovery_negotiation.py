"""多轮会审的模型取舍、硬限制、历史边界和降级路径。"""
import pytest

from conftest import login
from test_daily_chain import case  # noqa: F401
from test_joint_review import site, ask, current  # noqa: F401
from test_recovery_review import GOAL, proposal, inject

from app.ai import recovery_review as ai
from app.ai.client import AIError
from app.db import all_, one

MULTI = GOAL + "比较两套备选方案。"


def talk(result):
    return proposal(result)["negotiation"]


def test_auto_disagreement_triggers_new_drafts(site, monkeypatch):
    eng, c, *_ = site
    records = []

    def choose(kind, data, payload):
        if kind == "qa.reconcile":
            assert not payload["明确要求比较备选"]
            data.update(decision="redraft", reason="原方案资源依据不充分，需比较较低投入")
        if kind.endswith(".challenge"):
            prior = payload.get("本专业上轮意见及起草人答复", {})
            if "备选" in prior:
                assert "上轮意见" in prior and "主持人要求" in prior and "原答复" in prior
                assert "三方复审" not in payload
                records.append((prior["备选"], kind))
                if prior["备选"] == "A" and kind == "quality.challenge":
                    data.update(stance="oppose", issue="交接验收条件不清")
        if kind == "qa.compare":
            assert payload["可优先核查编号"] == ["B"]
            assert payload["两案"]["A"]["限制原因"] == ["质量反对"]
            data["pick"] = "B"

    inject(monkeypatch, choose)
    r = ask(eng, GOAL)
    t = talk(r)
    assert t["pick"] == "B" and "优先核查 B" in r["review"]["decision"]
    assert len(set(records)) == 6 and len(records) == 6
    assert t["options"]["A"]["trial"]["project"]["base"] == t["options"]["B"]["trial"]["project"]["base"]
    assert not r["degraded"] and current(eng, r)["investigation"]["proposal"] == proposal(r)
    assert not one(c, "SELECT 1 FROM audit WHERE action LIKE 'cmd.%'")


def test_resume_history_and_follow_no_rerun(site):
    eng, c, *_ = site
    initial = ask(eng, GOAL)
    assert talk(initial)["moderator"]["data"]["decision"] == "keep"
    hid = initial["history_id"]
    count = one(c, "SELECT MAX(id) n FROM ai_runs")["n"]
    continued = ask(eng, "继续协商", previous_id=hid)
    assert continued["continued"] and continued["review"]["investigation"]["source_history_id"] == hid
    assert proposal(continued)["rounds"] == proposal(initial)["rounds"]
    assert talk(continued)["pick"] == "A" and proposal(continued)["status"] == "verify"
    assert not current(eng, initial)["investigation"]["proposal"]["negotiation"]["options"]
    follow = ask(eng, "两套备选方案如何取舍？", previous_id=continued["history_id"])
    assert all(x in follow["answer"] for x in ("A 案", "B 案", "资源", "相对前稿", "离线模拟"))
    for question in ("比较两个赶工方案", "A 和 B 怎么选？", "B 案为什么优先？"):
        detail = ask(eng, question, previous_id=follow["history_id"])
        assert detail["continued"] and "综合比选" in detail["answer"]
    sources = ask(eng, "哪些是预设规则？", previous_id=follow["history_id"])
    assert "分工" in sources["answer"] and "重拟来源" in sources["answer"]
    kinds = [r["kind"] for r in all_(c, "SELECT kind FROM ai_runs WHERE id>?", (count,))]
    assert len(kinds) == 9 and kinds.count("quality.challenge") == 2
    assert not {"qa.revise", "progress.propose", "qa.review_plan"}.intersection(kinds)
    for who, prior in ((login("pm"), hid), (eng, continued["history_id"]), (eng, None)):
        assert who.post("/api/ask", json={"question": "继续协商", "previous_id": prior}).status_code == 400
    c.execute("UPDATE activities SET remain_dur_d=remain_dur_d+1 WHERE code='A3020'")
    assert eng.post("/api/ask", json={"question": "继续协商", "previous_id": hid}).status_code == 400
    stale = ask(eng, "哪套更好？", previous_id=continued["history_id"])
    assert "依据已变化" in stale["answer"] and "优先核查" not in stale["answer"]


@pytest.mark.parametrize("mode", ["identical", "prior", "missing", "stalled", "invalid", "false_pledge", "pick_blocked"])
def test_cannot_force_a_result(site, monkeypatch, mode):
    seen = []
    def alter(kind, data, payload):
        seen.append(kind)
        if kind == "qa.reconcile" and mode == "false_pledge":
            data["withheld"] = [payload["当前稿复算"]["measures"][0]["activity_code"]]
        if kind == "progress.alternatives":
            if mode == "identical":
                data["A"] = [dict(data["B"][0], action="仅改变说法")]
            if mode == "prior":
                data["A"][0]["cut"] = payload["已有稿复算"][0]["measures"][0]["cut"]
        if kind == "safety.challenge" and payload.get("本专业上轮意见及起草人答复", {}).get("备选") == "A":
            if mode == "missing":
                raise AIError("timeout")
            if mode == "pick_blocked":
                data["stance"] = "revise"
        if kind == "qa.compare":
            if mode == "stalled":
                raise AIError("timeout")
            if mode == "invalid":
                data["pick"] = "C"
            if mode == "pick_blocked":
                data["pick"] = "A"

    inject(monkeypatch, alter)
    r = ask(site[0], MULTI)
    assert proposal(r)["status"] == "incomplete" and r["degraded"] and not talk(r)["pick"]
    assert "未给出优先方案" in r["review"]["decision"]
    if mode in ("missing", "identical", "prior", "false_pledge"):
        assert "qa.compare" not in seen


def test_draft_promises_block_both_even_if_reviews_verify(site, monkeypatch):
    def alter(kind, data, payload):
        if kind == "qa.revise":
            data["responses"]["quality"] = "采纳，路基填筑未核实前不纳入措施。"
        if kind == "qa.reconcile":
            data.update(decision="redraft", withheld=["A3020"])
        if kind == "qa.compare":
            assert not payload["可优先核查编号"]
            data["pick"] = "hold"

    inject(monkeypatch, alter)
    r = ask(site[0], GOAL)
    assert talk(r)["pledges"] == {"A3020": ["quality"]}
    assert all("暂不纳入" in opt["blocks"][0] for opt in talk(r)["options"].values())
    assert talk(r)["pick"] == "hold" and not r["degraded"] and proposal(r)["status"] == "disputed"


@pytest.mark.parametrize("choice", ["pause", "empty"])
def test_reasonable_stop_without_hallucinated_options(site, monkeypatch, choice):
    def alter(kind, data, payload):
        if kind == "qa.reconcile" and choice == "pause":
            data.update(decision="pause")
        if kind == "progress.alternatives":
            data.update(A=[], B=[])
        assert kind != "qa.compare"
    inject(monkeypatch, alter)
    r = ask(site[0], MULTI)
    assert proposal(r)["status"] == "disputed" and not talk(r)["options"]
    assert not talk(r)["pick"] and not r["degraded"]


def test_scope_timing_and_no_cross_role(site, monkeypatch):
    eng, c, *_ = site
    pm = ask(login("pm"), MULTI)
    assert talk(pm)["options"] and all(x not in pm["answer"] for x in ("日报", "隐蔽验收台账"))
    assert login("tech1").get("/api/agent-reviews/" + str(pm["history_id"])).status_code in (400, 403)
    def alter(kind, data, payload):
        if kind == "progress.alternatives":
            c.execute("UPDATE relations SET lag_d=lag_d+1")
        assert kind != "qa.compare"
    inject(monkeypatch, alter)
    r = ask(eng, MULTI)
    assert r["degraded"] and r["review"]["investigation"]["stale"] and "A 案" not in r["answer"]


def test_evidence_questions_are_not_authorizations():
    user = {"role": "eng_sup"}
    for phrase in ("班组是否已落实", "未载明新增挖掘机、运输车辆及土方班组已落实"):
        assert ai._text(user, phrase, set()) == phrase
    for phrase in ("是否已落实，设备已到位", "未载明跳过验收的班组已落实", "无需质量复核", "检查班组已到位"):
        with pytest.raises(ValueError):
            ai._text(user, phrase, set())
