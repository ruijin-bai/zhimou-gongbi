"""Six-place price versions and frozen line amounts; old snapshots are not backfilled."""
from alembic import op
import sqlalchemy as sa

revision = "049_task_pricing"
down_revision = "048_capture_records"
branch_labels = depends_on = None


def uid(name, target=None, nullable=False, **kwargs):
    return sa.Column(name, sa.Uuid(), *([sa.ForeignKey(target, ondelete="RESTRICT")] if target else []), nullable=nullable, **kwargs)


def upgrade():
    for table in ("work_tasks", "actual_entries"):
        if op.get_bind().execute(sa.text(f"SELECT count(*) FROM {table} WHERE abs(unit_price) >= 1000000000000")).scalar():
            raise RuntimeError("旧单价超出18,6整数容量，须先对账，不自动改变旧值")
    for table in ("work_tasks", "actual_entries"):
        with op.batch_alter_table(table) as batch:
            batch.alter_column("unit_price", existing_type=sa.Numeric(18, 2), type_=sa.Numeric(18, 6), existing_nullable=True)
            if table == "actual_entries":
                batch.add_column(sa.Column("amount_snapshot", sa.Numeric(18, 2), nullable=True))
    op.create_table("task_pricing_versions", uid("id", primary_key=True), uid("project_id", "projects.id"),
        uid("work_task_id", "work_tasks.id"), sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(100), nullable=False), sa.Column("input_sha256", sa.String(64), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False), sa.Column("effective_to", sa.Date()),
        uid("supersedes_id", "task_pricing_versions.id", nullable=True), sa.Column("superseded_at", sa.DateTime()),
        sa.Column("task_unit", sa.String(20), nullable=False), sa.Column("currency", sa.String(8)),
        sa.Column("effective_unit_price", sa.Numeric(18, 6)), sa.Column("basis", sa.JSON(), nullable=False),
        sa.Column("gaps", sa.JSON(), nullable=False), sa.Column("note", sa.Text(), nullable=False),
        uid("confirmed_by", "users.id"), sa.Column("confirmed_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("work_task_id", "version_number", name="uq_task_price_version"),
        sa.UniqueConstraint("work_task_id", "request_id", name="uq_task_price_request"))
    op.create_index("ix_task_price_period", "task_pricing_versions", ["work_task_id", "effective_from", "effective_to"])
    op.create_table("task_price_components", uid("id", primary_key=True), uid("version_id", "task_pricing_versions.id"),
        sa.Column("component_index", sa.Integer(), nullable=False), uid("source_mapping_id", "project_source_mappings.id", nullable=True),
        sa.Column("source_snapshot", sa.JSON(), nullable=False), sa.Column("boq_code", sa.String(128), nullable=False),
        sa.Column("source_ref", sa.String(500), nullable=False), sa.Column("source_version", sa.String(64), nullable=False),
        sa.Column("unit", sa.String(20), nullable=False), sa.Column("share", sa.Numeric(9, 6)),
        sa.Column("conversion_factor", sa.Numeric(24, 12), nullable=False), sa.Column("rate", sa.Numeric(18, 6)),
        sa.Column("currency", sa.String(8)), sa.UniqueConstraint("version_id", "component_index", name="uq_task_price_component"))


def downgrade():
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT count(*) FROM task_pricing_versions")).scalar():
        raise RuntimeError("价格版本已存在；关闭入口并保留结构，禁止破坏性降级")
    if bind.execute(sa.text("SELECT count(*) FROM actual_entries WHERE amount_snapshot IS NOT NULL")).scalar():
        raise RuntimeError("已冻结逐行金额；不得降级删除金额口径")
    for table in ("actual_entries", "work_tasks"):
        if bind.execute(sa.text(f"SELECT count(*) FROM {table} WHERE unit_price <> round(unit_price, 2)")).scalar():
            raise RuntimeError("已有非分位单价，降级会丢失精度")
    op.drop_table("task_price_components")
    op.drop_table("task_pricing_versions")
    for table in ("work_tasks", "actual_entries"):
        with op.batch_alter_table(table) as batch:
            if table == "actual_entries":
                batch.drop_column("amount_snapshot")
            batch.alter_column("unit_price", existing_type=sa.Numeric(18, 6), type_=sa.Numeric(18, 2), existing_nullable=True)
