"""SiteImage 影像表 ORM 模型"""
import enum
import uuid
from datetime import datetime, timezone, timezone

from sqlalchemy import Column, String, BigInteger, DateTime, ForeignKey, Enum as SAEnum, JSON, Text
from sqlalchemy import UUID
from app.core.db_types import StrSafeUUID
from sqlalchemy.orm import relationship

from app.database import Base
from app.core.time_utils import utcnow_naive


class CaptureMethod(str, enum.Enum):
    """采集方式枚举"""
    drone = "drone"      # 无人机
    phone = "phone"      # 手机
    camera = "camera"    # 相机
    surveillance = "surveillance"  # 监控


class RecognitionStatus(str, enum.Enum):
    """识别状态枚举"""
    pending = "pending"            # 待识别
    recognized = "recognized"      # 已识别
    failed = "failed"              # 识别失败


class SiteImage(Base):
    """现场影像表"""
    __tablename__ = "site_images"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属项目")
    workpoint_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=True, index=True, comment="所属分项（可选）")
    part_id = Column(StrSafeUUID(as_uuid=True), nullable=True, index=True, comment="«legacy» 施工部位ID（已废弃，恒为 NULL，保留兼容）")
    file_path = Column(String(500), nullable=False, comment="文件路径")
    thumbnail_path = Column(String(500), nullable=True, comment="缩略图路径")
    original_filename = Column(String(255), nullable=True, comment="原始文件名")
    file_size = Column(String(50), nullable=True, comment="文件大小（展示用）")
    file_size_bytes = Column(BigInteger, nullable=True, comment="文件大小（字节，可聚合/排序）")
    file_type = Column(String(50), nullable=True, comment="文件类型")
    capture_time = Column(DateTime, nullable=True, comment="拍摄时间(EXIF)")
    capture_method = Column(SAEnum(CaptureMethod), nullable=False, default=CaptureMethod.phone, comment="采集方式")
    recognition_status = Column(SAEnum(RecognitionStatus), nullable=False, default=RecognitionStatus.pending, comment="识别状态")
    uploaded_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id"), nullable=False, comment="上传人")
    exif_data = Column(JSON, nullable=True, comment="EXIF元数据")
    remark = Column(Text, nullable=True, comment="备注")
    idempotency_key = Column(String(80), nullable=True, unique=True, index=True, comment="上传幂等键（弱网重试去重；客户端 crypto.randomUUID 生成，一次上传任务唯一身份）")
    content_sha256 = Column(String(64), nullable=True, comment="原件内容 SHA-256：同幂等键不同内容判为冲突，并支持字节变动检测")
    source_kind = Column(String(24), nullable=False, server_default="legacy_unknown", default="legacy_unknown", comment="来源种类：real_capture/demo/synthetic/legacy_unknown（R13，无可判定证据一律 legacy_unknown）")
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False, comment="上传时间")

    # 关系
    project = relationship("Project", back_populates="images")
    workpoint = relationship("Workpoint", back_populates="images")
    uploader = relationship("User", back_populates="uploaded_images", foreign_keys=[uploaded_by])
    recognition_result = relationship("RecognitionResult", back_populates="image", uselist=False, cascade="all, delete-orphan")
    daily_log_associations = relationship("DailyLogImage", back_populates="image")

    def __repr__(self) -> str:
        return f"<SiteImage {self.id} ({self.recognition_status})>"
