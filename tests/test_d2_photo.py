"""D2：只用合成照片和合成计划。缺失、错置、旧单还原、越权与补正闭环。"""
import hashlib
import io
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from docx import Document
from PIL import Image

from app import db
from app.routers import conceal as router
from app.services import conceal, media, recovery_memory, reports
from conftest import jpeg, login, settings
from test_gate import _cond, world


def _ok(response):
    assert response.is_success, (response.url.path, response.status_code, response.text[:200])
    return response.json()


def _row(table, rid):
    with closing(db.connect()) as c:
        return db.one(c, f"SELECT * FROM {table} WHERE id=?", (rid,))


def _prepare(t, e, end="passed"):
    rec = _ok(t.post("/api/conceal", json=dict(part="3#墩", activity_code="A1030", template_key="rebar")))
    tpl = rec["template"]
    url = f"/api/conceal/{rec['id']}"
    for i, shot in enumerate(tpl["shots"]):
        rec = _ok(t.post(url + "/photos", params={"version": rec["version"]}, data=dict(shot=shot["key"], place="3#墩"),
                         files={"files": ("合成.jpg", jpeg((80, 30*i+10, 9)))}))
    fields = {x["key"]: {"value": x.get("min", 1) if x["type"] == "number" else "合成样本"} for x in tpl["items"]}
    rec = _ok(t.put(url + "/fields", params={"version": rec["version"]}, json=dict(fields=fields)))
    for op, status, body in (("ready", "ready", {}), ("submit", "submitted", {}),
                             ("result", "passed", {"result": "passed", "note": "原登记"})):
        if rec["status"] == end:
            break
        rec = _ok((e if op == "result" else t).post(url + "/" + op, params={"version": rec["version"]}, json=body))
        assert rec["status"] == status
    mid = next(p["media_id"] for p in rec["photos"] if p["shot"] == "overview")
    m = _row("media", mid)
    path = (settings.media_dir / m["file"]).resolve()
    assert path.is_relative_to(settings.media_dir.resolve())
    return url, rec, m, path


def _docx(r):
    assert r.is_success
    doc = Document(io.BytesIO(r.content))
    return "\n".join(p.text for p in doc.paragraphs), len(doc.inline_shapes)


