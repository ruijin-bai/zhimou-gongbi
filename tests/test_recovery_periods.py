"""隔离合成计划。跟踪取原单日期，当前版决定写权限，已发布的文书继续读冻结底稿。"""
from contextlib import closing
from io import BytesIO
from unittest.mock import patch

from docx import Document
from time_machine import travel

from app import db
from app.ai import report_agent
from app.services import alerts, gongbi_more as gm, p6, recovery_tracking, reports
from conftest import login
from test_daily_chain import ok
from test_joint_review import ask
from test_recovery_memory import MULTI, NOTE, record, share
from test_report_revision import _payload
from test_roles import _add
from test_warning_evidence import day, field, team, xer


def _plan(n, rename=False):
    """合成计划补齐作业工时，使同一甲段开挖能完成会审和执行。"""
    lines = xer(n).decode().splitlines()
    table = ""
    for i, line in enumerate(lines):
        if line.startswith("%T"):
            table = line[3:]
        if table == "TASK":
            if line.startswith("%F"):
                lines[i] += "\ttarget_drtn_hr_cnt"
            if line.startswith("%R"):
                lines[i] += "\t128" if line.split("\t")[1].startswith("A") else "\t0"
    data = "\n".join(lines)+"\n"
    return (data.replace("甲段开挖", "新版改名作业") if rename else data).encode()


def _meeting(pm, uid, text):
    mid = ok(pm.post("/api/cmd/minutes", json={"text":"工程主管核实甲段作业面，明天复查。"}))["meeting"]["id"]
    iid = ok(pm.post(f"/api/meetings/{mid}/items", json=dict(text=text, owner_id=uid, due_date=day(9))))["id"]
    return mid, iid


def _track(who, cid, iid, action, rev):
    return who.post(f"/api/recovery-experience/{cid}/track",
                    json=dict(action=action, item_id=iid, revision=rev, evidence=NOTE))


def _origin(env, c):
    pid, u = env["project_id"], env["users"]
    team(env)
    eng, pm = login("eng"), login("pm")
    batch = p6.import_schedule(c, pid, u["eng"], "first.xer", _plan(1))["import_id"]
    ok(eng.post("/api/warnings/target", json=dict(import_id=batch,reference="合成批复-1")))
    field(c, pid, u["tech1"], batch, {"A1":23, "A2":80, "A3":80, "A4":80, "A5":80})
    with patch.object(alerts, "_send_email", return_value="failed:LocalStub"), patch.object(alerts, "_send_webhook", return_value="failed:LocalStub"):
        ok(eng.post("/api/alerts/detect", json={}))
    warning = next(r for r in ok(eng.get("/api/warnings"))["rows"] if r["code"] == "M1")
    ok(eng.post(f"/api/alerts/{warning['alerts'][0]}/feedback", json=dict(status="confirmed", note="合成甲段复核")))
    reviewed = ask(eng, MULTI.replace("A1010", "甲段开挖"))
    cid = ok(share(eng, reviewed, "A"))["id"]
    mid, iid = _meeting(pm, u["eng"], f"复盘#{cid} A1 交接")
    ok(_track(pm, cid, iid, "link", 1))
    ok(_track(eng, cid, iid, "ack", 2))
    return batch, cid, mid, iid


def _week(eng):
    return ok(eng.post("/api/reports", json={"kind":"week","ref_date":day(7)}))


def _pack(pm, when):
    return ok(pm.post("/api/gongbi/docs", json={"kind":"meeting_pack","ref":when}))


def _word(who, url):
    resp = who.get(url+"/docx")
    assert resp.status_code == 200
    doc = Document(BytesIO(resp.content))
    return [[cell.text for cell in r.cells] for t in doc.tables for r in t.rows]


