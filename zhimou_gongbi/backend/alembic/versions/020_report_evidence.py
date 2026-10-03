"""周月报影像证据列 evidence。

影像溯源是「智眸·工笔」的核心卖点，但历史报表与影像完全脱钩：
报表里的工程量和完成度无法追溯到任何一张现场照片。本列存放本期影像张数
与各分项的首末对比（首张/末张影像 id、拍摄日期、文件名），
前端据此渲染首末对比，导出时一并打包。
"""
from alembic import op
import sqlalchemy as sa

revision = "020_report_evidence"
down_revision = "019_report_workpoint_nullable"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    for table in ("weekly_reports", "monthly_reports"):
        cols = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        if "evidence" not in cols:
            op.add_column(table, sa.Column("evidence", sa.Text(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    for table in ("weekly_reports", "monthly_reports"):
        cols = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        if "evidence" in cols:
            op.drop_column(table, "evidence")
