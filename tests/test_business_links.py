"""用合成业务记录核对交接和重复办理。"""
from datetime import date, timedelta

from conftest import login
from test_cmd import _confirm, _finding
from test_docreg import CSV
from test_roles import _team

from app import db
from app.services import gongbi_more


def _upload(pm, csv=CSV):
    return pm.post("/api/doc-register/import", files={"file": ("list.csv", csv.encode("utf-8-sig"), "text/csv")})


def _intake(env):
    _team(env)
    pm = login("pm")
    assert _upload(pm).status_code == 200
    data = pm.get("/api/doc-register").json()
    doc = next(r for r in data["items"] if r["action"] == "需办理")
    owner = next(r["id"] for r in data["handlers"] if r["role"] == "safety_sup")
    return pm, login("ss"), f"/api/doc-register/{doc['id']}/followup", dict(version=0, state="assigned", owner_id=owner,
                        due_date=(date.today()+timedelta(days=2)).isoformat(), note="内部核对临建现场")


def _todo(client, source):
    r = client.get("/api/todo").json()
    assert not r["incomplete"]
    return [x for x in r["items"] if x["source"] == source]


def test_doc_report_preserves_source_and_versions(env):
    pm, ss, url, action = _intake(env)
    eng = login("eng")
    assert not _todo(ss, "correspondence")
    assert pm.post(url, json=action).status_code == 200
    assert pm.post(url, json=action).status_code == 409
    [item] = _todo(ss, "correspondence")
    assert "reg=" in item["action_route"] and action["note"] in item["reason"]
    assert _upload(pm).status_code == 200
    assert _upload(pm, CSV.replace("甲供砂", "甲供钢材")).status_code == 409
    report = dict(state="reported", version=1, note="已核实，见内部复函 010")
    assert eng.post(url, json=report).status_code == 403
    assert ss.post(url, json=dict(report, note=" ")).status_code == 400
    assert ss.post(url, json=report).status_code == 200
    assert not _todo(ss, "correspondence")
    assert any(n["title"] == "收文待办理" and n["state"] == "done" for n in ss.get("/api/notifications").json())
    assert ss.post(url, json=report).status_code == 409
    doc = next(r for r in pm.get("/api/doc-register").json()["items"] if r["action"] == "需办理")
    assert doc["follow"]["result"] == report["note"] and len(doc["history"]) == 2
    assert any(n["title"] == "收文已反馈" for n in pm.get("/api/notifications").json())
    assert "内部核对" not in login("tech1").get("/api/doc-register").text
    assert login("tech1").post(url, json=report).status_code == 403


def test_doc_reassign_and_file(env):
    pm, ss, url, action = _intake(env)
    assert ss.post(url, json=action).status_code == 403
    assert pm.post(url, json=dict(action, owner_id=env["users"]["tech1"])).status_code == 400
    assert pm.post(url, json=action).status_code == 200
    eng = login("eng")
    owner = next(r["id"] for r in pm.get("/api/doc-register").json()["handlers"] if r["role"] == "eng_sup")
    assert pm.post(url, json=dict(action, version=1, owner_id=owner)).status_code == 200
    assert not _todo(ss, "correspondence") and _todo(eng, "correspondence")
    assert ss.post(url, json=dict(state="reported", version=2, note="旧承办人")).status_code == 403
    assert pm.post(url, json=dict(state="filed", version=2, note="同一事项已发函")).status_code == 200
    assert not _todo(eng, "correspondence")


def test_one_source_for_meeting_and_finding(env):
    _team(env)
    pm, t, other = login("pm"), login("tech1"), login("tech2")
    fid = _finding(env, "缺口防护")
    day = date.today()
    mid = pm.post("/api/cmd/minutes", json={"text": "议题一：安全隐患跟踪", "date": (day-timedelta(days=2)).isoformat()}).json()["meeting"]["id"]
    i = _confirm(pm, mid, "补设临边防护", env["users"]["tech1"], day.isoformat(), finding=fid)
    _confirm(pm, mid, "配合调度", env["users"]["tech2"], day.isoformat(), finding=fid)
    assert other.get("/api/meetings/mine").json()[0]["finding"] is None
    assert t.post(f"/api/meetings/items/{i['id']}/done", json={}).status_code == 400
    items = t.get("/api/todo").json()["items"]
    matches = [x for x in items if x["action_route"] == f"finding?id={fid}"]
    assert len(matches) == 1 and "补设临边防护" in matches[0]["reason"]
    new = pm.post("/api/cmd/minutes", json={"text":"议题一：本周安全会议"}).json()["meeting"]["id"]
    _confirm(pm, new, "更新台账")
    conn = db.connect()
    try:
        user = dict(project_id=env["project_id"], role="manager", id=env["users"]["pm"])
        for state, expected in (("rejected", 2), ("resolved", 0), ("open", 2)):
            conn.execute("UPDATE findings SET status=? WHERE id=?", (state, fid))
            rv = pm.get(f"/api/meetings/review?meeting_id={mid}").json()
            assert len(rv["open_items"]) == expected
            acts = gongbi_more.meeting_facts(conn, user, "meeting_pack", None)["actions"]
            assert acts["total"] == 1 and len(acts["earlier"]) == expected
    finally:
        conn.close()
