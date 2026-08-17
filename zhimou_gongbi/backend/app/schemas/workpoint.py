"""分部分项树 Schema（Pydantic v2）"""
from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, Field

from app.models.workpoint import WorkpointStatus, NodeType


class WorkpointBase(BaseModel):
    """分部分项基础（含树结构 + 进度产值字段）"""
    project_id: Optional[str] = None
    name: str
    location: Optional[str] = None
    manager: Optional[str] = None
    status: WorkpointStatus = WorkpointStatus.active
    description: Optional[str] = None
    # 树结构
    parent_id: Optional[str] = None
    node_type: NodeType = NodeType.unit
    code: Optional[str] = None
    # 进度产值（WP0-05）
    start_date: Optional[date] = None
    planned_end_date: Optional[date] = None
    progress_percent: Optional[int] = Field(None, ge=0, le=100)
    quantity_value: Optional[float] = None
    quantity_unit: Optional[str] = None
    unit_price: Optional[float] = None  # BOQ 认价：元/单位，产值=工程量×单价
    output_value: Optional[float] = None


class WorkpointCreate(WorkpointBase):
    """创建分部分项节点"""
    pass


class WorkpointUpdate(BaseModel):
    """更新分部分项节点（全字段可选；改父走防环校验）"""
    project_id: Optional[str] = None
    name: Optional[str] = None
    location: Optional[str] = None
    manager: Optional[str] = None
    status: Optional[WorkpointStatus] = None
    description: Optional[str] = None
    # 树结构
    parent_id: Optional[str] = None
    node_type: Optional[NodeType] = None
    code: Optional[str] = None
    # 进度产值
    start_date: Optional[date] = None
    planned_end_date: Optional[date] = None
    progress_percent: Optional[int] = Field(None, ge=0, le=100)
    quantity_value: Optional[float] = None
    quantity_unit: Optional[str] = None
    unit_price: Optional[float] = None
    output_value: Optional[float] = None


class WorkpointResponse(WorkpointBase):
    """分部分项响应"""
    id: str
    hierarchy_level: int = 0
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class WorkpointTreeNode(WorkpointResponse):
    """分部分项树节点（嵌套 children）"""
    children: List["WorkpointTreeNode"] = []


# 前向引用
WorkpointTreeNode.model_rebuild()


class OutputValueItem(BaseModel):
    """产值明细项（裁剪自分部分项节点）"""
    id: str
    name: str
    node_type: str
    hierarchy_level: int
    progress_percent: Optional[int] = None
    output_value: Optional[float] = None


class OutputValueSummary(BaseModel):
    """项目产值汇总（合计 + 分部分项明细；最小可用，非 BOQ 四表）"""
    total_output_value: float
    workpoint_count: int
    items: List[OutputValueItem]
