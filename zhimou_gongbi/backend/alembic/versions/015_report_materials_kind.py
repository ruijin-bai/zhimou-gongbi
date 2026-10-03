"""周月报「材料栏实际语义」列 materials_kind。

日报的「材料使用」栏在现场常被填成工程量（如 `51 m³`）。报表必须知道自己拿到的
到底是材料还是工程量，才能正名展示，而不是把 m³ 当材料报出去。
"""
from alembic import op
import sqlalchemy as sa

revision = "015_report_materials_kind"
down_revision = "014_report_progress_delta"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    for table in ("weekly_reports", "monthly_reports"):
        cols = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        if "materials_kind" not in cols:
            op.add_column(table, sa.Column("materials_kind", sa.String(16), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    for table in ("weekly_reports", "monthly_reports"):
        cols = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        if "materials_kind" in cols:
            op.drop_column(table, "materials_kind")
