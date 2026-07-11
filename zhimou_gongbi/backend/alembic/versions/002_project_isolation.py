"""项目隔离迁移 — users.project_id + projects.is_active

Revision ID: 002
Revises: 001
Create Date: 2026-01-02

说明：
- 为 users 增加 project_id（单值归属，FK→projects.id ON DELETE SET NULL，可空，索引）。
- 为 projects 增加 is_active（BOOLEAN NOT NULL DEFAULT TRUE）。
- PostgreSQL 生产库使用 postgresql.UUID；若将来在其它方言运行则自动降级为字符串类型。
- 幂等：先检查列是否存在，避免重复运行报错。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _uuid_type():
    """根据当前方言返回合适的 UUID 类型。"""
    bind = op.get_bind()
    dialect = getattr(bind, "dialect", None)
    dialect_name = getattr(dialect, "name", "postgresql")
    if dialect_name == "postgresql":
        from sqlalchemy.dialects import postgresql
        return postgresql.UUID(as_uuid=True)
    # SQLite / 其它方言：以字符串存储 UUID
    return sa.String(36)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    users_cols = {c["name"] for c in inspector.get_columns("users")}
    projects_cols = {c["name"] for c in inspector.get_columns("projects")}

    if "project_id" not in users_cols:
        op.add_column(
            "users",
            sa.Column(
                "project_id",
                _uuid_type(),
                sa.ForeignKey("projects.id", ondelete="SET NULL"),
                nullable=True,
            ),
        )
        op.create_index("ix_users_project_id", "users", ["project_id"])

    if "is_active" not in projects_cols:
        op.add_column(
            "projects",
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    users_cols = {c["name"] for c in inspector.get_columns("users")}
    projects_cols = {c["name"] for c in inspector.get_columns("projects")}

    if "is_active" in projects_cols:
        op.drop_column("projects", "is_active")

    if "project_id" in users_cols:
        try:
            op.drop_index("ix_users_project_id", table_name="users")
        except Exception:  # noqa: BLE001
            pass
        op.drop_column("users", "project_id")
