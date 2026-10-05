"""User 用户表 ORM 模型"""
import enum
import uuid
from datetime import datetime, timezone, timezone

from sqlalchemy import Column, String, Boolean, DateTime, Enum as SAEnum, ForeignKey
from sqlalchemy import UUID
from app.core.db_types import StrSafeUUID
from sqlalchemy.orm import relationship

from app.database import Base
from app.core.time_utils import utcnow_naive


class UserRole(str, enum.Enum):
    """用户角色枚举"""
    technician = "technician"        # 技术员
    project_manager = "project_manager"  # 项目经理
    manager = "manager"              # 管理层
    documenter = "documenter"        # 资料员
    admin = "admin"                  # 系统管理员


class User(Base):
    """用户表"""
    __tablename__ = "users"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username = Column(String(50), unique=True, nullable=False, index=True, comment="用户名")
    password_hash = Column(String(255), nullable=False, comment="密码哈希")
    full_name = Column(String(100), nullable=False, comment="姓名")
    role = Column(SAEnum(UserRole), nullable=False, default=UserRole.technician, comment="角色")
    is_active = Column(Boolean, default=True, nullable=False, comment="是否启用")
    # 工作台视角（leader/engineering/commercial/safety/field）；为空时按权限角色推断，不影响权限判定
    workbench_role = Column(String(24), nullable=True, comment="工作台视角，不参与权限判定")
    # «deprecated» 单值项目归属：仅用于存量兼容，权限判定已迁移至 user_project_links 表
    project_id = Column(
        StrSafeUUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="«deprecated» 归属项目（admin 为 NULL=全局可见），新逻辑使用 project_links",
    )
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False, comment="创建时间")
    updated_at = Column(DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False, comment="更新时间")

    # 关系
    uploaded_images = relationship("SiteImage", back_populates="uploader", foreign_keys="SiteImage.uploaded_by")
    created_daily_logs = relationship("DailyLog", back_populates="creator", foreign_keys="DailyLog.created_by")
    operation_logs = relationship("OperationLog", back_populates="operator", foreign_keys="OperationLog.operator_id")
    # 归属项目（反向，deprecated）
    project = relationship("Project", back_populates="members", foreign_keys=[project_id])
    # 多项目关联（新）
    project_links = relationship(
        "UserProjectLink", back_populates="user",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<User {self.username} ({self.role})>"
