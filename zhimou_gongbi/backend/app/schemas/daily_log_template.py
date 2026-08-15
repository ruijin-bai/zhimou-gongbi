"""日报模板 Schema"""
from typing import Any, List, Optional

from pydantic import BaseModel


class TemplateSection(BaseModel):
    """栏目配置项"""
    key: str
    label: str
    enabled: bool = True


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
    created_at: Any = None
    updated_at: Any = None

    class Config:
        from_attributes = True
