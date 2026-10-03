"""追加的证据核查记录；不作为确认事实、批准或计量认证。"""
import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, JSON, String
from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive
from app.database import Base


class EvidenceReview(Base):
    __tablename__ = "evidence_reviews"
    __table_args__ = (Index("ix_evidence_reviews_log_created", "daily_log_id", "created_at"),)

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    daily_log_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("daily_logs.id", ondelete="CASCADE"), nullable=False)
    work_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("work_tasks.id", ondelete="SET NULL"), nullable=True)
    requested_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    log_version = Column(Integer, nullable=False)
    context_sha256 = Column(String(64), nullable=False)
    context_snapshot = Column(JSON, nullable=False)
    findings = Column(JSON, nullable=False)
    model_status = Column(String(40), nullable=False)
    model_name = Column(String(150), nullable=True)
    provider = Column(String(100), nullable=True)
    prompt_version = Column(String(80), nullable=False)
    model_note = Column(String(500), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)
