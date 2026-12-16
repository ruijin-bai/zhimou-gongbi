"""现场依据与报表的交接只使用隔离测试项目。"""
from contextlib import closing
from datetime import timedelta
from io import BytesIO

from docx import Document

from conftest import TODAY, backdate, jpeg, login, sample_xer
from test_roles import _add
from app import db as dbmod


def _case(env):
    _add(env, "eng", "eng_sup", "工程主管")
    with closing(dbmod.connect()) as db:
        db.execute("UPDATE projects SET config_json=? WHERE id=?",
                   ('{"cadence":"week","daily_log":true}', env["project_id"]))
    mon = TODAY - timedelta(days=TODAY.weekday())
    tech, eng = login("tech1"), login("eng")
    plan = sample_xer(data_date=(mon - timedelta(days=1)).isoformat())
    assert eng.post("/api/p6/import", files={"file": ("site.xer", plan, "application/octet-stream")}).is_success
    img = tech.post("/api/media", files={"files": ("shot.jpg", jpeg((70, 140, 160)), "image/jpeg")}).json()[0]["id"]
    text = "3#墩桩基施工今天完成2根，累计完成30%。钢筋工12人"
    assert tech.post("/api/notes", json={"text": text, "media_ids": [img], "source": "photo"}).is_success
    d = tech.post("/api/logs/organize", json={"preserve_edits": True}).json()
    w = tech.post("/api/logs", json={"period": "week", "log_date": mon.isoformat()}).json()
    url = f"/api/logs/{w['id']}"
    draft = tech.post(url + "/draft", json={"voice_text": ""}).json()
    assert next(r for r in draft["week_review"]["rows"] if r["key"] == "A1010")["ai_value"] == 2
    backdate(w["id"])
    s = tech.post(url + "/submit", json={"version": draft["version"], "active_seconds": 240,
                  "decisions": [{"key": "A1010", "decision": "modify", "final": 1}]})
    assert s.is_success, s.text
    return eng, tech, d, w, url


def test_trace_uses_final_value_exact_day_and_preserves_audience(env):
    eng, tech, d, w, url = _case(env)
    pm = login("pm")
    assert eng.get(url+"/weekly-report").status_code == 409
    assert pm.get(url+"/weekly-report").status_code == 403
    assert tech.get(url+"/weekly-report").status_code == 403
    assert "week_choices" not in pm.get(url).json()
    req = {"kind": "week", "from_log": w["id"], "ref_date": "2001-01-01"}
    assert pm.post("/api/reports", json=req).status_code == 403
    with closing(dbmod.connect()) as db:
        db.execute("UPDATE logs SET dq_json=NULL WHERE id=?", (w["id"],))
    check = eng.get(url).json()
    assert check["dq_review"] == {"rows": [], "reviewable": True}
    assert check["week_choices"]["A1010"]["final"] == 1
    assert eng.post(url+"/review", json={"action": "approve", "decisions": []}).is_success
    assert eng.get(url+"/weekly-report").json()["latest"] is None
    r = eng.post("/api/reports", json=req).json()
    assert r["period_start"] == w["log_date"] and r["status"] == "draft"
    f = r["facts"]
    entry = f["field_index"]["entries"][0]
    assert entry["days"] == [d["id"]] and entry["log_id"] == w["id"]
    assert entry["choice"] == {"decision": "modify", "ai": 2, "final": 1}
    assert entry["qty"] == 1 and entry["origin"] == "approved"
    assert f["progress"][0]["qty"][0]["qty"] == 1
    assert f["photo_refs"][0]["log_id"] == d["id"]
    assert r["photos"][0]["id"] == d["photos"][0]["id"]
    assert eng.get(url+"/weekly-report").json()["latest"]["current"]
    assert eng.post("/api/reports", json=req).json()["id"] == r["id"]
    path = f"/api/reports/{r['id']}"
    assert "field_index" not in pm.get(path).json()["facts"]
    image = r["photos"][0]["id"]
    url_doc = path + "/docx"
    assert not Document(BytesIO(pm.get(url_doc).content)).inline_shapes
    assert tech.post(url_doc, json={"photo_ids":[image]}).status_code == 403
    assert pm.post(url_doc, json={"photo_ids":[]}).status_code == 400
    assert pm.post(url_doc, json={"photo_ids":[image, image+999]}).status_code == 400
    export = pm.post(url_doc, json={"photo_ids":[image,image]})
    assert export.status_code == 200, export.text[:50] if not export.is_success else ""
    doc = Document(BytesIO(export.content))
    assert len(doc.inline_shapes) == 1 and any(f"L{d['id']}" in p.text for p in doc.paragraphs)
    assert not any("核定" in cell.text for table in doc.tables for cell in table.rows[0].cells)
    assert "field_index" not in pm.get(path).json()["facts"]
    assert not eng.put(path, json={"status":"published", "narrative":{}}).is_success
    with closing(dbmod.connect()) as db:
        db.execute("UPDATE logs SET version=version+1 WHERE id=?", (d["id"],))
    assert not eng.get(url+"/weekly-report").json()["latest"]["current"]
    assert eng.post("/api/reports", json=req).status_code == 409
    fresh = eng.post("/api/reports", json={**req, "previous_id": r["id"]}).json()
    assert fresh["id"] != r["id"]
    assert eng.get(path).json()["facts"]["field_index"] == f["field_index"]


def test_organize_from_home_preserves_edited_day(env):
    tech = login("tech1")
    assert tech.post("/api/notes", json={"text": "现场完成清表", "source": "text", "media_ids": []}).is_success
    log = tech.post("/api/logs/organize", json={}).json()
    manual = {**log["content"], "summary": "已按交接单人工校正"}
    assert tech.put(f"/api/logs/{log['id']}", json={"content": manual, "version": log["version"]}).is_success
    assert tech.post("/api/notes", json={"text": "次日继续施工", "source": "text", "media_ids": []}).is_success
    assert tech.get("/api/tech/home").json()["day_log"]["protected_draft"]
    current = tech.post("/api/logs/organize", json={"preserve_edits": True}).json()
    assert current["content"]["summary"] == manual["summary"] and current["pending_notes"]
