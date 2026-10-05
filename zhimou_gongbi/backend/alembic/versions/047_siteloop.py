"""SiteLoop: capture drafts, agent runs/suggestions, fixed-template report editions, weekly value records.

Additive only: new tables plus nullable users.workbench_role. No backfill of existing business data.
"""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision = "047_siteloop"
down_revision = "046_measure_decisions"
branch_labels = None
depends_on = None




def upgrade():
    if op.get_bind().dialect.name == "sqlite":
        return  # SQLite schemas are created from ORM metadata.
    op.add_column("users", sa.Column("workbench_role", sa.String(24), nullable=True))
    op.create_table("agent_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent_code", sa.String(32), nullable=False),
        sa.Column("trigger", sa.String(16), nullable=False),
        sa.Column("subject_type", sa.String(32)),
        sa.Column("subject_id", sa.String(64)),
        sa.Column("engine", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("input_digest", sa.JSON()),
        sa.Column("tool_calls", sa.JSON()),
        sa.Column("output", sa.JSON()),
        sa.Column("error", sa.Text()),
        sa.Column("started_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime()),
        sa.Column("duration_ms", sa.Integer()))
    op.create_index("ix_agent_runs_project_id", "agent_runs", ["project_id"])
    op.create_index("ix_agent_runs_project_agent", "agent_runs", ["project_id", "agent_code", "started_at"])
    op.create_table("agent_suggestions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent_code", sa.String(32), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("body", sa.Text()),
        sa.Column("evidence", sa.JSON()),
        sa.Column("proposed_action", sa.JSON()),
        sa.Column("subject_type", sa.String(32)),
        sa.Column("subject_id", sa.String(64)),
        sa.Column("dedupe_key", sa.String(160)),
        sa.Column("audience", sa.String(24)),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("decided_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("decided_at", sa.DateTime()),
        sa.Column("decision_note", sa.Text()),
        sa.Column("correction", sa.JSON()),
        sa.Column("result_type", sa.String(32)),
        sa.Column("result_id", sa.String(64)),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_agent_suggestions_run_id", "agent_suggestions", ["run_id"])
    op.create_index("ix_agent_suggestions_project_id", "agent_suggestions", ["project_id"])
    op.create_index("ix_agent_suggestions_project_status", "agent_suggestions", ["project_id", "status", "agent_code"])
    op.create_index("ix_agent_suggestions_dedupe", "agent_suggestions", ["project_id", "agent_code", "dedupe_key"])
    op.create_table("capture_drafts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("client_draft_id", sa.String(80), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("raw_text", sa.Text()),
        sa.Column("occurrence_date", sa.Date()),
        sa.Column("image_ids", sa.JSON()),
        sa.Column("parse", sa.JSON()),
        sa.Column("agent_run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("agent_runs.id", ondelete="SET NULL")),
        sa.Column("confirmed", sa.JSON()),
        sa.Column("corrections", sa.JSON()),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("daily_log_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("daily_logs.id", ondelete="SET NULL")),
        sa.Column("source_kind", sa.String(24), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("submitted_at", sa.DateTime()),
        sa.UniqueConstraint("project_id", "created_by", "client_draft_id", name="uq_capture_draft_client"))
    op.create_index("ix_capture_drafts_project_id", "capture_drafts", ["project_id"])
    op.create_index("ix_capture_drafts_project_status", "capture_drafts", ["project_id", "status"])
    op.create_table("report_editions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("template_code", sa.String(32), nullable=False),
        sa.Column("template_version", sa.String(16), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("revision_of_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("report_editions.id", ondelete="RESTRICT")),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("data_cutoff", sa.DateTime(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("sections", sa.JSON(), nullable=False),
        sa.Column("source_refs", sa.JSON()),
        sa.Column("narrative_engine", sa.String(64)),
        sa.Column("content_sha256", sa.String(64)),
        sa.Column("change_note", sa.Text()),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("published_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("published_at", sa.DateTime()),
        sa.UniqueConstraint("project_id", "template_code", "period_start", "revision", name="uq_report_edition_revision"))
    op.create_index("ix_report_editions_project_id", "report_editions", ["project_id"])
    op.create_index("ix_report_editions_period", "report_editions", ["project_id", "template_code", "period_start"])
    op.create_table("weekly_value_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("week_end", sa.Date(), nullable=False),
        sa.Column("output_value", sa.Numeric(18, 2), nullable=False),
        sa.Column("planned_value", sa.Numeric(18, 2)),
        sa.Column("currency", sa.String(8), nullable=False),
        sa.Column("source_kind", sa.String(24), nullable=False),
        sa.Column("source_file", sa.String(255)),
        sa.Column("source_row", sa.Integer()),
        sa.Column("note", sa.Text()),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("project_id", "week_start", "source_kind", name="uq_weekly_value_week_source"))
    op.create_index("ix_weekly_value_records_project_id", "weekly_value_records", ["project_id"])


def downgrade():
    if op.get_bind().dialect.name == "sqlite":
        return
    op.drop_table("weekly_value_records")
    op.drop_table("report_editions")
    op.drop_table("capture_drafts")
    op.drop_table("agent_suggestions")
    op.drop_table("agent_runs")
    op.drop_column("users", "workbench_role")
