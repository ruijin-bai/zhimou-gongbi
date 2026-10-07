"""Explicit additive upgrade of the owned local SQLite preview, never production PG.

No seeding, backfill, policy activation or history rewrite. Run with services stopped.
"""
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parents[1]
TABLES = ("task_config_changes", "collection_report_rules", "ai_automation_policies", "automation_jobs", "project_configurations", "mobile_memberships", "mobile_preferences", "scene_records", "scene_record_images", "scene_record_links")


def fingerprint(conn, columns=None):
    """Private row digests; do not log field values or identifiers."""
    if columns is None:
        columns = {
            name: [row[1] for row in conn.execute(f'PRAGMA table_info("{name}")')]
            for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        }
    result = {}
    for name, fields in columns.items():
        quoted = ','.join('"' + field.replace('"', '""') + '"' for field in fields)
        hashes = sorted(hashlib.sha256(repr(tuple(row)).encode()).hexdigest()
                        for row in conn.execute(f'SELECT {quoted} FROM "{name}"'))
        result[name] = (len(hashes), hashlib.sha256(''.join(hashes).encode()).hexdigest())
    return columns, result


def upgrade(db):
    from sqlalchemy import create_engine
    import app.models  # noqa: F401
    from app.database import Base

    with sqlite3.connect(db) as conn:
        columns, before = fingerprint(conn)
        assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert 'recognition_jobs' in columns, 'Not an existing application database'
    engine = create_engine('sqlite:///' + str(db))
    try:
        with engine.begin() as conn:
            Base.metadata.create_all(conn, tables=[Base.metadata.tables[name] for name in TABLES])
            if 'automation_reference' not in columns['recognition_jobs']:
                conn.exec_driver_sql('ALTER TABLE recognition_jobs ADD COLUMN automation_reference JSON')
    finally:
        engine.dispose()
    with sqlite3.connect(db) as conn:
        assert fingerprint(conn, columns)[1] == before, 'Existing rows changed'
        assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        for name in TABLES:
            if name not in columns:
                assert conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] == 0
        if 'automation_reference' not in columns['recognition_jobs']:
            assert conn.execute('SELECT COUNT(*) FROM recognition_jobs WHERE automation_reference IS NOT NULL').fetchone()[0] == 0
    return {'existing_table_count': len(before), 'existing_rows_preserved': True,
            'new_history_unknown_preserved': True}


def main():
    import argparse
    from datetime import datetime, timezone
    import uuid
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    if args.apply:
        import socket
        with socket.socket() as probe:
            probe.settimeout(1)
            if probe.connect_ex(('127.0.0.1', 8001)) == 0:
                raise RuntimeError('Stop the identified local preview backend before applying')
    preview = ROOT / '.runtime' / 'local-preview'
    db = preview / 'preview.db'
    if db.is_symlink() or db.resolve() != db.absolute() or not db.is_file():
        raise RuntimeError('Owned preview database is missing or redirected')
    # Reuse the launcher's private runtime settings without printing their values.
    from dotenv import load_dotenv
    load_dotenv(preview / '.env', override=True)
    sys.path.insert(0, str(BACKEND))
    from app.config import settings
    from sqlalchemy.engine import make_url
    if make_url(settings.DATABASE_URL).get_backend_name() != 'sqlite' or Path(make_url(settings.DATABASE_URL).database).resolve() != db.resolve():
        raise RuntimeError('Runtime is not the owned preview SQLite database')
    run = ROOT / '.runtime' / ('runtime-align-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8])
    run.mkdir()
    backup, shadow, restored = (run / name for name in ('backup.sqlite', 'rehearsal.sqlite', 'restore-check.sqlite'))
    with sqlite3.connect(f'file:{db.as_posix()}?mode=ro', uri=True) as source:
        for dest in (backup, shadow, restored):
            with sqlite3.connect(dest) as target:
                source.backup(target)
        original_columns, original_digest = fingerprint(source)
    rehearsal = upgrade(shadow)
    with sqlite3.connect(restored) as conn:
        assert fingerprint(conn, original_columns)[1] == original_digest
        assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    receipt = {'backup_verified': True, 'restore_verified': True, 'rehearsal': rehearsal, 'applied': False}
    if args.apply:
        with sqlite3.connect(db) as conn:
            assert fingerprint(conn, original_columns)[1] == original_digest, 'Database changed during rehearsal'
        receipt['application'] = upgrade(db)
        receipt['applied'] = True
    (run / 'result.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    print(json.dumps({'receipt': str(run / 'result.json'), **receipt}))


if __name__ == '__main__':
    main()
