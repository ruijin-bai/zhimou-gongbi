"""One batch mapping, with source conflict resolution kept explicit at management import."""
from typing import Annotated
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator


class HistoryTaskLink(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_key: str = Field(min_length=1, max_length=150)
    work_task_id: UUID


class HistoryScopeMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sheet: str = Field(min_length=1, max_length=100)
    scope_key: str = Field(min_length=1, max_length=100)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    task_links: list[HistoryTaskLink] = Field(default_factory=list, max_length=10000)
    mismatch_resolution: Annotated[str, Field(pattern=r"^(pending|use_source_cumulative)$")] = "pending"
    resolution_note: str | None = Field(default=None, max_length=1000)
    business_week_end_weekday: int | None = Field(default=None, ge=0, le=6, strict=True)
    business_calendar_note: str | None = Field(default=None, max_length=1000)
    confirmed_zero_production_years: list[Annotated[int, Field(ge=1900, le=2200, strict=True)]] = Field(default_factory=list, max_length=100)
    zero_production_note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def resolution(self):
        if self.mismatch_resolution != "pending" and not (self.resolution_note or "").strip():
            raise ValueError("选择来源开累优先须保留差异处理说明，不能静默修表")
        if self.business_week_end_weekday is not None and not (self.business_calendar_note or "").strip():
            raise ValueError("原表日期标签转换须保留业务周界说明")
        if self.confirmed_zero_production_years and not (self.zero_production_note or "").strip():
            raise ValueError("明确年度无生产须保留业务确认说明，不能从空白推断")
        if len(set(self.confirmed_zero_production_years)) != len(self.confirmed_zero_production_years):
            raise ValueError("年度无生产确认不能重复")
        return self


class HistoryStageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(min_length=1, max_length=100)
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    scopes: list[HistoryScopeMapping] = Field(min_length=1, max_length=100)


class HistoryActivateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    supersedes_opening_ids: list[UUID] = Field(default_factory=list, max_length=100)
