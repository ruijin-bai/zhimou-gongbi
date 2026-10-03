"""识别结果 Schema"""
from datetime import datetime
from typing import Any, List, Optional
from pydantic import BaseModel, Field, ConfigDict

from app.models.recognition import RecognitionSource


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
    """更新识别结果（人工校核）"""
    construction_part: Optional[str] = None
    process: Optional[str] = None
    personnel: Optional[str] = None
    machinery: Optional[str] = None
    materials: Optional[str] = None
    completion_status: Optional[str] = None
    issues: Optional[str] = None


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
    confidence: Optional[float] = None
    # 模型给出的判断依据；为空表示模型未提供（前端如实显示「未给出依据」，不编造）
    rationale: Optional[str] = None
    source: RecognitionSource
    ai_provider: Optional[str] = None
    original_elements: Optional[Any] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AIStatusResponse(BaseModel):
    """AI服务状态"""
    provider: str
    mode: str  # "real" 或 "fallback"
    available: bool
    api_key_configured: bool
