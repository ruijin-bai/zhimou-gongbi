"""真实计时与独立质量复核的输入；未知保留 None，操作者只能由登录服务给出。"""
import json
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, field_validator,
                      model_validator)

SourceKind = Literal["real_capture", "demo", "synthetic", "legacy_unknown"]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Minutes = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=6, allow_inf_nan=False)]
TIME_FIELDS = ("active_minutes", "wait_minutes", "review_minutes", "rework_minutes")


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def validate_protocol(value: dict[str, Any]) -> dict[str, Any]:
    if not value:
        raise ValueError("protocol must contain a declared measurement procedure")
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("protocol must be finite JSON") from exc
    if len(encoded.encode("utf-8")) > 65536:
        raise ValueError("protocol exceeds 64KiB")

    def walk(item, depth=0):
        if depth > 12:
            raise ValueError("protocol nesting exceeds 12 levels")
        if isinstance(item, dict):
            if any(not isinstance(key, str) for key in item):
                raise ValueError("protocol keys must be strings")
            for child in item.values():
                walk(child, depth + 1)
        elif isinstance(item, list):
            for child in item:
                walk(child, depth + 1)
    walk(value)
    return json.loads(encoded)


class StudyCreate(StrictInput):
    title: str = Field(min_length=1, max_length=200)
    purpose: Literal["daily_log", "report", "review", "configuration"]
    source_kind: SourceKind
    work_task_id: UUID | None = None
    period_start: date | None = None
    period_end: date | None = None
    participant_ids: list[UUID] = Field(default_factory=list, max_length=100)
    git_version: str | None = Field(default=None, max_length=100)
    migration_version: str | None = Field(default=None, max_length=100)
    model_version: str | None = Field(default=None, max_length=150)
    prompt_version: str | None = Field(default=None, max_length=100)
    quality_criteria: list[str] = Field(min_length=1, max_length=50)
    protocol: dict[str, Any]

    _valid_protocol = field_validator("protocol")(validate_protocol)

    @field_validator("quality_criteria")
    @classmethod
    def criteria(cls, value):
        value = [item.strip() for item in value]
        if any(not item or len(item) > 500 for item in value) or len(set(value)) != len(value):
            raise ValueError("quality criteria must be distinct nonempty strings of at most 500 characters")
        return value

    @model_validator(mode="after")
    def period(self):
        if self.period_start and self.period_end and self.period_end < self.period_start:
            raise ValueError("study period end precedes start")
        if len(set(self.participant_ids)) != len(self.participant_ids):
            raise ValueError("participants cannot repeat")
        return self


class StudyUpdate(StrictInput):
    """Only draft studies may be edited; source_kind/project/creator are not request fields."""
    expected_version: int = Field(ge=1, strict=True)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    work_task_id: UUID | None = None
    period_start: date | None = None
    period_end: date | None = None
    participant_ids: list[UUID] | None = Field(default=None, max_length=100)
    git_version: str | None = Field(default=None, max_length=100)
    migration_version: str | None = Field(default=None, max_length=100)
    model_version: str | None = Field(default=None, max_length=150)
    prompt_version: str | None = Field(default=None, max_length=100)
    quality_criteria: list[str] | None = Field(default=None, min_length=1, max_length=50)
    protocol: dict[str, Any] | None = None


class StudyVersion(StrictInput):
    expected_version: int = Field(ge=1, strict=True)


class TimeBasis(StrictInput):
    kind: Literal["stopwatch", "activity_log", "timesheet"]
    reference: str = Field(min_length=1, max_length=500)
    note: str | None = Field(default=None, max_length=1000)


class MeasurementInput(StrictInput):
    expected_version: int = Field(ge=1, strict=True, description="study CAS version, not measurement revision")
    pair_id: str = Field(min_length=1, max_length=80)
    input_sha256: Sha256
    method: Literal["manual", "system"]
    attempt_status: Literal["completed", "refused", "failed", "not_run"]
    active_minutes: Minutes | None = None
    wait_minutes: Minutes | None = None
    review_minutes: Minutes | None = None
    rework_minutes: Minutes | None = None
    time_basis: dict[str, TimeBasis] = Field(default_factory=dict)
    wall_started_at: AwareDatetime | None = None
    wall_ended_at: AwareDatetime | None = None
    actual_cost: Minutes | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    bill_reference: str | None = Field(default=None, min_length=1, max_length=500)
    fallback_for_id: UUID | None = None
    output_sha256: Sha256 | None = None
    note: str | None = Field(default=None, max_length=3000)

    @model_validator(mode="after")
    def measurement_basis(self):
        if set(self.time_basis) - set(TIME_FIELDS):
            raise ValueError("time basis contains an unknown component")
        for field in TIME_FIELDS:
            if getattr(self, field) is not None and field not in self.time_basis:
                raise ValueError(f"{field} including measured zero needs explicit measurement basis")
        if bool(self.wall_started_at) != bool(self.wall_ended_at):
            raise ValueError("wall timestamps must be supplied together")
        if self.wall_started_at and self.wall_ended_at < self.wall_started_at:
            raise ValueError("wall end precedes start")
        if self.fallback_for_id and self.method != "manual":
            raise ValueError("a manual fallback must use method manual")
        return self


class MeasurementRevision(MeasurementInput):
    expected_measurement_sha256: Sha256


class MeasurementReview(StrictInput):
    expected_version: int = Field(ge=1, strict=True)
    expected_measurement_sha256: Sha256
    quality_result: Literal["accepted", "needs_revision", "rejected", "insufficient"]
    criteria_results: dict[str, StrictBool | None] = Field(default_factory=dict)
    evidence_reference: str | None = Field(default=None, min_length=1, max_length=500)
    note: str | None = Field(default=None, max_length=3000)
