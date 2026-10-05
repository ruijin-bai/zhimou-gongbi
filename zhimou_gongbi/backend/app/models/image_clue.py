"""Human disposition is separate from immutable image observation and AI run."""
import uuid
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, UniqueConstraint
from app.database import Base
from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive

class ImageClueDecision(Base):
    __tablename__='image_clue_decisions'
    __table_args__=(UniqueConstraint('run_id','clue_index',name='uq_image_clue_decision'),)
    id=Column(StrSafeUUID(as_uuid=True),primary_key=True,default=uuid.uuid4)
    run_id=Column(StrSafeUUID(as_uuid=True),ForeignKey('ai_runs.id',ondelete='RESTRICT'),nullable=False,index=True)
    project_id=Column(StrSafeUUID(as_uuid=True),ForeignKey('projects.id',ondelete='RESTRICT'),nullable=False)
    clue_index=Column(Integer,nullable=False)
    decision=Column(String(20),nullable=False)
    request_id=Column(String(100),nullable=False)
    request_sha256=Column(String(64),nullable=False)
    reason=Column(Text,nullable=True)
    actor_id=Column(StrSafeUUID(as_uuid=True),ForeignKey('users.id',ondelete='RESTRICT'),nullable=False)
    issue_id=Column(StrSafeUUID(as_uuid=True),ForeignKey('issues.id',ondelete='RESTRICT'),nullable=True,unique=True)
    created_at=Column(DateTime,nullable=False,default=utcnow_naive)
