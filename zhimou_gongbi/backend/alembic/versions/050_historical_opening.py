"""Historical summaries/opening; never backfill diaries or approvals."""
from alembic import op
import sqlalchemy as sa

revision = "050_historical_opening"
down_revision = "049_task_pricing"
branch_labels = depends_on = None


def uid(name, target=None, nullable=False, **kwargs):
    return sa.Column(name, sa.Uuid(), *([sa.ForeignKey(target, ondelete="RESTRICT")] if target else []), nullable=nullable, **kwargs)


def upgrade():
    op.create_table("historical_import_batches", uid("id", primary_key=True), uid("project_id", "projects.id"),
        sa.Column("request_id", sa.String(100), nullable=False), sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("mapping_sha256", sa.String(64), nullable=False), sa.Column("file_name", sa.String(300), nullable=False),
        sa.Column("parser_version", sa.String(40), nullable=False), sa.Column("state", sa.String(30), nullable=False),
        sa.Column("preview", sa.JSON(), nullable=False), sa.Column("mapping", sa.JSON(), nullable=False),
        sa.Column("reconciliation", sa.JSON(), nullable=False), uid("staged_by", "users.id"),
        sa.Column("staged_at", sa.DateTime(), nullable=False), uid("activated_by", "users.id", nullable=True),
        sa.Column("activated_at", sa.DateTime()),
        sa.UniqueConstraint("project_id", "request_id", name="uq_history_batch_request"),
        sa.UniqueConstraint("project_id", "source_sha256", "mapping_sha256", name="uq_history_batch_payload"))
    op.create_table("historical_period_values", uid("id", primary_key=True), uid("batch_id", "historical_import_batches.id"),
        uid("project_id", "projects.id"), sa.Column("scope_key", sa.String(100), nullable=False),
        sa.Column("source_key", sa.String(150), nullable=False), sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("granularity", sa.String(10), nullable=False), sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False), sa.Column("currency", sa.String(8)),
        sa.Column("amount", sa.Numeric(18, 2)), uid("work_task_id", "work_tasks.id", nullable=True),
        sa.Column("quantity", sa.Text()), sa.Column("unit", sa.String(30)), sa.Column("source", sa.JSON(), nullable=False),
        sa.Column("value_basis", sa.String(40), nullable=False),
        sa.UniqueConstraint("batch_id", "scope_key", "source_key", "period_start", "period_end", "kind", name="uq_history_period_source"))
    op.create_index("ix_history_period_project", "historical_period_values", ["project_id", "period_start", "period_end"])
    op.create_table("opening_balances", uid("id", primary_key=True), uid("batch_id", "historical_import_batches.id"),
        uid("project_id", "projects.id"), sa.Column("scope_key", sa.String(100), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False), sa.Column("cutoff_date", sa.Date(), nullable=False),
        sa.Column("currency", sa.String(8)), sa.Column("amount", sa.Numeric(18, 2)),
        sa.Column("year_allocations", sa.JSON(), nullable=False), sa.Column("allocation_complete", sa.Boolean(), nullable=False),
        sa.Column("source", sa.JSON(), nullable=False), uid("activated_by", "users.id"),
        sa.Column("activated_at", sa.DateTime(), nullable=False), uid("supersedes_id", "opening_balances.id", nullable=True),
        sa.Column("superseded_at", sa.DateTime()),
        sa.UniqueConstraint("project_id", "scope_key", "version_number", name="uq_opening_scope_version"))
    op.create_index("ix_opening_project_cutoff", "opening_balances", ["project_id", "cutoff_date"])
    op.create_table("opening_task_quantities", uid("id", primary_key=True), uid("opening_id", "opening_balances.id"),
        uid("work_task_id", "work_tasks.id"), sa.Column("quantity", sa.Text(), nullable=False),
        sa.Column("unit", sa.String(30), nullable=False), sa.Column("source", sa.JSON(), nullable=False),
        sa.UniqueConstraint("opening_id", "work_task_id", name="uq_opening_task_quantity"))


def downgrade():
    if op.get_bind().execute(sa.text("SELECT count(*) FROM historical_import_batches")).scalar():
        raise RuntimeError("历史批次已存在；关闭导入开关并保留记录，不做破坏性降级")
    for table in ("opening_task_quantities", "opening_balances", "historical_period_values", "historical_import_batches"):
        op.drop_table(table)
