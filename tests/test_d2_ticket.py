"""D2 进场单、原件权限与复试依据。每个场景仅使用临时项目和合成影像。"""
from contextlib import closing
import sqlite3

from conftest import login, sample_xer
from test_gate import world  # noqa: F401
from test_roles import _add
from test_tickets import D, _draft, _receipt, _pour, _truck

from app import db
from app.routers import tickets as router
from app.services import gate, tickets


def _material(tech, lot="X-01", part="3#墩承台"):
    return _receipt(tech, part=part, material="钢筋", qty=5, issued_at=D(0), batch_no=lot)


def _move(world, company, scope="3#墩"):
    r = login("admin").put("/api/users/" + str(world["users"]["tech1"]),
                            json=dict(username="tech1", name="张工", role="tech", company=company, wbs_scope=scope))
    assert r.status_code == 200
    return login("tech1")


def _batches(c):
    return c.get("/api/batches").json()["items"]


def test_transfer_isolates_ticket_images_notes_and_actions(world):
    _add(world, "relief", "tech", "甲班同事", "甲", "3#墩")
    a, eng, peer = login("tech1"), login("eng"), login("relief")
    ticket = _material(a)
    photo = ticket["media"][0]
    url = f"/api/tickets/{ticket['id']}"
    path = f"/api/batches/{ticket['batch_id']}/retest"
    assert eng.put(path, json=dict(status="fail", report_no="D2-R1")).is_success
    draft = _draft(a, "material_receipt")
    draft_url = f"/api/tickets/{draft['id']}"
    pour = _pour(a)
    _truck(a, pour["id"], 8)
    assert peer.get(url).status_code == 404 and peer.get(photo["url"]).status_code == 403
    assert login("sa").get(photo["url"]).status_code == 403
    assert eng.get(photo["thumb"]).is_success
    with closing(db.connect()) as conn:
        tickets.notify_due(conn, world["project_id"])
    before = next(n for n in a.get("/api/notifications").json() if "D2-R1" in n["body"])
    assert before["link"]["params"]["unit_company"] == "甲"
    assert _move(world, "甲", "路基").get(url).status_code == 200
    moved = _move(world, "乙", "路基")
    for u in (url, draft_url, f"/api/pours/{pour['id']}", f"/api/pours/candidates?ticket_id={ticket['id']}"):
        assert moved.get(u).status_code == 404
    assert moved.get(photo["url"]).status_code == moved.get(photo["thumb"]).status_code == 403
    assert moved.put(draft_url, json={}).status_code == moved.post(draft_url + "/reocr").status_code == 404
    assert moved.post(draft_url + "/void", json={}).status_code == 404
    assert moved.put(path, json=dict(status="sampled")).status_code == 404
    assert not moved.get("/api/tickets").json()["counts"] and not _batches(moved)
    assert not moved.get("/api/tickets/risks").json()["pending_tickets"]
    masked = next(n for n in moved.get("/api/notifications").json() if n["id"] == before["id"])
    assert masked["unavailable"] and not masked["body"] and not masked["link"]
    with closing(db.connect()) as conn:
        assert gate.batch_companies(conn, world["project_id"])[ticket["batch_id"]] == {"甲"}
        row = next(i for i in tickets.risk_items(conn, world["project_id"]) if i["kind"] == "retest_fail")
        assert world["users"]["tech1"] not in row["_to"]
    assert eng.get(url).status_code == 200 and not _batches(peer)
    original = _move(world, "甲")
    assert original.get(url).status_code == original.get(photo["url"]).status_code == 200
    assert original.get(draft_url).status_code == 200 and len(_batches(original)) == 1
    assert any("D2-R1" in n["body"] for n in original.get("/api/notifications").json())


