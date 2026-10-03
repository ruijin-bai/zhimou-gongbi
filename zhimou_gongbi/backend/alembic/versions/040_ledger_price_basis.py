"""发布时保留价格出处；原实绩未知，不以当前清单回填历史。"""
import sqlalchemy as sa
from alembic import op

revision = "040_ledger_price_basis"
down_revision = "039_issue_warning_closure"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name != "sqlite":
        op.add_column("actual_entries", sa.Column("pricing_basis", sa.JSON(), nullable=True))


def downgrade():
    if op.get_bind().dialect.name != "sqlite":
        op.drop_column("actual_entries", "pricing_basis")
