"""请求发送前占额。使用临时库和本地替身，无外部模型。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event

import httpx
import pytest

from conftest import login
from test_ai_reliability import Resp, GOOD, _call, _last_run, fake  # noqa: F401
from test_deepseek import providers, switch  # noqa: F401
from app import db
from app.ai import client, pool, request_budget


@pytest.mark.parametrize("quota", ["daily_calls", "user_daily_calls"])
def test_second_in_flight_call_cannot_spend_last_unit(env, fake, monkeypatch, quota):
    pid, uid = env["project_id"], env["users"]["tech1"]
    with closing(db.connect()) as c:
        if quota == "daily_calls":
            c.execute("UPDATE ai_keys SET daily_calls=1")
        else:
            pool.set_config(c, {quota: 1})
        started, release = Event(), Event()
        post = client.httpx.Client.post

        def hold(*args, **kwargs):
            if not started.is_set():
                started.set()
                assert release.wait(8)
            return post(*args, **kwargs)

        monkeypatch.setattr(client.httpx.Client, "post", hold)
        with ThreadPoolExecutor(max_workers=1) as workers:
            first = workers.submit(_call, project_id=pid, user_id=uid)
            try:
                assert started.wait(8)
                with pytest.raises(client.AIError, match="额度|上限"):
                    _call(project_id=pid, user_id=uid)
            finally:
                release.set()
                assert first.result().data
        assert request_budget.status(c, pid)["used"] == len(fake["posts"]) == 1
        assert next(iter(pool.usage_map(c).values()))["today"] == dict(calls=1, tokens=10, fails=0)


def test_test_button_cannot_bypass_key_cap_or_disabled_key(providers):
    admin, kid, calls, _ = providers
    path = f"/api/admin/ai/keys/{kid}"
    assert admin.put(path, json={"daily_calls": 1}).is_success
    assert admin.post(path + "/test").json()["ok"]
    assert not admin.post(path + "/test").json()["ok"]
    assert admin.put(path, json={"daily_calls": 2, "enabled": False}).is_success
    assert not admin.post(path + "/test").json()["ok"]
    assert len(calls) == 1
    assert admin.get("/api/agent-patrol/budget").json()["used"] == 1


def test_repair_block_keeps_known_usage(env, fake):
    assert login("admin").put("/api/project", json={"name": "测试", "ai_daily_requests": 1}).is_success
    fake["script"] = [Resp(200, "无可用结构"), Resp(200, GOOD)]
    with pytest.raises(client.AIError, match="上限"):
        _call(project_id=env["project_id"])
    run = _last_run()
    assert run["ok"] == 0 and run["meta"]["http_calls"] == len(fake["posts"]) == 1
    assert pool.tokens_of(run["usage"]) == 10


def test_failed_probe_accounts_transport_before_response(providers, monkeypatch):
    admin, kid, _, _ = providers

    def timed_out(*args, **kwargs):
        raise httpx.ReadTimeout("local timeout")

    monkeypatch.setattr(httpx, "post", timed_out)
    assert not admin.post(f"/api/admin/ai/keys/{kid}/test").json()["ok"]
    assert admin.get("/api/admin/ai").json()["totals"]["today"] == dict(calls=1, fails=1, tokens=0)


def test_directory_get_obeys_key_quota_and_pause(providers, monkeypatch):
    admin, _, _, _ = providers
    kid = admin.get("/api/admin/ai").json()["keys"][0]["id"]
    assert admin.put(f"/api/admin/ai/keys/{kid}", json={"daily_calls": 1}).is_success
    log = []

    def directory(url, **kwargs):
        log.append("models")
        return httpx.Response(200, json={"data": [{"id": "test"}]}, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", directory)
    assert admin.get("/api/admin/ai/models").json()["models"]
    assert not admin.get("/api/admin/ai/models").json()["models"]
    assert log == ["models"]
    assert admin.get("/api/agent-patrol/budget").json()["used"] == 1


def test_run_list_is_project_scoped_and_redacts_old_and_new_metadata(env):
    with closing(db.connect()) as c:
        for pid in (env["project_id"], 999):
            db.insert(c, "ai_runs", dict(project_id=pid, provider="jiaorong", model="synthetic", kind="qa.answer",
                      prompt_version="audit", input_meta_json=db.dumps(dict(file="PRIVATE-file", http_calls=2,
                      note_ids=[4242], degraded="PRIVATE-fallback", period=["2026-01-01", "2026-01-07"])),
                      created_at=db.now_iso(), output_text="PRIVATE-output", error="PRIVATE-reason", ok=0))
    response = login("admin").get("/api/ai/runs")
    assert response.is_success and len(response.json()) == 1
    assert "PRIVATE-" not in response.text and "4242" not in response.text
    run = response.json()[0]
    assert run["requests"] == 2 and run["degraded"] and run["business_period"] == "2026-01-01 至 2026-01-07"
    assert login("pm").get("/api/ai/runs").status_code == 403
    assert login("tech1").get("/api/admin/audit").status_code == 403


def test_validation_never_echoes_pasted_value(env):
    admin = login("admin")
    for sample in ["x"*201, "private", "private value invalid"]:
        response = admin.post("/api/admin/ai/keys", json={"key": sample})
        assert response.status_code in (400, 422)
        assert sample not in response.text


def test_known_asr_usage_and_transport_retry_share_one_user_task(env, providers, monkeypatch):
    admin, _, calls, responses = providers
    switch(admin)
    uid = env["users"]["tech1"]
    with closing(db.connect()) as c:
        pool.set_config(c, {"user_daily_calls": 1})
        monkeypatch.setattr(client, "wav_chunks", lambda _: [b'first', b'second'])
        monkeypatch.setattr(client, "_sleep", lambda *_: None)
        responses.extend([httpx.Response(503),
                          httpx.Response(200, json={"text": "语音一", "usage": {"total_tokens": 7}}),
                          httpx.Response(200, json={"text": "语音二", "usage": {"total_tokens": 5}})])
        result = client.transcribe("local", "private-recording.wav", project_id=env["project_id"], user_id=uid)
        assert result.data == "语音一\n语音二"
        assert len(calls) == 3 and request_budget.status(c, env["project_id"])["used"] == 3
        assert pool.user_calls_today(c, uid) == 1
        assert admin.get("/api/admin/ai").json()["totals"]["today"] == dict(calls=3, fails=1, tokens=12)
        assert pool.tokens_of(_last_run()["usage"]) == 12
        with pytest.raises(client.AIError, match="个人上限"):
            client.transcribe("local", "unused.wav", project_id=env["project_id"], user_id=uid)
        assert len(calls) == 3 and request_budget.status(c, env["project_id"])["used"] == 3
