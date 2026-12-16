"""日志来源与周报更正单核验。只使用隔离合成项目、模拟转写和合成计划。"""
from contextlib import closing
from copy import deepcopy
from datetime import timedelta

import pytest

from app import db
from app.ai import report_agent
from app.services import reports
from conftest import TODAY, backdate, jpeg, login, sample_xer
from test_offline_sync import _voice
from test_roles import _add
from test_weekly import _weekly_project


def _note(tech, text, photo):
    ids = []
    if photo:
        upload = tech.post("/api/media", files={"files": ("sample.jpg", jpeg(), "image/jpeg")}, data={"scan": "0"})
        ids.append(upload.json()[0]["id"])
    note = tech.post("/api/quick/sync/note", json={"client_id": "g3-note-00001", "media_ids": ids, "text": text,
                                                "source": "photo" if photo else "text"})
    assert note.is_success, note.text
    return note.json()


@pytest.mark.parametrize("typed,photo,audio,label", [
    (True, False, False, "文字"), (False, True, False, "照片"), (True, True, False, "文字、照片"),
    (False, False, True, "录音转写"), (False, True, True, "录音转写、照片"), (True, True, True, "文字、录音转写、照片"),
])
def test_original_sources_survive_reload(env, typed, photo, audio, label):
    _weekly_project(env)
    tech = login("tech1")
    text = "桩基现场检查。" if typed else ""
    if typed or photo:
        _note(tech, text, photo)
    if audio:
        response = _voice(tech, "g3-audio-00001", note_cid="g3-note-00001" if photo else "")
        assert response.is_success
    view = tech.post("/api/logs/organize", json={"preserve_edits": True}).json()
    detail = tech.get(f"/api/logs/{view['id']}").json()
    assert view["record_sources"] == detail["record_sources"]
    assert view["record_sources"]["label"] == label
    assert view["voice_text"] == detail["voice_text"] and text in view["voice_text"]
    assert bool(detail["photos"]) == photo
    assert bool(detail["notes"][0]["audio"]) == audio
    assert bool("录音转写" in detail["record_sources"]["v"]) == audio
    if photo:
        assert "P1" in detail["content"]["works"][0]["sources"]


def test_old_or_unverified_input_does_not_imply_recording(env):
    _weekly_project(env)
    tech = login("tech1")
    note = _note(tech, "钢筋已绑扎。", True)
    view = tech.post("/api/logs/organize", json={}).json()
    with closing(db.connect()) as conn:
        conn.execute("UPDATE events SET data_json=? WHERE ref_id=? AND kind='note.add'",
                     (db.dumps({"source": "photo"}), note["id"]))
    old = tech.get(f"/api/logs/{view['id']}").json()
    assert old["record_sources"] == {"v": "来源待核", "label": "来源待核、照片"}
    assert old["content"] == view["content"] and old["voice_text"] == view["voice_text"]
    # 旧客户端填写 source/seconds，但没有任何已完成录音。
    other = login("tech2")
    assert other.post("/api/notes", json={"source": "voice", "text": "拌和站", "seconds": 6}).is_success
    assert other.post("/api/logs/organize", json={}).json()["record_sources"]["v"] == "来源待核"


