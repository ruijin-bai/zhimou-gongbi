"""日报 Schema"""
from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel

from app.models.daily_log import DailyLogStatus


class DailyLogBase(BaseModel):
    """日报基础"""
    date: date
    workpoint_id: str
    weather: Optional[str] = None
    construction_part: Optional[str] = None
    process: Optional[str] = None
    personnel: Optional[str] = None
    machinery: Optional[str] = None
    materials: Optional[str] = None
    completion: Optional[str] = None
    issues: Optional[str] = None
    next_day_plan: Optional[str] = None


class DailyLogCreate(DailyLogBase):
    """创建日报"""
    image_ids: Optional[List[str]] = None


class DailyLogUpdate(BaseModel):
    """更新日报"""
    date: Optional[date] = None
    workpoint_id: Optional[str] = None
    weather: Optional[str] = None
    construction_part: Optional[str] = None
    process: Optional[str] = None
    personnel: Optional[str] = None
    machinery: Optional[str] = None
    materials: Optional[str] = None
    completion: Optional[str] = None
    issues: Optional[str] = None
    next_day_plan: Optional[str] = None


class DailyLogResponse(DailyLogBase):
    """日报响应"""
    id: str
    project_id: Optional[str] = None
    status: DailyLogStatus
    created_by: str
    version: int
    created_at: datetime
    updated_at: datetime
    submitted_at: Optional[datetime] = None
    image_count: int = 0

    class Config:
        from_attributes = True


class DailyLogDetailResponse(DailyLogResponse):
    """日报详情（含绑定影像）"""
    images: List[dict] = []


class ReturnRequest(BaseModel):
    """退回请求"""
    reason: str


class BindImagesRequest(BaseModel):
    """绑定影像请求"""
    image_ids: List[str]
