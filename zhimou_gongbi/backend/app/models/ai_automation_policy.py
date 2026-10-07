"""项目AI执行策略：版本不可变，审批事件追加。"""
import uuid
from sqlalchemy import Column, String, Integer, JSON, DateTime, ForeignKey
from app.database import Base
from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive

class AIAutomationPolicy(Base):
    __tablename__ = 'ai_automation_policies'
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('projects.id', ondelete='RESTRICT'), nullable=False, index=True)
    author_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    status = Column(String(20), nullable=False, default='draft')
    version = Column(Integer, nullable=False, default=1)
    base_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('ai_automation_policies.id', ondelete='RESTRICT'), nullable=True)
    payload = Column(JSON, nullable=False)
    events = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)
    applied_at = Column(DateTime, nullable=True)
