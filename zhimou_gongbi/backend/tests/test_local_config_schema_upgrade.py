"""Owned SQLite additive upgrade preserves history and is repeatable."""
import sqlite3


def test_legacy_history_preserved_and_second_upgrade_is_noop(tmp_path):
    from tools.upgrade_local_config_schema import fingerprint, upgrade, TABLES
    db = tmp_path / 'legacy.sqlite'
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE recognition_jobs (id TEXT PRIMARY KEY, human_feedback JSON, status TEXT)')
        conn.execute('INSERT INTO recognition_jobs VALUES (?, ?, ?)', ('synthetic-old', '{"original": "人工保留"}', 'failed'))
        columns, old = fingerprint(conn)
    assert upgrade(db)['existing_rows_preserved']
    with sqlite3.connect(db) as conn:
        assert fingerprint(conn, columns)[1] == old
        assert conn.execute('SELECT automation_reference FROM recognition_jobs').fetchone()[0] is None
        for table in TABLES:
            assert conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] == 0
        _, first = fingerprint(conn)
    assert upgrade(db)['existing_rows_preserved']
    with sqlite3.connect(db) as conn:
        assert fingerprint(conn)[1] == first
