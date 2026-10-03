"""使用研究的独立领域表；尚未接入迁移/API，不是已上线成效。

测量与复核只能追加。ORM 防护不是数据库权限/触发器的替代，迁移接线时
仍须保护直接 SQL 写入；服务读取会重新核对摘要和冻结字段。
"""
import uuid

from sqlalchemy import (CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer, JSON,
                        Numeric, String, Text, UniqueConstraint, event, inspect)

from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive
from app.database import Base


class EffectStudy(Base):
    __tablename__ = "effect_studies"
    __table_args__ = (
        Index("ix_effect_studies_project_created", "project_id", "created_at"),
        CheckConstraint("version >= 1", name="ck_effect_study_version"),
        CheckConstraint("status IN ('draft','frozen','closed')", name="ck_effect_study_status"),
        CheckConstraint("source_kind IN ('real_capture','demo','synthetic','legacy_unknown')", name="ck_effect_study_source"),
        CheckConstraint("purpose IN ('daily_log','report','review','configuration')", name="ck_effect_study_purpose"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    work_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("work_tasks.id", ondelete="RESTRICT"), nullable=True)
    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    title = Column(String(200), nullable=False)
    purpose = Column(String(30), nullable=False)
    source_kind = Column(String(30), nullable=False)
    period_start = Column(Date, nullable=True)
    period_end = Column(Date, nullable=True)
    participant_ids = Column(JSON, nullable=False, default=list)
    git_version = Column(String(100), nullable=True)
    migration_version = Column(String(100), nullable=True)
    model_version = Column(String(150), nullable=True)
    prompt_version = Column(String(100), nullable=True)
    quality_criteria = Column(JSON, nullable=False)
    quality_sha256 = Column(String(64), nullable=False)
    protocol = Column(JSON, nullable=False)
    protocol_sha256 = Column(String(64), nullable=False)
    status = Column(String(20), nullable=False, default="draft")
    version = Column(Integer, nullable=False, default=1)
    frozen_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    frozen_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = Column(DateTime, nullable=False, default=utcnow_naive)


class EffectMeasurement(Base):
    __tablename__ = "effect_measurements"
    __table_args__ = (
        UniqueConstraint("study_id", "logical_id", "revision", name="uq_effect_measurement_revision"),
        UniqueConstraint("study_id", "study_version", name="uq_effect_measurement_study_version"),
        UniqueConstraint("supersedes_id", name="uq_effect_measurement_supersedes"),
        Index("ix_effect_measurements_study_created", "study_id", "created_at"),
        CheckConstraint("revision >= 1", name="ck_effect_measurement_revision"),
        CheckConstraint("study_version >= 2", name="ck_effect_measurement_study_version"),
        CheckConstraint("method IN ('manual','system')", name="ck_effect_measurement_method"),
        CheckConstraint("attempt_status IN ('completed','refused','failed','not_run')", name="ck_effect_measurement_status"),
        CheckConstraint("source_kind IN ('real_capture','demo','synthetic','legacy_unknown')", name="ck_effect_measurement_source"),
        CheckConstraint("active_minutes >= 0 AND wait_minutes >= 0 AND review_minutes >= 0 AND rework_minutes >= 0 AND actual_cost >= 0", name="ck_effect_measurement_nonnegative"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    study_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("effect_studies.id", ondelete="RESTRICT"), nullable=False)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    logical_id = Column(StrSafeUUID(as_uuid=True), nullable=False)
    revision = Column(Integer, nullable=False)
    study_version = Column(Integer, nullable=False)
    supersedes_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("effect_measurements.id", ondelete="RESTRICT"), nullable=True)
    operator_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    source_kind = Column(String(30), nullable=False)
    protocol_sha256 = Column(String(64), nullable=False)
    quality_sha256 = Column(String(64), nullable=False)
    pair_id = Column(String(80), nullable=False)
    input_sha256 = Column(String(64), nullable=False)
    method = Column(String(20), nullable=False)
    attempt_status = Column(String(20), nullable=False)
    active_minutes = Column(Numeric(18, 6), nullable=True)
    wait_minutes = Column(Numeric(18, 6), nullable=True)
    review_minutes = Column(Numeric(18, 6), nullable=True)
    rework_minutes = Column(Numeric(18, 6), nullable=True)
    time_basis = Column(JSON, nullable=False)
    wall_started_at = Column(DateTime, nullable=True)
    wall_ended_at = Column(DateTime, nullable=True)
    actual_cost = Column(Numeric(18, 6), nullable=True)
    currency = Column(String(3), nullable=True)
    bill_reference = Column(String(500), nullable=True)
    fallback_for_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("effect_measurements.id", ondelete="RESTRICT"), nullable=True)
    output_sha256 = Column(String(64), nullable=True)
    note = Column(Text, nullable=True)
    snapshot = Column(JSON, nullable=False)
    measurement_sha256 = Column(String(64), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)


class EffectReview(Base):
    __tablename__ = "effect_reviews"
    __table_args__ = (
        Index("ix_effect_reviews_measurement_created", "measurement_id", "created_at"),
        UniqueConstraint("study_id", "study_version", name="uq_effect_review_study_version"),
        CheckConstraint("measurement_revision >= 1", name="ck_effect_review_revision"),
        CheckConstraint("study_version >= 2", name="ck_effect_review_study_version"),
        CheckConstraint("quality_result IN ('accepted','needs_revision','rejected','insufficient')", name="ck_effect_review_quality"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    study_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("effect_studies.id", ondelete="RESTRICT"), nullable=False)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    measurement_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("effect_measurements.id", ondelete="RESTRICT"), nullable=False)
    measurement_revision = Column(Integer, nullable=False)
    study_version = Column(Integer, nullable=False)
    measurement_sha256 = Column(String(64), nullable=False)
    quality_sha256 = Column(String(64), nullable=False)
    reviewed_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    quality_result = Column(String(30), nullable=False)
    criteria_results = Column(JSON, nullable=False)
    evidence_reference = Column(String(500), nullable=True)
    note = Column(Text, nullable=True)
    snapshot = Column(JSON, nullable=False)
    review_sha256 = Column(String(64), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)


def _append_only(_mapper, _connection, _target):
    raise ValueError("effect records are append-only; create a new measurement revision/review")


for _model in (EffectMeasurement, EffectReview):
    event.listen(_model, "before_update", _append_only)
    event.listen(_model, "before_delete", _append_only)


@event.listens_for(EffectStudy, "before_update")
def _protect_study(_mapper, _connection, target):
    state = inspect(target)
    if state.attrs.source_kind.history.has_changes():
        raise ValueError("study source kind cannot be relabelled")
    previous = state.attrs.status.history.deleted
    was_frozen = (previous[0] if previous else target.status) in {"frozen", "closed"}
    if was_frozen:
        locked = ("project_id", "work_task_id", "created_by", "title", "purpose", "period_start", "period_end",
                  "participant_ids", "git_version", "migration_version", "model_version", "prompt_version",
                  "quality_criteria", "quality_sha256", "protocol", "protocol_sha256", "frozen_by", "frozen_at")
        if any(state.attrs[name].history.has_changes() for name in locked):
            raise ValueError("frozen study protocol cannot change")
