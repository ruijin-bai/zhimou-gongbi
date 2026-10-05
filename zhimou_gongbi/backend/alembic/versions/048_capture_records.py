"""Capture packages and automatic diary provenance; old rows unchanged."""
from alembic import op
import sqlalchemy as sa

revision = "048_capture_records"
down_revision = "047_project_time_viewer"
branch_labels = depends_on = None


def uid(name, target=None, *, nullable=False, primary_key=False, **kwargs):
    args = [sa.ForeignKey(target, ondelete="RESTRICT")] if target else []
    return sa.Column(name, sa.Uuid(), *args, nullable=nullable, primary_key=primary_key, **kwargs)


def upgrade():
    op.create_table("capture_records", uid("id", primary_key=True), uid("project_id", "projects.id", index=True),
        uid("created_by", "users.id"), sa.Column("client_record_id", sa.String(100), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("status", sa.String(30), nullable=False),
        sa.Column("schema_version", sa.String(30), nullable=False), sa.Column("raw_text", sa.Text()),
        sa.Column("input_channel", sa.String(30), nullable=False), sa.Column("input_sha256", sa.String(64), nullable=False),
        sa.Column("creation_sha256", sa.String(64), nullable=False), sa.Column("occurrence_date", sa.Date(), nullable=False),
        sa.Column("timezone", sa.String(100)), sa.Column("source_kind", sa.String(24), nullable=False),
        sa.Column("policy_version", sa.String(30), nullable=False), uid("parse_run_id", nullable=True),
        sa.Column("image_ids", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("project_id", "created_by", "client_record_id", name="uq_capture_client"))
    op.create_table("capture_items", uid("id", primary_key=True), uid("record_id", "capture_records.id", index=True),
        sa.Column("item_index", sa.Integer(), nullable=False), sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("state", sa.String(30), nullable=False), uid("work_task_id", "work_tasks.id", nullable=True),
        uid("workpoint_id", "workpoints.id", nullable=True), sa.Column("location_text", sa.Text()),
        sa.Column("process", sa.Text()), sa.Column("description", sa.Text(), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 3)), sa.Column("unit", sa.String(30)),
        sa.Column("source_spans", sa.JSON()), sa.Column("confirmation_snapshot", sa.JSON()),
        uid("daily_log_id", "daily_logs.id", nullable=True, unique=True), uid("issue_id", "issues.id", nullable=True, unique=True),
        sa.UniqueConstraint("record_id", "item_index", name="uq_capture_item_index"))
    op.create_table("capture_revisions", uid("id", primary_key=True), uid("record_id", "capture_records.id"),
        sa.Column("version", sa.Integer(), nullable=False), uid("actor_id", "users.id"),
        sa.Column("action", sa.String(30), nullable=False), sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False), sa.UniqueConstraint("record_id", "version", name="uq_capture_revision"))
    op.create_table("capture_request_receipts", uid("id", primary_key=True), uid("record_id", "capture_records.id"),
        sa.Column("request_id", sa.String(100), nullable=False), sa.Column("input_sha256", sa.String(64), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("record_id", "request_id", name="uq_capture_request"))
    with op.batch_alter_table("daily_logs") as batch:
        batch.add_column(sa.Column("capture_item_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("record_kind", sa.String(30), nullable=True))
        batch.add_column(sa.Column("capture_policy_version", sa.String(30), nullable=True))
        batch.add_column(sa.Column("field_origin_snapshot", sa.JSON(), nullable=True))
        batch.create_foreign_key("fk_daily_log_capture_item", "capture_items", ["capture_item_id"], ["id"], ondelete="RESTRICT")
        batch.create_unique_constraint("uq_daily_log_capture_item", ["capture_item_id"])


def downgrade():
    if op.get_bind().execute(sa.text("SELECT count(*) FROM capture_records")).scalar():
        raise RuntimeError("已存在采集记录；关闭新入口并保留结构，禁止破坏性降级")
    with op.batch_alter_table("daily_logs") as batch:
        batch.drop_constraint("uq_daily_log_capture_item", type_="unique")
        batch.drop_constraint("fk_daily_log_capture_item", type_="foreignkey")
        for key in ("capture_item_id", "record_kind", "capture_policy_version", "field_origin_snapshot"):
            batch.drop_column(key)
    for table in ("capture_request_receipts", "capture_revisions", "capture_items", "capture_records"):
        op.drop_table(table)
