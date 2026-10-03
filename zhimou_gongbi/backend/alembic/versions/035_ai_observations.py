"""T11 AI 观察与字段确认：ai_observations / observation_field_confirmations

对应 `docs/competition-upgrade/domain-contracts.md` 第 1 节与 01 第 5/8 节。

要点：
- `ai_observations` 是**只追加**的识别尝试历史（每次尝试一行，`job_id` 唯一）；
  现有 `recognition_results` 与影像是 1:1，重识别会替换旧结果，导致
  "正式记录当时引用的 AI 依据"消失 —— 这张表补上那条证据链。
- 字段级证据引用 `field_citations`：这个字段的值来自哪些输入影像。
- `sufficiency` / `contradictions` 是**建议**，确认前不得进入实绩（R04）。
- `observation_field_confirmations` 记录人工确认（含 `unknown`：看不清 ≠ 填 0）。

SQLite 分支为安全 no-op（演示库由 create_all 管理）。
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "035_ai_observations"
down_revision = "034_warnings_outbox"
branch_labels = None
depends_on = None

_OBS_STATUS = sa.Enum(
    "pending", "confirmed", "rejected", "failed",
    name="observationstatus", native_enum=False,
)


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

    if not _has_table(bind, "ai_observations"):
        op.create_table(
            "ai_observations",
            sa.Column("id", _uuid_type(), primary_key=True),
            sa.Column("project_id", _uuid_type(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("job_id", _uuid_type(), sa.ForeignKey("recognition_jobs.id", ondelete="CASCADE"), nullable=False),
            sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("primary_image_id", _uuid_type(), sa.ForeignKey("site_images.id", ondelete="SET NULL"), nullable=True),
            sa.Column("input_image_ids", sa.Text(), nullable=True),
            sa.Column("input_image_sha256", sa.Text(), nullable=True),
            sa.Column("provider", sa.String(100), nullable=True),
            sa.Column("model_name", sa.String(150), nullable=True),
            sa.Column("prompt_version", sa.String(100), nullable=True),
            sa.Column("prompt_hash", sa.String(64), nullable=True),
            sa.Column("fields", sa.Text(), nullable=True),
            sa.Column("field_citations", sa.Text(), nullable=True),
            sa.Column("rationale", sa.Text(), nullable=True),
            sa.Column("sufficiency", sa.Text(), nullable=True),
            sa.Column("contradictions", sa.Text(), nullable=True),
            sa.Column("suggested_actions", sa.Text(), nullable=True),
            sa.Column("status", _OBS_STATUS, nullable=False, server_default="pending"),
            sa.Column("failure_code", sa.String(80), nullable=True),
            sa.Column("failure_reason", sa.Text(), nullable=True),
            sa.Column("daily_log_id", _uuid_type(), sa.ForeignKey("daily_logs.id", ondelete="SET NULL"), nullable=True),
            sa.Column("referenced_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("job_id", name="uq_ai_observation_job"),
        )
        op.create_index("ix_ai_observations_project_id", "ai_observations", ["project_id"])
        op.create_index("ix_ai_observations_status", "ai_observations", ["status"])
        op.create_index("ix_ai_observations_image", "ai_observations", ["primary_image_id", "created_at"])
        op.create_index("ix_ai_observations_daily_log", "ai_observations", ["daily_log_id"])

    if not _has_table(bind, "observation_field_confirmations"):
        op.create_table(
            "observation_field_confirmations",
            sa.Column("id", _uuid_type(), primary_key=True),
            sa.Column("observation_id", _uuid_type(), sa.ForeignKey("ai_observations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("field_key", sa.String(100), nullable=False),
            sa.Column("ai_value", sa.Text(), nullable=True),
            sa.Column("confirmed_value", sa.Text(), nullable=True),
            sa.Column("is_modified", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("unknown", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("confirmed_by", _uuid_type(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("confirmed_at", sa.DateTime(), nullable=False),
            sa.Column("note", sa.Text(), nullable=True),
        )
        op.create_index(
            "ix_observation_field_confirmations_observation_id",
            "observation_field_confirmations", ["observation_id"],
        )
        op.create_index(
            "ix_obs_confirmations_lookup", "observation_field_confirmations",
            ["observation_id", "field_key"],
        )


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return
    for table in ("observation_field_confirmations", "ai_observations"):
        if _has_table(bind, table):
            op.drop_table(table)
