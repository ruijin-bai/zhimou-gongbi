"""项目 Schema — ProjectCreate / ProjectUpdate / ProjectResponse"""
from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict

from app.models.project import ProjectStatus


class ProjectBase(BaseModel):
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


class ProjectUpdate(BaseModel):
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
