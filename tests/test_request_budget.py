"""仅用假网络和临时库核对发送上限、并发、分段和重答。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import pytest

from conftest import login
from test_ai_reliability import Resp, GOOD, _call, fake  # noqa: F401
from test_deepseek import providers, switch  # noqa: F401
from test_daily_chain import case, ok  # noqa: F401
from test_joint_review import site  # noqa: F401
from test_patrol_inquiry import seed, active, RUN
from app import db
from app.ai import client, pool, request_budget as budget

URL = "/api/agent-patrol/budget"


def limit(**values):
    return login("admin").put("/api/project", json=dict(name="预算测试", **values))


def usage():
    return ok(login("admin").get(URL))


def test_strict_budget_and_mock_is_free(site):
    eng, c, *_ = site
    assert eng.get(URL).status_code == 403
    for fields in (dict(ai_daily_requests=-2), dict(patrol_daily_requests=-1),
                   dict(patrol_daily_requests=True), dict(ai_daily_requests=5.1)):
        assert limit(**fields).status_code == 422
    assert usage()["limit"] == -1 and usage()["patrol_limit"] == 5
    ok(limit(ai_daily_requests=0, patrol_daily_requests=0))
    seed(site)
    ok(eng.post(RUN))
    assert active(eng)["source"] == "离线模拟" and usage()["used"] == 0
    assert usage()["remaining"] == usage()["patrol_remaining"] == 0


def test_concurrent_project_and_sub_limit(env):
    pid = env["project_id"]
    ok(limit(ai_daily_requests=7, patrol_daily_requests=3, patrol_ai=True))
    def submit(kind):
        try:
            budget.reserve(pid, kind)
            return True
        except budget.LimitReached:
            return False
    with ThreadPoolExecutor(max_workers=8) as workers:
        assert sum(workers.map(submit, ["qa.discover", "qa.reassess"]*8)) == 3
        assert sum(workers.map(submit, ["qa.answer"]*16)) == 4
    assert usage()["used"] == 7 and usage()["patrol_used"] == 3
    with closing(db.connect()) as c:
        other = db.insert(c, "projects", dict(name="另项目",code="Q22",created_at=db.now_iso()))
        budget.reserve(other, "qa.answer")
        assert budget.status(c, other)["used"] == 1
        c.execute("UPDATE ai_request_usage SET day='2000-01-01' WHERE project_id=?", (pid,))
        assert budget.status(c, pid)["used"] == 0


def test_network_retry_and_repair_cannot_cross_limit(env, fake):
    pid = env["project_id"]
    ok(limit(ai_daily_requests=2))
    fake["script"] = [Resp(502), Resp(200, "坏格式"), Resp(200, GOOD)]
    with pytest.raises(client.AIError, match="上限"):
        _call(project_id=pid)
    assert len(fake["posts"]) == usage()["used"] == 2
    with pytest.raises(client.AIError, match="上限"):
        _call(project_id=pid)
    assert len(fake["posts"]) == 2
    ok(limit(ai_daily_requests=3))
    assert _call(project_id=pid).data
    assert usage()["remaining"] == 0


def test_paid_patrol_step_never_repeats(env, fake):
    pid = env["project_id"]
    ok(limit(patrol_ai=True, patrol_daily_requests=2))
    for resp in (Resp(200, "坏格式"), Resp(503)):
        fake["script"] = [resp]
        with pytest.raises(client.AIError):
            client.call_json("qa.reassess", system="复评", user="模拟", mock=lambda: {},
                             project_id=pid, prompt_version="test")
    assert usage()["patrol_used"] == len(fake["posts"]) == 2
    with pytest.raises(client.AIError, match="上限"):
        client.call_json("quality.inquiry", system="核查", user="模拟", mock=lambda: {},
                         project_id=pid, prompt_version="test")
    assert len(fake["posts"]) == 2


def test_preflight_does_not_start_unaffordable_round(site, monkeypatch):
    eng = site[0]
    seed(site)
    ok(limit(patrol_daily_requests=4))
    monkeypatch.setattr(pool, "current_provider", lambda: "deepseek")
    monkeypatch.setattr(client.httpx, "Client", lambda *a, **kw: pytest.fail("不得访问网络"))
    ok(eng.post(RUN))
    assert active(eng)["status"] == "budget"
    assert usage()["used"] == 0


def test_asr_chunks_and_admin_calls_use_same_cap(providers, env, monkeypatch):
    admin, _, calls, responses = providers
    switch(admin)
    ok(limit(ai_daily_requests=1))
    monkeypatch.setattr(client, "wav_chunks", lambda path: [b"first",b"second"])
    with pytest.raises(client.AIError, match="上限"):
        client.transcribe("unused", "voice.wav", project_id=env["project_id"], user_id=None)
    assert len(calls) == 1 and usage()["used"] == 1
    probe = admin.post("/api/admin/ai/lane-test", json={"lane":"core"}).json()
    assert not probe["ok"] and "上限" in probe["error"] and len(calls) == 1


def test_paid_path_five_then_wait_and_reassess_on_next_day(site, request, env):
    """走实际分发程序，网络层只返回脚本内容，断言请求次数和跨日恢复。"""
    from test_inquiry_tasks import task, vote
    eng, c, *_ = site
    seed(site)
    fake_http = request.getfixturevalue("fake")
    ok(limit(ai_daily_requests=8, patrol_daily_requests=5))
    pick = dict(target="C1", refs=[], tools=["progress"], question="进度凭证齐备吗？")
    review = dict(stance="check", basis=["progress"], question="是否需要补充现场记录？")
    merge = dict(decision="verify", priority="progress", question="先核实进度依据吗？")
    alt = dict(strategy="section", proposal="能否改用分段组织？", verify="交接条件是否具备？")
    fake_http["script"] = [Resp(200, db.dumps(v)) for v in (pick, review, review, review, merge, alt)]
    ok(eng.post(RUN))
    assert usage()["patrol_used"] == len(fake_http["posts"]) == 5
    assert task(eng)["state"] == "waiting"
    ok(vote(eng, task(eng), "progress", "ineffective", "crew"))
    ok(eng.post(RUN))
    assert task(eng)["state"] == "review" and len(fake_http["posts"]) == 5
    c.execute("UPDATE ai_request_usage SET day='2000-01-01' WHERE project_id=?", (env["project_id"],))
    ok(eng.post(RUN))
    ok(eng.post(RUN))
    assert task(eng)["state"] == "suggest" and usage()["used"] == usage()["patrol_used"] == 1
    assert len(fake_http["posts"]) == 6


def test_admin_metadata_stops_before_http_when_disabled(env, fake, monkeypatch):
    ok(limit(ai_daily_requests=0))
    monkeypatch.setattr(client.httpx, "get", lambda *a, **kw: pytest.fail("不允许访问模型目录"))
    response = ok(login("admin").get("/api/admin/ai/models"))
    assert "上限" in response["error"] and usage()["used"] == 0
