"""附件不接收路径或伪造身份；费用核对绑定原测量和实际字节摘要。"""
from typing import Literal

from pydantic import Field, StrictInt, model_validator

from app.schemas.effect_measurement import Minutes, Sha256, StrictInput


class AttachmentUpload(StrictInput):
    expected_version: int = Field(ge=1, strict=True)
    expected_measurement_sha256: Sha256


class CostAttachmentReview(AttachmentUpload):
    expected_byte_sha256: Sha256
    result: Literal["consistent", "inconsistent", "insufficient"]
    observed_amount: Minutes | None = None
    observed_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    page_numbers: list[StrictInt] = Field(default_factory=list, max_length=100)
    verification_basis: str = Field(min_length=1, max_length=2000)
    note: str | None = Field(default=None, max_length=3000)

    @model_validator(mode="after")
    def explicit_basis(self):
        if any(isinstance(page, bool) or page < 1 for page in self.page_numbers) or len(set(self.page_numbers)) != len(self.page_numbers):
            raise ValueError("page numbers must be unique positive integers")
        if self.result == "consistent" and (self.observed_amount is None or self.observed_currency is None or not self.page_numbers):
            raise ValueError("consistent review needs explicit amount/currency/pages and verification basis")
        return self
