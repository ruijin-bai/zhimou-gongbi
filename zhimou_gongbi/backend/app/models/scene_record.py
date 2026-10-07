"""Immutable synced field records; references do not imply approval or closure."""
import uuid
from sqlalchemy import Column, String, Text, DateTime, ForeignKey, JSON, UniqueConstraint
from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive
from app.database import Base

class SceneRecord(Base):
    __tablename__ = 'scene_records'
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('projects.id', ondelete='CASCADE'), nullable=False, index=True)
    owner_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('users.id'), nullable=False, index=True)
    workpoint_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('workpoints.id'), nullable=False)
    title = Column(String(100), nullable=False)
    note = Column(Text, nullable=False)
    recorded_at = Column(DateTime, nullable=False)
    record_date = Column(String(10), nullable=False)
    content_sha256 = Column(String(64), nullable=False)
    documents = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)

class SceneRecordImage(Base):
    __tablename__ = 'scene_record_images'
    record_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('scene_records.id', ondelete='CASCADE'), primary_key=True)
    image_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('site_images.id', ondelete='RESTRICT'), primary_key=True)

class SceneRecordLink(Base):
    __tablename__ = 'scene_record_links'
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    record_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('scene_records.id', ondelete='CASCADE'), nullable=False)
    daily_log_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('daily_logs.id', ondelete='RESTRICT'), nullable=True)
    issue_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('issues.id', ondelete='RESTRICT'), nullable=True)
    actor_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('users.id'), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)
    __table_args__ = (UniqueConstraint('record_id', 'daily_log_id'), UniqueConstraint('record_id', 'issue_id'))
