"""数据规范化列 — 文件字节数 + 识别标记升列

- site_images.file_size_bytes（可聚合排序）
- recognition_results.is_demo / needs_review（从 original_elements JSON 升为可查询列）

Revision ID: 006_normalize
Revises: 005_approval
Create Date: 2026-08-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "006_normalize"
down_revision: Union[str, None] = "005_approval"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    img_cols = {c["name"] for c in inspector.get_columns("site_images")}
    if "file_size_bytes" not in img_cols:
        op.add_column("site_images", sa.Column("file_size_bytes", sa.BigInteger(), nullable=True))

    rr_cols = {c["name"] for c in inspector.get_columns("recognition_results")}
    if "is_demo" not in rr_cols:
        op.add_column("recognition_results", sa.Column("is_demo", sa.Boolean(), nullable=False, server_default="false"))
    if "needs_review" not in rr_cols:
        op.add_column("recognition_results", sa.Column("needs_review", sa.Boolean(), nullable=False, server_default="false"))
        op.create_index("ix_recognition_results_needs_review", "recognition_results", ["needs_review"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    rr_cols = {c["name"] for c in inspector.get_columns("recognition_results")}
    if "needs_review" in rr_cols:
        op.drop_column("recognition_results", "needs_review")
    if "is_demo" in rr_cols:
        op.drop_column("recognition_results", "is_demo")
    img_cols = {c["name"] for c in inspector.get_columns("site_images")}
    if "file_size_bytes" in img_cols:
        op.drop_column("site_images", "file_size_bytes")
