"""项目 Schema — ProjectCreate / ProjectUpdate / ProjectResponse"""
from datetime import date, datetime
from typing import Optional, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import BaseModel, Field, ConfigDict, field_validator

from app.models.project import ProjectStatus


class ProjectTimeConfig(BaseModel):
    timezone: Optional[str] = Field(None, max_length=100)
    weekly_report_end_weekday: Optional[int] = Field(None, ge=0, le=6, strict=True)
    data_environment: Literal["production", "demo", "legacy_unknown"] = "legacy_unknown"

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        if value is not None:
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError):
                raise ValueError("项目时区必须是有效IANA名称，例如Africa/Lagos")
        return value


class ProjectBase(ProjectTimeConfig):
    """项目基础"""
    name: str = Field(..., max_length=200, description="项目名称")
    code: str = Field(..., max_length=50, description="项目编号")
    country: Optional[str] = None
    location: Optional[str] = None
    manager: Optional[str] = None
    status: ProjectStatus = ProjectStatus.active
    description: Optional[str] = None
    start_date: Optional[date] = None
    is_active: bool = True


class ProjectCreate(ProjectBase):
    """创建项目"""
    pass


class ProjectUpdate(ProjectTimeConfig):
    """更新项目"""
    name: Optional[str] = None
    code: Optional[str] = None
    country: Optional[str] = None
    location: Optional[str] = None
    manager: Optional[str] = None
    status: Optional[ProjectStatus] = None
    description: Optional[str] = None
    start_date: Optional[date] = None
    is_active: Optional[bool] = None


class ProjectResponse(ProjectBase):
    """项目响应"""
    id: str
    is_active: bool = True
    workpoint_count: Optional[int] = None
    daily_log_count: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
