"""周月报计划兑现对照：计划量/计划产值/完成率/状态灯/对照明细。

没有计划参照系的周报等于日报流水账，这组列让报表具备管理价值。
"""
from alembic import op
import sqlalchemy as sa

revision = "013_report_plan_comparison"
down_revision = "012_recognition_job_governance"
branch_labels = None
depends_on = None

_NEW_COLUMNS = [
    ("plan_status", sa.Column("plan_status", sa.String(20), nullable=True)),
    ("target_quantity", sa.Column("target_quantity", sa.Numeric(18, 3), nullable=True)),
    ("target_output_value", sa.Column("target_output_value", sa.Numeric(18, 2), nullable=True)),
    ("plan_quantity_rate", sa.Column("plan_quantity_rate", sa.Numeric(6, 1), nullable=True)),
    ("plan_output_rate", sa.Column("plan_output_rate", sa.Numeric(6, 1), nullable=True)),
    ("plan_comparison", sa.Column("plan_comparison", sa.Text(), nullable=True)),
]


def upgrade() -> None:
    bind = op.get_bind()
    for table in ("weekly_reports", "monthly_reports"):
        cols = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        for name, column in _NEW_COLUMNS:
            if name not in cols:
                op.add_column(table, column)


def downgrade() -> None:
    bind = op.get_bind()
    for table in ("weekly_reports", "monthly_reports"):
        cols = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        for name, _ in reversed(_NEW_COLUMNS):
            if name in cols:
                op.drop_column(table, name)
