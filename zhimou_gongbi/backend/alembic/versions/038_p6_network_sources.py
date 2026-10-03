"""P6原始关系/日历出处。旧批次不回填，日历未解码不按固定小时换天。"""
import sqlalchemy as sa
from alembic import op

revision = "038_p6_network_sources"
down_revision = "037_mainline_binding"
branch_labels = None
depends_on = None


def _uuid_type():
    from sqlalchemy.dialects.postgresql import UUID
    return UUID(as_uuid=True)


def upgrade():
    if op.get_bind().dialect.name == "sqlite":
        return
    op.add_column("p6_imports", sa.Column("network_metadata", sa.JSON(), nullable=True))
    op.add_column("p6_tasks", sa.Column("source_snapshot", sa.JSON(), nullable=True))
    op.add_column("p6_tasks", sa.Column("planned_duration_hours", sa.Numeric(18, 6), nullable=True))
    op.create_table("p6_source_relations",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("project_id", _uuid_type(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("import_id", _uuid_type(), sa.ForeignKey("p6_imports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_row_number", sa.Integer(), nullable=False),
        *[sa.Column(name, sa.String(128), nullable=True) for name in ("source_relation_id", "predecessor_source_id", "successor_source_id", "predecessor_source_project_id", "successor_source_project_id")],
        sa.Column("predecessor_task_id", _uuid_type(), sa.ForeignKey("p6_tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("successor_task_id", _uuid_type(), sa.ForeignKey("p6_tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("relation_type_raw", sa.String(128), nullable=True),
        sa.Column("relation_type", sa.String(2), nullable=True),
        sa.Column("lag_raw", sa.Text(), nullable=True),
        sa.Column("lag_hours", sa.Numeric(18, 6), nullable=True),
        sa.Column("parse_status", sa.String(24), nullable=False),
        sa.Column("reasons", sa.JSON(), nullable=False),
        sa.Column("raw_fields", sa.JSON(), nullable=False),
        sa.Column("captured_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("import_id", "source_row_number", name="uq_p6_source_relation_row"))
    op.create_table("p6_source_calendars",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("project_id", _uuid_type(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("import_id", _uuid_type(), sa.ForeignKey("p6_imports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_row_number", sa.Integer(), nullable=False),
        sa.Column("source_calendar_id", sa.String(128), nullable=True),
        sa.Column("name", sa.String(255), nullable=True),
        sa.Column("base_calendar_id", sa.String(128), nullable=True),
        sa.Column("calendar_type_raw", sa.String(128), nullable=True),
        *[sa.Column(name, sa.Numeric(18, 6), nullable=True) for name in ("day_hours", "week_hours", "month_hours", "year_hours")],
        sa.Column("calendar_data_raw", sa.Text(), nullable=True),
        sa.Column("parse_status", sa.String(24), nullable=False),
        sa.Column("reasons", sa.JSON(), nullable=False),
        sa.Column("raw_fields", sa.JSON(), nullable=False),
        sa.Column("captured_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("import_id", "source_calendar_id", name="uq_p6_source_calendar_id"),
        sa.UniqueConstraint("import_id", "source_row_number", name="uq_p6_source_calendar_row"))
    for table, names in (("p6_source_relations", ("project_id", "import_id", "predecessor_task_id", "successor_task_id")), ("p6_source_calendars", ("project_id", "import_id"))):
        for name in names:
            op.create_index(f"ix_{table}_{name}", table, [name])


def downgrade():
    if op.get_bind().dialect.name == "sqlite":
        return
    op.drop_table("p6_source_calendars")
    op.drop_table("p6_source_relations")
    op.drop_column("p6_tasks", "planned_duration_hours")
    op.drop_column("p6_tasks", "source_snapshot")
    op.drop_column("p6_imports", "network_metadata")
