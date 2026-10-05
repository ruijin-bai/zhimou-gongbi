"""价格由管理配置；份额、价格未知可保存缺口，不默补。"""
from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator

Rate = Annotated[Decimal, Field(ge=0, le=1000000000, decimal_places=6)]
Share = Annotated[Decimal, Field(ge=0, le=1, decimal_places=6)]


class PriceComponentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_mapping_id: UUID | None = None
    boq_code: str = Field(min_length=1, max_length=128)
    source_ref: str = Field(min_length=1, max_length=500)
    source_version: str = Field(min_length=1, max_length=64)
    unit: str = Field(min_length=1, max_length=20)
    share: Share | None = None
    rate: Rate | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    conversion_factor: Annotated[Decimal, Field(gt=0, le=1000000000000, decimal_places=12)] | None = None


class PriceVersionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(min_length=1, max_length=100)
    effective_from: date
    effective_to: date | None = None
    supersedes_id: UUID | None = None
    note: str = Field(min_length=1, max_length=1000)
    components: list[PriceComponentInput] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def dates(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("价格期间结束日不得早于起始日")
        if not self.note.strip():
            raise ValueError("价格依据说明不能为空")
        return self