def test_report_uses_frozen_correction_without_approving_the_wrong_quantity(env):
    _weekly_project(env)
    _add(env, "eng", "eng_sup", "工程主管")
    tech, eng, pm = login("tech1"), login("eng"), login("pm")
    monday = TODAY - timedelta(days=TODAY.weekday())
    plan = sample_xer(data_date=(monday - timedelta(days=1)).isoformat())
    assert eng.post("/api/p6/import", files={"file": ("sample.xer", plan, "application/octet-stream")}).is_success
    _note(tech, "A1010 3#墩桩基施工完成160立方米。", True)
    day = tech.post("/api/logs/organize", json={}).json()
    assert day["record_sources"] == {"v": "文字", "label": "文字、照片"}
    week = tech.post("/api/logs", json={"period": "week", "log_date": monday.isoformat()}).json()
    url = f"/api/logs/{week['id']}"
    draft = tech.post(url + "/draft", json={"voice_text": ""}).json()
    backdate(week["id"])
    decision = {"key": "A1010", "decision": "modify", "final": 150, "reason": "J-02 重复登记，扣除 10 立方米"}
    assert tech.post(url + "/submit", json={"version": draft["version"], "active_seconds": 240,
                                           "decisions": [decision]}).is_success
    review = eng.get(url).json()["dq_review"]["rows"]
    votes = [{"key": r["key"], "decision": "true"} for r in review]
    assert eng.post(url + "/review", json={"action": "approve", "decisions": votes}).is_success
    report = eng.post("/api/reports", json={"kind": "week", "from_log": week["id"]}).json()
    path = f"/api/reports/{report['id']}"
    narrative = {**report["narrative"], "overview": "本周核定 3 号墩桩基施工 150 立方米，已剔除 J-02 重复登记量。"}
    facts = report["facts"]
    entry = facts["field_index"]["entries"][0]
    assert entry["qty"] == 150 and entry["choice"]["ai"] == 160 and entry["correction_reason"] == decision["reason"]
    assert "J-02" not in report_agent.build_prompt(facts)
    assert eng.put(path, json={"narrative": narrative, "revision": report["revision"]}).is_success
    manager = pm.get(path).json()
    assert manager["narrative"] == narrative and manager["number_check"] == []
    release = {"status": "published", "verified": [], "revision": manager["revision"]}
    for wrong in ("J-03", "2027-01-02", "K0+150", "J-150", "J-02 重复登记量 151 方"):
        bad = {**narrative, "overview": narrative["overview"].replace("J-02", wrong)}
        assert pm.put(path, json={**release, "narrative": bad}).status_code == 400
    assert pm.put(path, json={**release, "narrative": narrative}).is_success
    assert pm.get(path).json()["narrative"] == narrative
    assert tech.get(f"/api/logs/{day['id']}").json()["content"]["progress"][0]["qty"] == 160


def test_distinct_references_and_neighbouring_numbers():
    prompt = "3#墩 K0+120 完成150立方米，2026-12-16"
    row = {"log_id": 9, "code": "B110", "origin": "approved", "period": "week", "confirmed_at": "2026-12-16",
           "choice": {"ai": 160, "final": 150, "decision": "modify"}, "qty": 150, "unit": "m³",
           "correction_reason": "原单 QZ-03 重复，扣除 10 方"}
    facts = {"progress": [{"code": "B110", "log_ids_approved": [9],
                           "qty": [{"qty": 150, "approved": 150, "self": 0, "unit": "立方米"}]}],
             "field_index": {"entries": [row]}}

    def flags(text, basis=facts):
        return [x["number"] for x in reports.number_checks({"overview": text}, basis, prompt)]

    assert not flags("12月16日 3 号墩 K0+120 完成 150 方，剔除 QZ-03 重复登记量。")
    assert not flags("2026年12月16日 更正原单 QZ-03。")
    for token in ("QZ-3", "QZ-150", "qz-03", "QZ-03A", "QZ-03-AB", "QZ-03_AB", "AB/QZ-03", "AB.QZ-03",
                  "QZ-03.XX", "QZ-03/X", "QZ-03 米", "2027-12-16", "K0+150", "150 号墩"):
        assert flags(f"已剔除 {token} 重复登记量。"), token
    for quantity in ("151立方米", "150米", "3方", "10m³", "150吨"):
        assert flags(f"已剔除 QZ-03 重复登记量，完成 {quantity}。"), quantity
    assert flags("剔除 QZ-03、QZ-150 重复登记量。") == ["QZ-150"]
    assert flags("施工 QZ-03。") == ["QZ-03"]
    for changes in ({"log_id": 11}, {"origin": "self"}, {"code": "B111"}, {"unit": "吨"},
                    {"choice": {**row["choice"], "final": 151}, "qty": 151},
                    {"correction_reason": "QZ-03 重复登记，后核为 QZ-04"}, {"correction_reason": ""}):
        basis = deepcopy(facts)
        basis["field_index"]["entries"][0].update(changes)
        assert flags("重复登记 QZ-03", basis) == ["QZ-03"], changes
    assert flags("重复登记 QZ-03", {"progress": facts["progress"]}) == ["QZ-03"]
    facts["field_index"]["entries"].append({**row, "log_id": 10})
    assert flags("重复登记 QZ-03") == ["QZ-03"]