def test_batch_only_exposes_own_originals_and_has_separate_locations(world):
    _add(world, "relief", "tech", "甲班同事", "甲", "3#墩")
    a, peer, eng = login("tech1"), login("relief"), login("eng")
    mine, other = _material(a), _material(peer)
    assert mine["batch_id"] == other["batch_id"]
    assert [r["id"] for r in _batches(a)[0]["tickets"]] == [mine["id"]]
    assert [r["id"] for r in _batches(peer)[0]["tickets"]] == [other["id"]]
    assert len(_batches(eng)[0]["tickets"]) == 2
    assert a.get("/api/tickets/" + str(other["id"])).status_code == 404
    place = _material(peer, part="7#墩承台")
    unit = _material(login("tech2"))
    assert len({r["batch_id"] for r in (mine, place, unit)}) == 3
    assert _batches(_move(world, "乙")) == []


def test_failed_receipt_requires_distinct_report_before_relocation_or_void(world):
    a, eng = login("tech1"), login("eng")
    r = _material(a)
    url = f"/api/tickets/{r['id']}"
    path = f"/api/batches/{r['batch_id']}/retest"
    bad = eng.put(path, json=dict(status="fail", report_no="R-1")).json()
    for status in ("sampled", "pending", "not_required", "pass"):
        assert eng.put(path, json=dict(status=status, report_no="R-1", version=bad["version"])).status_code == 409
    for body in ({"fields": {"part":"7#墩承台"}}, {"doc_kind":"cert"}, {"fields":{"batch_no":"X-02"}}):
        assert eng.put(url, json=body).status_code == 409
    assert eng.post(url + "/void", json={"reason":"误录"}).status_code == 409
    assert _batches(eng)[0]["retest_status"] == "fail"
    correction = {"status":"pass", "report_no":"R-2", "version": bad["version"]}
    ok = eng.put(path, json=correction).json()
    assert [h["result"]["report_no"] for h in ok["history"]] == ["R-1", "R-2"]
    assert ok["history"][1]["previous"]["retest_status"] == "fail"
    assert eng.put(path, json=correction).status_code == 409
    moved = eng.put(url, json={"fields":{"part":"7#墩承台"}}).json()
    assert moved["batch_id"] != r["batch_id"]
    current = {b["id"]: b for b in _batches(eng)}
    assert current[moved["batch_id"]]["retest_status"] == "pending"
    assert not current[r["batch_id"]]["qty"] and len(current[r["batch_id"]]["history"]) == 2
    assert eng.put(path, json={**correction, "version":current[r["batch_id"]]["version"]}).status_code == 409


def test_void_without_test_cannot_reuse_old_batch_number(world):
    a, eng = login("tech1"), login("eng")
    ticket = _material(a)
    assert eng.post(f"/api/tickets/{ticket['id']}/void", json=dict(reason="票号录错")).is_success
    assert _batches(eng) == []
    assert _material(a)["batch_id"] != ticket["batch_id"]
    assert eng.put(f"/api/batches/{ticket['batch_id']}/retest", json=dict(status="pass", report_no="R1")).status_code == 404


def test_void_and_reenter_no_prior_pass_or_report_reuse(world):
    a, eng = login("tech1"), login("eng")
    original = _material(a)
    old = original["batch_id"]
    assert eng.put(f"/api/batches/{old}/retest", json=dict(status="pass", report_no="R-A")).status_code == 200
    assert eng.post(f"/api/tickets/{original['id']}/void", json=dict(reason="更正原票")).status_code == 200
    replacement = _material(a)
    active, = _batches(a)
    assert old != replacement["batch_id"] == active["id"]
    assert active["retest_status"] == "pending" and not active["history"]
    assert next(b for b in _batches(eng) if b["id"] == old)["qty"] == 0


