"""独立私有费用附件及人工核对记录；只能追加，不替代计时/费用原声明。"""
import uuid

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint, event

from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive
from app.database import Base


class EffectAttachment(Base):
    __tablename__ = "effect_attachments"
    __table_args__ = (
        Index("ix_effect_attachments_measurement", "measurement_id", "created_at"),
        UniqueConstraint("study_id", "study_version", name="uq_effect_attachment_study_version"),
        CheckConstraint("size_bytes > 0 AND size_bytes <= 10485760", name="ck_effect_attachment_size"),
        CheckConstraint("measurement_revision >= 1 AND study_version >= 2", name="ck_effect_attachment_version"),
        CheckConstraint("page_count >= 1", name="ck_effect_attachment_pages"),
        CheckConstraint("mime_type IN ('image/png','image/jpeg','application/pdf')", name="ck_effect_attachment_mime"),
    )
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    study_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("effect_studies.id", ondelete="RESTRICT"), nullable=False)
    measurement_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("effect_measurements.id", ondelete="RESTRICT"), nullable=False)
    measurement_revision = Column(Integer, nullable=False)
    measurement_sha256 = Column(String(64), nullable=False)
    study_version = Column(Integer, nullable=False)
    uploaded_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    source_kind = Column(String(30), nullable=False)
    original_filename = Column(String(255), nullable=False)
    storage_key = Column(String(150), nullable=False, unique=True)
    mime_type = Column(String(40), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    page_count = Column(Integer, nullable=False)
    byte_sha256 = Column(String(64), nullable=False)
    attachment_sha256 = Column(String(64), nullable=False)
    snapshot = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)


class EffectCostReview(Base):
    __tablename__ = "effect_cost_reviews"
    __table_args__ = (
        Index("ix_effect_cost_reviews_attachment", "attachment_id", "created_at"),
        UniqueConstraint("study_id", "study_version", name="uq_effect_cost_review_study_version"),
        CheckConstraint("measurement_revision >= 1 AND study_version >= 2", name="ck_effect_cost_review_version"),
        CheckConstraint("result IN ('consistent','inconsistent','insufficient')", name="ck_effect_cost_review_result"),
        CheckConstraint("observed_amount >= 0", name="ck_effect_cost_review_amount"),
    )
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    study_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("effect_studies.id", ondelete="RESTRICT"), nullable=False)
    attachment_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("effect_attachments.id", ondelete="RESTRICT"), nullable=False)
    measurement_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("effect_measurements.id", ondelete="RESTRICT"), nullable=False)
    measurement_revision = Column(Integer, nullable=False)
    measurement_sha256 = Column(String(64), nullable=False)
    attachment_sha256 = Column(String(64), nullable=False)
    byte_sha256 = Column(String(64), nullable=False)
    study_version = Column(Integer, nullable=False)
    reviewed_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    result = Column(String(24), nullable=False)
    observed_amount = Column(Numeric(18, 6), nullable=True)
    observed_currency = Column(String(3), nullable=True)
    page_numbers = Column(JSON, nullable=False)
    verification_basis = Column(Text, nullable=False)
    note = Column(Text, nullable=True)
    review_sha256 = Column(String(64), nullable=False)
    snapshot = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)


def _append_only(_mapper, _connection, _target):
    raise ValueError("effect attachments and cost reviews are append-only")


for _model in (EffectAttachment, EffectCostReview):
    event.listen(_model, "before_update", _append_only)
    event.listen(_model, "before_delete", _append_only)
