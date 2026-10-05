from typing import Literal
from uuid import UUID
from pydantic import BaseModel,ConfigDict,Field,field_validator,model_validator

Check=Literal['edge_protection','excavation','access','material_surface','visible_crack','work_area']
class ImageClueRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    project_id:UUID
    image_id:UUID
    request_id:str=Field(min_length=1,max_length=100)
    checks:list[Check]=Field(min_length=1,max_length=6)
    @field_validator('checks')
    @classmethod
    def distinct(cls,value):
        if len(set(value))!=len(value):raise ValueError('检查项不得重复')
        return sorted(value)

class Region(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    x:float=Field(ge=0,le=1)
    y:float=Field(ge=0,le=1)
    width:float=Field(gt=0,le=1)
    height:float=Field(gt=0,le=1)
    @model_validator(mode='after')
    def bounds(self):
        if self.x+self.width>1 or self.y+self.height>1:raise ValueError('区域超出图像')
        return self

class ImageClue(BaseModel):
    model_config=ConfigDict(extra='forbid')
    category:Literal['safety','quality']
    description:str=Field(min_length=1,max_length=1000)
    image_id:UUID
    check:Check
    region:Region|None=None
    evidence_text:str=Field(min_length=1,max_length=1000)
    limitations:str=Field(min_length=1,max_length=1000)
    suggested_check:str=Field(min_length=1,max_length=1000)
    @field_validator('description','evidence_text','limitations','suggested_check')
    @classmethod
    def nonblank(cls,value):
        if not value.strip():raise ValueError('线索文字不得为空')
        return value.strip()

class ImageClueOutput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    clues:list[ImageClue]=Field(max_length=6)

class ImageClueDecisionRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request_id:str=Field(min_length=1,max_length=100)
    decision:Literal['confirm','reject']
    title:str|None=Field(default=None,min_length=1,max_length=200)
    risk_level:Literal['low','medium','high','critical']|None=None
    reason:str|None=Field(default=None,min_length=1,max_length=1000)
    workpoint_id:UUID|None=None
    work_task_id:UUID|None=None
    @model_validator(mode='after')
    def chosen(self):
        if self.decision=='confirm' and (not (self.title or '').strip() or not self.risk_level or self.reason is not None):
            raise ValueError('登记需标题和风险等级')
        if self.decision=='reject' and (not (self.reason or '').strip() or self.title is not None or self.risk_level is not None or self.workpoint_id or self.work_task_id):
            raise ValueError('不登记只需简短原因')
        if self.reason:self.reason=self.reason.strip()
        if self.title:self.title=self.title.strip()
        return self
