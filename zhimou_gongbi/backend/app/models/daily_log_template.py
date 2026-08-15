"""DailyLogTemplate 日报模板表 ORM 模型

不同项目/工点可配置不同的日报栏目（原先硬编码在前端 constants.ts）。
sections 存储有序栏目数组：`[{"key":"weather","label":"天气","enabled":true}, ...]`。
project_id 为空 = 全局默认模板（无项目专属模板时兜底）。
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, String, Boolean, DateTime, JSON, ForeignKey
from sqlalchemy.orm import relationship

from app.core.db_types import StrSafeUUID
from app.database import Base


class DailyLogTemplate(Base):
    __tablename__ = "daily_log_templates"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(200), nullable=False, comment="模板名称")
    project_id = Column(
        StrSafeUUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="专属项目（NULL=全局默认模板）",
    )
    sections = Column(JSON, nullable=False, comment="栏目配置 [{key,label,enabled}]")
    is_active = Column(Boolean, default=True, nullable=False, comment="是否启用")
    created_at = Column(DateTime, default=datetime.now(timezone.utc), nullable=False, comment="创建时间")
    updated_at = Column(DateTime, default=datetime.now(timezone.utc), onupdate=datetime.now(timezone.utc), nullable=False, comment="更新时间")

    project = relationship("Project")

    def __repr__(self) -> str:
        return f"<DailyLogTemplate {self.name}>"
