"""日报队伍列 — daily_logs.crew（分包/班组维度）

Revision ID: 007_crew
Revises: 006_normalize
Create Date: 2026-08-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "007_crew"
down_revision: Union[str, None] = "006_normalize"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("daily_logs")}
    if "crew" not in cols:
        op.add_column("daily_logs", sa.Column("crew", sa.String(100), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("daily_logs")}
    if "crew" in cols:
        op.drop_column("daily_logs", "crew")
