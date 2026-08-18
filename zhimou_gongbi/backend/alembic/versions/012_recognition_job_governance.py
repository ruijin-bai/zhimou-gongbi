"""R2 识别任务治理：重试链、尝试次数和供应商费用字段。"""
from alembic import op
import sqlalchemy as sa

revision = "012_recognition_job_governance"
down_revision = "011_issue_closure"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("recognition_jobs")}
    for name, column in [
        ("retry_of_job_id", sa.Column("retry_of_job_id", sa.String(36), nullable=True)),
        ("attempt", sa.Column("attempt", sa.Integer(), nullable=False, server_default="1")),
        ("input_bytes", sa.Column("input_bytes", sa.Integer(), nullable=True)),
        ("cost_cents", sa.Column("cost_cents", sa.Integer(), nullable=True)),
    ]:
        if name not in cols:
            op.add_column("recognition_jobs", column)


def downgrade() -> None:
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("recognition_jobs")}
    for name in ("cost_cents", "input_bytes", "attempt", "retry_of_job_id"):
        if name in cols:
            op.drop_column("recognition_jobs", name)