def test_completed_tracking_after_another_meeting_and_reimport(env):
    pid, u = env["project_id"], env["users"]
    with closing(db.connect()) as c, travel(day(7)+" 09:00:00", tick=False):
        batch, cid, mid, iid = _origin(env, c)
        eng, pm = login("eng"), login("pm")
        ok(_track(eng, cid, iid, "execute", 3))
        assert _track(eng, cid, iid, "execute", 4).status_code == 400
        assert record(eng, cid, "effective", 4, code="A1", days=1).status_code == 400
        stale = _pack(pm, day(7))
    with closing(db.connect()) as c, travel(day(8)+" 09:00:00", tick=False):
        eng, pm = login("eng"), login("pm")
        eid = ok(record(eng, cid, "ineffective", 4, code="A1"))["id"]
        assert record(eng, cid, "effective", 5, code="A1").status_code == 400
        done = f"/api/meetings/items/{iid}/done"
        ok(eng.post(done, json={"revision":1}))
        _meeting(pm, u["eng"], "后续例会普通行动项")
        assert pm.put(f"/api/gongbi/docs/{stale['id']}", json={"confirm":True,"verified":stale["check"]}).status_code == 400
        pack = _pack(pm, day(8))
        rows = pack["tables"]["actions"]["rows"]
        assert len(rows) == 2 and len([r for r in rows if r[0] == iid]) == 1
        assert all(s in str(rows) for s in (day(7), day(8), "已登记执行", f"E{eid}", "未达预期", "原行动项已完成"))
        assert "行动项 1 项" in pack["narrative"]["actions"] and "遗留" not in pack["narrative"]["actions"]
        assert eng.post(done, json={"done":False,"revision":1}).status_code == 409
        ok(pm.post(done, json={"done":False,"revision":2}))
        assert _track(eng, cid, iid, "execute", 5).status_code == 400
        assert len([r for r in _pack(pm, day(8))["tables"]["actions"]["rows"] if r[0] == iid]) == 1
        ok(eng.post(done, json={"revision":3}))
        confirmed = _pack(pm, day(8))
        m_url = f"/api/gongbi/docs/{confirmed['id']}"
        ok(pm.put(m_url, json={"confirm":True,"verified":confirmed["check"],"expected_revision":confirmed["edit_revision"]}))
        meeting_word = _word(pm, m_url)
        report = _week(eng)
        r_url = f"/api/reports/{report['id']}"
        published = ok(pm.put(r_url, json=_payload(report, "published")))
        assert "赶工跟踪" in published["narrative"]["issues"]
        before = _word(pm, r_url)
        assert "未达预期" in str(before)
        snapshot = db.one(c, "SELECT * FROM reports WHERE id=?", (report["id"],))
    with closing(db.connect()) as c, travel(day(9)+" 09:00:00", tick=False):
        eng, pm = login("eng"), login("pm")
        p6.import_schedule(c, pid, u["eng"], "new.xer", _plan(9, True))
        r = _week(eng)
        change, = r["facts"]["recovery_changes"]
        assert (change["case"], change["meeting"], change["item"], change["batch"]) == (cid, mid, iid, batch)
        assert change["readonly"] and change["previous"] and change["activities"][0]["short_name"] == "甲段开挖"
        assert [e["day"] for e in change["events"]] == [day(7)]*3 + [day(8)]
        assert change["events"][-1]["feedback"] == eid
        assert "未达预期" in report_agent.build_prompt(r["facts"]) and NOTE not in str(r)
        pack = _pack(pm, day(9))
        for url in (f"/api/gongbi/docs/{pack['id']}", f"/api/reports/{r['id']}"):
            row, = [t for t in _word(pm, url) if "复盘#" in str(t)]
            assert all(s in str(row) for s in ("已换版", "只读", "甲段开挖", "已登记执行", "未达预期"))
            assert "新版改名作业" not in str(row) and NOTE not in str(row)
        assert _word(pm, r_url) == before
        assert _word(pm, m_url) == meeting_word
        assert ok(pm.get(m_url))["tables"] == confirmed["tables"]
        assert db.one(c, "SELECT * FROM reports WHERE id=?", (report["id"],)) == snapshot
        assert ok(pm.get(r_url))["tables"] == published["tables"]
        assert pm.post(done, json={"done":False,"revision":4}).status_code == 400
        assert _track(eng, cid, iid, "execute", 5).status_code == 400
        assert record(eng, cid, "effective", 5, code="A1").status_code == 400
        assert pm.delete(f"/api/recovery-experience/{cid}/entries/{eid}?revision=5").status_code == 400
        current = ok(eng.get("/api/recovery-experience"))["items"][0]
        assert current["previous"] and not current["tracking"]["mine"] and not current["entries"][0]["can_revoke"]
        assert not reports.build_facts(c, pid, day(11), day(17))["recovery_changes"]
        assert not recovery_tracking.changes(c, pid, day(0), day(6))


