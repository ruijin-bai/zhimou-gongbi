"""Confirmed physical work weights and dated quantity plan; independent from price."""
import uuid
from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from app.database import Base
from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive


class ProgressBasisVersion(Base):
    __tablename__ = 'progress_basis_versions'
    __table_args__ = (UniqueConstraint('project_id', 'request_id', name='uq_progress_request'),
        UniqueConstraint('project_id', 'scope_key', 'version_number', name='uq_progress_scope_version'))
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('projects.id', ondelete='RESTRICT'), nullable=False)
    request_id = Column(String(100), nullable=False)
    input_sha256 = Column(String(64), nullable=False)
    scope_key = Column(String(100), nullable=False)
    scope_name = Column(String(200), nullable=False)
    scope_kind = Column(String(20), nullable=False)
    version_number = Column(Integer, nullable=False)
    effective_from = Column(Date, nullable=False)
    data_date = Column(Date, nullable=False)
    baseline_ref = Column(String(300), nullable=False)
    plan_import_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('p6_imports.id', ondelete='RESTRICT'), nullable=True)
    weight_method = Column(String(30), nullable=False)
    source_ref = Column(Text, nullable=False)
    confirmed_by = Column(StrSafeUUID(as_uuid=True), ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    confirmed_at = Column(DateTime, nullable=False, default=utcnow_naive)
    supersedes_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('progress_basis_versions.id', ondelete='RESTRICT'), nullable=True)
    superseded_at = Column(DateTime, nullable=True)


class TaskProgressWeight(Base):
    __tablename__ = 'task_progress_weights'
    __table_args__ = (UniqueConstraint('basis_id', 'work_task_id', name='uq_progress_basis_task'),)
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    basis_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('progress_basis_versions.id', ondelete='RESTRICT'), nullable=False)
    work_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('work_tasks.id', ondelete='RESTRICT'), nullable=False)
    unit = Column(String(30), nullable=False)
    target_quantity = Column(Text, nullable=True)
    weight = Column(Text, nullable=False)
    source_ref = Column(Text, nullable=False)


class PlanQuantityPoint(Base):
    __tablename__ = 'plan_quantity_points'
    __table_args__ = (UniqueConstraint('basis_id', 'work_task_id', 'point_date', name='uq_progress_plan_point'),)
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    basis_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('progress_basis_versions.id', ondelete='RESTRICT'), nullable=False)
    work_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('work_tasks.id', ondelete='RESTRICT'), nullable=False)
    point_date = Column(Date, nullable=False)
    cumulative_planned_quantity = Column(Text, nullable=False)
    source_ref = Column(Text, nullable=False)
