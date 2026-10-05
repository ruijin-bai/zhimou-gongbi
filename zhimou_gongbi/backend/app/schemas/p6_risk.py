"""固定P6版本的只读风险解释，不承诺网络重排程结果。"""
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class RiskReason(BaseModel):
    code: str
    label: str
    detail: str


class RiskActual(BaseModel):
    target_quantity: Optional[float] = None
    net_quantity: Optional[float] = None
    unit: Optional[str] = None
    actual_percent: Optional[float] = None
    evidence_status: Literal["known", "missing", "incomparable", "excluded"]


class RiskAuthority(BaseModel):
    criticality_basis: Literal["p6_export"] = "p6_export"
    is_critical: Optional[bool] = None
    total_float_hours: Optional[float] = None
    free_float_hours: Optional[float] = None
    calendar_status: Literal["raw_only", "missing"]
    plan_curve_status: Literal["unavailable"] = "unavailable"
    planned_percent_reference: Optional[float] = None
    percent_gap: None = None
    impact_days: None = None
    forecast_finish: None = None
    plan_known_at_cutoff: bool
    source_verification: Literal["captured", "legacy_unknown"]


class RiskPathStep(BaseModel):
    relation_id: str
    predecessor_id: str
    successor_id: str
    relation_type: Literal["FS", "SS", "FF", "SF"]
    lag_hours: Optional[float] = None
    statement: str


class RiskSuccessor(BaseModel):
    p6_task_id: str
    task_code: Optional[str] = None
    task_name: Optional[str] = None
    is_milestone: Optional[bool] = None
    milestone_type: Optional[Literal["start", "finish"]] = None
    path: list[RiskPathStep]
    implication: str


class RiskNetwork(BaseModel):
    has_cycle: bool
    truncated: bool
    unresolved_relation_count: int


class RiskEvidenceRefs(BaseModel):
    source_sha256: Optional[str] = None
    data_date: Optional[date] = None
    source_row_number: Optional[int] = None
    entry_ids: list[str] = Field(default_factory=list)
    mapping_ids: list[str] = Field(default_factory=list)
    work_task_ids: list[str] = Field(default_factory=list)
    relation_ids: list[str] = Field(default_factory=list)


class RiskManagerAction(BaseModel):
    code: str
    label: str
    detail: str
    target_p6_task_ids: list[str] = Field(default_factory=list)


class P6NodeProgress(BaseModel):
    version: Literal['p6-node-progress-v1']
    is_milestone: Optional[bool]
    event: Literal['start','finish']
    state: Literal['unknown','completed','overdue_incomplete','not_due','complete_date_unknown']
    due_source: Optional[Literal['baseline','target','planned']]
    due_date: Optional[date]
    actual_date: Optional[date]
    calendar_day_difference: Optional[int]
    elapsed_calendar_days: Optional[int]
    completion_basis: Optional[Literal['p6_export_actual_event','approved_quantity_at_cutoffs']]
    data_gaps: list[str]


class P6RiskAssessment(BaseModel):
    project_id: str
    import_id: str
    p6_task_id: str
    task_code: Optional[str] = None
    task_name: Optional[str] = None
    as_of: date
    fact_cutoff: datetime
    rule_version: Literal["p6-risk-v1"] = "p6-risk-v1"
    headline: str
    severity: Literal["critical", "warning", "info"]
    reasons: list[RiskReason]
    actual: RiskActual
    authority: RiskAuthority
    node_progress: Optional[P6NodeProgress] = None
    successors: list[RiskSuccessor]
    network: RiskNetwork
    evidence_refs: RiskEvidenceRefs
    missing_inputs: list[str]
    manager_actions: list[RiskManagerAction]
