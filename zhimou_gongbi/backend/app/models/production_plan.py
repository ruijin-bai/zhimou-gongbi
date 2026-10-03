"""轻量生产兑现：周计划任务。

计划只绑定现有 WBS/BOQ 节点（``workpoints``），实际量和产值不另起一套填报，
统一从已批准日报聚合。因此计划、现场记录和影像可以在同一条证据链内回溯。
"""
import uuid
from datetime import datetime, timezone, timezone

from sqlalchemy import Column, Date, DateTime, ForeignKey, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.db_types import StrSafeUUID
from app.database import Base
from app.core.time_utils import utcnow_naive


class WeeklyPlanTask(Base):
    """一项周计划目标；一个 WBS 节点同一周可拆成多道工序任务。"""

    __tablename__ = "weekly_plan_tasks"
    __table_args__ = (
        # 日报实际量目前按 workpoint 聚合；同一节点同一周只允许一个任务，避免
        # 同一笔实际量被拆分任务重复计入项目总量。
        UniqueConstraint("project_id", "workpoint_id", "week_start", name="uq_weekly_plan_task"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    workpoint_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=False, index=True)
    week_start = Column(Date, nullable=False, index=True, comment="计划周起始日")
    name = Column(String(200), nullable=False, comment="任务/工序名称")
    description = Column(Text, nullable=True, comment="计划说明")
    target_quantity = Column(Numeric(18, 3), nullable=False, comment="本周目标工程量")
    quantity_unit = Column(String(20), nullable=False, comment="目标工程量单位")
    # 计划确认时固化 BOQ 单价，避免后续清单调价改写历史周计划口径。
    unit_price = Column(Numeric(18, 2), nullable=True, comment="计划单价快照")
    target_output_value = Column(Numeric(18, 2), nullable=True, comment="目标产值；为空则按目标量乘单价")
    owner_name = Column(String(100), nullable=True, comment="责任人/班组")
    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)
    updated_at = Column(
        DateTime,
        default=lambda: utcnow_naive(),
        onupdate=lambda: utcnow_naive(),
        nullable=False,
    )

    project = relationship("Project", back_populates="weekly_plan_tasks")
    workpoint = relationship("Workpoint", back_populates="weekly_plan_tasks")
