"""Capture inputs contain visible facts only; provenance is server-owned."""
from datetime import date
from decimal import Decimal
from typing import Literal, Annotated
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator


class CaptureItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID | None = None
    kind: Literal["quantity_report", "activity_note", "safety_clue", "quality_clue"]
    work_task_id: UUID | None = None
    workpoint_id: UUID | None = None
    location_text: str | None = Field(None, max_length=2000)
    process: str | None = Field(None, max_length=2000)
    description: str = Field(min_length=1, max_length=20000)
    quantity: Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=3)] | None = None
    unit: str | None = Field(None, max_length=30)

    @model_validator(mode="after")
    def validate_visible_values(self):
        if not self.description.strip():
            raise ValueError("请填写现场情况")
        if self.quantity is not None and not (self.unit or "").strip():
            raise ValueError("填写工程量时请提供单位")
        if self.kind != "quantity_report" and self.quantity is not None:
            raise ValueError("情况或线索记录不作为工程量上报")
        return self


class CaptureCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: UUID
    client_record_id: str = Field(min_length=1, max_length=100)
    raw_text: str | None = Field(None, max_length=50000)
    items: list[CaptureItemInput] = Field(default_factory=list, max_length=100)
    input_channel: Literal["text", "keyboard_voice", "structured_form"] = "structured_form"
    occurrence_date: date
    timezone: str | None = Field(None, max_length=100)
    image_ids: list[UUID] = Field(default_factory=list, max_length=100)
    parse_run_id: UUID | None = None

    @model_validator(mode="after")
    def has_input(self):
        if not self.items and not (self.raw_text or "").strip():
            raise ValueError("请填写现场情况或结构化内容")
        if any(item.id is not None for item in self.items):
            raise ValueError("新采集项标识由系统生成")
        return self


class CapturePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    raw_text: str | None = Field(None, max_length=50000)
    occurrence_date: date | None = None
    image_ids: list[UUID] | None = Field(None, max_length=100)
    items: list[CaptureItemInput] | None = Field(None, max_length=100)


class CaptureAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    request_id: str = Field(min_length=1, max_length=100)
    selected_item_ids: list[UUID] = Field(min_length=1, max_length=100)
    items: list[CaptureItemInput] = Field(default_factory=list, max_length=100)


class CaptureMap(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_record_version: int = Field(ge=1)
    request_id: str = Field(min_length=1, max_length=100)
    work_task_id: UUID


class CaptureClueConfirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_record_version: int = Field(ge=1)
    request_id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=200)
    risk_level: Literal["low", "medium", "high", "critical"]
    work_task_id: UUID | None = None
    workpoint_id: UUID | None = None
    discovery_image_id: UUID | None = None


class CaptureClueReject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_record_version: int = Field(ge=1)
    request_id: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def meaningful_reason(self):
        self.reason = self.reason.strip()
        if not self.reason:
            raise ValueError("请简述不登记该线索的原因")
        return self
