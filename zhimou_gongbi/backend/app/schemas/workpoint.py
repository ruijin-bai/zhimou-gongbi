"""工点/施工部位 Schema"""
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field

from app.models.workpoint import WorkpointStatus


class ConstructionPartBase(BaseModel):
    """施工部位基础"""
    name: str
    parent_id: Optional[str] = None
    level: int = 0


class ConstructionPartCreate(ConstructionPartBase):
    """创建施工部位"""
    pass


class ConstructionPartResponse(ConstructionPartBase):
    """施工部位响应"""
    id: str
    workpoint_id: str
    created_at: datetime

    class Config:
        from_attributes = True


class ConstructionPartTreeNode(ConstructionPartResponse):
    """施工部位树节点"""
    children: List["ConstructionPartTreeNode"] = []


class WorkpointBase(BaseModel):
    """工点基础"""
    project_id: Optional[str] = None
    name: str
    location: Optional[str] = None
    manager: Optional[str] = None
    status: WorkpointStatus = WorkpointStatus.active
    description: Optional[str] = None


class WorkpointCreate(WorkpointBase):
    """创建工点"""
    pass


class WorkpointUpdate(BaseModel):
    """更新工点"""
    project_id: Optional[str] = None
    name: Optional[str] = None
    location: Optional[str] = None
    manager: Optional[str] = None
    status: Optional[WorkpointStatus] = None
    description: Optional[str] = None


class WorkpointResponse(WorkpointBase):
    """工点响应"""
    id: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class WorkpointDetailResponse(WorkpointResponse):
    """工点详情（含部位树）"""
    parts: List[ConstructionPartResponse] = []


# 前向引用
ConstructionPartTreeNode.model_rebuild()
