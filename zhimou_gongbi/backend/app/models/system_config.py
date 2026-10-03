"""SystemConfig 系统配置表（key-value 持久化，支持前端动态配置 AI 等参数）"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, String, Text, DateTime

from app.core.db_types import StrSafeUUID
from app.database import Base
from app.core.time_utils import utcnow_naive


class SystemConfig(Base):
    """系统配置键值表 — 用于持久化前端可配置的运行时参数（如 AI 模型/API Key）"""

    __tablename__ = "system_config"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key = Column(String(100), unique=True, nullable=False, index=True, comment="配置键")
    value = Column(Text, nullable=True, comment="配置值")
    description = Column(String(255), nullable=True, comment="配置说明")
    updated_at = Column(
        DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False, comment="更新时间"
    )

    def __repr__(self) -> str:
        return f"<SystemConfig {self.key}>"
