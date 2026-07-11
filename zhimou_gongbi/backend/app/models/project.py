"""Project 项目表 ORM 模型 — 多项目管理"""
import enum
import uuid
from datetime import datetime, date

from sqlalchemy import Column, String, Date, DateTime, Enum as SAEnum, Text
from sqlalchemy import UUID
from sqlalchemy.orm import relationship

from app.database import Base


class ProjectStatus(str, enum.Enum):
    """项目状态枚举"""
    active = "active"        # 在建
    completed = "completed"  # 完工
    paused = "paused"        # 暂停


class Project(Base):
    """项目表"""
    __tablename__ = "projects"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(200), nullable=False, comment="项目名称")
    code = Column(String(50), unique=True, nullable=False, index=True, comment="项目编号")
    country = Column(String(100), nullable=True, comment="所在国家")
    location = Column(String(500), nullable=True, comment="项目位置")
    manager = Column(String(100), nullable=True, comment="项目经理")
    status = Column(SAEnum(ProjectStatus), nullable=False, default=ProjectStatus.active, comment="状态")
    description = Column(Text, nullable=True, comment="项目描述")
    start_date = Column(Date, nullable=True, comment="开工日期")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, comment="创建时间")
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False, comment="更新时间")

    # 关系
    workpoints = relationship("Workpoint", back_populates="project")
    images = relationship("SiteImage", back_populates="project")
    daily_logs = relationship("DailyLog", back_populates="project")
    weekly_reports = relationship("WeeklyReport", back_populates="project")
    monthly_reports = relationship("MonthlyReport", back_populates="project")

    def __repr__(self) -> str:
        return f"<Project {self.name} ({self.code})>"
