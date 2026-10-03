"""Explicit assumptions and reviewer inputs; no client-calculated result fields."""
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field,
                      field_validator, model_validator)

QuantityBasis = Literal["frozen_task", "manual_assumption"]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


def _finite_decimal(value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValueError("numeric input must be a finite JSON number or decimal string")
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("numeric input must be a finite decimal") from exc
    if not number.is_finite():
        raise ValueError("numeric input must be finite")
    # Bound serialized inputs without rounding engineering quantities or money.
    if len(number.as_tuple().digits) > 1000 or abs(number.as_tuple().exponent) > 1000:
        raise ValueError("numeric input exceeds the supported decimal range")
    return number


FiniteDecimal = Annotated[Decimal | None, BeforeValidator(_finite_decimal)]
ReviewNumber = Annotated[Annotated[Decimal, Field(ge=0, max_digits=24, decimal_places=6)] | None,
                         BeforeValidator(_finite_decimal)]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, populate_by_name=True)


class MeasureAssumption(StrictInput):
    id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    productivity: FiniteDecimal = None
    preparation_shifts: FiniteDecimal = Field(default=None, alias="preparationShifts")
    mobilization_cost: FiniteDecimal = Field(default=None, alias="mobilizationCost")
    incremental_cost_per_shift: FiniteDecimal = Field(default=None, alias="incrementalCostPerShift")
    basis: str = Field(default="", max_length=2000)


class ComparisonInput(StrictInput):
    remaining_quantity: FiniteDecimal = Field(default=None, alias="remainingQuantity")
    unit: str | None = Field(default=None, max_length=100)
    available_shifts: FiniteDecimal = Field(default=None, alias="availableShifts")
    currency: str | None = Field(default=None, max_length=20)
    measures: list[MeasureAssumption] = Field(min_length=2, max_length=5)

    @field_validator("unit", "currency")
    @classmethod
    def empty_label(cls, value):
        return value or None

    @model_validator(mode="after")
    def distinct_options(self):
        ids = [measure.id for measure in self.measures]
        if len(ids) != len(set(ids)):
            raise ValueError("comparison option IDs must be distinct")
        return self


class DecisionIssueInput(StrictInput):
    title: str = Field(min_length=1, max_length=200)
    risk_level: Literal["low", "medium", "high", "critical"] = "medium"
    owner_id: UUID
    responsibility: str = Field(min_length=1, max_length=100)
    deadline: date | None = None
    discovery_image_id: UUID | None = None
    control_measures: str | None = Field(default=None, max_length=4000)


class DecisionCreate(StrictInput):
    project_id: UUID
    import_id: UUID
    p6_task_id: UUID
    work_task_id: UUID
    as_of: date
    fact_cutoff: AwareDatetime
    expected_context_sha256: Sha256
    request_id: UUID
    comparison: ComparisonInput
    selected_option_id: str = Field(min_length=1, max_length=100)
    quantity_basis: QuantityBasis
    quantity_note: str | None = Field(default=None, max_length=4000)
    selection_reason: str = Field(min_length=1, max_length=4000)
    review_goal: str = Field(min_length=1, max_length=4000)
    issue: DecisionIssueInput
    supersedes_decision_id: UUID | None = None

    @field_validator("fact_cutoff", mode="before")
    @classmethod
    def explicit_datetime(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("fact cutoff must be an explicit timezone-aware datetime")
        if isinstance(value, str) and not re.match(r"^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}", value):
            raise ValueError("fact cutoff must be an explicit ISO datetime with timezone")
        return value

    @model_validator(mode="after")
    def declared_quantity(self):
        if self.quantity_basis == "manual_assumption" and not self.quantity_note:
            raise ValueError("manual remaining quantity needs an explicit assumption basis")
        return self


class DecisionReviewCreate(StrictInput):
    request_id: UUID
    expected_context_sha256: Sha256
    expected_issue_version: int = Field(ge=1, strict=True)
    expected_issue_round: int = Field(ge=1, strict=True)
    action: Literal["approve_review", "return_review"]
    assessment: Literal["observed_improvement", "not_improved", "insufficient_evidence"]
    note: str = Field(min_length=1, max_length=4000)
    review_image_id: UUID | None = None
    start_date: date
    end_date: date
    fact_cutoff: AwareDatetime
    production_shifts: ReviewNumber = None
    preparation_shifts: ReviewNumber = None
    cost_amount: ReviewNumber = None
    cost_scope: Literal["incremental_same_basis", "total_cost", "unspecified"] = "unspecified"
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    resource_note: str | None = Field(default=None, max_length=4000)
    measurement_basis: str | None = Field(default=None, max_length=4000)

    _explicit_cutoff = field_validator("fact_cutoff", mode="before")(DecisionCreate.explicit_datetime.__func__)

    @field_validator("currency", mode="before")
    @classmethod
    def empty_currency(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def observation(self):
        if self.end_date < self.start_date:
            raise ValueError("observation end precedes start")
        if any(getattr(self, field) is not None for field in ("production_shifts", "preparation_shifts", "cost_amount")) and not self.measurement_basis:
            raise ValueError("manual days or costs, including zero, need a measurement basis")
        return self
