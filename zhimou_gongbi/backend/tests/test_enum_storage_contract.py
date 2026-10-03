"""PG 查询必须与迁移的 VARCHAR 枚举存储一致；不连接数据库。"""
import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql.asyncpg import dialect

from app.models.ai_observation import AIObservation
from app.models.fact_ledger import ActualEntry, WorkTask
from app.models.warning import OutboxDelivery, Warning


CASES = [
    (Warning, "status", "034_warnings_outbox.py", "_WARNING_STATUS"),
    (Warning, "severity", "034_warnings_outbox.py", "_WARNING_SEVERITY"),
    (OutboxDelivery, "status", "034_warnings_outbox.py", "_OUTBOX_STATUS"),
    (WorkTask, "status", "032_fact_ledger.py", "_TASK_STATUS_ENUM"),
    (WorkTask, "source_kind", "032_fact_ledger.py", "_SOURCE_KIND_ENUM"),
    (ActualEntry, "kind", "032_fact_ledger.py", "_ENTRY_KIND_ENUM"),
    (ActualEntry, "source_kind", "032_fact_ledger.py", "_SOURCE_KIND_ENUM"),
    (AIObservation, "status", "035_ai_observations.py", "_OBS_STATUS"),
]


@pytest.mark.parametrize("model,column_name,migration_name,type_name", CASES)
def test_enum_query_matches_migrated_storage(model, column_name, migration_name, type_name):
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / migration_name
    spec = importlib.util.spec_from_file_location("enum_storage_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    migrated_type = getattr(migration, type_name)
    column = model.__table__.c[column_name]
    assert column.type.native_enum == migrated_type.native_enum == False
    assert column.type.enums == migrated_type.enums
    assert column.type.compile(dialect=dialect()) == migrated_type.compile(dialect=dialect())
    statement = select(model.__table__.c.id).where(column == column.type.enums[0])
    sql = str(statement.compile(dialect=dialect()))
    assert f"::{migrated_type.name}" not in sql
