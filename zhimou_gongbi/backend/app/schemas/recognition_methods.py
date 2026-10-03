"""Frozen, explicit inputs for the three recognition methods; no database lookup."""
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.evidence_review import EvidenceCitation, SemanticFinding
from tools.eval_findings import FindingCode


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ImageMetadata(StrictInput):
    workpoint_name: str | None = Field(default=None, max_length=200)
    part_name: str | None = Field(default=None, max_length=200)
    capture_method: str | None = Field(default=None, max_length=80)


class MethodImage(StrictInput):
    image_id: str = Field(min_length=1, max_length=80)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    project_id: str = Field(min_length=1, max_length=80)
    work_task_id: str = Field(min_length=1, max_length=80)
    capture_time: datetime
    recorded_at: datetime
    metadata: ImageMetadata = Field(default_factory=ImageMetadata)


class MethodSource(StrictInput):
    source_kind: Literal["daily_log", "work_task", "manual_measurement", "actual_entry",
                         "task_plan_mapping", "p6_task", "p6_import"]
    source_id: str = Field(min_length=1, max_length=80)
    source_version: str | int
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    project_id: str = Field(min_length=1, max_length=80)
    work_task_id: str = Field(min_length=1, max_length=80)
    event_date: date
    known_at: datetime
    authority: Literal["saved_claim", "configured_target", "manual_measurement",
                       "approved_actual", "confirmed_mapping", "plan_reference"]
    data: dict[str, Any]


class MethodContext(StrictInput):
    image_ids: list[str] = Field(min_length=1, max_length=16)
    project_id: str = Field(min_length=1, max_length=80)
    work_task_id: str = Field(min_length=1, max_length=80)
    as_of: date
    fact_cutoff: datetime
    current_evidence: list[MethodSource] = Field(default_factory=list, max_length=40)
    approved_history: list[MethodSource] = Field(default_factory=list, max_length=100)
    p6_reference: list[MethodSource] = Field(default_factory=list, max_length=40)


class RecognitionFields(StrictInput):
    construction_part: str | None = Field(max_length=1600)
    process: str | None = Field(max_length=1600)
    personnel: str | None = Field(max_length=1600)
    machinery: str | None = Field(max_length=1600)
    materials: str | None = Field(max_length=1600)
    completion_status: str | None = Field(max_length=1600)
    issues: str | None = Field(max_length=1600)


class MethodFinding(SemanticFinding):
    # Legacy provider responses remain readable but cannot earn finding scores.
    finding_code: FindingCode | None = None


class MethodTextResponse(StrictInput):
    fields: RecognitionFields
    field_citations: dict[str, list[EvidenceCitation]]
    findings: list[MethodFinding] = Field(max_length=8)


class JointSelector(StrictInput):
    source_kind: str = Field(min_length=1, max_length=40)
    source_id: str = Field(min_length=1, max_length=80)
    field_path: str = Field(min_length=1, max_length=160)


class JointObservation(StrictInput):
    image_id: str = Field(min_length=1, max_length=80)
    fields: RecognitionFields
    rationale: str | None = Field(max_length=1600)


class JointMethodFinding(StrictInput):
    finding_code: FindingCode | None = None
    title: str = Field(min_length=1, max_length=100)
    detail: str = Field(min_length=1, max_length=1200)
    severity: Literal['info', 'warning']
    citations: list[JointSelector] = Field(min_length=1, max_length=8)


class JointMethodResponse(StrictInput):
    observations: list[JointObservation] = Field(min_length=1, max_length=16)
    fields: RecognitionFields
    field_sources: dict[str, list[JointSelector]]
    findings: list[JointMethodFinding] = Field(max_length=8)
