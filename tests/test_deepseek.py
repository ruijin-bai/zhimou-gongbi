"""供应商切换及 DeepSeek 协议回归，只使用临时库、合成媒体和本地 HTTP 替身。"""
import io
import wave
from contextlib import closing

import httpx
import pytest

from conftest import jpeg, login
from app import db
from app.ai import client, pool
from app.config import settings
from app.routers import aiadmin


@pytest.fixture()
def providers(env, monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "jiaorong")
    monkeypatch.setattr(settings, "ai_api_key", "")
    pool._cool.clear()
    admin = login("admin")
    calls = []
    responses = []

    def send(url, **kwargs):
        calls.append((url, kwargs))
        if responses:
            return responses.pop(0)
        if url.endswith("/asr"):
            return httpx.Response(200, json={"text": "完成两根桩"})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok":true}'}}]})

    class ModelClient:
        def __init__(self, **kwargs):
            assert not kwargs.get("follow_redirects")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        post = staticmethod(send)

    monkeypatch.setattr(httpx, "Client", ModelClient)
    monkeypatch.setattr(httpx, "post", send)

    def add(provider, key):
        res = admin.post("/api/admin/ai/keys", json={"provider": provider, "key": key})
        assert res.status_code == 200
        return res.json()["id"]

    add("jiaorong", "fake-group-one")
    key_id = add("deepseek", "fake-official-two")
    yield admin, key_id, calls, responses
    pool._cool.clear()
    pool._cfg_cache["val"] = None


def switch(admin, provider="deepseek"):
    result = admin.put("/api/admin/ai/provider", json={"provider": provider})
    assert result.status_code == 200, result.text


def test_select_and_route(providers, tmp_path):
    admin, key_id, calls, _ = providers
    assert login("pm").put("/api/admin/ai/provider", json={"provider": "deepseek"}).status_code == 403
    old = admin.get("/api/admin/ai").json()
    assert old["provider"] == "jiaorong"
    assert admin.post(f"/api/admin/ai/keys/{key_id}/test").json()["ok"]
    assert pool.current_provider() == "jiaorong"
    switch(admin)
    response = admin.get("/api/admin/ai")
    assert "fake-official" not in response.text
    assert response.json()["base_url"] == "https://api.deepseek.com"
    config = response.json()["config"]
    for lane in ("vision", "core", "agent", "admin"):
        assert config[f"model_{lane}"] == "deepseek-flash"
    assert config["model_asr"] == "deepseek-asr"
    assert admin.get("/api/me").json()["ai"]["provider"] == "deepseek"
    assert admin.put("/api/admin/ai/config", json={**config, "model_vision": "deepseek-v4-pro"}).status_code == 400
    assert admin.put("/api/admin/ai/config", json={**config, "provider": "jiaorong"}).status_code == 409
    image = tmp_path / "input.jpg"
    image.write_bytes(jpeg())
    args = dict(system="请返回 JSON", user="测试", mock=lambda: {}, prompt_version="test")
    for kind, images in [("log.draft", []), ("qa.answer", []), ("safety.scan", [str(image)])]:
        result = client.call_json(kind, images=images, **args)
        assert result.provider == "deepseek" and result.data["ok"]
    assert [kw["json"]["model"] for _, kw in calls] == ["deepseek-flash"] * 4
    for url, kw in calls:
        assert url == "https://api.deepseek.com/chat/completions"
        assert kw["headers"]["Authorization"] == "Bearer fake-official-two"
        assert kw["json"]["thinking"] == {"type": "disabled"}
    assert calls[-1][1]["json"]["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    config.update(model_core="deepseek-v4-pro", model_agent="deepseek-v4-pro", model_asr="")
    assert admin.put("/api/admin/ai/config", json=config).status_code == 200
    assert not client.provider_status()["asr"]
    switch(admin, "jiaorong")
    assert admin.get("/api/admin/ai").json()["config"] == old["config"]
    assert pool.acquire("core").secret == "fake-group-one"
    switch(admin)
    assert pool.model_for("core") == pool.model_for("agent") == "deepseek-v4-pro"
    client.call_json("qa.answer", **args)
    assert calls[-1][1]["json"]["model"] == "deepseek-v4-pro"


def test_key_rejection_never_falls_back_to_group(providers):
    admin, key_id, calls, responses = providers
    responses.append(httpx.Response(200, json={"success": False, "message": "invalid apikey"}))
    assert not admin.post(f"/api/admin/ai/keys/{key_id}/test").json()["ok"]
    switch(admin)
    responses.append(httpx.Response(401, json={"error": "invalid key"}))
    with pytest.raises(client.AIError):
        client._post("deepseek-flash", [], 10, 0)
    assert len(calls) == 2 and all(url.startswith("https://api.deepseek.com/") for url, _ in calls)
    assert not client.provider_status()["ready"]
    assert pool.acquire("core") is None


def test_vision_probe_and_interrupted_retry(providers, monkeypatch):
    admin, _, calls, responses = providers
    switch(admin)
    assert admin.post("/api/admin/ai/lane-test", json={"lane": "vision"}).json()["ok"]
    image = calls[0][1]["json"]["messages"][0]["content"][1]
    assert image["image_url"]["url"].startswith("data:image/jpeg;base64,")
    responses.append(httpx.Response(503))
    monkeypatch.setattr(client, "_sleep", lambda _: switch(admin, "jiaorong"))
    with pytest.raises(client.AIError, match="供应商已切换"):
        client._post("deepseek-flash", [], 10, 0)
    assert len(calls) == 2 and all(url.startswith("https://api.deepseek.com/") for url, _ in calls)


def test_unreadable_recording_is_not_sent(providers, tmp_path):
    admin, _, calls, _ = providers
    switch(admin)
    path = tmp_path / "broken.webm"
    path.write_bytes(b"bad recording")
    with pytest.raises(client.AIError, match="录音无法解码"):
        client.transcribe(str(path), path.name, project_id=None, user_id=None)
    assert not calls


def test_deepseek_asr_splits_and_validates(providers, tmp_path):
    admin, _, calls, responses = providers
    switch(admin)
    path = tmp_path / "audio.wav"
    with wave.open(str(path), "wb") as stream:
        stream.setparams((2, 2, 8000, 0, "NONE", ""))
        stream.writeframes(bytes(121 * 8000 * 4))
    result = client.transcribe(str(path), path.name, project_id=None, user_id=None)
    assert result.data.splitlines() == ["完成两根桩", "完成两根桩"]
    assert len(calls) == 2
    total = 0
    for url, kwargs in calls:
        assert url == "https://api.deepseek.com/v1/tools/asr" and not kwargs["data"]
        name, audio, mime = kwargs["files"]["file"]
        assert name == "speech.wav" and mime == "audio/wav" and len(audio) < 8 * 1024**2
        with wave.open(io.BytesIO(audio)) as wav:
            assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, 16000)
            assert wav.getnframes() <= 120 * 16000
            total += wav.getnframes()
    assert total == 121 * 16000
    responses.extend([httpx.Response(200, json={"text": "第一段"}), httpx.Response(200, json={"text": ""})])
    with pytest.raises(client.AIError):
        client.transcribe(str(path), path.name, project_id=None, user_id=None)
    with closing(db.connect()) as conn:
        last = db.one(conn, "SELECT * FROM ai_runs ORDER BY id DESC LIMIT 1")
        assert not last["ok"] and not last["output_text"] and last["provider"] == "deepseek"


