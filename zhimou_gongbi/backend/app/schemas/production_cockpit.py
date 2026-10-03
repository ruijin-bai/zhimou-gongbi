"""生产驾驶舱请求模型。"""
from datetime import date
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class WeeklyPlanTaskCreate(BaseModel):
    project_id: str
    workpoint_id: str
    week_start: date
    name: str = Field(min_length=1, max_length=200)
    description: Optional[str] = None
    target_quantity: Decimal = Field(gt=0)
    quantity_unit: str = Field(min_length=1, max_length=20)
    unit_price: Optional[Decimal] = Field(default=None, ge=0)
    target_output_value: Optional[Decimal] = Field(default=None, ge=0)
    owner_name: Optional[str] = Field(default=None, max_length=100)


class WeeklyPlanCopyRequest(BaseModel):
    """复制周计划：下周计划通常≈上周改 20%，不该每周重敲一遍。"""
    project_id: str
    from_week_start: date
    to_week_start: date
    workpoint_id: Optional[str] = None      # 留空=复制全项目
    quantity_factor: Decimal = Field(default=Decimal("1"), gt=0, le=100)  # 整体调量系数
    overwrite: bool = False                 # 目标周已存在同分项计划时是否覆盖


class WeeklyPlanTaskUpdate(BaseModel):
    week_start: Optional[date] = None
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = None
    target_quantity: Optional[Decimal] = Field(default=None, gt=0)
    quantity_unit: Optional[str] = Field(default=None, min_length=1, max_length=20)
    unit_price: Optional[Decimal] = Field(default=None, ge=0)
    target_output_value: Optional[Decimal] = Field(default=None, ge=0)
    owner_name: Optional[str] = Field(default=None, max_length=100)

