"""周月报增量指标与参照系快照列。

支撑「本周/本月推进量」与「累计量 / 累计产值 / 合同量 / 合同额」——
只给绝对值的指标没有管理价值。
"""
from alembic import op
import sqlalchemy as sa

revision = "014_report_progress_delta"
down_revision = "013_report_plan_comparison"
branch_labels = None
depends_on = None

NEW_COLUMNS = (
    ("completion_percent_start", sa.Integer()),
    ("cumulative_quantity", sa.Numeric(18, 3)),
    ("cumulative_output_value", sa.Numeric(18, 2)),
    ("contract_quantity", sa.Numeric(18, 3)),
    ("contract_value", sa.Numeric(18, 2)),
)


def upgrade() -> None:
    bind = op.get_bind()
    for table in ("weekly_reports", "monthly_reports"):
        cols = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        for name, col_type in NEW_COLUMNS:
            if name not in cols:
                op.add_column(table, sa.Column(name, col_type, nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    for table in ("weekly_reports", "monthly_reports"):
        cols = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        for name, _ in NEW_COLUMNS:
            if name in cols:
                op.drop_column(table, name)
