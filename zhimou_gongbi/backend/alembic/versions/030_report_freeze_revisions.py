"""Freeze report source metadata and assign unique revision slots.

Legacy reports retain their content and are marked legacy_unknown; this migration
does not invent historic source-log IDs or rewrite submitted reports.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "030_report_freeze_revisions"
down_revision = "029_idempotency_unique"
branch_labels = None
depends_on = None


def _uuid_type():
    if op.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import UUID
        return UUID(as_uuid=True)
    return sa.String(36)


def upgrade() -> None:
    bind = op.get_bind()
    for table, period, index_name, fk_name in (
        ("weekly_reports", "week_start", "ux_weekly_report_scope_revision", "fk_weekly_revision_of"),
        ("monthly_reports", "month", "ux_monthly_report_scope_revision", "fk_monthly_revision_of"),
    ):
        existing = {column["name"] for column in inspect(bind).get_columns(table)}
        columns = (
            sa.Column("scope_key", sa.String(64), nullable=False, server_default="project"),
            sa.Column("revision_number", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("revision_of_id", _uuid_type(), nullable=True),
            sa.Column("revision_reason", sa.Text(), nullable=True),
            sa.Column("source_snapshot", sa.Text(), nullable=True),
            sa.Column("source_state", sa.String(24), nullable=False, server_default="legacy_unknown"),
            sa.Column("metric_version", sa.String(40), nullable=True),
            sa.Column("source_cutoff_at", sa.DateTime(), nullable=True),
        )
        for column in columns:
            if column.name not in existing:
                op.add_column(table, column)

        # SQL concatenation and CAST work on both SQLite and PostgreSQL.
        bind.execute(sa.text(
            f"UPDATE {table} SET scope_key = CASE WHEN workpoint_id IS NULL "
            "THEN 'project' ELSE 'workpoint:' || CAST(workpoint_id AS VARCHAR) END "
            "WHERE revision_number = 1 AND revision_of_id IS NULL"
        ))
        duplicate = bind.execute(sa.text(
            f"SELECT project_id, {period}, scope_key, revision_number "
            f"FROM {table} GROUP BY project_id, {period}, scope_key, revision_number "
            "HAVING COUNT(*) > 1 LIMIT 1"
        )).first()
        if duplicate:
            raise RuntimeError(
                f"{table} has duplicate legacy report scope; audit and resolve copies before migration 030"
            )
        indexes = {item["name"] for item in inspect(bind).get_indexes(table)}
        if index_name not in indexes:
            op.create_index(
                index_name, table,
                ["project_id", period, "scope_key", "revision_number"],
                unique=True,
            )
        if bind.dialect.name == "postgresql":
            foreign_keys = {item.get("name") for item in inspect(bind).get_foreign_keys(table)}
            if fk_name not in foreign_keys:
                op.create_foreign_key(
                    fk_name, table, table, ["revision_of_id"], ["id"], ondelete="RESTRICT",
                )


def downgrade() -> None:
    bind = op.get_bind()
    for table, index_name, fk_name in (
        ("weekly_reports", "ux_weekly_report_scope_revision", "fk_weekly_revision_of"),
        ("monthly_reports", "ux_monthly_report_scope_revision", "fk_monthly_revision_of"),
    ):
        if bind.dialect.name == "postgresql":
            foreign_keys = {item.get("name") for item in inspect(bind).get_foreign_keys(table)}
            if fk_name in foreign_keys:
                op.drop_constraint(fk_name, table, type_="foreignkey")
        indexes = {item["name"] for item in inspect(bind).get_indexes(table)}
        if index_name in indexes:
            op.drop_index(index_name, table_name=table)
        for column in (
            "source_cutoff_at", "metric_version", "source_state", "source_snapshot",
            "revision_reason", "revision_of_id", "revision_number", "scope_key",
        ):
            if column in {item["name"] for item in inspect(bind).get_columns(table)}:
                op.drop_column(table, column)
