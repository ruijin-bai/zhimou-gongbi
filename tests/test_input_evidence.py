"""隔离合成记录，按模型输出和原始输入交叉核对，不评估实际语音或照片识别率。"""
import pytest

from conftest import jpeg, login, sample_xer
from app import db
from app.ai import log_agent
from app.services import logs


def setup_log(photo=False):
    assert login("admin").post("/api/p6/import", files={"file": ("test.xer", sample_xer())}).status_code == 200
    tech = login("tech1")
    day = tech.post("/api/logs", json={}).json()
    if photo:
        assert tech.post("/api/media", data={"log_id": day["id"]}, files={"files": ("plain.jpg", jpeg(), "image/jpeg")}).is_success
    return tech, day


def draft(tech, log, text=""):
    response = tech.post(f"/api/logs/{log['id']}/draft", json={"voice_text": text})
    assert response.status_code == 200, response.text
    return response.json()


def test_unrelated_photo_cannot_support_a_weekly_quantity(env, monkeypatch):
    tech, day = setup_log(photo=True)
    real = draft(tech, day)
    assert not real["content"]["progress"]
    assert any("数量" in x["question"] for x in real["qa"])
    bad = {"summary": "今天完成50方，累计90%", "progress": [
        {"activity_code": "A1010", "qty": 50, "pct": 90, "unit": "方", "sources": ["P1", "V"]}],
        "works": [{"desc": "完成50立方米", "sources": ["P1"]}], "materials": [{"name": "土方", "qty": 50, "unit": "方"}]}
    monkeypatch.setattr(log_agent, "mock_draft", lambda _: bad)
    d = draft(tech, day)
    assert not d["content"]["progress"]
    assert "50" not in logs.summarize(d["content"])
    assert not any(m["qty"] is not None for m in d["content"]["materials"])
    assert [m["id"] for m in d["photos"]] == [m["id"] for m in real["photos"]]
    monkeypatch.setattr(log_agent, "mock_week", lambda _: dict(bad, progress=[dict(bad["progress"][0], sources=["D1", "V"])]))
    w = draft(tech, tech.post("/api/logs", json={"period": "week"}).json(), "钢筋工50人")
    assert not w["content"]["progress"] and not w["week_review"]["rows"]
    assert "50方" not in logs.summarize(w["content"]) and "50立方米" not in logs.summarize(w["content"])


def test_speech_and_units(env):
    tech, day = setup_log()
    for text, amount, unit in (
        ("3#墩桩基施工，完成十五根", 15, "根"),
        ("3#墩桩基施工，完成五十根", 50, "根"),
        ("A1010 completed fifteen m³", 15, "m³"),
        ("A1010 completed fifty m²", 50, "m²"),
        ("A1010 完成 15.5 m2", 15.5, "m2"),
        ("工点 A1010 完成 15方", 15, "方"),
        ("A1010 completed 15 cubic metres", 15, "m³"),
        ("A1010 完成 0 立方米", 0, "立方米"),
    ):
        d = draft(tech, day, text)
        assert [(p["qty"], p["unit"], p["pct"]) for p in d["content"]["progress"]] == [(amount, unit, None)], text
    for text in ("A1010 完成 fifteen or fifty m³", "A1010 完成十五还是五十方", "A1010 完成15方…噪声",
                 "A1010 15m2和50m3", "A1010 15米还是15方", "A1010 [inaudible]", "A1010 计划完成50米",
                 "A1010 未完成50根", "A1010 15", "A1010 明天完成15米", "A1010 完成15mm",
                 "A1010 十五、五十米", "A1010 fifteen... fifty piles", "A1010 完成一百五十方", "A1010 设备故障停工，缺15方",
                 "A1010 完成15或50方", "A1010 需要15方", "A1010 完成15 还是 50方", "A1010 还差50米"):
        d = draft(tech, day, text)
        assert not d["content"]["progress"], text


