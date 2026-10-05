"""日报 Schema"""
from datetime import date as date_type, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, ConfigDict

from app.models.daily_log import DailyLogStatus


class DailyLogBase(BaseModel):
    """日报基础"""
    date: date_type
    workpoint_id: str
    work_task_id: Optional[str] = None
    weather: Optional[str] = None
    crew: Optional[str] = None
    construction_part: Optional[str] = None
    process: Optional[str] = None
    personnel: Optional[str] = None
    machinery: Optional[str] = None
    materials: Optional[str] = None
    completion: Optional[str] = None
    issues: Optional[str] = None
    next_day_plan: Optional[str] = None
    # 结构化数据字段（产值汇集与周月报汇总用）
    personnel_count: Optional[int] = None
    machinery_count: Optional[int] = None
    quantity_done: Optional[Decimal] = None
    quantity_unit: Optional[str] = None
    completion_percent: Optional[int] = None
    daily_output_value: Optional[Decimal] = None
    field_values: Dict[str, Any] = Field(default_factory=dict)


class DailyLogCreate(DailyLogBase):
    """创建日报"""
    image_ids: Optional[List[str]] = None


class DailyLogUpdate(BaseModel):
    """更新日报"""
    date: Optional[date_type] = None
    workpoint_id: Optional[str] = None
    work_task_id: Optional[str] = None
    weather: Optional[str] = None
    crew: Optional[str] = None
    construction_part: Optional[str] = None
    process: Optional[str] = None
    personnel: Optional[str] = None
    machinery: Optional[str] = None
    materials: Optional[str] = None
    completion: Optional[str] = None
    issues: Optional[str] = None
    next_day_plan: Optional[str] = None
    personnel_count: Optional[int] = None
    machinery_count: Optional[int] = None
    quantity_done: Optional[Decimal] = None
    quantity_unit: Optional[str] = None
    completion_percent: Optional[int] = None
    daily_output_value: Optional[Decimal] = None
    field_values: Optional[Dict[str, Any]] = None


class DailyLogResponse(DailyLogBase):
    """日报响应"""
    id: str
    project_id: Optional[str] = None
    status: DailyLogStatus
    created_by: str
    version: int
    created_at: datetime
    updated_at: datetime
    submitted_at: Optional[datetime] = None
    image_count: int = 0
    template_id: Optional[str] = None
    template_version: Optional[int] = None
    template_snapshot: Optional[dict] = None
    ai_observation_refs: List[dict] = Field(default_factory=list)
    confirmed_facts: Optional[dict] = None
    capture_item_id: Optional[str] = None
    record_kind: Optional[str] = None
    capture_policy_version: Optional[str] = None
    field_origin_snapshot: Optional[dict] = None
    field_values: Dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(from_attributes=True)


class DailyLogDetailResponse(DailyLogResponse):
    """日报详情（含绑定影像）"""
    images: List[dict] = []


class ApproveRequest(BaseModel):
    """审核通过请求。

    expected_version：复核台所展示的日报版本。带上它以后，审批不再只是"批 id"，
    而是"批我看到的那个版本"——期间被合法修订过就报冲突，避免用旧内容完成审批。
    可选，保持既有调用方（批量复核、脚本）兼容。
    """
    expected_version: Optional[int] = Field(default=None, ge=1)


class ReturnRequest(BaseModel):
    """退回请求"""
    reason: str
    expected_version: Optional[int] = Field(default=None, ge=1)


class ConvertIssueRequest(BaseModel):
    """把日报里的「现场问题」文本登记为可跟踪的问题台账条目。"""
    category: Optional[str] = Field(default=None, max_length=50)
    risk_level: Optional[str] = Field(default=None, pattern="^(low|medium|high|critical)$")
    responsibility: Optional[str] = Field(default=None, max_length=100)
    deadline: Optional[date_type] = None


class BatchReviewRequest(BaseModel):
    """批量复核请求：项目经理一次处理多篇日报（通过 / 退回）"""
    log_ids: List[str]
    action: str = Field(default="approve", pattern="^(approve|return)$")
    reason: Optional[str] = None
    expected_versions: Dict[str, int] = Field(default_factory=dict)


class BindImagesRequest(BaseModel):
    """绑定影像请求"""
    image_ids: List[str]


class FillRecognitionRequest(BaseModel):
    expected_version: int = Field(..., ge=1)


class CorrectApprovalRequest(BaseModel):
    """正式更正请求（撤回已批准记录，必须说明原因）"""

    reason: str = Field(..., min_length=2, max_length=500, description="更正原因（写入审计轨迹）")
