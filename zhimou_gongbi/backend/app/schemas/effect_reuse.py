"""Project-independent configuration templates: finite choices, no free JSON."""
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.effect_measurement import Sha256, SourceKind, StrictInput

CONFIGURATION_STAGES = (
    "dictionary", "units", "p6_source", "roles", "ai", "report_template", "backup", "restore", "trial",
)
QualityCode = Literal["target_scope", "traceable_basis", "step_requirements", "unknown_preserved"]
UnitCode = Literal["m", "m2", "m3", "kg", "t", "pcs", "h", "day", "%"]


class PortableConfiguration(StrictInput):
    """Planned choices, never project bindings or assertions that work is done."""
    dictionary: Literal["civil_basics", "empty"] = "civil_basics"
    units: list[UnitCode] = Field(default_factory=lambda: ["m", "m2", "m3", "t", "pcs"], min_length=1, max_length=9)
    p6_source: Literal["unselected", "xer", "xml", "xlsx"] = "unselected"
    roles: Literal["standard_project_roles"] = "standard_project_roles"
    ai: Literal["disabled", "single_image_review", "joint_image_review", "joint_image_p6_review"] = "disabled"
    report_template: Literal["unselected", "daily", "weekly", "monthly"] = "unselected"
    backup: Literal["unselected", "manual_private_backup"] = "unselected"
    restore: Literal["unselected", "isolated_validation"] = "unselected"
    trial: Literal["unselected", "manual_walkthrough", "paired_observation"] = "unselected"

    @field_validator("units")
    @classmethod
    def distinct_units(cls, values):
        if len(values) != len(set(values)):
            raise ValueError("unit choices cannot repeat")
        return values


class PortableTemplate(StrictInput):
    schema_version: Literal[1]
    time_basis: Literal["stopwatch", "activity_log", "timesheet"] = "stopwatch"
    comparison_control: Literal["observational", "parallel_roles"] = "observational"
    quality_codes: list[QualityCode] = Field(
        default_factory=lambda: ["target_scope", "traceable_basis", "step_requirements", "unknown_preserved"],
        min_length=1, max_length=4,
    )
    configuration: PortableConfiguration = Field(default_factory=PortableConfiguration)

    @field_validator("schema_version", mode="before")
    @classmethod
    def exact_schema_version(cls, value):
        if type(value) is not int or value != 1:
            raise ValueError("portable template schema_version must be integer 1")
        return value

    @field_validator("quality_codes")
    @classmethod
    def distinct_quality_codes(cls, values):
        if len(values) != len(set(values)):
            raise ValueError("quality check codes cannot repeat")
        return values


class ReuseStudyInput(StrictInput):
    expected_source_version: int = Field(ge=1, strict=True)
    expected_source_protocol_sha256: Sha256
    expected_template_sha256: Sha256
    title: str = Field(min_length=1, max_length=200)
    # Study source cannot be relabelled later, so copying must require an explicit selection.
    source_kind: SourceKind
