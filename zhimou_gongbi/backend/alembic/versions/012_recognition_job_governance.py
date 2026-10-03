"""R2 识别任务治理：重试链、尝试次数和供应商费用字段。"""
from alembic import op
import sqlalchemy as sa

revision = "012_recognition_job_governance"
down_revision = "011_issue_closure"
branch_labels = None
depends_on = None


def _uuid_type():
    """根据当前方言返回逻辑 UUID 列类型（PG 原生 UUID / 其它方言 VARCHAR(36)）。

    阶段 2B 修复：001 建表用方言感知 UUID，本文件历史上写死 sa.String(36)，
    在 PG 上与被引用 PK（uuid）类型不匹配导致 CREATE TABLE ... FK 直接失败。
    统一改用方言感知类型（SQLite 渲染不变，PG 渲染为 native UUID）。
    """
    from sqlalchemy.dialects import postgresql

    if op.get_bind().dialect.name == "postgresql":
        return postgresql.UUID(as_uuid=True)
    return sa.String(36)


def upgrade() -> None:
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("recognition_jobs")}
    for name, column in [
        ("retry_of_job_id", sa.Column("retry_of_job_id", _uuid_type(), nullable=True)),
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
