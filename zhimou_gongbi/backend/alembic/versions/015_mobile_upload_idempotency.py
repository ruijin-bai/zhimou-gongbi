"""add mobile upload idempotency fields

Revision ID: 015_mobile_upload_idempotency
Revises: 014_recognition_review_gate
Create Date: 2026-08-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "015_mobile_upload_idempotency"
down_revision: Union[str, None] = "014_recognition_review_gate"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("site_images", sa.Column("client_upload_id", sa.String(length=64), nullable=True))
    op.add_column("site_images", sa.Column("client_file_index", sa.Integer(), nullable=True))
    op.create_unique_constraint(
        "uq_site_images_mobile_upload_item",
        "site_images",
        ["uploaded_by", "client_upload_id", "client_file_index"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_site_images_mobile_upload_item", "site_images", type_="unique")
    op.drop_column("site_images", "client_file_index")
    op.drop_column("site_images", "client_upload_id")