def test_validate_bytes_even_with_same_stat_and_digest_cache(env, tmp_path):
    raw = jpeg((80, 16, 20), exif_date="2026:12:01 12:01:02")
    m = dict(file="probe.jpg", sha256=hashlib.sha256(raw).hexdigest(), width=640, height=480)
    path = settings.media_dir / m["file"]
    path.write_bytes(raw)
    assert media.original_valid(m) and media.original_bytes(m) == raw
    assert not media.original_valid(dict(m, width=1))
    assert not media.original_valid(dict(m, sha256=""))
    for full in (False, True):
        image = Image.open(io.BytesIO(media.thumbnail_bytes(m, full=full)))
        assert not image.getexif() and image.size[0] == (640 if full else 420)
    stat = path.stat()
    other = next(b for i in range(255) if len(b := jpeg((100, i, 75), exif_date="2026:12:01 12:01:03")) == len(raw))
    path.write_bytes(other)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert not media.original_valid(m) and media.thumbnail_bytes(m) is None
    outside = tmp_path / "outside.jpg"
    outside.write_bytes(raw)
    for name in (str(outside), str(Path("..") / "outside.jpg"), str(path)):
        assert not media.original_valid(dict(m, file=name))
    for bad in (b"", raw[: len(raw)//2], b"not a JPEG"):
        path.write_bytes(bad)
        assert not media.original_valid(dict(m, sha256=hashlib.sha256(bad).hexdigest()))
    path.unlink()
    assert not media.original_valid(m)


def test_live_original_gate_reports_and_restore(world):
    t, e = login("tech1"), login("eng")
    url, rec, m, path = _prepare(t, e)
    raw, pid, mid = path.read_bytes(), rec["project_id"], m["id"]
    old = _row("conceal_records", rec["id"])
    day = rec["inspection_date"]
    with closing(db.connect()) as c:
        def verify(valid):
            live = _ok(e.get(url))
            assert live["check"]["complete"] is valid and live["can"]["correct"] is not valid
            assert live["check"]["invalid_photos"] == ([] if valid else [mid])
            assert conceal.verified_snapshot(c, old)["complete"] is valid
            assert conceal.covered(c, pid, "A1030", template_key="rebar") is valid
            assert reports._inspections(c, pid, day, day)[0]["complete"] is valid
            auto = _cond(_ok(e.get("/api/gate/A1030")), "rebar_conceal")
            if valid:
                assert auto["effective"] == "ready"
            else:
                assert auto["locked"] and auto["effective"] != "ready"
                assert recovery_memory.holds(c, pid, [dict(activity_code="A1030")])
            for kind in ("thumb", "file"):
                assert t.get(f"/api/media/{mid}/{kind}").status_code == (200 if valid else 404)
            assert _row("conceal_records", rec["id"]) == old
            return recovery_memory.conditions_version(c, pid)

        initial = verify(True)
        try:
            for bad in (None, b"", b"broken", jpeg((100, 55, 67))):
                if bad is None:
                    path.unlink()
                else:
                    path.write_bytes(bad)
                assert verify(False) != initial
            path.write_bytes(raw)
            c.execute("UPDATE media SET sha256='' WHERE id=?", (mid,))
            assert verify(False) != initial
        finally:
            c.execute("UPDATE media SET sha256=? WHERE id=?", (m["sha256"], mid))
            path.write_bytes(raw)
        assert verify(True) == initial


def test_archive_refile_reinspect_word_and_old_window(world):
    t, e, ss = login("tech1"), login("eng"), login("ss")
    url, first, m, path = _prepare(t, e)
    raw, mid = path.read_bytes(), m["id"]
    n = len(first["photos"])
    def read():
        return _ok(e.get(url))
    def op(key, rec=None):
        return url + "/" + key + "?version=" + (rec or read())["version"]
    def word(valid):
        for r in (e.get(url + "/docx"), e.get("/api/conceal/docx", params={"part": "3#墩"})):
            text, count = _docx(r)
            assert count == (n if valid else n-1)
            if not valid:
                assert "原件缺失或核验失败" in text and "【缺拍】" in text
    wrong = jpeg((19, 60, 95))
    path.write_bytes(wrong)
    word(False)
    damaged = read()
    assert e.post(op("correct", first), json={"reason": "旧页"}).status_code == 409
    for c in (t, ss):
        assert c.post(op("correct"), json={"reason": "无权"}).status_code == 403
    path.write_bytes(raw)
    assert e.post(op("correct", damaged), json={"reason": "已恢复"}).status_code == 409
    path.write_bytes(wrong)
    draft = _ok(e.post(op("correct"), json={"reason": "错置原件"}))
    assert draft["correcting"] and draft["status"] == "draft"
    assert [p["media_id"] for p in draft["photos"]] == [p["media_id"] for p in first["photos"] if p["media_id"] != mid]
    assert draft["versions"][0]["result"] == "原登记"
    assert t.post(op("ready"), json={"note": "不可忽略异常"}).status_code == 400
    assert t.post(op("photos/attach"), json={"media_ids": [mid], "shot": "overview"}).status_code == 400
    assert t.post(op("photos"), data={"shot": "overview"}, files={"files": ("same.jpg", raw)}).status_code == 400
    assert path.read_bytes() == wrong
    new = _ok(t.post(op("photos"), data={"shot": "overview", "place": "3#墩"},
                     files={"files": ("new.jpg", jpeg((42, 17, 93)))}))
    assert new["check"]["complete"] and new["photos"][-1]["media_id"] != mid
    _ok(t.post(op("ready"), json={}))
    _ok(t.post(op("submit"), json={}))
    assert e.post(op("result"), json=dict(result="passed")).status_code == 400
    _ok(e.post(op("result"), json=dict(result="passed", note="已核补拍")))
    assert path.read_bytes() == wrong and _row("media", mid) == m
    path.write_bytes(raw)
    old, now = read()["versions"]
    archived = next(p for p in old["photos"] if p["media_id"] == mid)
    assert archived["valid"] and archived["archived_valid"] is False
    assert now["result"] == "已核补拍" and all(p["archived_valid"] for p in now["photos"])
    word(True)
    assert "归档时核验失败" in _docx(e.get(url + "/docx"))[0]


def test_recheck_at_submission_and_result(world):
    t, e = login("tech1"), login("eng")
    url, rec, m, path = _prepare(t, e, "ready")
    raw = path.read_bytes()
    try:
        path.write_bytes(b"")
        assert t.post(url + "/submit", json={}).status_code == 409
        path.write_bytes(raw)
        _ok(t.post(url + "/submit", params={"version": rec["version"]}, json={}))
        path.write_bytes(b"")
        assert e.post(url + "/result", json={"result": "passed"}).status_code == 409
        assert _ok(e.post(url + "/result", json={"result": "rejected", "note": "核原件"}))["status"] == "rejected"
        _ok(t.post(url + "/reopen"))
        assert t.post(url + "/ready", json={"note": "原图缺失"}).status_code == 400
        assert t.post(url + "/analyze", json={}).status_code == 409
    finally:
        path.write_bytes(raw)


def test_missing_author_identity_cannot_confirm_gate(world):
    t, e = login("tech1"), login("eng")
    url, rec, m, _ = _prepare(t, e)
    def gate():
        return _cond(_ok(e.get("/api/gate/A1030")), "rebar_conceal")
    with closing(db.connect()) as c:
        c.execute("UPDATE conceal_records SET unit_role=NULL,unit_company=NULL WHERE id=?", (rec["id"],))
        # 旧单仍有原件身份时按当时归属查证。
        before = gate()
        assert before["effective"] == "ready"
        c.execute("UPDATE media SET unit_company='乙' WHERE id=?", (m["id"],))
        assert gate()["locked"]
        c.execute("UPDATE media SET unit_role=NULL,unit_company=NULL")
        assert t.get(url).status_code == 403
        assert _ok(e.get(url))["can"]["correct"]
        after = gate()
        assert after["locked"] and after["effective"] != "ready"
        assert after["evidence_version"] != before["evidence_version"]


def test_tech_reassignment_and_legacy_owner(world):
    t, e, a = login("tech1"), login("eng"), login("admin")
    url, first, m, _ = _prepare(t, e)
    draft = _ok(t.post("/api/conceal", json=dict(part="3#墩", template_key="rebar")))
    tech = world["users"]["tech1"]
    assert _row("conceal_records", first["id"])["unit_company"] == "甲"
    def switch(company):
        _ok(a.put(f"/api/users/{tech}", json=dict(username="tech1", name="张工", role="tech", company=company, wbs_scope="3#墩")))
        return login("tech1")
    def denied(c):
        assert _ok(c.get("/api/conceal"))["records"] == []
        assert c.get(url).status_code == 403 and c.get(url + "/docx").status_code == 403
        assert c.get("/api/conceal/docx", params={"part": "3#墩"}).status_code == 404
        assert c.get("/api/conceal/candidates", params={"part": "3#墩", "record_id": first["id"]}).status_code == 403
        assert c.post(f"/api/conceal/{draft['id']}/photos", files={"files": ("x.jpg", jpeg())}).status_code == 403
        assert c.get(f"/api/media/{m['id']}/file").status_code == 403
        assert e.get(url).is_success and e.get(url + "/docx").is_success
    moved = switch("乙")
    denied(moved)
    with closing(db.connect()) as c:
        c.execute("UPDATE conceal_records SET unit_company=NULL,unit_role=NULL")
    denied(moved)
    restored = switch("甲")
    assert restored.get(url).is_success
    assert restored.get(f"/api/conceal/{draft['id']}").status_code == 403
    assert e.get(f"/api/conceal/{draft['id']}").is_success


def test_old_schema_migration_preserves_snapshot():
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE conceal_records(id INTEGER PRIMARY KEY, photos_json TEXT, missing_json TEXT)")
        conn.execute("INSERT INTO conceal_records VALUES(1,?,?)", ('[{"media_id":123}]', '{"complete":true}'))
        for _ in range(2):
            router.migrate(conn)
        row = dict(conn.execute("SELECT * FROM conceal_records").fetchone())
        assert row["unit_company"] is None and row["unit_role"] is None
        assert row["photos_json"] == '[{"media_id":123}]' and row["missing_json"] == '{"complete":true}'



def test_upgrade_v16_restore_legacy_and_correct(world):
    """真实升级函数只对本测试临时库执行。旧单不按现账号回填，也不接受无摘要原件。"""
    t, e = login("tech1"), login("eng")
    url, rec, m, path = _prepare(t, e)
    rid = rec["id"]
    stem = settings.db_path.name + f".v16-before-v{db.SCHEMA_VERSION}-*.bak"
    backups = set(settings.db_path.parent.glob(stem))
    with closing(db.connect()) as c:
        row = _row("conceal_records", rid)
        legacy = db.loads(row["photos_json"])
        for p in legacy:
            del p["sha256"]
        c.execute("UPDATE conceal_records SET photos_json=? WHERE id=?", (db.dumps(legacy), rid))
        for col in ("unit_role", "unit_company"):
            c.execute("ALTER TABLE conceal_records DROP COLUMN " + col)
        c.execute("PRAGMA user_version=16")
    for _ in range(2):
        db._initialized = False
        db.init_db()
    added = set(settings.db_path.parent.glob(stem)) - backups
    assert len(added) == 1
    with closing(sqlite3.connect(added.pop())) as old:
        assert old.execute("PRAGMA user_version").fetchone()[0] == 16
        assert old.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        photos_json, missing_json = old.execute("SELECT photos_json,missing_json FROM conceal_records").fetchone()
    migrated = _row("conceal_records", rid)
    assert migrated["unit_company"] is None and migrated["unit_role"] is None
    assert migrated["missing_json"] == missing_json and migrated["photos_json"] == photos_json
    assert _ok(t.get(url))["check"]["complete"] and not _ok(e.get(url))["can"]["correct"]
    with closing(db.connect()) as c:
        assert not db.all_(c, "PRAGMA foreign_key_check")
        c.execute("UPDATE media SET sha256='' WHERE id=?", (m["id"],))
        assert not conceal.verified_snapshot(c, migrated)["complete"]
        invalid = _ok(e.get(url))
        assert invalid["can"]["correct"]
        _ok(e.post(url + "/correct", params={"version": invalid["version"]}, json={"reason": "历史摘要缺失"}))
        assert _row("media", m["id"])["sha256"] == "" and path.is_file()
        assert _ok(t.get(url))["versions"][0]["photos"][0]["archived_valid"] is False


def test_supervisor_photo_is_not_a_tech_export_or_edit_grant(world):
    t, e = login("tech1"), login("eng")
    rec = _ok(t.post("/api/conceal", json=dict(part="3#墩", template_key="rebar")))
    url = "/api/conceal/" + str(rec["id"])
    rec = _ok(e.post(url + "/photos", data={"shot": "overview"}, files={"files": ("engineer.jpg", jpeg((70, 15, 26)))}))
    mid = rec["photos"][0]["media_id"]
    p = _ok(t.get(url))["photos"][0]
    assert p["restricted"] and not p["url"] and not p["thumb"]
    assert t.get(f"/api/media/{mid}/file").status_code == 403
    assert t.delete(url + f"/photos/{mid}").status_code == 403
    assert t.put(url + f"/photos/{mid}", json={"shot": "spacing"}).status_code == 403
    assert _docx(t.get(url + "/docx"))[1] == 0
    assert _docx(e.get(url + "/docx"))[1] == 1
    assert e.delete(url + f"/photos/{mid}").is_success


def test_verified_word_ignores_derivative_and_reads_original_once(world, monkeypatch):
    t, e = login("tech1"), login("eng")
    url, rec, m, _ = _prepare(t, e)
    expected = media.thumbnail_bytes(m)
    stale = jpeg((10, 100, 60))
    for col in ("thumb", "ai_file"):
        path = settings.media_dir / m[col]
        assert path.resolve().is_relative_to(settings.media_dir.resolve())
        path.write_bytes(stale)
    assert e.get(f"/api/media/{m['id']}/thumb").content == expected
    assert t.get(f"/api/media/{m['id']}/file").content == media.thumbnail_bytes(m, full=True)
    calls = []
    checked = media._checked_image

    def count(source, edge=0):
        calls.append((source["id"], edge))
        return checked(source, edge)

    monkeypatch.setattr(media, "_checked_image", count)
    result = e.get(url + "/docx")
    doc = Document(io.BytesIO(result.content))
    blobs = [p.blob for p in doc.part.package.parts if p.content_type.startswith("image/")]
    assert expected in blobs and stale not in blobs
    assert sorted(calls) == sorted((p["media_id"], media.THUMB_EDGE) for p in rec["photos"])
