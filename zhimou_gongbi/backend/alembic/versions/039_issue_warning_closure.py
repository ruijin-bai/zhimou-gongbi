"""Issue 唯一闭环权威；旧记录不补签、不伪造责任人。"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "039_issue_warning_closure"
down_revision = "038_p6_network_sources"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name == "sqlite":
        return
    for name in ("version", "round"):
        op.add_column("issues", sa.Column(name, sa.Integer(), nullable=False, server_default=sa.text("1")))
    for name, target, deletion in (
        ("work_task_id", "work_tasks.id", "RESTRICT"),
        ("owner_id", "users.id", "SET NULL"),
        ("review_submitted_by", "users.id", "SET NULL"),
        ("reviewed_by", "users.id", "SET NULL"),
    ):
        op.add_column("issues", sa.Column(name, UUID(as_uuid=True), nullable=True))
        op.create_foreign_key(f"fk_issues_{name}", "issues", target.split(".")[0], [name], ["id"], ondelete=deletion)
    for name in ("work_task_id", "owner_id"):
        op.create_index(f"ix_issues_{name}", "issues", [name])
    for name in ("review_submitted_at", "reviewed_at"):
        op.add_column("issues", sa.Column(name, sa.DateTime(), nullable=True))
    op.add_column("warnings", sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")))
    op.add_column("outbox_deliveries", sa.Column("read_at", sa.DateTime(), nullable=True))


def downgrade():
    if op.get_bind().dialect.name == "sqlite":
        return
    op.drop_column("outbox_deliveries", "read_at")
    op.drop_column("warnings", "version")
    for name in ("work_task_id", "owner_id"):
        op.drop_index(f"ix_issues_{name}", table_name="issues")
    for name in ("work_task_id", "owner_id", "review_submitted_by", "reviewed_by"):
        op.drop_constraint(f"fk_issues_{name}", "issues", type_="foreignkey")
    for name in ("reviewed_at", "review_submitted_at", "reviewed_by", "review_submitted_by", "owner_id", "work_task_id", "round", "version"):
        op.drop_column("issues", name)