def test_range_and_negative_amounts_are_not_positive_quantities(env):
    tech, day = setup_log()
    for text in (
        "3#墩桩基施工，今天完成十五到五十根。", "3#墩桩基施工，今天完成负十五根。",
        "A1010 finished fifteen to fifty piles.", "A1010 finished 15–50 piles.",
        "A1010 finished fifteen through fifty piles.", "A1010 finished between 15 and 50 piles.",
        "A1010 finished minus fifteen piles.", "A1010 finished negative 15 piles.",
        "A1010 完成15 至 50根", "A1010 完成十五～五十根", "A1010 完成15到五十根",
        "A1010 完成－ 15根", "A1010 完成-十五根", "A1010 完成− 15根", "A1010 完成15 — 50根",
    ):
        d = draft(tech, day, text)
        assert not d["content"]["progress"] and any("数量" in q["question"] for q in d["qa"]), text
    for text, n in (("A1010 K0+000—K0+150 完成十五根", 15), ("A1010 K0+000 至 1+200，完成50根", 50),
                    ("A1010 finished twenty-five piles.", 25)):
        assert [p["qty"] for p in draft(tech, day, text)["content"]["progress"]] == [n], text


def test_ambiguous_names_need_a_distinct_code(env):
    tech, day = setup_log()
    conn = db.connect()
    conn.execute("UPDATE activities SET name='3#墩桩基施工' WHERE code='A1020'")
    conn.close()
    d = draft(tech, day, "3#墩桩基施工完成15根")
    assert not d["content"]["progress"] and not d["content"]["works"][0]["activity_code"]
    assert any("作业" in x["question"] for x in d["qa"])
    d = draft(tech, day, "A1020 3#墩桩基施工完成15根")
    assert [(p["activity_code"], p["qty"]) for p in d["content"]["progress"]] == [("A1020", 15)]


def test_false_v_tag_does_not_override_spoken_unit_code_qty_or_pct(env, monkeypatch):
    tech, day = setup_log(photo=True)
    bad = {"summary": "正常", "progress": [{"activity_code": "A1010", "qty": 50, "unit": "m³", "pct": 88, "sources": ["V"]}]}
    monkeypatch.setattr(log_agent, "mock_draft", lambda _: bad)
    for text in ("A1010 15立方米，88人", "A1010 50平方米", "A1020 50立方米", "A1010、A1020 完成50方",
                 "A1010数量听不清，50方", "A1010 50人", "A1010 150方"):
        d = draft(tech, day, text)
        assert not d["content"]["progress"], text
    d = draft(tech, day, "A1010 完成50立方米")
    assert d["content"]["progress"][0]["pct"] is None
    assert d["content"]["progress"][0]["qty"] == 50
    wk = tech.post("/api/logs", json={"period": "week"}).json()
    monkeypatch.setattr(log_agent, "mock_week", lambda _: dict(bad, progress=[dict(bad["progress"][0], qty=500, sources=["D1", "V"])]))
    w = draft(tech, wk, "A1010 工人500人")
    assert all(x["qty"] != 500 for x in w["content"]["progress"])
    assert w["week_review"]["rows"][0]["daily_sum"] == 50


def test_failed_redraft_preserves_old_voice_and_weather(env, monkeypatch):
    tech, day = setup_log()
    draft(tech, day, "A1010 完成15根")
    conn = db.connect()
    current = logs.get_log(conn, day["id"])
    user = db.one(conn, "SELECT * FROM users WHERE username='tech1'")
    def fail(*args, **kwargs):
        raise RuntimeError("offline")
    monkeypatch.setattr(logs, "call_json", fail)
    with pytest.raises(RuntimeError, match="offline"):
        logs.draft(conn, logs.get_log(conn, day["id"]), user, "A1010 完成50根", "雨天")
    after = logs.get_log(conn, day["id"])
    conn.close()
    assert (after["voice_text"], after["weather"], after["version"]) == (current["voice_text"], current["weather"], current["version"])


