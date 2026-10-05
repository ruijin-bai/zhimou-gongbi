"""Explicit AI requests and terminal results; proposals never publish engineering facts."""
import uuid
from sqlalchemy import Column, String, Integer, DateTime, JSON, ForeignKey, UniqueConstraint, Boolean
from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive
from app.database import Base

class AIRun(Base):
    __tablename__ = 'ai_runs'
    __table_args__ = (UniqueConstraint('project_id','actor_id','capability','request_id',name='uq_ai_run_request'),)
    id = Column(StrSafeUUID(as_uuid=True),primary_key=True,default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True),ForeignKey('projects.id',ondelete='RESTRICT'),nullable=False,index=True)
    actor_id = Column(StrSafeUUID(as_uuid=True),ForeignKey('users.id',ondelete='RESTRICT'),nullable=False,index=True)
    capability = Column(String(40),nullable=False)
    request_id = Column(String(100),nullable=False)
    request_sha256 = Column(String(64),nullable=False)
    input_sha256 = Column(String(64),nullable=False,index=True)
    input_snapshot = Column(JSON,nullable=False)
    provider = Column(String(100),nullable=True)
    model = Column(String(150),nullable=True)
    prompt_version = Column(String(100),nullable=False)
    prompt_sha256 = Column(String(64),nullable=False)
    schema_version = Column(String(40),nullable=False)
    state = Column(String(30),nullable=False,default='queued',index=True)
    error_code = Column(String(40),nullable=True)
    attempts = Column(Integer,nullable=False,default=0)
    elapsed_ms = Column(Integer,nullable=True)
    usage = Column(JSON,nullable=True)
    output = Column(JSON,nullable=True)
    reused_run_id = Column(StrSafeUUID(as_uuid=True),ForeignKey('ai_runs.id',ondelete='RESTRICT'),nullable=True)
    calls_reserved = Column(Integer,nullable=False,default=2)
    tokens_reserved = Column(Integer,nullable=False)
    created_at = Column(DateTime,nullable=False,default=utcnow_naive)
    started_at = Column(DateTime,nullable=True)
    finished_at = Column(DateTime,nullable=True)

class AIProjectBudget(Base):
    __tablename__ = 'ai_project_budgets'
    project_id = Column(StrSafeUUID(as_uuid=True),ForeignKey('projects.id',ondelete='RESTRICT'),primary_key=True)
    enabled = Column(Boolean,nullable=False,default=True)
    daily_calls = Column(Integer,nullable=False,default=40)
    daily_reserved_tokens = Column(Integer,nullable=False,default=100000)
    version = Column(Integer,nullable=False,default=1)
    changed_by = Column(StrSafeUUID(as_uuid=True),ForeignKey('users.id',ondelete='RESTRICT'),nullable=False)
    changed_at = Column(DateTime,nullable=False,default=utcnow_naive)
