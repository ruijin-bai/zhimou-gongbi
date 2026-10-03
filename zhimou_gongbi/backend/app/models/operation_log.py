"""OperationLog 操作审计日志表"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, String, DateTime, ForeignKey, Text
from sqlalchemy import UUID
from sqlalchemy.orm import relationship
from app.core.db_types import StrSafeUUID

from app.database import Base
from app.core.time_utils import utcnow_naive


class OperationLog(Base):
    """操作审计日志表"""
    __tablename__ = "operation_logs"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    entity_type = Column(String(50), nullable=False, comment="实体类型(daily_log/report/image等)")
    entity_id = Column(StrSafeUUID(as_uuid=True), nullable=True, index=True, comment="实体ID")
    action = Column(String(50), nullable=False, comment="操作动作(create/update/submit/approve/return/delete)")
    operator_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id"), nullable=False, comment="操作人")
    remark = Column(Text, nullable=True, comment="备注(如退回原因)")
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False, comment="操作时间")

    # 关系
    operator = relationship("User", back_populates="operation_logs", foreign_keys=[operator_id])
    daily_log = relationship("DailyLog", back_populates="operation_logs", foreign_keys="OperationLog.entity_id", primaryjoin="DailyLog.id == foreign(OperationLog.entity_id)", viewonly=True)

    def __repr__(self) -> str:
        return f"<OperationLog {self.entity_type}:{self.action} by={self.operator_id}>"
