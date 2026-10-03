"""R1 隐患销项闭环：风险分级、管控措施、前后影像与作废状态。

Revision ID: 011_issue_closure
Revises: 010_production_cockpit
"""
from alembic import op
import sqlalchemy as sa


revision = "011_issue_closure"
down_revision = "010_production_cockpit"
branch_labels = None
depends_on = None


def _uuid_type():
    """根据当前方言返回逻辑 UUID 列类型（PG 原生 UUID / 其它方言 VARCHAR(36)）。

    阶段 2B 修复：001 建表用方言感知 UUID，本文件历史上写死 sa.String(36)，
    在 PG 上与被引用 PK（uuid）类型不匹配导致 CREATE TABLE ... FK 直接失败。
    统一改用方言感知类型（SQLite 渲染不变，PG 渲染为 native UUID）。
    """
    from sqlalchemy.dialects import postgresql

    if op.get_bind().dialect.name == "postgresql":
        return postgresql.UUID(as_uuid=True)
    return sa.String(36)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TYPE issuestatus ADD VALUE IF NOT EXISTS 'dispatched'")
        op.execute("ALTER TYPE issuestatus ADD VALUE IF NOT EXISTS 'voided'")
    columns = {column["name"] for column in sa.inspect(bind).get_columns("issues")}
    additions = [
        ("risk_level", sa.Column("risk_level", sa.String(20), nullable=False, server_default="medium")),
        ("control_measures", sa.Column("control_measures", sa.Text(), nullable=True)),
        ("rectification_note", sa.Column("rectification_note", sa.Text(), nullable=True)),
        ("review_note", sa.Column("review_note", sa.Text(), nullable=True)),
        ("discovery_image_id", sa.Column("discovery_image_id", _uuid_type(), nullable=True)),
        ("rectification_image_id", sa.Column("rectification_image_id", _uuid_type(), nullable=True)),
        ("review_image_id", sa.Column("review_image_id", _uuid_type(), nullable=True)),
    ]
    for name, column in additions:
        if name not in columns:
            op.add_column("issues", column)


def downgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("issues")}
    for name in ("review_image_id", "rectification_image_id", "discovery_image_id", "review_note", "rectification_note", "control_measures", "risk_level"):
        if name in columns:
            op.drop_column("issues", name)
