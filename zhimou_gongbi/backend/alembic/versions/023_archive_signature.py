"""内容签名留底表 —— 「数据怎么保证没被改过」的可举证答案。

新增独立表 `archive_signatures`，存放日报（后续可扩展到影像/报表）的
内容哈希 + 签署人 + 修订号。批准时签署，合法修订时追加修订号（历史不覆盖）。

⚠️ 本迁移**不建基线**：历史已批准日报需由
`tools/backfill_archive_signature.py` 以当前内容为基准补建基线。
不在迁移里做是因为签名需要应用层的规范化哈希实现（字段清单、UUID 归一化、
影像排序），用 SQL 重写一遍必然与实际算法漂移 —— 那种"看起来签了、其实算不对"
的假证据比没有更糟。
"""
from alembic import op
import sqlalchemy as sa

revision = "023_archive_signature"
down_revision = "022_output_value_published"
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
    if "archive_signatures" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "archive_signatures",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("entity_type", sa.String(32), nullable=False,
                  comment="实体类型，如 daily_log"),
        sa.Column("entity_id", _uuid_type(), nullable=False, comment="实体ID"),
        sa.Column("content_sha256", sa.String(64), nullable=False,
                  comment="内容哈希（SHA256 十六进制）"),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1",
                  comment="修订号（同一实体多次签署时递增）"),
        sa.Column("signed_at", sa.DateTime(), nullable=False,
                  comment="签署时间"),
        sa.Column("signed_by", _uuid_type(), nullable=True, comment="签署人"),
        sa.Column("signature_payload", sa.Text(), nullable=True,
                  comment="签名载荷（算法/字段清单/摘要信息）"),
        sa.ForeignKeyConstraint(["signed_by"], ["users.id"]),
    )
    op.create_index("ix_archive_signatures_entity_type", "archive_signatures", ["entity_type"])
    op.create_index("ix_archive_signatures_entity_id", "archive_signatures", ["entity_id"])
    # 校验路径固定按 (类型, 实体, 修订号倒序) 取最新一条
    op.create_index(
        "ix_archive_signatures_lookup", "archive_signatures",
        ["entity_type", "entity_id", "revision"],
    )


def downgrade() -> None:
    op.drop_index("ix_archive_signatures_lookup", table_name="archive_signatures")
    op.drop_index("ix_archive_signatures_entity_id", table_name="archive_signatures")
    op.drop_index("ix_archive_signatures_entity_type", table_name="archive_signatures")
    op.drop_table("archive_signatures")
