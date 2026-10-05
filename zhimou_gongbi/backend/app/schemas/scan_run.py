from datetime import date
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class ScanPolicyUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_version: int = Field(ge=0)
    enabled: bool
    import_id: UUID | None = None
    plan_valid_until: date | None = None
    owner_id: UUID | None = None