def test_ack_only_old_open_item_cannot_be_executed_or_reassigned(env):
    pid, u = env["project_id"], env["users"]
    with closing(db.connect()) as c, travel(day(7)+" 09:00:00", tick=False):
        batch, cid, mid, iid = _origin(env, c)
        eng, pm = login("eng"), login("pm")
        assert record(eng, cid, "effective", 3, code="A1").status_code == 400
        assert _track(eng, cid, iid, "execute", 2).status_code == 400
        assert _track(eng, cid, iid, "ack", 3).status_code == 400
        assert _track(pm, cid, iid, "execute", 3).status_code == 403
        other = db.insert(c, "projects", dict(name="合成邻标", code="T2", created_at=db.now_iso()))
        _add({"project_id":other,"users":{}}, "other_pm", "manager", "邻标经理")
        outsider = login("other_pm")
        assert not ok(outsider.get("/api/recovery-experience"))["items"]
        assert _track(outsider, cid, iid, "execute", 3).status_code == 400
        assert outsider.get(f"/api/meetings/review?meeting_id={mid}").status_code == 400
        assert not recovery_tracking.changes(c, other, day(0), day(7))
    with closing(db.connect()) as c, travel(day(10)+" 09:00:00", tick=False):
        eng, pm = login("eng"), login("pm")
        p6.import_schedule(c, pid, u["eng"], "next.xer", _plan(10, True))
        review = ok(pm.get(f"/api/meetings/review?meeting_id={mid}"))
        old, = review["readonly_items"]
        assert old["recovery_case"] == cid and old["recovery_batch"] == batch and old["recovery_state"] == "已签收"
        assert "甲段开挖" in old["text"] and "新版改名作业" not in old["text"]
        assert not old["adjustable"] and review["stats"]["total"] == review["stats"]["overdue"] == 0
        assert eng.post(f"/api/meetings/items/{iid}/done", json={"revision":1}).status_code == 400
        assert pm.put(f"/api/meetings/items/{iid}", json=dict(revision=1, owner_id=u["pm"], due_date=day(12), reason="调整交接核查")).status_code == 400
        assert _track(eng, cid, iid, "execute", 3).status_code == 400
        r, = recovery_tracking.changes(c, pid, day(4), day(10))
        assert [e["kind"] for e in r["events"]] == ["link", "ack"]
        assert "登记执行" not in str(_week(eng)["tables"]["issues"])
        pack = _pack(pm, day(10))
        assert "登记执行" not in str(pack["tables"]["actions"])
        assert "不计入本版行动项" in pack["narrative"]["actions"]
        assert not db.one(c, "SELECT executed_at FROM recovery_links WHERE case_id=?", (cid,))["executed_at"]


def test_feedback_and_revoke_have_distinct_periods(env):
    pid = env["project_id"]
    with closing(db.connect()) as c, travel(day(7)+" 09:00:00", tick=False):
        _, cid, _, iid = _origin(env, c)
        ok(_track(login("eng"), cid, iid, "execute", 3))
    with closing(db.connect()) as c, travel(day(11)+" 09:00:00", tick=False):
        event = ok(record(login("eng"), cid, "effective", 4, code="A1"))
        earlier, = recovery_tracking.changes(c, pid, day(4), day(10))
        assert [e["kind"] for e in earlier["events"]] == ["link", "ack", "execute"]
        next_week, = recovery_tracking.changes(c, pid, day(11), day(17))
        assert [e["kind"] for e in next_week["events"]] == ["effective"]
    with closing(db.connect()) as c, travel(day(18)+" 09:00:00", tick=False):
        pm = login("pm")
        ok(pm.delete(f"/api/recovery-experience/{cid}/entries/{event['id']}?revision=5"))
        prior, = recovery_tracking.changes(c, pid, day(11), day(17))
        assert prior["events"][0]["revoked"] and "现场核实有效" not in prior["status"]
        user = dict(project_id=pid, role="manager", id=env["users"]["pm"])
        facts = gm.meeting_facts(c, user, "meeting_pack", day(18))
        row, = facts["recovery_changes"]
        assert [e["kind"] for e in row["events"]] == ["revoke"]
        assert row["day"] == day(18) and row["events"][0]["feedback"] == event["id"]
