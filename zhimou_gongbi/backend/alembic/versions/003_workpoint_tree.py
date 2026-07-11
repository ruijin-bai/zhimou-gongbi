"""工点树迁移 — workpoints 加列 + construction_parts 并入（保留空表）

Revision ID: 003
Revises: 002
Create Date: 2026-01-03

说明：
- workpoints 增加 10 个树结构/进度产值字段（parent_id 自引用 FK ON DELETE CASCADE、
  hierarchy_level、node_type 枚举、code、start_date、planned_end_date、
  progress_percent、quantity_value、quantity_unit、output_value）。
- 存量 construction_parts 按 level 升序并入 workpoints（复用同一 UUID 作为 workpoint.id，
  parent_id 转写为同为迁移来的父 workpoint，node_type 按 level 映射），
  目标 workpoint.id 已存在则跳过（幂等）。
- 并入后清空 construction_parts（保留空表以保全 site_images.part_id 外键）。
- PostgreSQL 生产库使用 postgresql.UUID；其它方言自动降级为字符串。
- 幂等：先检查列是否存在，避免重复运行报错。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _uuid_type():
    """根据当前方言返回合适的 UUID 类型。"""
    bind = op.get_bind()
    dialect = getattr(bind, "dialect", None)
    dialect_name = getattr(dialect, "name", "postgresql")
    if dialect_name == "postgresql":
        from sqlalchemy.dialects import postgresql
        return postgresql.UUID(as_uuid=True)
    return sa.String(36)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("workpoints")}

    if "parent_id" not in cols:
        op.add_column(
            "workpoints",
            sa.Column(
                "parent_id",
                _uuid_type(),
                sa.ForeignKey("workpoints.id", ondelete="CASCADE"),
                nullable=True,
            ),
        )
        op.create_index("ix_workpoints_parent_id", "workpoints", ["parent_id"])

    # 普通字段
    simple_cols = [
        ("hierarchy_level", sa.Integer(), False, 0),
        ("progress_percent", sa.Integer(), True, None),
        ("quantity_value", sa.Numeric(18, 3), True, None),
        ("output_value", sa.Numeric(18, 2), True, None),
        ("quantity_unit", sa.String(20), True, None),
        ("code", sa.String(50), True, None),
        ("start_date", sa.Date(), True, None),
        ("planned_end_date", sa.Date(), True, None),
    ]
    for name, col_type, nullable, _default in simple_cols:
        if name not in cols:
            op.add_column("workpoints", sa.Column(name, col_type, nullable=nullable))

    if "node_type" not in cols:
        op.add_column(
            "workpoints",
            sa.Column(
                "node_type",
                sa.Enum("unit", "division", "subdivision", "inspection_batch", name="nodetype"),
                nullable=False,
                server_default="unit",
            ),
        )

    # 数据并入（与 SQLite 同逻辑：按 level 升序，目标 id 守卫）
    parts = bind.execute(
        sa.text(
            "SELECT id, workpoint_id, name, parent_id, level "
            "FROM construction_parts ORDER BY level ASC"
        )
    ).fetchall()
    for pid, wp_id, name, parent_id, level in parts:
        exists = bind.execute(
            sa.text("SELECT 1 FROM workpoints WHERE id = :id"), {"id": pid}
        ).first()
        if exists:
            continue
        proj = bind.execute(
            sa.text("SELECT project_id FROM workpoints WHERE id = :id"), {"id": wp_id}
        ).first()
        proj_id = proj[0] if proj else None
        node_type = "division" if level == 0 else "subdivision"
        bind.execute(
            sa.text(
                "INSERT INTO workpoints "
                "(id, project_id, name, parent_id, hierarchy_level, node_type, status, created_at, updated_at) "
                "VALUES (:id, :pid, :name, :parent_id, :lvl, :nt, 'active', now(), now())"
            ),
            {
                "id": pid,
                "pid": proj_id,
                "name": name,
                "parent_id": parent_id,
                "lvl": level,
                "nt": node_type,
            },
        )

    # 并入后清空 construction_parts（保留空表）
    bind.execute(sa.text("DELETE FROM construction_parts"))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("workpoints")}

    for name in [
        "parent_id", "hierarchy_level", "node_type", "code", "start_date",
        "planned_end_date", "progress_percent", "quantity_value", "quantity_unit", "output_value",
    ]:
        if name in cols:
            if name == "parent_id":
                try:
                    op.drop_index("ix_workpoints_parent_id", table_name="workpoints")
                except Exception:  # noqa: BLE001
                    pass
            op.drop_column("workpoints", name)
