"""AI 识别任务台账。

识别目前仍以同步调用完成，但每一次调用均应有独立、可审计的任务记录，
便于追溯使用了哪张原始影像、哪个模型/提示词版本以及失败原因。
"""
import enum
import uuid
from datetime import datetime, timezone, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, String, Text

from app.core.db_types import StrSafeUUID
from app.database import Base
from app.core.time_utils import utcnow_naive


class RecognitionJobStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"


class RecognitionJob(Base):
    __tablename__ = "recognition_jobs"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    image_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("site_images.id", ondelete="CASCADE"), nullable=False, index=True)
    recognition_result_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("recognition_results.id", ondelete="SET NULL"), nullable=True, index=True)
    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)

    status = Column(String(20), nullable=False, default=RecognitionJobStatus.queued.value, index=True)
    retry_of_job_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("recognition_jobs.id", ondelete="SET NULL"), nullable=True, index=True)
    attempt = Column(Integer, nullable=False, default=1, comment="同一影像的识别尝试次数")
    input_bytes = Column(Integer, nullable=True, comment="本次送入模型的原始文件字节数")
    cost_cents = Column(Integer, nullable=True, comment="供应商返回的实际费用；未返回则保持空值")
    automation_reference = Column(JSON, nullable=True, comment="实际调用时批准的项目AI策略；历史未知保留空值")
    image_sha256 = Column(String(64), nullable=True, comment="识别时原始文件 SHA-256")
    provider = Column(String(100), nullable=True, comment="AI 服务供应商")
    model_name = Column(String(150), nullable=True, comment="实际调用模型")
    prompt_version = Column(String(100), nullable=True, comment="提示词版本")
    latency_ms = Column(Integer, nullable=True, comment="端到端识别耗时毫秒")
    failure_code = Column(String(80), nullable=True)
    failure_reason = Column(Text, nullable=True)

    # 为后续“人工判定 AI 是否可用、应如何修正”预留，不与识别原始结果混存。
    human_feedback = Column(JSON, nullable=True)
    feedback_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    feedback_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    def __repr__(self) -> str:
        return f"<RecognitionJob {self.id} ({self.status})>"
