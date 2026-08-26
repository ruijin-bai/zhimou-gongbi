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
    dispatched_by: Optional[str] = None
    dispatched_at: Optional[datetime] = None
    rectifying_by: Optional[str] = None
    rectifying_at: Optional[datetime] = None
    rectification_submitted_by: Optional[str] = None
    rectification_submitted_at: Optional[datetime] = None
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    closed_by: Optional[str] = None
    resolved_at: Optional[datetime] = None
    voided_by: Optional[str] = None
    voided_at: Optional[datetime] = None
    rectification_note: Optional[str] = None
    review_note: Optional[str] = None
    discovery_image_id: Optional[str] = None
    rectification_image_id: Optional[str] = None
    review_image_id: Optional[str] = None

    class Config:
        from_attributes = True
