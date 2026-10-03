"""T10 预警、通知与反馈：warnings / warning_events / outbox_deliveries

对应 `docs/competition-upgrade/domain-contracts.md` 第 1/2 节与 01 第 7.6/7.7 节。

要点：
- `warnings`：规则版本化（rule_code/rule_version/rule_params）、口径（as_of/fact_cutoff）、
  证据引用与 `evidence_sufficient`（证据不足必须单列）、责任人与期限、生命周期状态与轮次；
- `warning_events`：只追加的流转轨迹（轮次保留，重开不删历史）；
- `outbox_deliveries`：事务性 outbox，唯一键 `(event_key, channel, recipient_ref)`
  保证"同一事件同一渠道同一收件人只投一次"。

SQLite 分支为安全 no-op（演示库由 create_all 管理）。
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "034_warnings_outbox"
down_revision = "033_p6_baseline_mapping"
branch_labels = None
depends_on = None

_WARNING_STATUS = sa.Enum(
    "open", "acknowledged", "in_progress", "pending_review", "closed", "dismissed",
    name="warningstatus", native_enum=False,
)
_WARNING_SEVERITY = sa.Enum("info", "warning", "critical", name="warningseverity", native_enum=False)
_OUTBOX_STATUS = sa.Enum("pending", "delivered", "failed", "skipped", name="outboxstatus", native_enum=False)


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

    if not _has_table(bind, "warnings"):
        op.create_table(
            "warnings",
            sa.Column("id", _uuid_type(), primary_key=True),
            sa.Column("project_id", _uuid_type(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("rule_code", sa.String(48), nullable=False),
            sa.Column("rule_version", sa.String(24), nullable=False),
            sa.Column("rule_params", sa.Text(), nullable=True),
            sa.Column("plan_version", sa.String(64), nullable=True),
            sa.Column("as_of", sa.DateTime(), nullable=True),
            sa.Column("fact_cutoff", sa.DateTime(), nullable=True),
            sa.Column("subject_type", sa.String(32), nullable=False),
            sa.Column("subject_id", sa.String(64), nullable=False),
            sa.Column("subject_label", sa.String(255), nullable=True),
            sa.Column("severity", _WARNING_SEVERITY, nullable=False),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("detail", sa.Text(), nullable=True),
            sa.Column("evidence_refs", sa.Text(), nullable=True),
            sa.Column("evidence_sufficient", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("dedup_key", sa.String(200), nullable=False),
            sa.Column("owner_id", _uuid_type(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("owner_name", sa.String(120), nullable=True),
            sa.Column("due_date", sa.DateTime(), nullable=True),
            sa.Column("linked_issue_id", _uuid_type(), sa.ForeignKey("issues.id", ondelete="SET NULL"), nullable=True),
            sa.Column("status", _WARNING_STATUS, nullable=False, server_default="open"),
            sa.Column("round", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("acknowledged_by", _uuid_type(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("acknowledged_at", sa.DateTime(), nullable=True),
            sa.Column("closed_by", _uuid_type(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("closed_at", sa.DateTime(), nullable=True),
            sa.Column("close_note", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("dedup_key", name="uq_warning_dedup_key"),
        )
        op.create_index("ix_warnings_project_id", "warnings", ["project_id"])
        op.create_index("ix_warnings_status", "warnings", ["status"])
        op.create_index("ix_warnings_project_status", "warnings", ["project_id", "status"])
        op.create_index("ix_warnings_subject", "warnings", ["subject_type", "subject_id"])

    if not _has_table(bind, "warning_events"):
        op.create_table(
            "warning_events",
            sa.Column("id", _uuid_type(), primary_key=True),
            sa.Column("warning_id", _uuid_type(), sa.ForeignKey("warnings.id", ondelete="CASCADE"), nullable=False),
            sa.Column("round", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("action", sa.String(32), nullable=False),
            sa.Column("from_status", sa.String(24), nullable=True),
            sa.Column("to_status", sa.String(24), nullable=True),
            sa.Column("actor_id", _uuid_type(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("actor_name", sa.String(120), nullable=True),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_warning_events_warning_id", "warning_events", ["warning_id"])

    if not _has_table(bind, "outbox_deliveries"):
        op.create_table(
            "outbox_deliveries",
            sa.Column("id", _uuid_type(), primary_key=True),
            sa.Column("project_id", _uuid_type(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=True),
            sa.Column("warning_id", _uuid_type(), sa.ForeignKey("warnings.id", ondelete="CASCADE"), nullable=True),
            sa.Column("event_key", sa.String(200), nullable=False),
            sa.Column("channel", sa.String(24), nullable=False, server_default="in_app"),
            sa.Column("recipient_ref", sa.String(120), nullable=False),
            sa.Column("payload", sa.Text(), nullable=True),
            sa.Column("status", _OUTBOX_STATUS, nullable=False, server_default="pending"),
            sa.Column("attempt", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("next_attempt_at", sa.DateTime(), nullable=True),
            sa.Column("receipt", sa.String(255), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("delivered_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("event_key", "channel", "recipient_ref", name="uq_outbox_delivery_target"),
        )
        op.create_index("ix_outbox_deliveries_project_id", "outbox_deliveries", ["project_id"])
        op.create_index("ix_outbox_deliveries_warning_id", "outbox_deliveries", ["warning_id"])
        op.create_index("ix_outbox_deliveries_status", "outbox_deliveries", ["status"])
        op.create_index("ix_outbox_status_next_attempt", "outbox_deliveries", ["status", "next_attempt_at"])


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return
    for table in ("outbox_deliveries", "warning_events", "warnings"):
        if _has_table(bind, table):
            op.drop_table(table)
