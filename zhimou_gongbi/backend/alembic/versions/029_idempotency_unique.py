"""幂等键升级为数据库级唯一约束（阶段 5 批 3，白总裁决 2026-09-21）

并发下应用层查重（SELECT→INSERT）存在竞态：两个同 key 请求可能同时 miss 后各自 INSERT。
必须由数据库 UNIQUE 兜底：
- PG 采用 partial unique index（WHERE idempotency_key IS NOT NULL），NULL 历史记录不受限；
- 028 的普通索引替换为该唯一索引。
SQLite 演示库由 create_all 管理且有 unique=True 列约束，无需迁移。
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "029_idempotency_unique"
down_revision = "028_image_idempotency_key"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return
    insp = inspect(bind)
    idx = {i["name"] for i in insp.get_indexes("site_images")}
    if "ix_site_images_idempotency_key" in idx:
        op.drop_index("ix_site_images_idempotency_key", table_name="site_images")
    if "ux_site_images_idempotency_key" not in idx:
        op.create_index(
            "ux_site_images_idempotency_key",
            "site_images",
            ["idempotency_key"],
            unique=True,
            postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return
    insp = inspect(bind)
    idx = {i["name"] for i in insp.get_indexes("site_images")}
    if "ux_site_images_idempotency_key" in idx:
        op.drop_index("ux_site_images_idempotency_key", table_name="site_images")
    op.create_index("ix_site_images_idempotency_key", "site_images", ["idempotency_key"])
