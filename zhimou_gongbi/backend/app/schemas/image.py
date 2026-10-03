"""影像相关 Schema"""
from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, ConfigDict

from app.models.image import CaptureMethod, RecognitionStatus


class ImageMetadataUpdate(BaseModel):
    """更新影像元数据"""
    workpoint_id: Optional[str] = None
    part_id: Optional[str] = None
    capture_method: Optional[CaptureMethod] = None
    capture_time: Optional[datetime] = None
    remark: Optional[str] = None


class ImageResponse(BaseModel):
    """影像响应"""
    id: str
    project_id: Optional[str] = None
    workpoint_id: str
    part_id: Optional[str] = None
    file_path: str
    thumbnail_path: Optional[str] = None
    original_filename: Optional[str] = None
    file_size: Optional[str] = None
    file_type: Optional[str] = None
    capture_time: Optional[datetime] = None
    capture_method: CaptureMethod
    recognition_status: RecognitionStatus
    uploaded_by: str
    uploader_name: Optional[str] = None
    exif_data: Optional[Any] = None
    remark: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ImageDetailResponse(ImageResponse):
    """影像详情（含识别结果摘要）"""
    recognition_result: Optional[Any] = None


class UploaderItem(BaseModel):
    """项目内去重上传人（用于筛选下拉）"""
    id: str
    name: str


class UploadResponse(BaseModel):
    """上传响应"""
    id: str
    original_filename: str
    file_path: str
    thumbnail_path: Optional[str] = None
    recognition_status: str
