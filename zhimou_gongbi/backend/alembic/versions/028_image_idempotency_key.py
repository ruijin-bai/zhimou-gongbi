"""影像上传幂等键（阶段 5 影像专项，白总弱网重试去重）

site_images 增加 idempotency_key 列（可空、索引）。客户端为每个待上传文件生成
稳定键（project_id|workpoint_id|文件指纹|拍摄时间），服务端保存前按键查重：
命中即返回已有记录，保证"结果未知后重试"不产生重复 site_image 记录。
SQLite 分支安全 no-op（演示库由 create_all 管理）。
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "028_image_idempotency_key"
down_revision = "027_pg_native_uuid"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return  # SQLite 演示库由 create_all 管理
    insp = inspect(bind)
    cols = {c["name"] for c in insp.get_columns("site_images")}
    if "idempotency_key" not in cols:
        op.add_column("site_images", sa.Column("idempotency_key", sa.String(80), nullable=True))
    idx = {i["name"] for i in insp.get_indexes("site_images")}
    if "ix_site_images_idempotency_key" not in idx:
        op.create_index("ix_site_images_idempotency_key", "site_images", ["idempotency_key"])


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return
    idx = {i["name"] for i in inspect(bind).get_indexes("site_images")}
    if "ix_site_images_idempotency_key" in idx:
        op.drop_index("ix_site_images_idempotency_key", table_name="site_images")
    cols = {c["name"] for c in inspect(bind).get_columns("site_images")}
    if "idempotency_key" in cols:
        op.drop_column("site_images", "idempotency_key")
