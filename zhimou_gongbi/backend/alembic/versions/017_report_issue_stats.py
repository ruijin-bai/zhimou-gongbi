"""周月报问题台账列 issue_stats。

报表只给「新增6/销项1/遗留4」没有行动价值：项目经理要知道**哪一条**还挂着、
挂了多久、谁负责、到期没有。同时修正原实现的口径错误——原 SQL 只有下界没有上界，
"区间新增"统计的其实是累计值。
"""
from alembic import op
import sqlalchemy as sa

revision = "017_report_issue_stats"
down_revision = "016_report_data_completeness"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    for table in ("weekly_reports", "monthly_reports"):
        cols = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        if "issue_stats" not in cols:
            op.add_column(table, sa.Column("issue_stats", sa.Text(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    for table in ("weekly_reports", "monthly_reports"):
        cols = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        if "issue_stats" in cols:
            op.drop_column(table, "issue_stats")
