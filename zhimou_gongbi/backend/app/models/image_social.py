"""Project-scoped image discussions; never approval or evidence transitions."""
import uuid
from sqlalchemy import Column, DateTime, ForeignKey, Text, Boolean
from app.database import Base
from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive


class ImageLike(Base):
    __tablename__ = 'image_likes'
    image_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('site_images.id', ondelete='CASCADE'), primary_key=True)
    user_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)


class ImageComment(Base):
    __tablename__ = 'image_comments'
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    image_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('site_images.id', ondelete='CASCADE'), nullable=False, index=True)
    author_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    parent_id = Column(StrSafeUUID(as_uuid=True), ForeignKey('image_comments.id', ondelete='SET NULL'), nullable=True)
    body = Column(Text, nullable=False)
    deleted = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)
