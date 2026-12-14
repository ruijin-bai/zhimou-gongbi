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
