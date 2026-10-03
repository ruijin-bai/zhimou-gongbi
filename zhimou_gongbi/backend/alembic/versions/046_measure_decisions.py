"""Freeze mitigation decisions and independent implementation reviews; no backfill."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision = "046_measure_decisions"
down_revision = "045_task_spatial_bindings"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name == "sqlite":
        return  # SQLite schemas are created from ORM metadata.
    op.create_table("measure_decisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("workpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("workpoints.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("work_task_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("work_tasks.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("import_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("p6_imports.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("p6_task_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("p6_tasks.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("issue_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("issues.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("fact_cutoff", sa.DateTime(), nullable=False),
        sa.Column("context_snapshot", sa.JSON(), nullable=False),
        sa.Column("context_sha256", sa.String(64), nullable=False),
        sa.Column("comparison_snapshot", sa.JSON(), nullable=False),
        sa.Column("selected_option_id", sa.String(100), nullable=False),
        sa.Column("quantity_basis", sa.String(30), nullable=False),
        sa.Column("quantity_note", sa.Text()),
        sa.Column("selection_reason", sa.Text(), nullable=False),
        sa.Column("review_goal", sa.Text(), nullable=False),
        sa.Column("supersedes_decision_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("measure_decisions.id", ondelete="RESTRICT")),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_sha256", sa.String(64), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("project_id", "created_by", "request_id", name="uq_measure_decision_request"),
        sa.UniqueConstraint("issue_id", name="uq_measure_decision_issue"),
        sa.CheckConstraint("quantity_basis IN ('frozen_task','manual_assumption')", name="ck_measure_decision_quantity_basis"),
        sa.CheckConstraint("length(trim(selected_option_id)) > 0 AND length(trim(selection_reason)) > 0 AND length(trim(review_goal)) > 0", name="ck_measure_decision_selection"),
        sa.CheckConstraint("length(context_sha256) = 64 AND length(request_sha256) = 64", name="ck_measure_decision_hashes"))
    op.create_index("ix_measure_decisions_project_plan", "measure_decisions", ["project_id", "import_id", "p6_task_id", "created_at"])
    op.create_table("measure_decision_reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("decision_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("measure_decisions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("issue_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("issues.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("issue_version", sa.Integer(), nullable=False),
        sa.Column("issue_round", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("assessment", sa.String(30), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("review_image_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("site_images.id", ondelete="RESTRICT")),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("fact_cutoff", sa.DateTime(), nullable=False),
        sa.Column("production_shifts", sa.Numeric(24, 6)),
        sa.Column("preparation_shifts", sa.Numeric(24, 6)),
        sa.Column("cost_amount", sa.Numeric(24, 6)),
        sa.Column("currency", sa.String(3)),
        sa.Column("resource_note", sa.Text()),
        sa.Column("measurement_basis", sa.Text()),
        sa.Column("context_sha256", sa.String(64), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_sha256", sa.String(64), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("decision_id", "created_by", "request_id", name="uq_measure_decision_review_request"),
        sa.UniqueConstraint("decision_id", "issue_round", name="uq_measure_decision_review_round"),
        sa.CheckConstraint("issue_version >= 1 AND issue_round >= 1", name="ck_measure_decision_review_issue_version"),
        sa.CheckConstraint("action IN ('approve_review','return_review')", name="ck_measure_decision_review_action"),
        sa.CheckConstraint("assessment IN ('observed_improvement','not_improved','insufficient_evidence')", name="ck_measure_decision_review_assessment"),
        sa.CheckConstraint("end_date >= start_date", name="ck_measure_decision_review_period"),
        sa.CheckConstraint("production_shifts >= 0 AND preparation_shifts >= 0 AND cost_amount >= 0", name="ck_measure_decision_review_nonnegative"),
        sa.CheckConstraint("length(context_sha256) = 64 AND length(request_sha256) = 64", name="ck_measure_decision_review_hashes"))
    op.create_index("ix_measure_decision_reviews_project_created", "measure_decision_reviews", ["project_id", "created_at"])
    op.execute("""CREATE FUNCTION zhimou_measure_decision_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'measure decisions and reviews are append-only';
    END;
    $$""")
    for table in ("measure_decisions", "measure_decision_reviews"):
        op.execute(f"CREATE TRIGGER trg_{table}_append_only BEFORE UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION zhimou_measure_decision_append_only()")


def downgrade():
    if op.get_bind().dialect.name == "sqlite":
        return
    op.drop_table("measure_decision_reviews")
    op.drop_table("measure_decisions")
    op.execute("DROP FUNCTION zhimou_measure_decision_append_only()")
