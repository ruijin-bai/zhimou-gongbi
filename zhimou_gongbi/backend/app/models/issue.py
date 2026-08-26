"""Issue 现场问题表 ORM 模型

问题管理闭环：发现 → 派发（责任单位/期限）→ 整改 → 复查 → 销项。
每个关键动作保存独立操作人和时间，避免仅凭最终状态推断全过程。
"""
import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, String, Date, DateTime, Text, ForeignKey, Enum as SAEnum
from sqlalchemy.orm import relationship

from app.core.db_types import StrSafeUUID
from app.database import Base


class IssueStatus(str, enum.Enum):
    open = "open"
    dispatched = "dispatched"
    rectifying = "rectifying"
    resolved = "resolved"
    closed = "closed"
    voided = "voided"


class Issue(Base):
    __tablename__ = "issues"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属项目")
    workpoint_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("workpoints.id", ondelete="SET NULL"), nullable=True, index=True, comment="所属分部分项")
    daily_log_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("daily_logs.id", ondelete="SET NULL"), nullable=True, comment="来源日报")
    title = Column(String(200), nullable=False, comment="问题描述")
    category = Column(String(50), nullable=True, comment="类别（质量/安全/进度/资源/其他）")
    risk_level = Column(String(20), nullable=False, default="medium", comment="风险等级（low/medium/high/critical）")
    control_measures = Column(Text, nullable=True, comment="风险管控措施")
    responsibility = Column(String(100), nullable=True, comment="责任单位/责任人")
    deadline = Column(Date, nullable=True, comment="整改期限")
    status = Column(SAEnum(IssueStatus), nullable=False, default=IssueStatus.open, index=True, comment="状态")

    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id"), nullable=False, comment="发现人")
    created_at = Column(DateTime, default=datetime.now(timezone.utc), nullable=False, comment="发现时间")
    updated_at = Column(DateTime, default=datetime.now(timezone.utc), onupdate=datetime.now(timezone.utc), nullable=False, comment="更新时间")

    dispatched_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, comment="派发人")
    dispatched_at = Column(DateTime, nullable=True, comment="派发时间")
    rectifying_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, comment="整改接收/启动人")
    rectifying_at = Column(DateTime, nullable=True, comment="整改开始时间")
    rectification_submitted_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, comment="整改提交人")
    rectification_submitted_at = Column(DateTime, nullable=True, comment="整改提交时间")
    reviewed_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, comment="复查人")
    reviewed_at = Column(DateTime, nullable=True, comment="复查时间")
    closed_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, comment="销项人")
    resolved_at = Column(DateTime, nullable=True, comment="销项时间")
    voided_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, comment="作废人")
    voided_at = Column(DateTime, nullable=True, comment="作废时间")

    rectification_note = Column(Text, nullable=True, comment="整改说明")
    review_note = Column(Text, nullable=True, comment="复查结论")
    discovery_image_id = Column(String(36), nullable=True, comment="发现影像ID")
    rectification_image_id = Column(String(36), nullable=True, comment="整改影像ID")
    review_image_id = Column(String(36), nullable=True, comment="复查影像ID")

    project = relationship("Project")
    workpoint = relationship("Workpoint")
    creator = relationship("User", foreign_keys=[created_by])

    def __repr__(self) -> str:
        return f"<Issue {self.title} ({self.status.value})>"
