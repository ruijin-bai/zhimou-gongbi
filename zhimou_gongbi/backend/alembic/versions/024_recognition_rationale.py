"""识别结果增加「判断依据」字段 —— AI 信任三要素之一。

模型必须说明"结论是根据画面中的哪些可见特征得出的"。
没有理由的结论无法被现场复核，等于黑箱；审核人只能整体采信或整体否定。

配套：`app/ai/prompts.py` 统一要求模型返回 `rationale`，
`base_provider.parse_rationale()` 兼容各模型的不同键名写法。
历史数据无该字段 → 留空，前端如实显示「模型未给出判断依据」，不回填编造。
"""
from alembic import op
import sqlalchemy as sa

revision = "024_recognition_rationale"
down_revision = "023_archive_signature"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("recognition_results")}
    if "rationale" not in cols:
        op.add_column(
            "recognition_results",
            sa.Column("rationale", sa.Text(), nullable=True,
                      comment="模型给出的判断依据（依据画面哪些可见特征）"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("recognition_results")}
    if "rationale" in cols:
        op.drop_column("recognition_results", "rationale")
