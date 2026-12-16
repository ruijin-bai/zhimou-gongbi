"""G 批。合成候选修订、授权与下游取值。"""
from contextlib import closing

import pytest

from app import db
from app.services import ai_trace, qa, sub_letters
from conftest import login
from test_candidate import _cand, _row


def _ok(response):
    assert response.is_success, (response.status_code, response.text[:250])
    return response.json()


def test_category_only_needs_deliberate_description_review(env):
    _, fid = _cand(env)
    s = login("ss")
    url = f"/api/findings/{fid}"
    original = _ok(s.get(url))
    data = dict(category="临边防护", assignee_id=env["users"]["sa_a"])
    for extra in ({}, {"desc": original["body"]["desc"]}, {"desc": "  "}):
        res = s.post(url + "/confirm", json={**data, **extra})
        assert res.status_code == 400
        assert _ok(s.get(url))["candidate"]
    assert s.post(url + "/confirm", json={**data, "keep_desc": "false"}).status_code == 422
    assert login("eng").post(url + "/confirm", json={**data, "basis": "越权"}).status_code == 403
    data["category"] = "个人防护用品"
    new = _ok(s.post(url + "/confirm", json={**data, "keep_desc": True}))
    assert new["body"]["description_confirmed"] and new["body"]["desc"] == original["body"]["desc"]
    assert new["body"]["basis_source"] == "pending" and not new["body"].get("measure")
    assert new["body"]["ai_original"]["basis"] == original["body"]["basis"]


@pytest.mark.parametrize("edits", [
    {"desc": "同类问题文字更正"},
    {"desc": "G-01 临边护栏待补", "category": "临边防护", "level": "high"},
    {"desc": "G-01 临边护栏待补", "measure": "合成现场新要求", "basis": "G 复核第 6 条"},
])
def test_proposal_not_in_current_finding_or_letter(env, edits):
    _, fid = _cand(env)
    pid = env["project_id"]
    s, a = login("ss"), login("sa_a")
    url = f"/api/findings/{fid}"
    initial = _ok(s.get(url))
    payload = dict(id=fid, action="confirm", assignee_id=env["users"]["sa_a"], **edits)
    _ok(s.post("/api/candidates/batch", json={"items": [payload]}))
    assert login("sa_b").get(url).status_code == 404
    for user in [s, a, login("pm")]:
        row = _ok(user.get(url))
        b = row["body"]
        assert b["severity"] == row["level"]
        assert b["basis_source"] == ("manual" if edits.get("basis") else "pending")
        assert b.get("basis") == edits.get("basis") and b.get("measure") == edits.get("measure")
        assert all(b["ai_original"][k] == initial["body"][k] for k in ["category", "desc", "measure", "basis"])
        assert "安全帽" not in str({k: v for k, v in b.items() if k != "ai_original"})
    assert s.post("/api/candidates/batch", json={"items": [payload]}).status_code == 400
    with closing(db.connect()) as conn:
        viewer = db.one(conn, "SELECT id,role,project_id FROM users WHERE id=?", (env["users"]["ss"],))
        trace = ai_trace._finding_trace(conn, viewer, fid)
        src = sub_letters.source_facts(conn, pid, f"finding:{fid}")
        answer = qa._findings_facts(conn, pid, "safety", [], "安全")
        assert "安全帽" not in str([trace["basis"], src, answer])
        assert edits.get("basis", "依据待核实") in str(trace["basis"])
        if "measure" in edits:
            assert src["requirement"] == edits["measure"]


def test_legacy_projection_never_overwrites_original(env):
    _, fid = _cand(env)
    s = login("ss")
    url = f"/api/findings/{fid}"
    original = _ok(s.get(url))
    old = original["body"]
    old["ai_original"] = {k: old[k] for k in ("category", "desc", "measure")}
    old.update(category="临边防护", desc="合成旧单描述")
    with closing(db.connect()) as conn:
        conn.execute("UPDATE findings SET body_json=?,title=?,level='high',confirmed_at=created_at WHERE id=?",
                     (db.dumps(old), "临边防护：合成旧单描述", fid))
    frozen = dict(_row(fid))
    for route in (url, "/api/findings"):
        r = _ok(s.get(route))
        b = (r[0] if isinstance(r, list) else r)["body"]
        assert not b.get("basis") and not b.get("measure") and "安全帽" in b["ai_original"]["basis"]
        assert b["severity"] == "high"
    with closing(db.connect()) as conn:
        assert "安全帽" not in str(sub_letters.source_facts(conn, env["project_id"], f"finding:{fid}"))
    assert dict(_row(fid)) == frozen


@pytest.mark.parametrize("action", ["confirm", "onspot"])
def test_unchanged_and_onspot_preserve_the_correct_evidence(env, action):
    _, fid = _cand(env)
    s = login("ss")
    url = f"/api/findings/{fid}"
    old = _ok(s.get(url))["body"]
    edits = {"level": "high"} if action == "confirm" else {"desc": "合成更正", "basis": "复核单 G-5"}
    _ok(s.post("/api/candidates/batch", json={"items": [dict(id=fid, action=action, **edits)]}))
    row = _ok(s.get(url))
    assert row["body"]["ai_original"]["basis"] == old["basis"]
    if action == "confirm":
        assert row["level"] == "high" and row["body"]["basis"] == old["basis"]
        assert row["body"]["measure"] == old["measure"]
    else:
        assert row["status"] == "resolved" and row["body"]["basis"] == edits["basis"]
        assert row["body"]["desc"] == edits["desc"] and not row["body"].get("measure")
