"""现场问题 Schema"""
from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel

from app.models.issue import IssueStatus


class IssueCreate(BaseModel):
    project_id: str
    workpoint_id: Optional[str] = None
    daily_log_id: Optional[str] = None
    title: str
    category: Optional[str] = None
    responsibility: Optional[str] = None
    deadline: Optional[date] = None


class IssueUpdate(BaseModel):
    title: Optional[str] = None
    category: Optional[str] = None
    responsibility: Optional[str] = None
    deadline: Optional[date] = None
    workpoint_id: Optional[str] = None
    status: Optional[IssueStatus] = None


class IssueResponse(BaseModel):
    id: str
    project_id: str
    workpoint_id: Optional[str] = None
    daily_log_id: Optional[str] = None
    title: str
    category: Optional[str] = None
    responsibility: Optional[str] = None
    deadline: Optional[date] = None
    status: IssueStatus
    created_by: str
    created_at: datetime
    updated_at: datetime
    resolved_at: Optional[datetime] = None

    class Config:
        from_attributes = True
