"""报告冻结净账本与计划依据；旧报告保持未知，不重算或回填。"""
import sqlalchemy as sa
from alembic import op

revision = "041_report_ledger_snapshot"
down_revision = "040_ledger_price_basis"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("weekly_reports", "monthly_reports"):
        columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}
        for column in (sa.Column("ledger_snapshot", sa.JSON(), nullable=True),
                       sa.Column("as_of", sa.Date(), nullable=True),
                       sa.Column("fact_cutoff", sa.DateTime(), nullable=True)):
            if column.name not in columns:
                op.add_column(table, column)


def downgrade():
    for table in ("weekly_reports", "monthly_reports"):
        with op.batch_alter_table(table) as batch:
            for name in ("fact_cutoff", "as_of", "ledger_snapshot"):
                batch.drop_column(name)
