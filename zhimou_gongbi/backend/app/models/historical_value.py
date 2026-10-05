"""Original historical summaries and opening, separate from daily approval/actual entries."""
import uuid
from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint
from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive
from app.database import Base


class HistoricalImportBatch(Base):
    __tablename__ = "historical_import_batches"
    __table_args__ = (UniqueConstraint("project_id", "request_id", name="uq_history_batch_request"),
        UniqueConstraint("project_id", "source_sha256", "mapping_sha256", name="uq_history_batch_payload"))
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    request_id = Column(String(100), nullable=False)
    source_sha256 = Column(String(64), nullable=False)
    mapping_sha256 = Column(String(64), nullable=False)
    file_name = Column(String(300), nullable=False)
    parser_version = Column(String(40), nullable=False)
    state = Column(String(30), nullable=False, default="staged")
    preview = Column(JSON, nullable=False)
    mapping = Column(JSON, nullable=False)
    reconciliation = Column(JSON, nullable=False)
    staged_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    staged_at = Column(DateTime, nullable=False, default=utcnow_naive)
    activated_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    activated_at = Column(DateTime, nullable=True)


class HistoricalPeriodValue(Base):
    __tablename__ = "historical_period_values"
    __table_args__ = (UniqueConstraint("batch_id", "scope_key", "source_key", "period_start", "period_end", "kind", name="uq_history_period_source"),
        Index("ix_history_period_project", "project_id", "period_start", "period_end"))
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("historical_import_batches.id", ondelete="RESTRICT"), nullable=False)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    scope_key = Column(String(100), nullable=False)
    source_key = Column(String(150), nullable=False)
    kind = Column(String(30), nullable=False)  # value_summary or task_quantity, never both added as value
    granularity = Column(String(10), nullable=False)
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    currency = Column(String(8), nullable=True)
    amount = Column(Numeric(18, 2), nullable=True)
    work_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("work_tasks.id", ondelete="RESTRICT"), nullable=True)
    quantity = Column(Text, nullable=True, comment="原表十进制文本，不截为日报3位，不由金额反推")
    unit = Column(String(30), nullable=True)
    source = Column(JSON, nullable=False)
    value_basis = Column(String(40), nullable=False, default="historical_internal_value")


class OpeningBalance(Base):
    __tablename__ = "opening_balances"
    __table_args__ = (UniqueConstraint("project_id", "scope_key", "version_number", name="uq_opening_scope_version"),
        Index("ix_opening_project_cutoff", "project_id", "cutoff_date"),)
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("historical_import_batches.id", ondelete="RESTRICT"), nullable=False)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    scope_key = Column(String(100), nullable=False)
    version_number = Column(Integer, nullable=False)
    cutoff_date = Column(Date, nullable=False)
    currency = Column(String(8), nullable=True)
    amount = Column(Numeric(18, 2), nullable=True)
    year_allocations = Column(JSON, nullable=False, comment="经接入核定的年度金额；未知年额不补零")
    allocation_complete = Column(Boolean, nullable=False, default=False)
    source = Column(JSON, nullable=False)
    activated_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    activated_at = Column(DateTime, nullable=False, default=utcnow_naive)
    supersedes_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("opening_balances.id", ondelete="RESTRICT"), nullable=True)
    superseded_at = Column(DateTime, nullable=True)


class OpeningTaskQuantity(Base):
    __tablename__ = "opening_task_quantities"
    __table_args__ = (UniqueConstraint("opening_id", "work_task_id", name="uq_opening_task_quantity"),)
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    opening_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("opening_balances.id", ondelete="RESTRICT"), nullable=False)
    work_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("work_tasks.id", ondelete="RESTRICT"), nullable=False)
    quantity = Column(Text, nullable=False, comment="原表十进制原精度保留；不造逐日日报")
    unit = Column(String(30), nullable=False)
    source = Column(JSON, nullable=False)
