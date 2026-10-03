"""Add explicit frozen task location references; no existing object backfill."""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op


revision = "045_task_spatial_bindings"
down_revision = "044_effect_measurement"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name == "sqlite":
        return  # SQLite schema remains owned by ORM metadata.
    op.create_table("task_spatial_bindings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("work_task_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("work_tasks.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("catalog_id", sa.String(100), nullable=False),
        sa.Column("asset_sha256", sa.String(64), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("marker_id", sa.String(200), nullable=False),
        sa.Column("route_label", sa.String(200), nullable=False),
        sa.Column("confirmation_note", sa.Text(), nullable=False),
        sa.Column("marker_snapshot", sa.JSON(), nullable=False),
        sa.Column("source_kind", sa.String(30), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="confirmed"),
        sa.Column("active_slot", sa.Integer(), nullable=True, server_default="1"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("confirmed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("revocation_reason", sa.Text(), nullable=True),
        sa.UniqueConstraint("work_task_id", "active_slot", name="uq_task_spatial_binding_active"),
        sa.CheckConstraint("version >= 1", name="ck_task_spatial_binding_version"),
        sa.CheckConstraint(
            "(status = 'confirmed' AND active_slot IS NOT NULL AND active_slot = 1 "
            "AND revoked_by IS NULL AND revoked_at IS NULL AND revocation_reason IS NULL) OR "
            "(status = 'revoked' AND active_slot IS NULL AND revoked_by IS NOT NULL "
            "AND revoked_at IS NOT NULL AND revocation_reason IS NOT NULL "
            "AND length(trim(revocation_reason)) > 0)",
            name="ck_task_spatial_binding_state"))
    op.create_index("ix_task_spatial_bindings_project_catalog_status", "task_spatial_bindings",
                    ["project_id", "catalog_id", "status"])
    op.execute("""CREATE FUNCTION zhimou_task_spatial_binding_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'task spatial bindings cannot be deleted';
        END IF;
        -- Only one atomic revocation is legal. Service CAS and permissions are
        -- still mandatory; this guard is the final invariant for direct SQL.
        IF OLD.status IS DISTINCT FROM 'confirmed' OR OLD.active_slot IS DISTINCT FROM 1 OR
            NEW.status IS DISTINCT FROM 'revoked' OR NEW.active_slot IS NOT NULL OR
            NEW.version IS DISTINCT FROM OLD.version + 1 OR NEW.revoked_by IS NULL OR
            NEW.revoked_at IS NULL OR NEW.revocation_reason IS NULL OR
            length(btrim(NEW.revocation_reason)) = 0 THEN
            RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'task spatial binding requires a single complete revocation';
        END IF;
        IF (to_jsonb(NEW) - ARRAY['status', 'active_slot', 'version', 'revoked_by', 'revoked_at', 'revocation_reason'])
            IS DISTINCT FROM
            (to_jsonb(OLD) - ARRAY['status', 'active_slot', 'version', 'revoked_by', 'revoked_at', 'revocation_reason']) THEN
            RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'task spatial binding source and location are immutable';
        END IF;
        RETURN NEW;
    END;
    $$""")
    op.execute("CREATE TRIGGER trg_task_spatial_bindings_guard BEFORE UPDATE OR DELETE ON task_spatial_bindings "
               "FOR EACH ROW EXECUTE FUNCTION zhimou_task_spatial_binding_guard()")


def downgrade():
    if op.get_bind().dialect.name == "sqlite":
        return
    op.drop_table("task_spatial_bindings")
    op.execute("DROP FUNCTION zhimou_task_spatial_binding_guard()")