@pytest.mark.parametrize("mode", ["disabled", "mock"])
def test_no_external_calls_in_offline_modes(providers, monkeypatch, mode):
    admin, kid, calls, _ = providers
    switch(admin)
    monkeypatch.setattr(settings, "ai_provider", mode)
    assert pool.current_provider() == mode
    assert admin.put("/api/admin/ai/provider", json={"provider": "deepseek"}).status_code == 400
    assert admin.post(f"/api/admin/ai/keys/{kid}/test").status_code == 400
    assert not admin.get("/api/admin/ai/models").json()["models"]
    assert not calls


def test_old_keys_and_new_environment_seed(env, monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "deepseek")
    monkeypatch.setenv("ZB_DEEPSEEK_API_KEY", "fake-official")
    monkeypatch.setenv("ZB_AI_API_KEY", "fake-group")
    with closing(db.connect()) as conn:
        pool.add_key(conn, "fake-existing")
        conn.execute("ALTER TABLE ai_keys DROP COLUMN provider")
        aiadmin.migrate(conn)
        aiadmin.migrate(conn)
        assert [row["provider"] for row in db.all_(conn, "SELECT provider FROM ai_keys ORDER BY id")] == [
            "jiaorong", "jiaorong", "deepseek"]
    assert pool.acquire("core").secret == "fake-official"
    monkeypatch.setattr(settings, "ai_api_key", "fake-group")
    monkeypatch.setattr(settings, "ai_provider", "jiaorong")
    with closing(db.connect()) as conn:
        for row in db.all_(conn, "SELECT id FROM ai_keys WHERE provider='jiaorong'"):
            pool.delete_key(conn, row["id"])
    assert pool.acquire("core") is None
    assert not client.provider_status()["ready"]
    assert pool.cooldown_wait("core") is None
