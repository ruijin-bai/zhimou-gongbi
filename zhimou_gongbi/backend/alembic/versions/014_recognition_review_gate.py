"""Recognition human review gate

Revision ID: 014_recognition_review_gate
Revises: 013_issue_audit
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


revision: str = "014_recognition_review_gate"
down_revision: Union[str, None] = "013_issue_audit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "recognition_results" not in inspector.get_table_names():
        return

    existing = {column["name"] for column in inspector.get_columns("recognition_results")}
    if "review_status" not in existing:
        # 历史识别结果默认视为“尚未人工确认”，避免升级后自动获得可信资格。
        op.add_column(
            "recognition_results",
            sa.Column("review_status", sa.String(20), nullable=False, server_default="pending_review"),
        )
    if "reviewed_by" not in existing:
        op.add_column("recognition_results", sa.Column("reviewed_by", _uuid_type(), nullable=True))
    if "reviewed_at" not in existing:
        op.add_column("recognition_results", sa.Column("reviewed_at", sa.DateTime(), nullable=True))
    if "review_note" not in existing:
        op.add_column("recognition_results", sa.Column("review_note", sa.Text(), nullable=True))

    # 刷新 inspector 后再判断索引/外键，迁移可重复审计且兼容不同测试数据库。
    inspector = sa.inspect(bind)
    existing_indexes = {idx.get("name") for idx in inspector.get_indexes("recognition_results")}
    if "ix_recognition_results_review_status" not in existing_indexes:
        op.create_index("ix_recognition_results_review_status", "recognition_results", ["review_status"])
    if "ix_recognition_results_reviewed_by" not in existing_indexes:
        op.create_index("ix_recognition_results_reviewed_by", "recognition_results", ["reviewed_by"])

    if bind.dialect.name == "postgresql":
        existing_fks = {fk.get("name") for fk in sa.inspect(bind).get_foreign_keys("recognition_results")}
        fk_name = "fk_recognition_results_reviewed_by_users"
        if fk_name not in existing_fks:
            op.create_foreign_key(
                fk_name,
                "recognition_results",
                "users",
                ["reviewed_by"],
                ["id"],
                ondelete="SET NULL",
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "recognition_results" not in inspector.get_table_names():
        return

    if bind.dialect.name == "postgresql":
        existing_fks = {fk.get("name") for fk in inspector.get_foreign_keys("recognition_results")}
        fk_name = "fk_recognition_results_reviewed_by_users"
        if fk_name in existing_fks:
            op.drop_constraint(fk_name, "recognition_results", type_="foreignkey")

    existing_indexes = {idx.get("name") for idx in sa.inspect(bind).get_indexes("recognition_results")}
    for index_name in ["ix_recognition_results_reviewed_by", "ix_recognition_results_review_status"]:
        if index_name in existing_indexes:
            op.drop_index(index_name, table_name="recognition_results")

    existing = {column["name"] for column in sa.inspect(bind).get_columns("recognition_results")}
    for column in ["review_note", "reviewed_at", "reviewed_by", "review_status"]:
        if column in existing:
            op.drop_column("recognition_results", column)
