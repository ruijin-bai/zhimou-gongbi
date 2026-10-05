"""Immediate FK transport preserves revision values and the explicit capture cycle."""
import sys
import asyncio
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import migrate_sqlite_to_pg as service
import app.models  # noqa: F401
from app.database import Base


def test_all_immediate_foreign_keys_follow_table_order_except_explicit_capture_link():
    positions = {name: i for i, name in enumerate(service.TABLE_ORDER)}
    deferred = []
    for name, table in Base.metadata.tables.items():
        for column in table.columns:
            for fk in column.foreign_keys:
                parent = fk.column.table.name
                if parent != name and positions[parent] >= positions[name]:
                    deferred.append((name, column.name, parent, fk.column.name))
    assert deferred == [('daily_logs', 'capture_item_id', 'capture_items', 'id')]


def test_multiple_self_references_parent_first_original_values_and_order():
    a, b, c, d = [uuid4() for _ in range(4)]
    rows = [(d, b, c, {'original': [None, 3]}), (c, a, None, {'v': 2}),
            (b, a, a, {'v': 1}), (a, None, None, {'v': 0})]
    service._blockers.clear()
    ordered = service._order_parent_rows('effect_measurements', ['id', 'supersedes_id', 'fallback_for_id', 'json'], rows,
                                         ['supersedes_id', 'fallback_for_id'])
    assert ordered == [rows[3], rows[1], rows[2], rows[0]]
    assert not service._blockers and rows[0][3] == {'original': [None, 3]}
    assert all(any(row is original for original in rows) for row in ordered)


def test_each_revision_type_blocks_missing_parent_or_cycle_before_write():
    for table, column in [('opening_balances','supersedes_id'), ('ai_runs','reused_run_id'),
                          ('task_pricing_versions','supersedes_id'), ('actual_entries','corrects_entry_id'),
                          ('workpoints','parent_id'), ('weekly_reports','revision_of_id')]:
        first, second = uuid4(), uuid4()
        for rows, reason in [([(first, second)], '缺父'), ([(first, second),(second, first)], '循环')]:
            service._blockers.clear()
            assert service._order_parent_rows(table, ['id',column], rows, [column]) == rows
            assert any(table in problem and reason in problem for problem in service._blockers)
    service._blockers.clear()


def test_capture_link_is_restored_without_mutating_source_plan():
    log, item, record = uuid4(), uuid4(), uuid4()
    plan = [('daily_logs',['id','capture_item_id'],[(log,item)]),
            ('capture_records',['id'],[(record,)]),
            ('capture_items',['id','record_id','daily_log_id'],[(item,record,log)])]
    operations = []
    class Connection:
        async def executemany(self, sql, rows):
            operations.append((sql, list(rows)))
    asyncio.run(service.insert_plan(Connection(), plan))
    assert operations[0][1] == [[log,None]]
    assert operations[2][1] == [(item,record,log)]
    assert operations[3] == ('UPDATE daily_logs SET capture_item_id=$1 WHERE id=$2', [(item,log)])
    assert plan[0][2] == [(log,item)]
