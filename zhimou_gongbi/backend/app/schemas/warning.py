"""预警办理与关联请求。本人通知路由不接受任意收件人。"""
from datetime import datetime
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, Field, model_validator, field_validator, ConfigDict
from app.schemas.issue import IssueCreate


class WarningTransitionRequest(BaseModel):
    action: str = Field(pattern="^(acknowledge|start|submit_review|close|return_review|reopen|dismiss)$")
    expected_version: int = Field(ge=1)
    note: Optional[str] = Field(default=None, max_length=2000)
    owner_id: Optional[UUID] = None
    owner_name: Optional[str] = Field(default=None, max_length=120)
    due_date: Optional[datetime] = None


class WarningScanRequest(BaseModel):
    project_id: UUID
    import_id: Optional[UUID] = None
    as_of: Optional[str] = None
    fact_cutoff: Optional[str] = None
    cutoff_mode: str = Field(default="strict", pattern="^(strict|include_late)$")
    assign_owner_to: Optional[UUID] = None
    owner_name: Optional[str] = Field(default=None, max_length=120)


class WarningIssueLinkRequest(BaseModel):
    expected_version: int = Field(ge=1)
    issue_id: Optional[UUID] = None
    create_issue: Optional[IssueCreate] = None

    @model_validator(mode="after")
    def one_target(self):
        if (self.issue_id is None) == (self.create_issue is None):
            raise ValueError("必须且只能选择关联已有问题或登记新问题")
        return self


class WarningDeliveryRetryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_attempt: int = Field(ge=0, strict=True)
    note: str = Field(min_length=1, max_length=500)

    @field_validator("note")
    @classmethod
    def nonblank_note(cls, value):
        if not value.strip():
            raise ValueError("请填写重新排队原因")
        return value.strip()
