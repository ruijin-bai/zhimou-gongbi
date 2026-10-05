"""Project 项目表 ORM 模型 — 多项目管理"""
import enum
import uuid
from datetime import datetime, timezone, date

from sqlalchemy import Column, String, Date, DateTime, Enum as SAEnum, Text, Boolean, Integer, CheckConstraint
from sqlalchemy import UUID
from app.core.db_types import StrSafeUUID
from sqlalchemy.orm import relationship

from app.database import Base
from app.core.time_utils import utcnow_naive


class ProjectStatus(str, enum.Enum):
    """项目状态枚举"""
    active = "active"        # 在建
    completed = "completed"  # 完工
    paused = "paused"        # 暂停


class Project(Base):
    """项目表"""
    __tablename__ = "projects"
    __table_args__ = (CheckConstraint("weekly_report_end_weekday BETWEEN 0 AND 6", name="ck_project_report_weekday"),)

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(200), nullable=False, comment="项目名称")
    code = Column(String(50), unique=True, nullable=False, index=True, comment="项目编号")
    country = Column(String(100), nullable=True, comment="所在国家")
    location = Column(String(500), nullable=True, comment="项目位置")
    manager = Column(String(100), nullable=True, comment="项目经理")
    status = Column(SAEnum(ProjectStatus), nullable=False, default=ProjectStatus.active, comment="状态")
    description = Column(Text, nullable=True, comment="项目描述")
    start_date = Column(Date, nullable=True, comment="开工日期")
    timezone = Column(String(100), nullable=True, comment="IANA项目时区；旧项目待配置")
    weekly_report_end_weekday = Column(Integer, nullable=True, comment="周报结算日0周一至6周日；空沿用ISO周")
    data_environment = Column(String(30), nullable=False, default="legacy_unknown", server_default="legacy_unknown")
    # 生命周期开关：False=停用（对成员不可见、数据保留）；True=启用
    is_active = Column(
        Boolean,
        nullable=False,
        default=True,
        comment="是否启用（False=停用，对成员不可见、数据保留）",
    )
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False, comment="创建时间")
    updated_at = Column(DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False, comment="更新时间")

    # 关系
    # 子表 FK 均含 ondelete="CASCADE"；配合 passive_deletes=True 让数据库级联删除，
    # 避免 ORM 在删除项目时把子表外键置 NULL（列本身 NOT NULL 会报错）。
    workpoints = relationship(
        "Workpoint", back_populates="project",
        cascade="all, delete-orphan", passive_deletes=True,
    )
    images = relationship(
        "SiteImage", back_populates="project",
        cascade="all, delete-orphan", passive_deletes=True,
    )
    daily_logs = relationship(
        "DailyLog", back_populates="project",
        cascade="all, delete-orphan", passive_deletes=True,
    )
    weekly_reports = relationship(
        "WeeklyReport", back_populates="project",
        cascade="all, delete-orphan", passive_deletes=True,
    )
    monthly_reports = relationship(
        "MonthlyReport", back_populates="project",
        cascade="all, delete-orphan", passive_deletes=True,
    )
    # 归属成员（单值 project_id 反向，deprecated）：删除项目时由 ondelete=SET NULL 置空，不级联删人
    members = relationship(
        "User", back_populates="project",
        foreign_keys="User.project_id", passive_deletes=True,
    )
    # 多项目成员关联（新）
    member_links = relationship(
        "UserProjectLink", back_populates="project",
        cascade="all, delete-orphan",
    )
    weekly_plan_tasks = relationship(
        "WeeklyPlanTask", back_populates="project",
        cascade="all, delete-orphan", passive_deletes=True,
    )

    def __repr__(self) -> str:
        return f"<Project {self.name} ({self.code})>"
