"""周月报数据完整性列：应报/实报天数 + 缺报日期清单。

7 天里只有 2 天日报还静默生成报表，是这个系统最危险的行为——报表看起来完整，
实际是拿残缺数据算的产值和完成度。缺报必须显式告警，作为催办依据。
"""
from alembic import op
import sqlalchemy as sa

revision = "016_report_data_completeness"
down_revision = "015_report_materials_kind"
branch_labels = None
depends_on = None

NEW_COLUMNS = (
    ("expected_days", sa.Integer()),
    ("reported_days", sa.Integer()),
    ("missing_dates", sa.Text()),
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
