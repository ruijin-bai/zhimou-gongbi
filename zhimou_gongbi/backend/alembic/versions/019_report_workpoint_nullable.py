"""周月报 workpoint_id 改为可空：支持项目级汇总报表。

历史建表把它写成 NOT NULL，导致服务层的 is_project_level 分支一直是死代码——
项目级周报/月报一插就 IntegrityError，项目级汇总功能从未真正可用。
"""
from alembic import op
import sqlalchemy as sa

revision = "019_report_workpoint_nullable"
down_revision = "018_report_workpoint_breakdown"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("weekly_reports", "monthly_reports"):
        op.alter_column(
            table,
            "workpoint_id",
            existing_type=sa.UUID(),
            nullable=True,
            existing_comment="所属分部分项",
            comment="所属分部分项（空=项目级汇总报表）",
        )


def downgrade() -> None:
    for table in ("weekly_reports", "monthly_reports"):
        op.alter_column(
            table,
            "workpoint_id",
            existing_type=sa.UUID(),
            nullable=False,
            existing_comment="所属分部分项（空=项目级汇总报表）",
            comment="所属分部分项",
        )
