from datetime import date,datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel,ConfigDict,Field

class CaptureAIRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    project_id:UUID
    request_id:str=Field(min_length=1,max_length=100)
    raw_text:str=Field(min_length=1,max_length=12000)
    occurrence_date:date
    workpoint_id:UUID|None=None

class TextSpan(BaseModel):
    model_config=ConfigDict(extra='forbid')
    start:int=Field(ge=0)
    end:int=Field(gt=0)
    text:str=Field(min_length=1,max_length=2000)

class AITaskCandidate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    task_id:UUID
    reason_codes:list[Literal['assigned','location_match','process_match','text_match','unit_match']]=Field(default_factory=list,max_length=5)

class AICaptureItem(BaseModel):
    model_config=ConfigDict(extra='forbid')
    kind:Literal['quantity_report','activity_note','safety_clue','quality_clue']
    description:str=Field(min_length=1,max_length=2000)
    location_text:str|None=Field(default=None,max_length=500)
    process:str|None=Field(default=None,max_length=500)
    quantity:str|None=Field(default=None,max_length=40)
    unit:str|None=Field(default=None,max_length=30)
    quantity_span:TextSpan|None=None
    text_span:TextSpan
    task_candidates:list[AITaskCandidate]=Field(default_factory=list,max_length=3)
    clarifications:list[str]=Field(default_factory=list,max_length=10)

class AICaptureOutput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    schema_version:Literal['capture-ai-v1']
    items:list[AICaptureItem]=Field(max_length=10)

class AIBudgetUpdate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_version:int=Field(ge=0)
    enabled:bool
    daily_calls:int=Field(ge=0,le=10000)
    daily_reserved_tokens:int=Field(ge=0,le=10000000)

class ReportAIRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    project_id:UUID
    request_id:str=Field(min_length=1,max_length=100)
    report_kind:Literal['weekly','monthly']
    report_id:UUID
    expected_version:int=Field(ge=1)

class ReportAIAttach(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_version:int=Field(ge=1)

class ManagementAIRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    project_id:UUID
    request_id:str=Field(min_length=1,max_length=100)
    as_of:date
    fact_cutoff:datetime|None=None
    issue_id:UUID|None=None
    p6_import_id:UUID|None=None
    p6_task_id:UUID|None=None