def test_same_second_photo_and_reorganize_preserve_input_links(env):
    tech, day = setup_log()
    conn = db.connect()
    user = db.one(conn, "SELECT * FROM users WHERE username='tech1'")
    ids, mids = [], []
    for i in [100, 125]:
        m = tech.post("/api/media", files={"files": ("plain.jpg", jpeg((i, 80, 90)), "image/jpeg")}).json()[0]
        mids.append(m["id"])
        ids.append(logs.add_note(conn, user, "", [m["id"]], 8, "photo")["id"])
        conn.execute("UPDATE notes SET created_at='2026-01-01T01:01:01' WHERE id=?", (ids[-1],))
        lg = logs.organize_day(conn, user, day["log_date"])
        assert [p["id"] for p in logs.photos_of(conn, day["id"])] == mids
    d = draft(tech, day, "A1010 完成15根")
    run = db.one(conn, "SELECT * FROM ai_runs WHERE id=?", (logs.get_log(conn, d["id"])["ai_run_id"],))
    meta = db.loads(run["input_meta_json"], {})
    assert meta["note_ids"] == ids and meta["media_ids"] == mids
    conn.close()


def test_stale_question_carry_redraft_and_reorganize_do_not_overwrite_new_log(env):
    tech, day = setup_log(photo=True)
    url = f"/api/logs/{day['id']}"
    original = draft(tech, day)
    old = original["version"]
    current = tech.put(url, json={"version": old, "content": dict(original["content"], summary="手工修订")}).json()
    mid = tech.post("/api/media", files={"files": ("new.jpg", jpeg((44, 55, 66)), "image/jpeg")}).json()[0]["id"]
    assert tech.post("/api/notes", json={"source": "photo", "media_ids": [mid]}).is_success
    assert tech.get(url).json()["pending_notes"] == 1
    assert tech.post(url+"/answer", json={"version": old, "index": 0, "answer": "A1010 完成15根"}).status_code == 409
    assert tech.post(url+f"/carry?version={old}").status_code == 409
    assert tech.post(url+"/draft", json={"version": old, "voice_text": "A1010 完成50根"}).status_code == 409
    assert tech.post("/api/logs/organize", json={"version": old}).status_code == 409
    fresh = tech.get(url).json()
    assert fresh["content"]["summary"] == "手工修订" and fresh["version"] == current["version"]
    answered = tech.post(url+"/answer", json={"version": fresh["version"], "index": 0, "answer": "A1010 完成15根"}).json()
    assert answered["version"] == fresh["version"] + 1
    assert draft(tech, day)["content"]["progress"][0]["qty"] == 15


def test_day_model_cannot_overwrite_new_input(env, monkeypatch):
    tech, day = setup_log()
    conn = db.connect()
    user = db.one(conn, "SELECT * FROM users WHERE username='tech1'")
    logs.add_note(conn, user, "A1010 完成15根", [], 8, "voice")
    original = log_agent.mock_draft
    def delayed(ctx):
        logs.add_note(conn, user, "A1020 完成5吨", [], 6, "text")
        return original(ctx)
    monkeypatch.setattr(log_agent, "mock_draft", delayed)
    with pytest.raises(logs.Conflict):
        logs.organize_day(conn, user, day["log_date"])
    assert logs.get_log(conn, day["id"])["voice_text"] == ""
    monkeypatch.setattr(log_agent, "mock_draft", original)
    merged = logs.organize_day(conn, user, day["log_date"])
    assert [(p["activity_code"], p["qty"]) for p in db.loads(merged["content_json"])["progress"]] == [("A1010", 15), ("A1020", 5)]
    amended = draft(tech, day, "A1010 完成14根。A1020 完成5吨")
    run = db.one(conn, "SELECT input_meta_json FROM ai_runs WHERE id=?", (logs.get_log(conn, amended["id"])["ai_run_id"],))
    assert db.loads(run["input_meta_json"])["note_ids"] == [1, 2]
    conn.close()
