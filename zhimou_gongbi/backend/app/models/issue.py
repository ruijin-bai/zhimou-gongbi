"""Issue 现场问题表 ORM 模型

问题管理闭环：发现 → 派发（责任单位/期限）→ 整改 → 复查 → 销项。
issues 从"日报里的文本"升级为可跟踪的实体，支持状态流转与周报量化（新增/销项/遗留）。
"""
import enum
import uuid
from datetime import datetime, timezone, date, timezone

from sqlalchemy import Column, String, Date, DateTime, Text, ForeignKey, Integer, Enum as SAEnum
from sqlalchemy.orm import relationship

from app.core.db_types import StrSafeUUID
from app.database import Base
from app.core.time_utils import utcnow_naive


class IssueStatus(str, enum.Enum):
    """问题状态枚举"""
    open = "open"              # 待整改
    dispatched = "dispatched"  # 已派发
    rectifying = "rectifying"  # 整改中
    resolved = "resolved"      # 已整改（待复查）
    closed = "closed"          # 已销项
    voided = "voided"          # 作废


class Issue(Base):
    __tablename__ = "issues"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属项目")
    workpoint_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("workpoints.id", ondelete="SET NULL"), nullable=True, index=True, comment="所属分项")
    daily_log_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("daily_logs.id", ondelete="SET NULL"), nullable=True, comment="来源日报")
    work_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("work_tasks.id", ondelete="RESTRICT"), nullable=True, index=True)
    owner_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    version = Column(Integer, nullable=False, default=1, server_default="1")
    round = Column(Integer, nullable=False, default=1, server_default="1")
    review_submitted_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    review_submitted_at = Column(DateTime, nullable=True)
    reviewed_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    title = Column(String(200), nullable=False, comment="问题描述")
    category = Column(String(50), nullable=True, comment="类别（质量/安全/进度/资源/其他）")
    risk_level = Column(String(20), nullable=False, default="medium", comment="风险等级（low/medium/high/critical）")
    control_measures = Column(Text, nullable=True, comment="风险管控措施")
    responsibility = Column(String(100), nullable=True, comment="责任单位/责任人")
    deadline = Column(Date, nullable=True, comment="整改期限")
    status = Column(SAEnum(IssueStatus), nullable=False, default=IssueStatus.open, index=True, comment="状态")
    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id"), nullable=False, comment="发现人")
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False, comment="发现时间")
    updated_at = Column(DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False, comment="更新时间")
    resolved_at = Column(DateTime, nullable=True, comment="销项时间")
    rectification_note = Column(Text, nullable=True, comment="整改说明")
    review_note = Column(Text, nullable=True, comment="复查结论")
    discovery_image_id = Column(StrSafeUUID(as_uuid=True), nullable=True, comment="发现影像ID")
    rectification_image_id = Column(StrSafeUUID(as_uuid=True), nullable=True, comment="整改影像ID")
    review_image_id = Column(StrSafeUUID(as_uuid=True), nullable=True, comment="复查影像ID")

    project = relationship("Project")
    workpoint = relationship("Workpoint")
    creator = relationship("User", foreign_keys=[created_by])

    def __repr__(self) -> str:
        return f"<Issue {self.title} ({self.status.value})>"
