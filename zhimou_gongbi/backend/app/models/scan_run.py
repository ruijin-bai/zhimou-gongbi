"""Durable automatic scans; original Warning bases are never refreshed."""
import uuid
from sqlalchemy import Column, String, Integer, Date, DateTime, JSON, Boolean, ForeignKey, UniqueConstraint
from app.database import Base
from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive


class ScanPolicy(Base):
    __tablename__ = 'scan_policies'
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('projects.id', ondelete='RESTRICT'), primary_key=True)
    enabled = Column(Boolean, nullable=False, default=False)
    version = Column(Integer, nullable=False, default=1)
    import_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('p6_imports.id', ondelete='RESTRICT'), nullable=True)
    plan_valid_until = Column(Date, nullable=True)
    owner_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('users.id', ondelete='RESTRICT'), nullable=True)
    last_daily_date = Column(Date, nullable=True)
    changed_by = Column(StrSafeUUID(as_uuid=True), ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    changed_at = Column(DateTime, nullable=False, default=utcnow_naive)


class ScanRun(Base):
    __tablename__ = 'scan_runs'
    __table_args__ = (UniqueConstraint('project_id', 'rule_version', 'trigger_event_id', name='uq_scan_run_trigger'),)
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('projects.id', ondelete='RESTRICT'), nullable=False, index=True)
    rule_version = Column(String(64), nullable=False)
    trigger_event_id = Column(String(150), nullable=False)
    policy_snapshot = Column(JSON, nullable=False)
    as_of = Column(Date, nullable=True)
    fact_cutoff = Column(DateTime, nullable=True)
    plan_version = Column(String(64), nullable=True)
    input_snapshot = Column(JSON, nullable=True)
    state = Column(String(24), nullable=False, default='queued', index=True)
    attempts = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime, nullable=False)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    error_code = Column(String(80), nullable=True)
    result = Column(JSON, nullable=True)
    retry_audit = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)


class ScanTrigger(Base):
    __tablename__ = 'scan_triggers'
    __table_args__ = (UniqueConstraint('project_id', 'rule_version', 'event_id', name='uq_scan_source_event'),)
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('projects.id', ondelete='RESTRICT'), nullable=False)
    rule_version = Column(String(64), nullable=False)
    run_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('scan_runs.id', ondelete='RESTRICT'), nullable=False, index=True)
    event_id = Column(String(150), nullable=False)
    kind = Column(String(30), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)


class ScanEpisode(Base):
    __tablename__ = 'scan_episodes'
    __table_args__ = (UniqueConstraint('project_id', 'rule_code', 'rule_version', 'plan_version', 'subject_id', name='uq_scan_episode_basis'),)
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('projects.id', ondelete='RESTRICT'), nullable=False)
    rule_code = Column(String(48), nullable=False)
    rule_version = Column(String(24), nullable=False)
    plan_version = Column(String(64), nullable=False)
    subject_id = Column(String(64), nullable=False)
    warning_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('warnings.id', ondelete='RESTRICT'), nullable=True)
    last_state = Column(String(20), nullable=False, default='unknown')
    recovered_since_warning = Column(Boolean, nullable=False, default=False)
    occurrence = Column(Integer, nullable=False, default=0)
    last_run_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('scan_runs.id', ondelete='RESTRICT'), nullable=True)
