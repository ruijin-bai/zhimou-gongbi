"""周月报 AI 归纳列 ai_narrative。

存 AI 生成的「本期综述 + 风险提示 + 下期计划建议」。遵循去降级原则：
无 Key / 调用失败 / 返回不可解析时不写任何内容，前端明确提示失败，绝不落一个模板文本冒充 AI。
"""
from alembic import op
import sqlalchemy as sa

revision = "021_report_ai_narrative"
down_revision = "020_report_evidence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    for table in ("weekly_reports", "monthly_reports"):
        cols = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        if "ai_narrative" not in cols:
            op.add_column(table, sa.Column("ai_narrative", sa.Text(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    for table in ("weekly_reports", "monthly_reports"):
        cols = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        if "ai_narrative" in cols:
            op.drop_column(table, "ai_narrative")
