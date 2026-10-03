"""site_images 增加原件内容 SHA-256（T05 幂等键载荷摘要）。

背景：029 把 idempotency_key 升为数据库级唯一约束后，重放判定只看键；
同键不同内容（客户端复用键、或人为构造）会被当成"重试"而静默丢弃新上传的现场影像。
本迁移补上 `content_sha256`，让服务层能按 R11 判定"同键不同载荷 = 冲突"，
并为后续"图片字节变动检测"提供依据。

SQLite 分支为安全 no-op（演示库由 create_all 管理）。
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "031_image_content_sha256"
down_revision = "030_report_freeze_revisions"
branch_labels = None
depends_on = None

_COLUMN = "content_sha256"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return
    columns = {column["name"] for column in inspect(bind).get_columns("site_images")}
    if _COLUMN not in columns:
        op.add_column("site_images", sa.Column(_COLUMN, sa.String(64), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return
    columns = {column["name"] for column in inspect(bind).get_columns("site_images")}
    if _COLUMN in columns:
        op.drop_column("site_images", _COLUMN)
