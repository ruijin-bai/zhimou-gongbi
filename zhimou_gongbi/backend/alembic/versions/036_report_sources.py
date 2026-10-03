"""T13 报告来源冻结：report_sources

对应 `docs/competition-upgrade/domain-contracts.md` 第 1/2 节与 01 第 5 节
（`ReportRevision/ReportSource`）、R06/R10/R14/R15。

T03 已在周/月报上落了 `source_snapshot`（JSON 列），但 JSON 列做不到三件事：
1. 逐项跳回原记录；
2. 报告发布后源文件被换掉时**按字节**检出（R14：不能只校验图片 ID）；
3. 某条实绩被更正后反查"哪些已发布报告受影响"。

`report_sources` 是这张逐条来源表：一行 = 一个修订引用的一个源对象 + 内容摘要。

SQLite 分支为安全 no-op（演示库由 create_all 管理）。
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "036_report_sources"
down_revision = "035_ai_observations"
branch_labels = None
depends_on = None


def _uuid_type():
    if op.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import UUID
        return UUID(as_uuid=True)
    return sa.String(36)


def _has_table(bind, name):
    return name in set(inspect(bind).get_table_names())


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return

    if not _has_table(bind, "report_sources"):
        op.create_table(
            "report_sources",
            sa.Column("id", _uuid_type(), primary_key=True),
            sa.Column("project_id", _uuid_type(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("report_kind", sa.String(16), nullable=False),
            sa.Column("report_id", _uuid_type(), nullable=False),
            sa.Column("report_revision", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("source_kind", sa.String(24), nullable=False),
            sa.Column("source_id", _uuid_type(), nullable=False),
            sa.Column("source_version", sa.Integer(), nullable=True),
            sa.Column("content_sha256", sa.String(64), nullable=True),
            sa.Column("file_path", sa.String(500), nullable=True),
            sa.Column("captured_at", sa.DateTime(), nullable=True),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "report_kind", "report_id", "source_kind", "source_id",
                name="uq_report_source",
            ),
        )
        op.create_index("ix_report_sources_project_id", "report_sources", ["project_id"])
        op.create_index("ix_report_sources_lookup", "report_sources", ["source_kind", "source_id"])
        op.create_index("ix_report_sources_report", "report_sources", ["report_kind", "report_id"])


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return
    if _has_table(bind, "report_sources"):
        op.drop_table("report_sources")
