"""Issue workflow audit actors and timestamps

Revision ID: 010_issue_audit
Revises: 009_recognition_jobs
Create Date: 2026-08-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


def _uuid_type():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        from sqlalchemy.dialects import postgresql
        return postgresql.UUID(as_uuid=True)
    return sa.String(36)


revision: str = "010_issue_audit"
down_revision: Union[str, None] = "009_recognition_jobs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_UUID_COLUMNS = [
    "dispatched_by",
    "rectifying_by",
    "rectification_submitted_by",
    "reviewed_by",
    "closed_by",
    "voided_by",
]
_DATETIME_COLUMNS = [
    "dispatched_at",
    "rectifying_at",
    "rectification_submitted_at",
    "reviewed_at",
    "voided_at",
]


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "issues" not in inspector.get_table_names():
        return

    existing = {column["name"] for column in inspector.get_columns("issues")}
    for column in _UUID_COLUMNS:
        if column not in existing:
            op.add_column("issues", sa.Column(column, _uuid_type(), nullable=True))
    for column in _DATETIME_COLUMNS:
        if column not in existing:
            op.add_column("issues", sa.Column(column, sa.DateTime(), nullable=True))

    # PostgreSQL 生产库为审计操作人建立显式外键；SQLite 开发库不走 Alembic。
    if bind.dialect.name == "postgresql":
        existing_fks = {fk.get("name") for fk in sa.inspect(bind).get_foreign_keys("issues")}
        for column in _UUID_COLUMNS:
            name = f"fk_issues_{column}_users"
            if name not in existing_fks:
                op.create_foreign_key(name, "issues", "users", [column], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "issues" not in inspector.get_table_names():
        return

    if bind.dialect.name == "postgresql":
        existing_fks = {fk.get("name") for fk in inspector.get_foreign_keys("issues")}
        for column in reversed(_UUID_COLUMNS):
            name = f"fk_issues_{column}_users"
            if name in existing_fks:
                op.drop_constraint(name, "issues", type_="foreignkey")

    existing = {column["name"] for column in sa.inspect(bind).get_columns("issues")}
    for column in reversed(_DATETIME_COLUMNS + _UUID_COLUMNS):
        if column in existing:
            op.drop_column("issues", column)
