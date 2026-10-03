"""Explicit project/task/source confirmation; clients cannot supply coordinates."""
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator


class SpatialBindingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: UUID
    work_task_id: UUID
    catalog_id: str = Field(min_length=1, max_length=100)
    asset_sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    source_sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    marker_id: str = Field(min_length=1, max_length=200)
    route_label: str = Field(min_length=1, max_length=200)
    confirmation_note: str = Field(min_length=1, max_length=2000)
    location_confirmed: StrictBool

    @field_validator("route_label", "confirmation_note", mode="before")
    @classmethod
    def trim_business_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("location_confirmed")
    @classmethod
    def require_location_confirmation(cls, value):
        if value is not True:
            raise ValueError("请先明确核对任务位置")
        return value


class SpatialBindingRevoke(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: UUID
    expected_version: StrictInt = Field(ge=1)
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def trim_reason(cls, value):
        return value.strip() if isinstance(value, str) else value
