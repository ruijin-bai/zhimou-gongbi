"""分离模式只在临时目录验证，不依赖本机数据。"""
import hashlib
import os
import sqlite3
import zipfile
from contextlib import closing

import pytest

from app import storage
from tools import launch


@pytest.fixture
def layout(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "ROOT", tmp_path / "repo")
    monkeypatch.setattr(storage, "HOME", tmp_path / "data")
    monkeypatch.setattr(storage, "BACKUPS", tmp_path / "backup")
    storage.ROOT.mkdir()
    (storage.ROOT / ".zb-separated").touch()
    for role in ("demo", "real", "dev"):
        target = storage.folder(role)
        target.mkdir(parents=True)
        (target / ".zb-role").write_text(role)
        with closing(sqlite3.connect(target / "zhimou.db")) as c:
            c.execute("CREATE TABLE projects(code, config_json)")
            c.execute("INSERT INTO projects VALUES (?, ?)", ("SITE", "{}") if role == "real"
                      else ("SIM-ROAD", '{"simulation":true}'))
            c.commit()
    demo = storage.folder("demo")
    archive = demo.parent / "标准演示数据.zip"
    with zipfile.ZipFile(archive, "x") as z:
        z.write(demo / "zhimou.db", "zhimou.db")
        z.writestr("media/test.jpg", b"test")
    archive.with_suffix(".sha256").write_text(hashlib.sha256(archive.read_bytes()).hexdigest())
    monkeypatch.setitem(launch.PORTS, "demo", 0)
    return demo


def test_forbid_wrong_target(layout):
    for path in (storage.folder("real"), storage.folder("real") / "media", layout,
                 storage.BACKUPS / "snapshot", storage.ROOT / "data"):
        with pytest.raises(ValueError):
            storage.guard_target(path, "dev")
    assert storage.guard_target(storage.folder("dev"), "dev") == storage.folder("dev")
    with pytest.raises(ValueError):
        storage.verify_db(storage.folder("real"), "demo")
    with pytest.raises(ValueError):
        storage.verify_db(layout, "real")


def test_no_empty_database(layout):
    (layout / ".zb-role").write_text("real")
    with pytest.raises(ValueError):
        storage.require("demo")
    (layout / ".zb-role").write_text("demo")
    (layout / "zhimou.db").unlink()
    with pytest.raises(ValueError):
        storage.require("demo")
    assert not (layout / "zhimou.db").exists()


@pytest.mark.parametrize("role,provider", [("dev", "mock"), ("demo", "disabled")])
def test_offline(layout, monkeypatch, role, provider):
    monkeypatch.setattr(os, "environ", {"ZB_SMTP_PASSWORD": "dummy", "ZB_AI_API_KEYS": "dummy",
                                       "ZB_ENV_FILE": "wrong", "ZB_WEBHOOK_URL": "dummy"})
    assert launch.prepare(role) == storage.folder(role)
    assert os.environ["ZB_SCHEDULER"] == "0" and os.environ["ZB_AI_PROVIDER"] == provider
    assert os.environ["ZB_ENV_FILE"] == os.devnull and "dummy" not in os.environ.values()


def test_restore_and_rollback_guard(layout):
    (layout / "before").touch()
    with launch.demo_lock(), pytest.raises(ValueError):
        launch.restore()
    assert (layout / "before").exists()
    launch.restore()
    assert (layout / "media/test.jpg").read_bytes() == b"test"
    assert not (layout / "before").exists()
    assert len(list(storage.BACKUPS.rglob("before"))) == 1
    for role in ("real", "dev"):
        assert not (storage.require(role) / "media/test.jpg").exists()


def test_bad_archive_keeps_current(layout):
    (layout.parent / "标准演示数据.sha256").write_text("mismatch")
    with pytest.raises(ValueError):
        launch.restore()
    assert storage.require("demo") == layout
    assert not storage.BACKUPS.exists()


def test_disabled_blocks_dispatch(monkeypatch):
    from app.ai import client
    monkeypatch.setattr(client.settings, "ai_provider", "disabled")
    with pytest.raises(client.AIError):
        client._dispatch("core", lambda *_: pytest.fail("unexpected network"), [], [0])


def test_newer_db_never_relabelled(tmp_path, monkeypatch):
    from app import db
    monkeypatch.setattr(db.settings, "data_dir", tmp_path)
    monkeypatch.setattr(db, "_initialized", False)
    with closing(sqlite3.connect(db.settings.db_path)) as c:
        c.execute(f"PRAGMA user_version={db.SCHEMA_VERSION + 1}")
    before = db.settings.db_path.read_bytes()
    with pytest.raises(ValueError, match="版本"):
        db.init_db()
    assert not db._initialized and before == db.settings.db_path.read_bytes()


@pytest.mark.parametrize("fault", ["future", "missing", "altered", "thumb", "foreign_key", "drive", "voice", "dm", "none"])
def test_standard_content_before_switch(layout, fault):
    from app import db
    (layout / "keep").touch()
    source = layout.parent / "synthetic.db"
    raw = b"synthetic-photo"
    with closing(sqlite3.connect(source)) as c:
        c.execute("CREATE TABLE projects(code PRIMARY KEY, config_json)")
        c.execute("INSERT INTO projects VALUES ('SIM-ROAD', '{\"simulation\":true}')")
        c.execute("CREATE TABLE media(file,ai_file,thumb,sha256)")
        c.execute("INSERT INTO media VALUES ('a.jpg','a.jpg','t.jpg',?)", (hashlib.sha256(raw).hexdigest(),))
        if fault == "future":
            c.execute(f"PRAGMA user_version={db.SCHEMA_VERSION + 1}")
        if fault == "foreign_key":
            c.execute("CREATE TABLE extra(code REFERENCES projects(code))")
            c.execute("INSERT INTO extra VALUES ('UNKNOWN')")
        if fault == "drive":
            c.execute("CREATE TABLE drive_files(path,deleted_at,size)")
            c.execute("INSERT INTO drive_files VALUES ('drive/1/a.txt',NULL,8)")
        if fault == "voice":
            c.execute("CREATE TABLE voice_pending(audio_file)")
            c.execute("INSERT INTO voice_pending VALUES ('voice/a.wav')")
        if fault == "dm":
            c.execute("CREATE TABLE dm_files(file,thumb)")
            c.execute("INSERT INTO dm_files VALUES ('dm/img.jpg','dm/s.jpg')")
        c.commit()
    archive = layout.parent / "标准演示数据.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.write(source, "zhimou.db")
        if fault != "missing":
            z.writestr("media/a.jpg", b"tampered" if fault == "altered" else raw)
        if fault != "thumb":
            z.writestr("media/t.jpg", b"thumbnail")
    archive.with_suffix(".sha256").write_text(hashlib.sha256(archive.read_bytes()).hexdigest())
    if fault == "none":
        launch.restore()
        assert (layout / "media/a.jpg").read_bytes() == raw
        assert len(list(storage.BACKUPS.rglob("keep"))) == 1
        return
    with pytest.raises(ValueError):
        launch.restore()
    assert (layout / "keep").exists() and not storage.BACKUPS.exists()
