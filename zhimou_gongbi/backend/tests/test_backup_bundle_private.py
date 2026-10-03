"""Private-root backup contract: only synthetic SQLite, bytes and PG stubs."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile

import pytest

from tools import backup_bundle as bundle


def args(database, uploads, archive, effects=None, **overrides):
    values = dict(database_url=f"sqlite:///{database.as_posix()}", uploads_dir=str(uploads),
                  effect_attachments_dir=str(effects) if effects is not None else None,
                  out=str(archive), archive=str(archive), docker_container=None, yes=True)
    values.update(overrides)
    return argparse.Namespace(**values)


def source(tmp_path, *, private=True):
    root = tmp_path / "s"
    root.mkdir()
    database, uploads, effects, archive = (root / name for name in ("db", "u", "e", "bundle.tgz"))
    uploads.mkdir()
    effects.mkdir()
    (uploads / "same.bin").write_bytes(b"SYNTHETIC-FIELD-PHOTO")
    (effects / "p").mkdir()
    receipt = b"SYNTHETIC-RECEIPT-USD5-ONLY"
    (effects / "p" / "bill.pdf").write_bytes(receipt)
    (effects / "same.bin").write_bytes(b"SYNTHETIC-PRIVATE-SECOND-FILE")
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE synthetic_state (value TEXT)")
        db.execute("INSERT INTO synthetic_state VALUES ('at-backup')")
        db.execute("CREATE TABLE synthetic_attachments (storage_key TEXT, byte_sha256 TEXT)")
        db.execute("INSERT INTO synthetic_attachments VALUES (?, ?)",
                   ("p/bill.pdf", hashlib.sha256(receipt).hexdigest()))
    options = args(database, uploads, archive, effects if private else None)
    assert bundle.create(options) == 0
    return options, database, uploads, effects, archive


def archive_items(archive):
    with tarfile.open(archive, "r:gz") as tar:
        return [(member.name, tar.extractfile(member).read()) for member in tar.getmembers()]


def write_archive(archive, items):
    with tarfile.open(archive, "w:gz") as tar:
        for name, data in items:
            member = tarfile.TarInfo(name)
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))


def altered(archive, mutation):
    items = archive_items(archive)
    index = next(i for i, item in enumerate(items) if item[0] == bundle.MANIFEST_NAME)
    manifest = json.loads(items[index][1])
    if mutation == "missing":
        items = [item for item in items if item[0] != "effect-attachments/p/bill.pdf"]
    elif mutation == "bytes":
        items = [(name, b"x" * len(data) if name == "effect-attachments/p/bill.pdf" else data) for name, data in items]
    elif mutation == "duplicate-member":
        items.append(items[0])
    elif mutation == "extra-member":
        items.append(("uploads/undeclared.bin", b"UNDECLARED-SYNTHETIC"))
    elif mutation == "escape-member":
        items.append(("../outside.bin", b"SYNTHETIC-ESCAPE"))
    else:
        if mutation == "duplicate-entry":
            manifest["roots"]["effect_attachments"]["files"].append(manifest["roots"]["effect_attachments"]["files"][0])
        elif mutation == "escape-entry":
            manifest["roots"]["effect_attachments"]["files"][0]["path"] = "../outside.bin"
        elif mutation == "absolute-entry":
            manifest["roots"]["effect_attachments"]["files"][0]["path"] = "/outside.bin"
        elif mutation == "windows-entry":
            manifest["roots"]["effect_attachments"]["files"][0]["path"] = "C:/outside.bin"
        elif mutation == "unc-entry":
            manifest["roots"]["effect_attachments"]["files"][0]["path"] = "\\\\synthetic.invalid\\share"
        elif mutation == "windows-dotdot":
            manifest["roots"]["effect_attachments"]["files"][0]["path"] = ".. /outside.bin"
        elif mutation == "windows-alias":
            manifest["roots"]["effect_attachments"]["files"][0]["path"] = "p/bill.pdf."
        elif mutation == "windows-device":
            manifest["roots"]["effect_attachments"]["files"][0]["path"] = "NUL.pdf"
        elif mutation == "bool-bytes":
            manifest["database_dump"]["bytes"] = True
        elif mutation == "unknown-root":
            manifest["roots"]["unknown"] = manifest["roots"].pop("effect_attachments")
        elif mutation == "wrong-prefix":
            manifest["roots"]["effect_attachments"]["archive_prefix"] = "uploads"
        elif mutation == "legacy-conflict":
            manifest["files"] = []
        elif mutation == "unsupported-version":
            manifest["schema_version"] = 3
        elif mutation == "bool-version":
            manifest["schema_version"] = True
        else:
            raise AssertionError(mutation)
        items[index] = (bundle.MANIFEST_NAME, json.dumps(manifest).encode())
    target = archive.with_name("bad.tgz")
    write_archive(target, items)
    return target


def test_v2_restores_each_private_namespace(tmp_path, capsys):
    options, _, _, _, archive = source(tmp_path)
    assert bundle.verify(options) == 0
    manifest = bundle._read_manifest(archive)
    assert manifest["schema_version"] == 2
    assert set(manifest["roots"]) == {"uploads", "effect_attachments"}
    assert manifest["files"] == manifest["roots"]["uploads"]["files"]
    assert len(manifest["roots"]["effect_attachments"]["files"]) == 2
    target = tmp_path / "t"
    target.mkdir()
    database, uploads, effects = (target / name for name in ("db", "u", "e"))
    assert bundle.restore(args(database, uploads, archive, effects)) == 0
    assert (uploads / "same.bin").read_bytes() == b"SYNTHETIC-FIELD-PHOTO"
    assert (effects / "same.bin").read_bytes() == b"SYNTHETIC-PRIVATE-SECOND-FILE"
    with sqlite3.connect(database) as db:
        key, expected_sha = db.execute("SELECT * FROM synthetic_attachments").fetchone()
        assert db.execute("SELECT value FROM synthetic_state").fetchone() == ("at-backup",)
    assert hashlib.sha256((effects / key).read_bytes()).hexdigest() == expected_sha
    assert "业务一致性" in capsys.readouterr().out


def test_v2_preserves_unique_pre_restore_copies(tmp_path):
    _, _, _, _, archive = source(tmp_path)
    root = tmp_path / "t"
    root.mkdir()
    database, uploads, effects = (root / name for name in ("db", "u", "e"))
    uploads.mkdir(); effects.mkdir()
    (uploads / "same.bin").write_bytes(b"BEFORE-FIELD")
    (effects / "same.bin").write_bytes(b"BEFORE-PRIVATE")
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE previous_state (value TEXT)")
        db.execute("INSERT INTO previous_state VALUES ('before-restore')")
    prior = root / "u.pre-restore-previous"
    prior.mkdir()
    (prior / "keep.bin").write_bytes(b"EARLIER-ROLLBACK")
    assert bundle.restore(args(database, uploads, archive, effects)) == 0
    snapshots = [path for path in root.glob("u.pre-restore-*") if path != prior]
    assert len(snapshots) == 1 and (snapshots[0] / "same.bin").read_bytes() == b"BEFORE-FIELD"
    effects_pre = list(root.glob("e.pre-restore-*"))
    assert len(effects_pre) == 1 and (effects_pre[0] / "same.bin").read_bytes() == b"BEFORE-PRIVATE"
    database_pre = list(root.glob("db.pre-restore-*"))
    assert len(database_pre) == 1
    with sqlite3.connect(database_pre[0]) as db:
        assert db.execute("SELECT value FROM previous_state").fetchone() == ("before-restore",)
    assert (prior / "keep.bin").read_bytes() == b"EARLIER-ROLLBACK"


@pytest.mark.parametrize("mutation", ["missing", "bytes", "duplicate-member", "extra-member", "escape-member",
    "duplicate-entry", "escape-entry", "absolute-entry", "windows-entry", "unc-entry", "windows-dotdot",
    "windows-alias", "windows-device", "bool-bytes",
    "unknown-root", "wrong-prefix", "legacy-conflict", "unsupported-version", "bool-version"])
def test_bad_archives_fail_before_target_writes(tmp_path, mutation):
    _, _, _, _, archive = source(tmp_path)
    bad = altered(archive, mutation)
    target = tmp_path / "target-must-not-exist"
    options = args(target / "db", target / "u", bad, target / "e")
    assert bundle.verify(options) == 2
    assert bundle.restore(options) == 2
    assert not target.exists()


def test_corrupt_restore_preserves_existing_targets(tmp_path):
    _, _, _, _, archive = source(tmp_path)
    bad = altered(archive, "bytes")
    target = tmp_path / "t"
    target.mkdir()
    database, uploads, effects = (target / name for name in ("db", "u", "e"))
    database.write_bytes(b"SYNTHETIC-EXISTING-DB-NOT-OPENED")
    uploads.mkdir(); effects.mkdir()
    (uploads / "keep").write_bytes(b"UNCHANGED-U")
    (effects / "keep").write_bytes(b"UNCHANGED-E")
    assert bundle.restore(args(database, uploads, bad, effects)) == 2
    assert database.read_bytes() == b"SYNTHETIC-EXISTING-DB-NOT-OPENED"
    assert (uploads / "keep").read_bytes() == b"UNCHANGED-U"
    assert (effects / "keep").read_bytes() == b"UNCHANGED-E"
    assert sorted(path.name for path in target.iterdir()) == ["db", "e", "u"]


@pytest.mark.parametrize("member_type", [tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.DIRTYPE, tarfile.FIFOTYPE])
def test_archive_links_and_special_files_fail(tmp_path, member_type):
    _, _, _, _, archive = source(tmp_path)
    bad = archive.with_name("link.tgz")
    items = archive_items(archive)
    with tarfile.open(bad, "w:gz") as tar:
        for name, data in items:
            member = tarfile.TarInfo(name)
            if name == "effect-attachments/p/bill.pdf":
                member.type = member_type
                member.linkname = "../synthetic-outside"
                tar.addfile(member)
            else:
                member.size = len(data)
                tar.addfile(member, io.BytesIO(data))
    target = tmp_path / "t"
    options = args(target / "db", target / "u", bad, target / "e")
    assert bundle.verify(options) == 2 and bundle.restore(options) == 2
    assert not target.exists()


def test_duplicate_manifest_json_fields_fail(tmp_path):
    _, _, _, _, archive = source(tmp_path)
    items = archive_items(archive)
    bad = archive.with_name("duplicate-json.tgz")
    changed = []
    for name, data in items:
        if name == bundle.MANIFEST_NAME:
            data = b'{"schema_version":2,' + data.strip()[1:]
        changed.append((name, data))
    write_archive(bad, changed)
    target = tmp_path / "t"
    options = args(target / "db", target / "u", bad, target / "e")
    assert bundle.verify(options) == 2 and bundle.restore(options) == 2
    assert not target.exists()


@pytest.mark.parametrize("relation", ["same", "effect-inside", "upload-inside"])
def test_v2_rejects_overlapping_roots(tmp_path, relation):
    options, database, uploads, effects, archive = source(tmp_path)
    target = tmp_path / "t"
    target.mkdir()
    if relation == "same": target_u = target_e = target / "shared"
    elif relation == "effect-inside": target_u, target_e = target / "u", target / "u" / "e"
    else: target_u, target_e = target / "e" / "u", target / "e"
    assert bundle.restore(args(target / "db", target_u, archive, target_e)) == 2
    assert not list(target.iterdir())
    options.out = str(tmp_path / "overlap.tgz")
    options.effect_attachments_dir = str(uploads)
    assert bundle.create(options) == 2
    assert not Path(options.out).exists()
    assert database.exists() and effects.exists()


def test_v2_requires_obtainable_private_root(tmp_path, capsys):
    options, _, _, effects, archive = source(tmp_path)
    options.out = str(tmp_path / "missing.tgz")
    options.effect_attachments_dir = str(tmp_path / "missing-root")
    assert bundle.create(options) == 2 and not Path(options.out).exists()
    target = tmp_path / "t"
    options = args(target / "db", target / "u", archive)
    assert bundle.restore(options) == 2 and not target.exists()
    assert effects.is_dir()
    assert "--effect-attachments-dir" in capsys.readouterr().out


def test_v1_warns_and_leaves_private_root_untouched(tmp_path, capsys):
    options, _, _, _, archive = source(tmp_path, private=False)
    assert bundle.verify(options) == 0
    assert "schema_version" not in bundle._read_manifest(archive)
    target = tmp_path / "t"
    target.mkdir()
    effects = target / "private"
    effects.mkdir()
    (effects / ".env").write_bytes(b"SYNTHETIC-NOT-READ")
    assert bundle.restore(args(target / "db", target / "u", archive, effects)) == 0
    assert (effects / ".env").read_bytes() == b"SYNTHETIC-NOT-READ"
    assert sorted(path.name for path in effects.iterdir()) == [".env"]
    assert bundle.LEGACY_NOTICE in capsys.readouterr().out


def test_v1_missing_file_is_not_silently_skipped(tmp_path):
    _, _, _, _, archive = source(tmp_path, private=False)
    bad = archive.with_name("bad.tgz")
    write_archive(bad, [(name, data) for name, data in archive_items(archive) if not name.startswith("uploads/")])
    target = tmp_path / "t"
    assert bundle.verify(args(target / "db", target / "u", bad)) == 2
    assert bundle.restore(args(target / "db", target / "u", bad)) == 2
    assert not target.exists()


def test_no_yes_or_cross_engine_has_no_target_writes(tmp_path):
    _, _, _, _, archive = source(tmp_path)
    target = tmp_path / "t"
    assert bundle.restore(args(target / "db", target / "u", archive, target / "e", yes=False)) == 3
    assert bundle.restore(args(target / "db", target / "u", archive, target / "e",
                               database_url="postgresql://synthetic@127.0.0.1/synthetic")) == 2
    assert not target.exists()


def test_source_env_and_links_are_not_read(tmp_path, monkeypatch):
    options, _, uploads, _, _ = source(tmp_path)
    options.out = str(tmp_path / "env.tgz")
    (uploads / ".env").write_bytes(b"SYNTHETIC-ENV-MUST-NOT-BE-READ")
    original = Path.open
    def guarded(path, *positional, **keyword):
        if path.name == ".env": raise AssertionError("synthetic env was read")
        return original(path, *positional, **keyword)
    monkeypatch.setattr(Path, "open", guarded)
    assert bundle.create(options) == 2 and not Path(options.out).exists()


def test_source_link_is_rejected(tmp_path):
    options, _, uploads, _, _ = source(tmp_path)
    options.out = str(tmp_path / "link.tgz")
    outside = tmp_path / "outside"
    outside.write_bytes(b"SYNTHETIC-OUTSIDE")
    try:
        (uploads / "linked.bin").symlink_to(outside)
    except OSError:
        pytest.skip("test account cannot create a synthetic symlink")
    assert bundle.create(options) == 2 and not Path(options.out).exists()


@pytest.mark.parametrize("root", ["https://synthetic.invalid/private", "\\\\synthetic.invalid\\share", "//synthetic.invalid/share"])
def test_remote_private_roots_fail_without_lookup(tmp_path, monkeypatch, root):
    options, _, _, _, _ = source(tmp_path)
    options.out = str(tmp_path / "remote.tgz")
    options.effect_attachments_dir = root
    original = Path.is_dir
    def is_dir(path):
        if "synthetic.invalid" in str(path): raise AssertionError("remote filesystem lookup")
        return original(path)
    monkeypatch.setattr(Path, "is_dir", is_dir)
    assert bundle.create(options) == 2 and not Path(options.out).exists()


@pytest.mark.parametrize("container", [None, "synthetic-stub-only"])
@pytest.mark.parametrize("returncode", [1, 2, 7])
def test_pg_nonzero_is_failure_without_processes(tmp_path, monkeypatch, container, returncode):
    calls = []
    dump = tmp_path / "dump"
    dump.write_bytes(b"SYNTHETIC-PG-DUMP")
    def run(command, **kwargs):
        restoring = "pg_restore" in command or "pg_restore" in command[0]
        if restoring: calls.append(command)
        stdout = hashlib.sha256(dump.read_bytes()).hexdigest().encode() if "sha256sum" in command else b""
        return subprocess.CompletedProcess(command, returncode if restoring else 0, stdout=stdout, stderr=b"SYNTHETIC-RESTORE-FAILURE")
    monkeypatch.setattr(bundle.subprocess, "run", run)
    monkeypatch.setattr(bundle.shutil, "which", lambda _: "synthetic-pg_restore")
    with pytest.raises(RuntimeError):
        bundle._pg_restore_from("postgresql://synthetic@127.0.0.1/synthetic", dump, container)
    assert "--exit-on-error" in calls[-1]


def test_pg_cli_failure_never_reports_restored(tmp_path, monkeypatch, capsys):
    _, _, _, _, archive = source(tmp_path)
    items = archive_items(archive)
    index = next(i for i, item in enumerate(items) if item[0] == bundle.MANIFEST_NAME)
    manifest = json.loads(items[index][1]); manifest["engine"] = "postgresql"
    items[index] = (bundle.MANIFEST_NAME, json.dumps(manifest).encode())
    pg_archive = archive.with_name("pg.tgz")
    write_archive(pg_archive, items)
    target = tmp_path / "t"
    target.mkdir()
    uploads, effects = target / "u", target / "e"
    uploads.mkdir(); effects.mkdir()
    (uploads / "same.bin").write_bytes(b"UNCHANGED-U")
    (effects / "same.bin").write_bytes(b"UNCHANGED-E")
    def run(command, **kwargs):
        if "pg_dump" in command[0]:
            kwargs["stdout"].write(b"SYNTHETIC-PRE-RESTORE-DUMP")
            return subprocess.CompletedProcess(command, 0, stderr=b"")
        return subprocess.CompletedProcess(command, 1, stderr=b"SYNTHETIC-RESTORE-FAILURE")
    monkeypatch.setattr(bundle.subprocess, "run", run)
    monkeypatch.setattr(bundle.shutil, "which", lambda name: "synthetic-" + name)
    capsys.readouterr()
    options = args(target / "db", uploads, pg_archive, effects,
                   database_url="postgresql://synthetic@127.0.0.1/synthetic")
    assert bundle.restore(options) == 2
    output = capsys.readouterr().out
    assert "未报告成功" in output and "已恢复数据库" not in output
    assert (uploads / "same.bin").read_bytes() == b"UNCHANGED-U"
    assert (effects / "same.bin").read_bytes() == b"UNCHANGED-E"
    assert len(list(target.glob("u.pre-restore-*"))) == 1
    assert len(list(target.glob("e.pre-restore-*"))) == 1


def test_create_never_overwrites_archive_or_captures_it(tmp_path):
    options, _, uploads, _, archive = source(tmp_path)
    before = archive.read_bytes()
    assert bundle.create(options) == 2 and archive.read_bytes() == before
    options.out = str(uploads / "self.tgz")
    assert bundle.create(options) == 2 and not Path(options.out).exists()


def test_main_cli_v2_synthetic_roundtrip(tmp_path, monkeypatch):
    _, database, uploads, effects, _ = source(tmp_path)
    archive = tmp_path / "cli.tgz"
    monkeypatch.setattr(sys, "argv", ["backup_bundle", "create", "--database-url", f"sqlite:///{database.as_posix()}",
        "--uploads-dir", str(uploads), "--effect-attachments-dir", str(effects), "--out", str(archive)])
    assert bundle.main() == 0
    monkeypatch.setattr(sys, "argv", ["backup_bundle", "verify", "--archive", str(archive)])
    assert bundle.main() == 0
    target = tmp_path / "r"
    monkeypatch.setattr(sys, "argv", ["backup_bundle", "restore", "--database-url", f"sqlite:///{(target / 'db').as_posix()}",
        "--uploads-dir", str(target / "u"), "--effect-attachments-dir", str(target / "e"), "--archive", str(archive), "--yes"])
    assert bundle.main() == 0
    assert (target / "e" / "p" / "bill.pdf").read_bytes() == (effects / "p" / "bill.pdf").read_bytes()


def replace_dump(archive, raw):
    items = archive_items(archive)
    result = []
    for name, data in items:
        if name == bundle.DB_DUMP_NAME:
            data = raw
        elif name == bundle.MANIFEST_NAME:
            manifest = json.loads(data)
            manifest["database_dump"].update(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
            data = json.dumps(manifest).encode()
        result.append((name, data))
    bad = archive.with_name("bad-db.tgz")
    write_archive(bad, result)
    return bad


@pytest.mark.parametrize("corruption", ["not-sqlite", "truncated-header", "bad-page"])
def test_signed_bad_sqlite_has_zero_target_writes(tmp_path, corruption):
    _, _, _, _, archive = source(tmp_path)
    if corruption == "not-sqlite": raw = b"SYNTHETIC-NONSQLITE-DUMP"
    elif corruption == "truncated-header": raw = b"SQLite format 3\x00" + b"\x00" * 16
    else:
        raw = bytearray(next(data for name, data in archive_items(archive) if name == bundle.DB_DUMP_NAME))
        raw[4096] = 255
        raw = bytes(raw)
    bad = replace_dump(archive, raw)
    target = tmp_path / "t"
    target.mkdir()
    (target / "u").mkdir(); (target / "e").mkdir()
    (target / "u" / "keep").write_bytes(b"KEEP-U")
    (target / "e" / "keep").write_bytes(b"KEEP-E")
    (target / "db").write_bytes(b"UNCHANGED-TARGET-NOT-OPENED")
    before = {path.relative_to(target).as_posix(): path.read_bytes() for path in target.rglob("*") if path.is_file()}
    options = args(target / "db", target / "u", bad, target / "e")
    assert bundle.verify(options) == 2 and bundle.restore(options) == 2
    after = {path.relative_to(target).as_posix(): path.read_bytes() for path in target.rglob("*") if path.is_file()}
    assert before == after
    assert sorted(path.name for path in target.iterdir()) == ["db", "e", "u"]


def test_quiesced_wal_target_restores_logical_state(tmp_path):
    _, _, _, _, archive = source(tmp_path)
    live = tmp_path / "live"
    live_connection = sqlite3.connect(live)
    try:
        assert live_connection.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        live_connection.execute("PRAGMA wal_autocheckpoint=0")
        live_connection.execute("CREATE TABLE old_wal_state (value TEXT)")
        live_connection.execute("INSERT INTO old_wal_state VALUES ('committed-in-wal')")
        live_connection.commit()
        target = tmp_path / "t"
        target.mkdir()
        database = target / "db"
        for suffix in ("", "-wal", "-shm"):
            shutil.copy2(Path(str(live) + suffix), Path(str(database) + suffix))
    finally:
        live_connection.close()
    assert Path(str(database) + "-wal").stat().st_size > 0
    assert bundle.restore(args(database, target / "u", archive, target / "e")) == 0
    with sqlite3.connect(database) as restored:
        assert restored.execute("SELECT value FROM synthetic_state").fetchone() == ("at-backup",)
        assert restored.execute("SELECT name FROM sqlite_master WHERE name='old_wal_state'").fetchall() == []
        assert restored.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    wal = Path(str(database) + "-wal")
    assert not wal.exists() or wal.stat().st_size == 0


def test_live_wal_writer_is_refused_without_fact_changes(tmp_path, capsys):
    _, _, _, _, archive = source(tmp_path)
    target = tmp_path / "t"
    target.mkdir()
    database, uploads, effects = target / "db", target / "u", target / "e"
    uploads.mkdir(); effects.mkdir()
    (uploads / "same.bin").write_bytes(b"KEEP-U")
    (effects / "same.bin").write_bytes(b"KEEP-E")
    live = sqlite3.connect(database)
    try:
        live.execute("PRAGMA journal_mode=WAL")
        live.execute("CREATE TABLE ongoing_state (value TEXT)")
        live.execute("INSERT INTO ongoing_state VALUES ('committed-before')")
        live.commit()
        live.execute("BEGIN IMMEDIATE")
        live.execute("INSERT INTO ongoing_state VALUES ('uncommitted-owned-writer')")
        capsys.readouterr()
        assert bundle.restore(args(database, uploads, archive, effects)) == 2
        assert live.in_transaction
        assert live.execute("SELECT value FROM ongoing_state ORDER BY rowid").fetchall() == [("committed-before",), ("uncommitted-owned-writer",)]
        assert live.execute("SELECT name FROM sqlite_master WHERE name='synthetic_state'").fetchall() == []
        assert (uploads / "same.bin").read_bytes() == b"KEEP-U"
        assert (effects / "same.bin").read_bytes() == b"KEEP-E"
        assert "已恢复数据库" not in capsys.readouterr().out
    finally:
        live.rollback()
        live.close()


@pytest.mark.parametrize("conflict", ["parent-file", "target-dir", "db-parent-file"])
def test_target_type_conflict_precedes_all_writes(tmp_path, conflict):
    _, _, _, _, archive = source(tmp_path)
    target = tmp_path / "t"
    target.mkdir()
    database, uploads, effects = target / "db", target / "u", target / "e"
    uploads.mkdir(); effects.mkdir()
    (uploads / "same.bin").write_bytes(b"KEEP-U")
    (effects / "same.bin").write_bytes(b"KEEP-E")
    if conflict == "parent-file": (effects / "p").write_bytes(b"NOT-A-DIRECTORY")
    elif conflict == "target-dir": (uploads / "same.bin").unlink(); (uploads / "same.bin").mkdir()
    else:
        (target / "parent-file").write_bytes(b"NOT-A-DB-DIRECTORY")
        database = target / "parent-file" / "db"
    if conflict != "db-parent-file":
        with sqlite3.connect(database) as db:
            db.execute("CREATE TABLE before_state (value TEXT)")
            db.execute("INSERT INTO before_state VALUES ('never-restored')")
    before = {path.relative_to(target).as_posix(): path.read_bytes() for path in target.rglob("*") if path.is_file()}
    assert bundle.restore(args(database, uploads, archive, effects)) == 2
    after = {path.relative_to(target).as_posix(): path.read_bytes() for path in target.rglob("*") if path.is_file()}
    assert before == after
    assert not list(target.glob("*.pre-restore-*"))


@pytest.mark.parametrize("linked", ["database", "parent"])
def test_database_link_guard_without_os_privilege(tmp_path, monkeypatch, linked):
    options, _, _, _, archive = source(tmp_path)
    target = tmp_path / "t"
    database = target / "p" / "db"
    forbidden = database if linked == "database" else database.parent
    original = bundle._linked
    monkeypatch.setattr(bundle, "_linked", lambda path: path == forbidden or original(path))
    assert bundle.restore(args(database, target / "u", archive, target / "e")) == 2
    assert not target.exists()
    options.database_url = f"sqlite:///{database.as_posix()}"
    options.out = str(tmp_path / "never.tgz")
    assert bundle.create(options) == 2 and not Path(options.out).exists()


def pg_archive(archive):
    items = archive_items(archive)
    changed = []
    for name, data in items:
        if name == bundle.MANIFEST_NAME:
            manifest = json.loads(data); manifest["engine"] = "postgresql"
            data = json.dumps(manifest).encode()
        changed.append((name, data))
    result = archive.with_name("pg-safe.tgz")
    write_archive(result, changed)
    return result


@pytest.mark.parametrize("failure", ["dump-stderr", "restore-stderr", "cp-exception", "restore-exception", "sqlite-error"])
def test_failure_output_never_exposes_synthetic_secrets(tmp_path, monkeypatch, capsys, failure):
    options, database, _, _, archive = source(tmp_path)
    secret = "SYNTHETIC_PASSWORD_NEVER_PRINT"
    dsn = f"postgresql://synthetic:{secret}@127.0.0.1/synthetic"
    detail = "DETAIL: SYNTHETIC-PRIVATE-SQL-VALUES"
    bad_message = f"{dsn} {detail}".encode()
    target = tmp_path / "t"
    target.mkdir()
    if failure == "sqlite-error":
        database.write_bytes(b"SYNTHETIC-BAD-SQLITE-SOURCE")
        options.out = str(tmp_path / "never.tgz")
        capsys.readouterr()
        result = bundle.create(options)
    else:
        options = args(target / "db", target / "u", pg_archive(archive), target / "e",
                       database_url=dsn, docker_container="synthetic-stub-only" if failure == "cp-exception" else None)
        def run(command, **kwargs):
            is_dump = "pg_dump" in command or "pg_dump" in command[0]
            if is_dump:
                if failure == "dump-stderr": return subprocess.CompletedProcess(command, 7, stdout=b"", stderr=bad_message)
                kwargs["stdout"].write(b"SYNTHETIC-ONLY")
            elif command[:2] == ["docker", "cp"]:
                raise subprocess.CalledProcessError(8, [*command, dsn], output=bad_message, stderr=bad_message)
            elif "pg_restore" in command[0]:
                if failure == "restore-exception":
                    raise subprocess.CalledProcessError(9, command, output=bad_message, stderr=bad_message)
                return subprocess.CompletedProcess(command, 6, stdout=b"", stderr=bad_message)
            return subprocess.CompletedProcess(command, 0, stdout=b"", stderr=b"")
        monkeypatch.setattr(bundle.subprocess, "run", run)
        monkeypatch.setattr(bundle.shutil, "which", lambda name: "synthetic-" + name)
        capsys.readouterr()
        result = bundle.restore(options)
    captured = capsys.readouterr()
    assert result == 2
    assert secret not in captured.out + captured.err
    assert dsn not in captured.out + captured.err
    assert detail not in captured.out + captured.err
    assert "Traceback" not in captured.out + captured.err and "已恢复数据库" not in captured.out


@pytest.mark.parametrize("correct_hash", [True, False])
def test_container_uuid_hash_and_owned_cleanup(tmp_path, monkeypatch, correct_hash):
    dump = tmp_path / "dump"
    dump.write_bytes(b"SYNTHETIC-PG-PRIVATE-BYTES")
    calls = []
    expected = hashlib.sha256(dump.read_bytes()).hexdigest()
    def run(command, **kwargs):
        calls.append(command)
        stdout = ((expected if correct_hash else "0" * 64) + "  " + command[-1]).encode() if "sha256sum" in command else b""
        return subprocess.CompletedProcess(command, 0, stdout=stdout, stderr=b"")
    monkeypatch.setattr(bundle.subprocess, "run", run)
    for _ in range(2):
        if correct_hash:
            bundle._pg_restore_from("postgresql://synthetic@127.0.0.1/synthetic", dump, "synthetic-stub-only")
        else:
            with pytest.raises(RuntimeError):
                bundle._pg_restore_from("postgresql://synthetic@127.0.0.1/synthetic", dump, "synthetic-stub-only")
    directories = [command[-1] for command in calls if "mkdir" in command]
    assert len(directories) == 2 and directories[0] != directories[1]
    assert all(path.startswith("/tmp/zhimou-restore-") and len(path.split("-")[-1]) == 32 for path in directories)
    restores = [command for command in calls if "pg_restore" in command]
    assert len(restores) == (2 if correct_hash else 0)
    for directory in directories:
        filename = directory + "/database.dump"
        assert any(command[:2] == ["docker", "cp"] and command[-1] == "synthetic-stub-only:" + filename for command in calls)
        assert ["docker", "exec", "synthetic-stub-only", "sha256sum", filename] in calls
        assert ["docker", "exec", "synthetic-stub-only", "rm", "-f", "--", filename] in calls
        assert ["docker", "exec", "synthetic-stub-only", "rmdir", "--", directory] in calls


def test_staged_pg_hash_drift_stops_before_processes(tmp_path, monkeypatch):
    dump = tmp_path / "dump"
    dump.write_bytes(b"SYNTHETIC-ORIGINAL")
    expected = hashlib.sha256(dump.read_bytes()).hexdigest()
    dump.write_bytes(b"SYNTHETIC-ALTERED-AFTER-ARCHIVE-CHECK")
    def forbidden(*args, **kwargs): raise AssertionError("database process must not run")
    monkeypatch.setattr(bundle.subprocess, "run", forbidden)
    with pytest.raises(RuntimeError):
        bundle._pg_restore_from("postgresql://synthetic@127.0.0.1/synthetic", dump,
                                "synthetic-stub-only", expected_sha256=expected)
