"""来源关联必须人工确认；只有出处指向，不自动分配实绩或改价。"""
from typing import Literal, Optional
from uuid import UUID
from pydantic import BaseModel, Field, field_validator


class SourceMappingRevision(BaseModel):
    model_config = {"extra": "forbid"}
    source_system: str = Field(min_length=1, max_length=32)
    external_id: str = Field(min_length=1, max_length=128)
    source_version: str = Field(min_length=1, max_length=64)
    target_type: Literal["work_task", "workpoint", "p6_task"]
    target_id: UUID
    note: str = Field(min_length=1, max_length=8000)
    confirmed: Literal[True]
    expected_revision: int = Field(ge=0, strict=True)
    expected_mapping_id: Optional[UUID] = None

    @field_validator("source_system", "external_id", "source_version", "note")
    @classmethod
    def nonempty(cls, value):
        value = value.strip()
        if not value: raise ValueError("不能只含空白")
        return value
