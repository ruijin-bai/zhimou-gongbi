"""Append-only capture revisions; acceptance does not approve a quantity."""
import uuid

from sqlalchemy import Column, String, Integer, Date, DateTime, Text, JSON, ForeignKey, Numeric, UniqueConstraint
from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive
from app.database import Base


class CaptureRecord(Base):
    __tablename__ = "capture_records"
    __table_args__ = (UniqueConstraint("project_id", "created_by", "client_record_id", name="uq_capture_client"),)
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False, index=True)
    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    client_record_id = Column(String(100), nullable=False)
    version = Column(Integer, nullable=False, default=1)
    status = Column(String(30), nullable=False, default="draft")
    schema_version = Column(String(30), nullable=False, default="capture-v1")
    raw_text = Column(Text, nullable=True)
    input_channel = Column(String(30), nullable=False)
    input_sha256 = Column(String(64), nullable=False)
    creation_sha256 = Column(String(64), nullable=False)
    occurrence_date = Column(Date, nullable=False)
    timezone = Column(String(100), nullable=True)
    source_kind = Column(String(24), nullable=False)
    policy_version = Column(String(30), nullable=False, default="low-burden-v1")
    parse_run_id = Column(StrSafeUUID(as_uuid=True), nullable=True)
    image_ids = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)
    updated_at = Column(DateTime, nullable=False, default=utcnow_naive, onupdate=utcnow_naive)


class CaptureItem(Base):
    __tablename__ = "capture_items"
    __table_args__ = (UniqueConstraint("record_id", "item_index", name="uq_capture_item_index"),)
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    record_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("capture_records.id", ondelete="RESTRICT"), nullable=False, index=True)
    item_index = Column(Integer, nullable=False)
    kind = Column(String(30), nullable=False)
    state = Column(String(30), nullable=False, default="draft")
    work_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("work_tasks.id", ondelete="RESTRICT"), nullable=True)
    workpoint_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("workpoints.id", ondelete="RESTRICT"), nullable=True)
    location_text = Column(Text, nullable=True)
    process = Column(Text, nullable=True)
    description = Column(Text, nullable=False)
    quantity = Column(Numeric(18, 3), nullable=True)
    unit = Column(String(30), nullable=True)
    source_spans = Column(JSON, nullable=True)
    confirmation_snapshot = Column(JSON, nullable=True)
    clue_disposition = Column(JSON, nullable=True)
    daily_log_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("daily_logs.id", ondelete="RESTRICT"), nullable=True, unique=True)
    issue_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("issues.id", ondelete="RESTRICT"), nullable=True, unique=True)


class CaptureRevision(Base):
    __tablename__ = "capture_revisions"
    __table_args__ = (UniqueConstraint("record_id", "version", name="uq_capture_revision"),)
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    record_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("capture_records.id", ondelete="RESTRICT"), nullable=False)
    version = Column(Integer, nullable=False)
    actor_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    action = Column(String(30), nullable=False)
    snapshot = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)


class CaptureRequestReceipt(Base):
    __tablename__ = "capture_request_receipts"
    __table_args__ = (UniqueConstraint("record_id", "request_id", name="uq_capture_request"),)
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    record_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("capture_records.id", ondelete="RESTRICT"), nullable=False)
    request_id = Column(String(100), nullable=False)
    input_sha256 = Column(String(64), nullable=False)
    result = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)
