from sqlalchemy import Column, ForeignKey, String, JSON, Integer, Boolean
from app.core.db_types import StrSafeUUID
from app.database import Base

class MobileMembership(Base):
    __tablename__ = "mobile_memberships"
    user_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    unit = Column(String(100), nullable=True)
    team = Column(String(100), nullable=True)
    leader_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    contact_phone = Column(String(30), nullable=True)
    contact_authorized = Column(Boolean, nullable=False, default=False)
    assignments = Column(JSON, nullable=False, default=list)
    version = Column(Integer, nullable=False, default=1)

class MobilePreference(Base):
    __tablename__ = "mobile_preferences"
    user_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    result = Column(Boolean, nullable=False, default=True)
    comments = Column(Boolean, nullable=False, default=True)
    likes = Column(Boolean, nullable=False, default=False)
    version = Column(Integer, nullable=False, default=1)
