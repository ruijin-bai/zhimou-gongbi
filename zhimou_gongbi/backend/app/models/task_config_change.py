"""待审批配置与不可变事件；不承载实绩。"""
import uuid
from sqlalchemy import Column, String, Integer, JSON, DateTime, ForeignKey
from app.database import Base
from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive


class TaskConfigChange(Base):
    __tablename__ = 'task_config_changes'
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('work_tasks.id', ondelete='RESTRICT'), nullable=False, index=True)
    author_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    status = Column(String(20), nullable=False, default='draft')
    version = Column(Integer, nullable=False, default=1)
    baseline = Column(JSON, nullable=False)
    payload = Column(JSON, nullable=False)
    events = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)
