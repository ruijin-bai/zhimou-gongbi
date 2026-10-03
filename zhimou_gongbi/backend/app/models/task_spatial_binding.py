"""Explicit task location references; frozen provenance survives revocation."""
import uuid

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint

from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive
from app.database import Base


class TaskSpatialBinding(Base):
    __tablename__ = "task_spatial_bindings"
    __table_args__ = (
        UniqueConstraint("work_task_id", "active_slot", name="uq_task_spatial_binding_active"),
        Index("ix_task_spatial_bindings_project_catalog_status", "project_id", "catalog_id", "status"),
        CheckConstraint("version >= 1", name="ck_task_spatial_binding_version"),
        CheckConstraint(
            "(status = 'confirmed' AND active_slot IS NOT NULL AND active_slot = 1 "
            "AND revoked_by IS NULL AND revoked_at IS NULL AND revocation_reason IS NULL) OR "
            "(status = 'revoked' AND active_slot IS NULL AND revoked_by IS NOT NULL "
            "AND revoked_at IS NOT NULL AND revocation_reason IS NOT NULL "
            "AND length(trim(revocation_reason)) > 0)",
            name="ck_task_spatial_binding_state",
        ),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    work_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("work_tasks.id", ondelete="RESTRICT"), nullable=False)
    catalog_id = Column(String(100), nullable=False)
    asset_sha256 = Column(String(64), nullable=False)
    source_sha256 = Column(String(64), nullable=False)
    marker_id = Column(String(200), nullable=False)
    route_label = Column(String(200), nullable=False)
    confirmation_note = Column(Text, nullable=False)
    marker_snapshot = Column(JSON, nullable=False, comment="Server-frozen five-field source marker snapshot")
    source_kind = Column(String(30), nullable=False, comment="Copied from the task without upgrading its provenance")
    status = Column(String(20), nullable=False, default="confirmed", server_default="confirmed")
    active_slot = Column(Integer, nullable=True, default=1, server_default="1")
    version = Column(Integer, nullable=False, default=1, server_default="1")
    confirmed_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    confirmed_at = Column(DateTime, nullable=False, default=utcnow_naive)
    revoked_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    revocation_reason = Column(Text, nullable=True)
