"""分部分项单价列 — workpoints.unit_price（BOQ 认价，产值=工程量×单价自动算）

Revision ID: 003_unit_price
Revises: 002_template
Create Date: 2026-08-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "003_unit_price"
down_revision: Union[str, None] = "002_template"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("workpoints")}
    if "unit_price" not in cols:
        op.add_column("workpoints", sa.Column("unit_price", sa.Numeric(18, 2), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("workpoints")}
    if "unit_price" in cols:
        op.drop_column("workpoints", "unit_price")
