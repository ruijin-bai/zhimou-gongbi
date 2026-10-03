"""日报产值发布标记 —— 「提交 ≠ 批准」口径改造。

产值口径由「日报 status = submitted」改为「output_value_published_at 非空」：
提交只表示技术员写完了，**不表示有人核对过**；产值必须在批准时才进入统计，
退回时清空，避免未核对数据落到成本/产值口径上。

⚠️ 迁移里**必须回填**历史已批准日报的标记（本文件 upgrade 内完成）：
否则新口径生效瞬间产值会归零（缺少标记 = 不计入）。
参考 OpenConstructionERP 的 `v3286_diary_labour_published`：改口径不加幂等标记，
历史数据会在新逻辑生效时被重复计入或漏计。
"""
from alembic import op
import sqlalchemy as sa

revision = "022_output_value_published"
down_revision = "021_report_ai_narrative"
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
    cols = {c["name"] for c in sa.inspect(bind).get_columns("daily_logs")}
    if "output_value_published_at" not in cols:
        op.add_column(
            "daily_logs",
            sa.Column(
                "output_value_published_at", sa.DateTime(), nullable=True,
                comment="产值进入统计的时间（批准时置位，退回时清空）",
            ),
        )
    if "output_value_published_by" not in cols:
        op.add_column(
            "daily_logs",
            sa.Column(
                "output_value_published_by", _uuid_type(), nullable=True,
                comment="产值发布操作人",
            ),
        )

    # 回填：已批准的日报按批准时间补标记，保证口径切换前后产值一致（幂等）
    op.execute(
        """
        UPDATE daily_logs
           SET output_value_published_at = COALESCE(approved_at, submitted_at, created_at),
               output_value_published_by = COALESCE(approved_by, submitted_by)
         WHERE status = 'submitted'
           AND output_value_published_at IS NULL
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("daily_logs")}
    if "output_value_published_by" in cols:
        op.drop_column("daily_logs", "output_value_published_by")
    if "output_value_published_at" in cols:
        op.drop_column("daily_logs", "output_value_published_at")
