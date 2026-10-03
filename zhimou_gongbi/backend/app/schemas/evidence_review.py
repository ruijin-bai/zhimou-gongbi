"""证据核查的输入与模型引用信任边界。"""
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


class EvidenceReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    use_ai: bool = True
    review_mode: Literal["records", "joint_images"] = "records"


class EvidenceCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_kind: str = Field(min_length=1, max_length=40)
    source_id: str = Field(min_length=1, max_length=80)
    source_version: int | str | None
    content_sha256: str = Field(min_length=64, max_length=64)
    field_path: str = Field(min_length=1, max_length=160)
    value: Any


class EvidenceSuggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: Literal["next_day_plan"] = "next_day_plan"
    text: str = Field(min_length=1, max_length=600)


class SemanticFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=100)
    detail: str = Field(min_length=1, max_length=1200)
    severity: Literal["info", "warning"] = "warning"
    citations: list[EvidenceCitation] = Field(min_length=1, max_length=8)
    suggestion: EvidenceSuggestion | None = None


class SemanticResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    findings: list[SemanticFinding] = Field(max_length=8)


class JointSemanticFinding(SemanticFinding):
    # 旧模型的记录疑点仍可用；影像/混合依据必须额外核验实际发送的原件来源。
    evidence_basis: Literal["records", "images", "mixed"] = "records"


class JointSemanticResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    findings: list[JointSemanticFinding] = Field(max_length=8)
