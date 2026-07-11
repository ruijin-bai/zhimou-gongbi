"""Workpoint 工点表 + ConstructionPart 施工部位表"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import Column, String, Integer, DateTime, ForeignKey, Enum as SAEnum, Text
from sqlalchemy import UUID
from app.core.db_types import StrSafeUUID
from sqlalchemy.orm import relationship

from app.database import Base


class WorkpointStatus(str, enum.Enum):
    """工点状态枚举"""
    active = "active"        # 在建
    completed = "completed"  # 完工
    suspended = "suspended"  # 暂停


class Workpoint(Base):
    """工点表"""
    __tablename__ = "workpoints"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属项目")
    name = Column(String(200), nullable=False, comment="工点名称")
    location = Column(String(500), nullable=True, comment="位置")
    manager = Column(String(100), nullable=True, comment="负责人")
    status = Column(SAEnum(WorkpointStatus), nullable=False, default=WorkpointStatus.active, comment="状态")
    description = Column(Text, nullable=True, comment="描述")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, comment="创建时间")
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False, comment="更新时间")

    # 关系
    project = relationship("Project", back_populates="workpoints")
    parts = relationship("ConstructionPart", back_populates="workpoint", cascade="all, delete-orphan")
    images = relationship("SiteImage", back_populates="workpoint")
    daily_logs = relationship("DailyLog", back_populates="workpoint")
    weekly_reports = relationship("WeeklyReport", back_populates="workpoint")
    monthly_reports = relationship("MonthlyReport", back_populates="workpoint")

    def __repr__(self) -> str:
        return f"<Workpoint {self.name} ({self.status})>"


class ConstructionPart(Base):
    """施工部位表（支持层级树）"""
    __tablename__ = "construction_parts"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workpoint_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属工点")
    name = Column(String(200), nullable=False, comment="部位名称")
    parent_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("construction_parts.id", ondelete="CASCADE"), nullable=True, comment="父部位ID")
    level = Column(Integer, default=0, nullable=False, comment="层级(0=分部工程,1=分项工程)")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, comment="创建时间")

    # 关系
    workpoint = relationship("Workpoint", back_populates="parts")
    parent = relationship("ConstructionPart", remote_side="ConstructionPart.id", back_populates="children")
    children = relationship("ConstructionPart", back_populates="parent", cascade="all, delete-orphan")
    images = relationship("SiteImage", back_populates="part")

    def __repr__(self) -> str:
        return f"<ConstructionPart {self.name} (L{self.level})>"
