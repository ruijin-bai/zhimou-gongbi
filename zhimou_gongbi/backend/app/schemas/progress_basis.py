from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

OptionalTarget = Annotated[Decimal, Field(gt=0, max_digits=24, decimal_places=9)] | None


class PlanPointInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    point_date: date
    cumulative_planned_quantity: Decimal = Field(ge=0, max_digits=24, decimal_places=9)
    source_ref: str = Field(min_length=1, max_length=2000)


class ProgressTaskInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    work_task_id: UUID
    unit: str = Field(min_length=1, max_length=30)
    target_quantity: OptionalTarget = None
    weight: Decimal = Field(gt=0, max_digits=24, decimal_places=9)
    source_ref: str = Field(min_length=1, max_length=2000)
    plan_points: list[PlanPointInput] = Field(default_factory=list, max_length=1000)


class ProgressBasisInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: str = Field(min_length=1, max_length=100)
    scope_key: str = Field(min_length=1, max_length=100)
    scope_name: str = Field(min_length=1, max_length=200)
    scope_kind: Literal['project', 'lot', 'wbs', 'task_range'] = 'task_range'
    effective_from: date
    data_date: date
    baseline_ref: str = Field(min_length=1, max_length=300)
    plan_import_id: UUID | None = None
    weight_method: Literal['budget_hours', 'manual_work_points']
    source_ref: str = Field(min_length=1, max_length=2000)
    supersedes_id: UUID | None = None
    tasks: list[ProgressTaskInput] = Field(min_length=1, max_length=1000)
