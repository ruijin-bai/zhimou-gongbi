"""Add explicit project time/environment and read-only viewer; no backfill."""
from alembic import op
import sqlalchemy as sa

revision = "047_project_time_viewer"
down_revision = "046_measure_decisions"
branch_labels = depends_on = None


def upgrade():
    op.add_column("projects", sa.Column("timezone", sa.String(100), nullable=True))
    op.add_column("projects", sa.Column("data_environment", sa.String(30), nullable=False, server_default="legacy_unknown"))
    if op.get_bind().dialect.name == "postgresql":
        # No new enum value is written in this migration; compatible with transactional ALTER TYPE.
        op.execute("ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'viewer'")


def downgrade():
    # Once viewer accounts or configured projects exist, preserve them for forward-compatible readback.
    conn = op.get_bind()
    used = conn.execute(sa.text("SELECT count(*) FROM users WHERE CAST(role AS TEXT)='viewer'")).scalar()
    configured = conn.execute(sa.text("SELECT count(*) FROM projects WHERE timezone IS NOT NULL OR data_environment <> 'legacy_unknown'")).scalar()
    if used or configured:
        raise RuntimeError("新项目配置或viewer账号已使用；关闭新入口，保留结构，不可降级删除")
    op.drop_column("projects", "data_environment")
    op.drop_column("projects", "timezone")
    # PostgreSQL enum value intentionally retained; never rewrite user roles.
