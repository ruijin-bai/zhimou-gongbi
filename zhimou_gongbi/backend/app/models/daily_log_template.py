"""DailyLogTemplate 日报模板表 ORM 模型

不同项目可配置不同的日报字段。sections 存储有序字段定义：
`[{"key":"concrete_volume","label":"混凝土浇筑量","field_type":"number", ...}]`。
project_id 为空 = 全局默认模板（无项目专属模板时兜底）。
"""
import uuid
from datetime import datetime, timezone, timezone

from sqlalchemy import Column, String, Boolean, DateTime, Integer, JSON, ForeignKey
from sqlalchemy.orm import relationship

from app.core.db_types import StrSafeUUID
from app.database import Base
from app.core.time_utils import utcnow_naive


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
    sections = Column(JSON, nullable=False, comment="字段配置 [{key,label,field_type,required,unit,aggregation,...}]")
    version = Column(Integer, nullable=False, default=1, comment="字段定义版本；变更后递增")
    is_active = Column(Boolean, default=True, nullable=False, comment="是否启用")
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False, comment="创建时间")
    updated_at = Column(DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False, comment="更新时间")

    project = relationship("Project")

    def __repr__(self) -> str:
        return f"<DailyLogTemplate {self.name}>"
