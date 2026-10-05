"""周报/月报 Schema"""
from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.report import ReportStatus


class WeeklyReportBase(BaseModel):
    """周报基础"""
    week_start: date
    week_end: date
    workpoint_id: str


class WeeklyReportGenerate(BaseModel):
    """生成周报请求（workpoint_id 留空=项目级汇总）"""
    week_start: date
    workpoint_id: Optional[str] = None
    project_id: Optional[str] = None
    regenerate: bool = False  # 已存在时是否覆盖重算（日报补充后刷新）

    @field_validator("week_start")
    @classmethod
    def canonical_week(cls, value):
        from app.utils.date_utils import require_iso_week_start
        return require_iso_week_start(value)


class WeeklyReportUpdate(BaseModel):
    """更新周报"""
    progress: Optional[str] = None
    personnel_summary: Optional[str] = None
    machinery_summary: Optional[str] = None
    materials_summary: Optional[str] = None
    issues_summary: Optional[str] = None
    next_week_plan: Optional[str] = None


class WeeklyReportResponse(BaseModel):
    """周报响应"""
    id: str
    project_id: Optional[str] = None
    week_start: date
    week_end: date
    workpoint_id: str
    progress: Optional[str] = None
    personnel_summary: Optional[str] = None
    machinery_summary: Optional[str] = None
    materials_summary: Optional[str] = None
    issues_summary: Optional[str] = None
    next_week_plan: Optional[str] = None
    status: ReportStatus
    version: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MonthlyReportBase(BaseModel):
    """月报基础"""
    month: str
    workpoint_id: str


class MonthlyReportGenerate(BaseModel):
    """生成月报请求（workpoint_id 留空=项目级汇总）"""
    month: str
    workpoint_id: Optional[str] = None
    project_id: Optional[str] = None
    regenerate: bool = False  # 已存在时是否覆盖重算（日报补充后刷新）


class MonthlyReportUpdate(BaseModel):
    """更新月报"""
    progress: Optional[str] = None
    personnel_summary: Optional[str] = None
    machinery_summary: Optional[str] = None
    materials_summary: Optional[str] = None
    issues_summary: Optional[str] = None
    next_month_plan: Optional[str] = None


class ReportRevisionRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class MonthlyReportResponse(BaseModel):
    """月报响应"""
    id: str
    project_id: Optional[str] = None
    month: str
    workpoint_id: str
    progress: Optional[str] = None
    personnel_summary: Optional[str] = None
    machinery_summary: Optional[str] = None
    materials_summary: Optional[str] = None
    issues_summary: Optional[str] = None
    next_month_plan: Optional[str] = None
    status: ReportStatus
    version: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
