"""识别结果 Schema"""
from datetime import datetime
from typing import Any, List, Optional
from pydantic import BaseModel, Field

from app.models.recognition import RecognitionSource, RecognitionReviewStatus


class RecognitionElements(BaseModel):
    """6类施工要素"""
    construction_part: Optional[str] = None
    process: Optional[str] = None
    personnel: Optional[str] = None
    machinery: Optional[str] = None
    materials: Optional[str] = None
    completion_status: Optional[str] = None
    issues: Optional[str] = None


class RecognizeRequest(BaseModel):
    """识别请求（单张）"""
    image_id: str


class RecognizeBatchRequest(BaseModel):
    """批量识别请求（上限 50 张，防资源耗尽）"""
    image_ids: List[str] = Field(default_factory=list, max_length=50)


class RecognitionResultUpdate(BaseModel):
    """更新识别结果（人工校核编辑；保存后重新进入待确认状态）"""
    construction_part: Optional[str] = None
    process: Optional[str] = None
    personnel: Optional[str] = None
    machinery: Optional[str] = None
    materials: Optional[str] = None
    completion_status: Optional[str] = None
    issues: Optional[str] = None


class RecognitionReviewRequest(BaseModel):
    """人工确认识别结果；说明可选。"""
    note: Optional[str] = Field(default=None, max_length=2000)


class RecognitionRejectRequest(BaseModel):
    """人工驳回识别结果；必须说明原因。"""
    note: str = Field(min_length=1, max_length=2000)


class RecognitionJobFeedbackUpdate(BaseModel):
    """人工对一次识别任务的评价与修正建议；字段保持开放以支持后续评测体系。"""
    feedback: dict[str, Any]


class RecognitionResultResponse(BaseModel):
    """识别结果响应"""
    id: str
    image_id: str
    construction_part: Optional[str] = None
    process: Optional[str] = None
    personnel: Optional[str] = None
    machinery: Optional[str] = None
    materials: Optional[str] = None
    completion_status: Optional[str] = None
    issues: Optional[str] = None
    confidence: float
    source: RecognitionSource
    ai_provider: Optional[str] = None
    original_elements: Optional[Any] = None
    is_demo: bool = False
    needs_review: bool = False
    review_status: RecognitionReviewStatus = RecognitionReviewStatus.pending_review
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    review_note: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class AIStatusResponse(BaseModel):
    """AI服务状态"""
    provider: str
    mode: str  # "real" 或 "fallback"
    available: bool
    api_key_configured: bool
