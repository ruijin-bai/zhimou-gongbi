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

    @model_validator(mode="after")
    def resolution(self):
        if self.mismatch_resolution != "pending" and not (self.resolution_note or "").strip():
            raise ValueError("选择来源开累优先须保留差异处理说明，不能静默修表")
        return self


class HistoryStageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(min_length=1, max_length=100)
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    scopes: list[HistoryScopeMapping] = Field(min_length=1, max_length=100)


class HistoryActivateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    supersedes_opening_ids: list[UUID] = Field(default_factory=list, max_length=100)
