"""使用研究、不可变测量/复核和私有费用附件；不改既有业务表。"""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision = "044_effect_measurement"
down_revision = "043_evidence_review"
branch_labels = None
depends_on = None

_APPEND_TABLES = ("effect_measurements", "effect_reviews", "effect_attachments", "effect_cost_reviews")


def upgrade():
    if op.get_bind().dialect.name == "sqlite":
        return
    op.create_table("effect_studies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("work_task_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("work_tasks.id", ondelete="RESTRICT")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False), sa.Column("purpose", sa.String(30), nullable=False),
        sa.Column("source_kind", sa.String(30), nullable=False), sa.Column("period_start", sa.Date()), sa.Column("period_end", sa.Date()),
        sa.Column("participant_ids", sa.JSON(), nullable=False),
        sa.Column("git_version", sa.String(100)), sa.Column("migration_version", sa.String(100)),
        sa.Column("model_version", sa.String(150)), sa.Column("prompt_version", sa.String(100)),
        sa.Column("quality_criteria", sa.JSON(), nullable=False), sa.Column("quality_sha256", sa.String(64), nullable=False),
        sa.Column("protocol", sa.JSON(), nullable=False), sa.Column("protocol_sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("frozen_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT")), sa.Column("frozen_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), nullable=False), sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("version >= 1", name="ck_effect_study_version"),
        sa.CheckConstraint("status IN ('draft','frozen','closed')", name="ck_effect_study_status"),
        sa.CheckConstraint("source_kind IN ('real_capture','demo','synthetic','legacy_unknown')", name="ck_effect_study_source"),
        sa.CheckConstraint("purpose IN ('daily_log','report','review','configuration')", name="ck_effect_study_purpose"))
    op.create_index("ix_effect_studies_project_created", "effect_studies", ["project_id", "created_at"])

    op.create_table("effect_measurements",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("study_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("effect_studies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("logical_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("study_version", sa.Integer(), nullable=False),
        sa.Column("supersedes_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("effect_measurements.id", ondelete="RESTRICT")),
        sa.Column("operator_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_kind", sa.String(30), nullable=False), sa.Column("protocol_sha256", sa.String(64), nullable=False),
        sa.Column("quality_sha256", sa.String(64), nullable=False), sa.Column("pair_id", sa.String(80), nullable=False),
        sa.Column("input_sha256", sa.String(64), nullable=False), sa.Column("method", sa.String(20), nullable=False),
        sa.Column("attempt_status", sa.String(20), nullable=False),
        sa.Column("active_minutes", sa.Numeric(18, 6)), sa.Column("wait_minutes", sa.Numeric(18, 6)),
        sa.Column("review_minutes", sa.Numeric(18, 6)), sa.Column("rework_minutes", sa.Numeric(18, 6)),
        sa.Column("time_basis", sa.JSON(), nullable=False), sa.Column("wall_started_at", sa.DateTime()), sa.Column("wall_ended_at", sa.DateTime()),
        sa.Column("actual_cost", sa.Numeric(18, 6)), sa.Column("currency", sa.String(3)), sa.Column("bill_reference", sa.String(500)),
        sa.Column("fallback_for_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("effect_measurements.id", ondelete="RESTRICT")),
        sa.Column("output_sha256", sa.String(64)), sa.Column("note", sa.Text()), sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("measurement_sha256", sa.String(64), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("study_id", "logical_id", "revision", name="uq_effect_measurement_revision"),
        sa.UniqueConstraint("study_id", "study_version", name="uq_effect_measurement_study_version"),
        sa.UniqueConstraint("supersedes_id", name="uq_effect_measurement_supersedes"),
        sa.CheckConstraint("revision >= 1", name="ck_effect_measurement_revision"),
        sa.CheckConstraint("study_version >= 2", name="ck_effect_measurement_study_version"),
        sa.CheckConstraint("method IN ('manual','system')", name="ck_effect_measurement_method"),
        sa.CheckConstraint("attempt_status IN ('completed','refused','failed','not_run')", name="ck_effect_measurement_status"),
        sa.CheckConstraint("source_kind IN ('real_capture','demo','synthetic','legacy_unknown')", name="ck_effect_measurement_source"),
        sa.CheckConstraint("active_minutes >= 0 AND wait_minutes >= 0 AND review_minutes >= 0 AND rework_minutes >= 0 AND actual_cost >= 0",
            name="ck_effect_measurement_nonnegative"))
    op.create_index("ix_effect_measurements_study_created", "effect_measurements", ["study_id", "created_at"])

    op.create_table("effect_reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("study_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("effect_studies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("measurement_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("effect_measurements.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("measurement_revision", sa.Integer(), nullable=False), sa.Column("study_version", sa.Integer(), nullable=False),
        sa.Column("measurement_sha256", sa.String(64), nullable=False), sa.Column("quality_sha256", sa.String(64), nullable=False),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quality_result", sa.String(30), nullable=False), sa.Column("criteria_results", sa.JSON(), nullable=False),
        sa.Column("evidence_reference", sa.String(500)), sa.Column("note", sa.Text()), sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("review_sha256", sa.String(64), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("study_id", "study_version", name="uq_effect_review_study_version"),
        sa.CheckConstraint("measurement_revision >= 1", name="ck_effect_review_revision"),
        sa.CheckConstraint("study_version >= 2", name="ck_effect_review_study_version"),
        sa.CheckConstraint("quality_result IN ('accepted','needs_revision','rejected','insufficient')", name="ck_effect_review_quality"))
    op.create_index("ix_effect_reviews_measurement_created", "effect_reviews", ["measurement_id", "created_at"])

    op.create_table("effect_attachments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("study_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("effect_studies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("measurement_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("effect_measurements.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("measurement_revision", sa.Integer(), nullable=False), sa.Column("measurement_sha256", sa.String(64), nullable=False),
        sa.Column("study_version", sa.Integer(), nullable=False),
        sa.Column("uploaded_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_kind", sa.String(30), nullable=False), sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("storage_key", sa.String(150), nullable=False), sa.Column("mime_type", sa.String(40), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False), sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("byte_sha256", sa.String(64), nullable=False), sa.Column("attachment_sha256", sa.String(64), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("storage_key"), sa.UniqueConstraint("study_id", "study_version", name="uq_effect_attachment_study_version"),
        sa.CheckConstraint("size_bytes > 0 AND size_bytes <= 10485760", name="ck_effect_attachment_size"),
        sa.CheckConstraint("measurement_revision >= 1 AND study_version >= 2", name="ck_effect_attachment_version"),
        sa.CheckConstraint("page_count >= 1", name="ck_effect_attachment_pages"),
        sa.CheckConstraint("mime_type IN ('image/png','image/jpeg','application/pdf')", name="ck_effect_attachment_mime"))
    op.create_index("ix_effect_attachments_measurement", "effect_attachments", ["measurement_id", "created_at"])

    op.create_table("effect_cost_reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("study_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("effect_studies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("attachment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("effect_attachments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("measurement_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("effect_measurements.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("measurement_revision", sa.Integer(), nullable=False), sa.Column("measurement_sha256", sa.String(64), nullable=False),
        sa.Column("attachment_sha256", sa.String(64), nullable=False), sa.Column("byte_sha256", sa.String(64), nullable=False),
        sa.Column("study_version", sa.Integer(), nullable=False),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("result", sa.String(24), nullable=False), sa.Column("observed_amount", sa.Numeric(18, 6)),
        sa.Column("observed_currency", sa.String(3)), sa.Column("page_numbers", sa.JSON(), nullable=False),
        sa.Column("verification_basis", sa.Text(), nullable=False), sa.Column("note", sa.Text()),
        sa.Column("review_sha256", sa.String(64), nullable=False), sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("study_id", "study_version", name="uq_effect_cost_review_study_version"),
        sa.CheckConstraint("measurement_revision >= 1 AND study_version >= 2", name="ck_effect_cost_review_version"),
        sa.CheckConstraint("result IN ('consistent','inconsistent','insufficient')", name="ck_effect_cost_review_result"),
        sa.CheckConstraint("observed_amount >= 0", name="ck_effect_cost_review_amount"))
    op.create_index("ix_effect_cost_reviews_attachment", "effect_cost_reviews", ["attachment_id", "created_at"])

    op.execute("""CREATE FUNCTION zhimou_effect_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'effect records are append-only';
    END;
    $$""")
    for table in _APPEND_TABLES:
        op.execute(f"CREATE TRIGGER trg_{table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION zhimou_effect_append_only()")
    op.execute("""CREATE FUNCTION zhimou_effect_study_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            IF OLD.status IN ('frozen', 'closed') THEN
                RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'frozen effect study cannot be deleted';
            END IF;
            RETURN OLD;
        END IF;
        IF NEW.source_kind IS DISTINCT FROM OLD.source_kind THEN
            RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'effect study source kind is immutable';
        END IF;
        IF OLD.status = 'closed' AND NEW.status IS DISTINCT FROM 'closed' THEN
            RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'closed effect study cannot be reopened';
        END IF;
        IF OLD.status = 'frozen' AND NEW.status NOT IN ('frozen', 'closed') THEN
            RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'frozen effect study cannot return to draft';
        END IF;
        IF OLD.status IN ('frozen', 'closed') AND
            (to_jsonb(NEW) - ARRAY['version', 'updated_at', 'status']) IS DISTINCT FROM
            (to_jsonb(OLD) - ARRAY['version', 'updated_at', 'status']) THEN
            RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'frozen effect study fields are immutable';
        END IF;
        -- 服务先CAS递增，再flush同一版本的状态/字段；这两个SQL步骤都合法。
        IF NEW.version NOT IN (OLD.version, OLD.version + 1) THEN
            RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'effect study version cannot decrease or skip';
        END IF;
        RETURN NEW;
    END;
    $$""")
    op.execute("CREATE TRIGGER trg_effect_studies_guard BEFORE UPDATE OR DELETE ON effect_studies "
        "FOR EACH ROW EXECUTE FUNCTION zhimou_effect_study_guard()")


def downgrade():
    if op.get_bind().dialect.name == "sqlite":
        return
    op.drop_table("effect_cost_reviews")
    op.drop_table("effect_attachments")
    op.drop_table("effect_reviews")
    op.drop_table("effect_measurements")
    op.drop_table("effect_studies")
    op.execute("DROP FUNCTION zhimou_effect_append_only()")
    op.execute("DROP FUNCTION zhimou_effect_study_guard()")
