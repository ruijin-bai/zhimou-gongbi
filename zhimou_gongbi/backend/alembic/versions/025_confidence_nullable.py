"""置信度列改为可空 + 清除被兜底值污染的 0.0。

## 为什么必须改

产品原则：**模型未返回置信度时不编造数字**（前端显示「未评估」）。
但该列此前是 `FLOAT NOT NULL DEFAULT 0.0`，服务层写入 None 时被列默认值兜成了 0.0
—— 等于对外宣称"模型对该识别有 0% 的把握"。这比不显示更糟：
现场会理解为"系统认为这条识别完全不可信"，而实际是模型压根没给置信度。

## 数据处置

仅清除 `source='ai'` 且 `confidence = 0.0` 的行（真实多模态模型不会恰好报 0.0，
这些就是被兜底值污染的行）。demo / rule_engine 行的置信度属种子数据，保持不动。
"""
from alembic import op
import sqlalchemy as sa

revision = "025_confidence_nullable"
down_revision = "024_recognition_rationale"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "recognition_results", "confidence",
        existing_type=sa.Float(), nullable=True,
        existing_server_default=None, server_default=None,
        comment="置信度(0-1)；NULL=模型未给出，不编造数字",
    )
    # 清除被 NOT NULL DEFAULT 0.0 兜出来的假值（幂等）
    op.execute(
        """
        UPDATE recognition_results
           SET confidence = NULL
         WHERE source = 'ai' AND confidence = 0.0
        """
    )


def downgrade() -> None:
    # 回滚时 NULL 无法还原成"模型真实值"，按 0.0（旧的兜底语义）写回后再恢复非空约束
    op.execute("UPDATE recognition_results SET confidence = 0.0 WHERE confidence IS NULL")
    op.alter_column(
        "recognition_results", "confidence",
        existing_type=sa.Float(), nullable=False, server_default="0.0",
    )
