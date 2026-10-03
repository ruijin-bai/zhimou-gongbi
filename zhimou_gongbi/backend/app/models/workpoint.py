"""Workpoint 分项表（多级树节点）

方案 A：节点即分项，单一自引用实体承载「单位工程 → 分部工程 → 分项工程 →
检验批」多级树。原独立 ConstructionPart 表已删除（数据并入 workpoints 树）。
"""
import enum
import uuid
from datetime import datetime, timezone, date

from sqlalchemy import (
    Column,
    String,
    Integer,
    DateTime,
    Date,
    Numeric,
    ForeignKey,
    Enum as SAEnum,
    Text,
)
from app.core.db_types import StrSafeUUID
from sqlalchemy.orm import relationship

from app.database import Base
from app.core.time_utils import utcnow_naive


class WorkpointStatus(str, enum.Enum):
    """分项状态枚举"""
    active = "active"        # 在建
    completed = "completed"  # 完工
    suspended = "suspended"  # 暂停


class NodeType(str, enum.Enum):
    """分项节点类型枚举（GB 50300 / GB 50500 国标层级）"""
    single_item = "single_item"            # 单项工程
    unit = "unit"                          # 单位工程
    division = "division"                  # 分部工程
    subdivision = "subdivision"            # 分项工程
    inspection_batch = "inspection_batch"  # 检验批


class Workpoint(Base):
    """分项表（多级树节点）"""
    __tablename__ = "workpoints"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属项目")
    name = Column(String(500), nullable=False, comment="分项名称（BOQ 清单名可为整句英文）")
    location = Column(String(500), nullable=True, comment="位置")
    manager = Column(String(100), nullable=True, comment="负责人")
    status = Column(SAEnum(WorkpointStatus), nullable=False, default=WorkpointStatus.active, comment="状态")
    description = Column(Text, nullable=True, comment="描述")

    # ===== 树结构字段（方案 A：自引用多级树，节点即分项）=====
    parent_id = Column(
        StrSafeUUID(as_uuid=True),
        ForeignKey("workpoints.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
        comment="父节点ID（自引用，空=根单位工程）",
    )
    hierarchy_level = Column(Integer, nullable=False, default=0, comment="层级深度序号：根=0，子节点=父+1")
    node_type = Column(SAEnum(NodeType), nullable=False, default=NodeType.unit, comment="节点类型（单位/分部/分项/检验批）")
    code = Column(String(100), nullable=True, comment="分项编码（可选）")

    # ===== 进度产值字段（WP0-05）=====
    start_date = Column(Date, nullable=True, comment="开工日期")
    planned_end_date = Column(Date, nullable=True, comment="计划完工日期")
    progress_percent = Column(Integer, nullable=True, comment="形象进度%（0-100）")
    quantity_value = Column(Numeric(18, 3), nullable=True, comment="合同工程量数值")
    quantity_unit = Column(String(20), nullable=True, comment="工程量单位（如 m³/t）")
    unit_price = Column(Numeric(18, 2), nullable=True, comment="工序单价（元/单位，BOQ 认价）")
    output_value = Column(Numeric(18, 2), nullable=True, comment="合同产值（元）")

    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False, comment="创建时间")
    updated_at = Column(DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False, comment="更新时间")

    # 关系
    project = relationship("Project", back_populates="workpoints")
    # 自引用树：删除由 DB CASCADE 负责（PRAGMA foreign_keys=ON / ON DELETE CASCADE）。
    # children 必须加 passive_deletes=True：否则 ORM 在发 DELETE 父节点前，会先把子节点
    # parent_id UPDATE 为 NULL（关系清理），导致子节点脱离父引用、DB 层 CASCADE 仅对根生效、
    # 子树变成孤儿。加 passive_deletes=True 后，ORM 把整棵子树交给 DB 级联删除。
    parent = relationship("Workpoint", remote_side="Workpoint.id", back_populates="children")
    children = relationship("Workpoint", back_populates="parent", passive_deletes=True)
    images = relationship("SiteImage", back_populates="workpoint")
    daily_logs = relationship("DailyLog", back_populates="workpoint")
    weekly_reports = relationship("WeeklyReport", back_populates="workpoint")
    monthly_reports = relationship("MonthlyReport", back_populates="workpoint")
    weekly_plan_tasks = relationship(
        "WeeklyPlanTask", back_populates="workpoint",
        cascade="all, delete-orphan", passive_deletes=True,
    )

    def __repr__(self) -> str:
        return f"<Workpoint {self.name} ({self.node_type.value if self.node_type else '?'})>"
