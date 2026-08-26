"""SiteImage 影像表 ORM 模型"""
import enum
import uuid

from sqlalchemy import Column, String, BigInteger, Integer, DateTime, ForeignKey, Enum as SAEnum, JSON, Text, UniqueConstraint
from app.core.db_types import StrSafeUUID
from sqlalchemy.orm import relationship

from app.database import Base
from app.utils.time import utcnow_naive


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
    __table_args__ = (
        UniqueConstraint(
            "uploaded_by",
            "client_upload_id",
            "client_file_index",
            name="uq_site_images_mobile_upload_item",
        ),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属项目")
    workpoint_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=True, index=True, comment="所属分部分项（可选）")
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
    client_upload_id = Column(String(64), nullable=True, comment="客户端上传批次幂等ID")
    client_file_index = Column(Integer, nullable=True, comment="客户端上传批次内文件序号")
    exif_data = Column(JSON, nullable=True, comment="EXIF元数据")
    remark = Column(Text, nullable=True, comment="备注")
    created_at = Column(DateTime, default=utcnow_naive, nullable=False, comment="上传时间（UTC）")

    # 关系
    project = relationship("Project", back_populates="images")
    workpoint = relationship("Workpoint", back_populates="images")
    uploader = relationship("User", back_populates="uploaded_images", foreign_keys=[uploaded_by])
    recognition_result = relationship("RecognitionResult", back_populates="image", uselist=False, cascade="all, delete-orphan")
    daily_log_associations = relationship("DailyLogImage", back_populates="image")

    def __repr__(self) -> str:
        return f"<SiteImage {self.id} ({self.recognition_status})>"
