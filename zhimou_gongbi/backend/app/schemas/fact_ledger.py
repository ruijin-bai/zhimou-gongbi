"""施工任务与计划关联输入。未知量/价格保留空，不从P6资源单位猜测。"""
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class WorkTaskCreate(BaseModel):
    project_id: UUID
    workpoint_id: UUID
    process_code: str = Field(min_length=1, max_length=64)
    process_name: Optional[str] = Field(default=None, max_length=200)
    unit: Optional[str] = Field(default=None, max_length=20)
    target_quantity: Optional[Decimal] = Field(default=None, ge=0, le=1000000000)
    unit_price: Optional[Decimal] = Field(default=None, ge=0, le=1000000000)
    currency: Optional[str] = Field(default=None, pattern=r"^[A-Z]{3}$")
    price_basis: Optional[str] = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def paired_basis(self):
        if self.target_quantity is not None and not (self.unit or "").strip():
            raise ValueError("有目标量时必须配置计量单位")
        if (self.unit_price is None) != (self.currency is None):
            raise ValueError("单价与币种必须成对")
        if self.unit_price is not None and (not (self.unit or "").strip() or not (self.price_basis or "").strip()):
            raise ValueError("计价必须有单位和价格依据")
        return self


class PlanMappingCreate(BaseModel):
    work_task_id: UUID
    p6_task_id: UUID
    allocation_ratio: Decimal = Field(gt=0, le=1, decimal_places=6)
    note: Optional[str] = Field(default=None, max_length=500)


class WorkTaskUpdate(BaseModel):
    process_name: Optional[str] = Field(default=None, max_length=200)
    unit: Optional[str] = Field(default=None, max_length=20)
    target_quantity: Optional[Decimal] = Field(default=None, ge=0, le=1000000000)
    unit_price: Optional[Decimal] = Field(default=None, ge=0, le=1000000000)
    currency: Optional[str] = Field(default=None, pattern=r"^[A-Z]{3}$")
    price_basis: Optional[str] = Field(default=None, max_length=500)
    status: Optional[str] = Field(default=None, pattern=r"^(open|closed)$")
    reason: str = Field(min_length=1, max_length=500)