def test_first_booking_batch_and_upload_unit_survive_edit(world):
    a, eng = login("tech1"), login("eng")
    draft = _draft(a, "material_receipt")
    _move(world, "乙")
    url = f"/api/tickets/{draft['id']}"
    saved = eng.put(url, json={"fields":{"part":"3#墩承台", "material":"钢筋", "qty":4, "batch_no":"X-01"}}).json()
    assert saved["batch_id"]
    with closing(db.connect()) as conn:
        first = db.one(conn, "SELECT * FROM material_batch_scope WHERE batch_id=?", (saved["batch_id"],))
    assert first["company"] == "甲"
    assert eng.post("/api/p6/import", files={"file":("new.xer", sample_xer(shift={"A1030":2}))}).status_code == 200
    edited = eng.put(url, json={"fields":{"part":"7#墩承台"}}).json()
    with closing(db.connect()) as conn:
        b = db.one(conn, "SELECT * FROM material_batch_scope WHERE batch_id=?", (edited["batch_id"],))
        assert b["company"] == "甲" and b["import_id"] == first["import_id"]
        assert b["import_id"] != db.one(conn, "SELECT id FROM p6_imports WHERE is_current=1")["id"]


def test_same_quantity_replacement_rejects_previous_window(world):
    a, eng = login("tech1"), login("eng")
    anchor, old = _material(a), _material(a)
    snapshot, = _batches(eng)
    assert eng.post(f"/api/tickets/{old['id']}/void", json=dict(reason="重录")).is_success
    assert _material(a)["batch_id"] == anchor["batch_id"]
    current, = _batches(eng)
    assert current["qty"] == snapshot["qty"] == 10
    path = f"/api/batches/{anchor['batch_id']}/retest"
    assert eng.put(path, json=dict(status="pass", report_no="QA-R1", version=snapshot["version"])).status_code == 409
    assert eng.put(path, json=dict(status="pass", report_no="QA-R1")).status_code == 409
    assert eng.put(path, json=dict(status="pass", report_no="QA-R2", version=current["version"])).is_success


def test_certificate_without_part_is_unlinked_when_lot_becomes_ambiguous(world):
    a = login("tech1")
    first = _material(a)
    cert = _draft(a, "cert")
    url = "/api/tickets/" + str(cert["id"])
    saved = a.put(url, json={"fields":{"batch_no":"X-01", "supplier":first["fields"]["supplier"], "part":""}}).json()
    assert saved["batch_id"] == first["batch_id"]
    second = _material(a, part="7#墩承台")
    assert first["batch_id"] != second["batch_id"]
    assert a.get(url).json()["batch_id"] is None
    assert [b["qty"] for b in _batches(a)] == [5, 5]


def test_transfer_last_user_does_not_release_failed_material(world):
    a, eng = login("tech1"), login("eng")
    r = _material(a)
    path = f"/api/batches/{r['batch_id']}/retest"
    assert eng.put(path, json=dict(status="fail", report_no="QA-R1")).is_success
    def material():
        return next(c for c in eng.get("/api/gate/A1030").json()["conditions"] if c["key"] == "material")
    assert material()["locked"]
    _move(world, "乙")
    assert material()["locked"] and material()["effective"] == "missing"


def test_old_rows_are_not_attributed_from_current_account():
    # 仅构造升级前的内存库，无需读取既有项目。
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as c:
        c.row_factory = sqlite3.Row
        c.executescript(router.SCHEMA)
        c.execute("INSERT INTO material_batches (id,project_id,created_at) VALUES (1,1,'2025-01-01')")
        c.execute("INSERT INTO material_batch_scope VALUES (1,99,'甲','3#墩',1)")
        for i, label, batch in [(1,"3#墩",1), (2,"7#墩",1), (3,"3#墩",None)]:
            c.execute("""INSERT INTO tickets (id,project_id,doc_kind,status,uploaded_by,batch_id,part,created_at,updated_at)
                         VALUES (?,1,'material_receipt','confirmed',3,?,?,'2025-01-01','2025-01-01')""", (i,batch,label))
        router.migrate(c)
        router.migrate(c)
        assert [tuple(r) for r in c.execute("SELECT unit_company,import_id FROM tickets ORDER BY id")] == [
            ("甲", 99), (None, None), (None, None)]

