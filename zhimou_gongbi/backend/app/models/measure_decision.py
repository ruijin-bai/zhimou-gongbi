"""Immutable decisions and independent reviews; database triggers are wired by migration."""
import uuid

from sqlalchemy import (CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer,
                        JSON, Numeric, String, Text, UniqueConstraint, event)

from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive
from app.database import Base


class MeasureDecision(Base):
    __tablename__ = "measure_decisions"
    __table_args__ = (
        UniqueConstraint("project_id", "created_by", "request_id", name="uq_measure_decision_request"),
        UniqueConstraint("issue_id", name="uq_measure_decision_issue"),
        Index("ix_measure_decisions_project_plan", "project_id", "import_id", "p6_task_id", "created_at"),
        CheckConstraint("quantity_basis IN ('frozen_task','manual_assumption')", name="ck_measure_decision_quantity_basis"),
        CheckConstraint("length(trim(selected_option_id)) > 0 AND length(trim(selection_reason)) > 0 "
                        "AND length(trim(review_goal)) > 0", name="ck_measure_decision_selection"),
        CheckConstraint("length(context_sha256) = 64 AND length(request_sha256) = 64", name="ck_measure_decision_hashes"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    workpoint_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("workpoints.id", ondelete="RESTRICT"), nullable=False)
    work_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("work_tasks.id", ondelete="RESTRICT"), nullable=False)
    import_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("p6_imports.id", ondelete="RESTRICT"), nullable=False)
    p6_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("p6_tasks.id", ondelete="RESTRICT"), nullable=False)
    issue_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("issues.id", ondelete="RESTRICT"), nullable=False)
    as_of = Column(Date, nullable=False)
    fact_cutoff = Column(DateTime, nullable=False, comment="Frozen cutoff normalized to UTC-naive")
    context_snapshot = Column(JSON, nullable=False)
    context_sha256 = Column(String(64), nullable=False)
    comparison_snapshot = Column(JSON, nullable=False)
    selected_option_id = Column(String(100), nullable=False)
    quantity_basis = Column(String(30), nullable=False)
    quantity_note = Column(Text, nullable=True)
    selection_reason = Column(Text, nullable=False)
    review_goal = Column(Text, nullable=False)
    supersedes_decision_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("measure_decisions.id", ondelete="RESTRICT"), nullable=True)
    request_id = Column(StrSafeUUID(as_uuid=True), nullable=False)
    request_sha256 = Column(String(64), nullable=False)
    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)


class MeasureDecisionReview(Base):
    __tablename__ = "measure_decision_reviews"
    __table_args__ = (
        UniqueConstraint("decision_id", "created_by", "request_id", name="uq_measure_decision_review_request"),
        UniqueConstraint("decision_id", "issue_round", name="uq_measure_decision_review_round"),
        Index("ix_measure_decision_reviews_project_created", "project_id", "created_at"),
        CheckConstraint("issue_version >= 1 AND issue_round >= 1", name="ck_measure_decision_review_issue_version"),
        CheckConstraint("action IN ('approve_review','return_review')", name="ck_measure_decision_review_action"),
        CheckConstraint("assessment IN ('observed_improvement','not_improved','insufficient_evidence')", name="ck_measure_decision_review_assessment"),
        CheckConstraint("end_date >= start_date", name="ck_measure_decision_review_period"),
        CheckConstraint("production_shifts >= 0 AND preparation_shifts >= 0 AND cost_amount >= 0", name="ck_measure_decision_review_nonnegative"),
        CheckConstraint("length(context_sha256) = 64 AND length(request_sha256) = 64", name="ck_measure_decision_review_hashes"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    decision_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("measure_decisions.id", ondelete="RESTRICT"), nullable=False)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    issue_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("issues.id", ondelete="RESTRICT"), nullable=False)
    issue_version = Column(Integer, nullable=False, comment="Issue CAS version before this review transition")
    issue_round = Column(Integer, nullable=False)
    action = Column(String(30), nullable=False)
    assessment = Column(String(30), nullable=False)
    note = Column(Text, nullable=False)
    review_image_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("site_images.id", ondelete="RESTRICT"), nullable=True)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    fact_cutoff = Column(DateTime, nullable=False, comment="Observation cutoff normalized to UTC-naive")
    production_shifts = Column(Numeric(24, 6), nullable=True, comment="Explicit reviewer input, not ledger-derived days")
    preparation_shifts = Column(Numeric(24, 6), nullable=True)
    cost_amount = Column(Numeric(24, 6), nullable=True)
    currency = Column(String(3), nullable=True)
    resource_note = Column(Text, nullable=True)
    measurement_basis = Column(Text, nullable=True)
    context_sha256 = Column(String(64), nullable=False)
    snapshot = Column(JSON, nullable=False)
    request_id = Column(StrSafeUUID(as_uuid=True), nullable=False)
    request_sha256 = Column(String(64), nullable=False)
    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)


def _append_only(_mapper, _connection, _target):
    raise ValueError("measure decisions and reviews are append-only; create a new record")


for _model in (MeasureDecision, MeasureDecisionReview):
    event.listen(_model, "before_update", _append_only)
    event.listen(_model, "before_delete", _append_only)
