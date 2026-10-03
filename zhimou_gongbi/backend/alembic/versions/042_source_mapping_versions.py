"""来源关联治理修订与词表CAS。仅新版本结构，旧来源行保持修订1且不补签。"""
import sqlalchemy as sa
from alembic import op

revision = "042_source_mapping_versions"
down_revision = "041_report_ledger_snapshot"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name == "sqlite":
        return
    from sqlalchemy.dialects.postgresql import UUID
    op.add_column("project_source_mappings", sa.Column("governance_revision", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("project_source_mappings", sa.Column("supersedes_id", UUID(as_uuid=True), nullable=True))
    op.add_column("project_source_mappings", sa.Column("confirmed_by", UUID(as_uuid=True), nullable=True))
    op.add_column("project_source_mappings", sa.Column("confirmed_at", sa.DateTime(), nullable=True))
    op.create_foreign_key("fk_source_mapping_supersedes", "project_source_mappings", "project_source_mappings", ["supersedes_id"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_source_mapping_confirmer", "project_source_mappings", "users", ["confirmed_by"], ["id"], ondelete="SET NULL")
    op.drop_constraint("uq_project_source_mapping_version", "project_source_mappings", type_="unique")
    op.create_unique_constraint("uq_source_mapping_governance_revision", "project_source_mappings", ["project_id", "source_system", "external_id", "source_version", "governance_revision"])
    op.create_index("uq_source_mapping_active_identity", "project_source_mappings", ["project_id", "source_system", "external_id", "source_version"], unique=True, postgresql_where=sa.text("is_active"))
    op.add_column("project_dictionaries", sa.Column("revision", sa.Integer(), nullable=False, server_default="1"))


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return
    if bind.execute(sa.text("SELECT EXISTS(SELECT 1 FROM project_source_mappings WHERE governance_revision > 1)")).scalar():
        raise RuntimeError("已有来源治理历史修订，不能降级为覆盖式单行约束；请先制定保留历史的恢复方案")
    op.drop_column("project_dictionaries", "revision")
    op.drop_index("uq_source_mapping_active_identity", table_name="project_source_mappings")
    op.drop_constraint("uq_source_mapping_governance_revision", "project_source_mappings", type_="unique")
    op.create_unique_constraint("uq_project_source_mapping_version", "project_source_mappings", ["project_id", "source_system", "external_id", "source_version"])
    op.drop_constraint("fk_source_mapping_supersedes", "project_source_mappings", type_="foreignkey")
    op.drop_constraint("fk_source_mapping_confirmer", "project_source_mappings", type_="foreignkey")
    for name in ("confirmed_at", "confirmed_by", "supersedes_id", "governance_revision"):
        op.drop_column("project_source_mappings", name)
