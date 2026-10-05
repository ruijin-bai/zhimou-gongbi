"""管理确认的价格构成版本；旧版本及已批准账本快照永不覆盖。"""
import uuid
from sqlalchemy import Column, Date, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint
from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive
from app.database import Base


class TaskPricingVersion(Base):
    __tablename__ = "task_pricing_versions"
    __table_args__ = (
        UniqueConstraint("work_task_id", "version_number", name="uq_task_price_version"),
        UniqueConstraint("work_task_id", "request_id", name="uq_task_price_request"),
        Index("ix_task_price_period", "work_task_id", "effective_from", "effective_to"),
    )
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    work_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("work_tasks.id", ondelete="RESTRICT"), nullable=False)
    version_number = Column(Integer, nullable=False)
    request_id = Column(String(100), nullable=False)
    input_sha256 = Column(String(64), nullable=False)
    effective_from = Column(Date, nullable=False)
    effective_to = Column(Date, nullable=True)
    supersedes_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("task_pricing_versions.id", ondelete="RESTRICT"), nullable=True)
    superseded_at = Column(DateTime, nullable=True)
    task_unit = Column(String(20), nullable=False)
    currency = Column(String(8), nullable=True)
    effective_unit_price = Column(Numeric(18, 6), nullable=True)
    basis = Column(JSON, nullable=False)
    gaps = Column(JSON, nullable=False)
    note = Column(Text, nullable=False)
    confirmed_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    confirmed_at = Column(DateTime, nullable=False, default=utcnow_naive)


class TaskPriceComponent(Base):
    __tablename__ = "task_price_components"
    __table_args__ = (UniqueConstraint("version_id", "component_index", name="uq_task_price_component"),)
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("task_pricing_versions.id", ondelete="RESTRICT"), nullable=False)
    component_index = Column(Integer, nullable=False)
    source_mapping_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("project_source_mappings.id", ondelete="RESTRICT"), nullable=True)
    source_snapshot = Column(JSON, nullable=False)
    boq_code = Column(String(128), nullable=False)
    source_ref = Column(String(500), nullable=False)
    source_version = Column(String(64), nullable=False)
    unit = Column(String(20), nullable=False)
    share = Column(Numeric(9, 6), nullable=True)
    conversion_factor = Column(Numeric(24, 12), nullable=False)
    rate = Column(Numeric(18, 6), nullable=True)
    currency = Column(String(8), nullable=True)
