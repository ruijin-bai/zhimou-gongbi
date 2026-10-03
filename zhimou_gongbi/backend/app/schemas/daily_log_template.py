"""日报模板 Schema"""
from typing import Any, List, Optional

from pydantic import BaseModel, Field, field_validator, ConfigDict


class TemplateSection(BaseModel):
    """可采集、可汇总的日报字段定义。"""
    key: str
    label: str
    enabled: bool = True
    field_type: str = "textarea"
    required: bool = False
    unit: Optional[str] = None
    options: List[str] = Field(default_factory=list)
    aggregation: str = "none"
    analysis_enabled: bool = False
    ai_assist: bool = True

    @field_validator("key")
    @classmethod
    def field_key_must_be_safe(cls, value: str) -> str:
        import re
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,99}", value):
            raise ValueError("字段编码仅支持小写字母、数字和下划线，且须以字母开头")
        return value


class DailyLogTemplateCreate(BaseModel):
    name: str
    project_id: Optional[str] = None
    sections: List[TemplateSection]
    is_active: bool = True


class DailyLogTemplateUpdate(BaseModel):
    name: Optional[str] = None
    project_id: Optional[str] = None
    sections: Optional[List[TemplateSection]] = None
    is_active: Optional[bool] = None


class DailyLogTemplateResponse(BaseModel):
    id: str
    name: str
    project_id: Optional[str] = None
    sections: List[Any] = []
    is_active: bool
    version: int = 1
    created_at: Any = None
    updated_at: Any = None

    model_config = ConfigDict(from_attributes=True)
