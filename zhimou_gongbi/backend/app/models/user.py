"""User 用户表 ORM 模型"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import Column, String, Boolean, DateTime, Enum as SAEnum
from sqlalchemy import UUID
from sqlalchemy.orm import relationship

from app.database import Base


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

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username = Column(String(50), unique=True, nullable=False, index=True, comment="用户名")
    password_hash = Column(String(255), nullable=False, comment="密码哈希")
    full_name = Column(String(100), nullable=False, comment="姓名")
    role = Column(SAEnum(UserRole), nullable=False, default=UserRole.technician, comment="角色")
    is_active = Column(Boolean, default=True, nullable=False, comment="是否启用")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, comment="创建时间")
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False, comment="更新时间")

    # 关系
    uploaded_images = relationship("SiteImage", back_populates="uploader", foreign_keys="SiteImage.uploaded_by")
    created_daily_logs = relationship("DailyLog", back_populates="creator", foreign_keys="DailyLog.created_by")
    operation_logs = relationship("OperationLog", back_populates="operator", foreign_keys="OperationLog.operator_id")

    def __repr__(self) -> str:
        return f"<User {self.username} ({self.role})>"
