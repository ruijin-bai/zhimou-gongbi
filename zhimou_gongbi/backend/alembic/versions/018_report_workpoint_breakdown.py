"""项目级报表分项明细列 workpoint_breakdown。

项目级周报/月报如果不做分项拆分，项目经理看到的只是一堆全项目合计，
无法定位哪个分项拖后腿。分项明细（日报数/人天/台班/工程量/产值/计划完成率/红黄绿灯）
以 JSON 落库，前端渲染成可展开附表与排行榜。
"""
from alembic import op
import sqlalchemy as sa

revision = "018_report_workpoint_breakdown"
down_revision = "017_report_issue_stats"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    for table in ("weekly_reports", "monthly_reports"):
        cols = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        if "workpoint_breakdown" not in cols:
            op.add_column(table, sa.Column("workpoint_breakdown", sa.Text(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    for table in ("weekly_reports", "monthly_reports"):
        cols = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        if "workpoint_breakdown" in cols:
            op.drop_column(table, "workpoint_breakdown")
