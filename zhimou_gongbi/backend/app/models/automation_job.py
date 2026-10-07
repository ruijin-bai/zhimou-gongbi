"""Durable automation work, separate from approved facts and model attempts."""
import uuid
from sqlalchemy import Column, String, Integer, DateTime, JSON, ForeignKey
from app.database import Base
from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive


class AutomationJob(Base):
    __tablename__ = 'automation_jobs'
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('projects.id', ondelete='RESTRICT'), nullable=False, index=True)
    actor_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    dedupe_key = Column(String(200), unique=True, nullable=False)
    kind = Column(String(30), nullable=False)
    status = Column(String(20), nullable=False, default='queued', index=True)
    payload = Column(JSON, nullable=False)
    result = Column(JSON, nullable=True)
    failure_code = Column(String(60), nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    due_at = Column(DateTime, nullable=False)
    started_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)
