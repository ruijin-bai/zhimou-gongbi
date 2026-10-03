"""追加证据核查快照与建议，业务事实和批准表保持原样。"""
import sqlalchemy as sa
from alembic import op

revision = "043_evidence_review"
down_revision = "042_source_mapping_versions"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name == "sqlite":
        return
    from sqlalchemy.dialects import postgresql
    op.create_table("evidence_reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("daily_log_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("daily_logs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("work_task_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("work_tasks.id", ondelete="SET NULL")),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("log_version", sa.Integer(), nullable=False),
        sa.Column("context_sha256", sa.String(64), nullable=False),
        sa.Column("context_snapshot", sa.JSON(), nullable=False),
        sa.Column("findings", sa.JSON(), nullable=False),
        sa.Column("model_status", sa.String(40), nullable=False),
        sa.Column("model_name", sa.String(150)), sa.Column("provider", sa.String(100)),
        sa.Column("prompt_version", sa.String(80), nullable=False),
        sa.Column("model_note", sa.String(500)), sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_evidence_reviews_log_created", "evidence_reviews", ["daily_log_id", "created_at"])


def downgrade():
    if op.get_bind().dialect.name == "sqlite":
        return
    op.drop_index("ix_evidence_reviews_log_created", table_name="evidence_reviews")
    op.drop_table("evidence_reviews")
