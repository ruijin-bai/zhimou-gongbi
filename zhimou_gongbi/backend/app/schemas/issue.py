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
    risk_level: str = "medium"
    control_measures: Optional[str] = None
    responsibility: Optional[str] = None
    deadline: Optional[date] = None
    discovery_image_id: Optional[str] = None


class IssueUpdate(BaseModel):
    title: Optional[str] = None
    category: Optional[str] = None
    risk_level: Optional[str] = None
    control_measures: Optional[str] = None
    responsibility: Optional[str] = None
    deadline: Optional[date] = None
    workpoint_id: Optional[str] = None
    status: Optional[IssueStatus] = None
    rectification_note: Optional[str] = None
    review_note: Optional[str] = None
    rectification_image_id: Optional[str] = None
    review_image_id: Optional[str] = None


class IssueResponse(BaseModel):
    id: str
    project_id: str
    workpoint_id: Optional[str] = None
    daily_log_id: Optional[str] = None
    title: str
    category: Optional[str] = None
    risk_level: str
    control_measures: Optional[str] = None
    responsibility: Optional[str] = None
    deadline: Optional[date] = None
    status: IssueStatus
    created_by: str
    created_at: datetime
    updated_at: datetime
    resolved_at: Optional[datetime] = None
    rectification_note: Optional[str] = None
    review_note: Optional[str] = None
    discovery_image_id: Optional[str] = None
    rectification_image_id: Optional[str] = None
    review_image_id: Optional[str] = None

    class Config:
        from_attributes = True
