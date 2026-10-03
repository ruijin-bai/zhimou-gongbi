"""UserProjectLink 用户-项目多对多关联表 ORM 模型"""
from datetime import datetime, timezone, timezone

from sqlalchemy import Column, DateTime, ForeignKey
from app.core.db_types import StrSafeUUID
from sqlalchemy.orm import relationship

from app.database import Base
from app.core.time_utils import utcnow_naive


class UserProjectLink(Base):
    """用户-项目多对多关联表（替代 User.project_id 单值归属）

    联合主键 (user_id, project_id) 防止重复分配。
    双向外键 CASCADE：删除用户或项目时自动清理关联记录。
    admin 用户不入此表（通过 UserRole.admin 全局旁路）。
    """
    __tablename__ = "user_project_links"

    user_id = Column(
        StrSafeUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
        nullable=False,
        comment="用户标识",
    )
    project_id = Column(
        StrSafeUUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        primary_key=True,
        nullable=False,
        comment="项目标识",
    )
    created_at = Column(
        DateTime,
        default=lambda: utcnow_naive(),
        nullable=False,
        comment="分配时间",
    )

    # 关系
    user = relationship("User", back_populates="project_links")
    project = relationship("Project", back_populates="member_links")

    def __repr__(self) -> str:
        return f"<UserProjectLink user={self.user_id} project={self.project_id}>"
