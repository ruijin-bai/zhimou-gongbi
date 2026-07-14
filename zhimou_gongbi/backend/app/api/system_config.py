"""系统配置路由 — AI 模型/API 配置（仅系统管理员可访问）

- GET  /system/ai-config  → 返回脱敏配置 + 当前运行时状态
- PUT  /system/ai-config  → 保存配置并热更新（无需重启）
"""
import logging
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.dependencies import get_current_user
from app.models.user import User, UserRole
from app.core.exceptions import ForbiddenException, ValidationException
from app.schemas.common import ApiResponse
from app.services.system_config_service import system_config_service
from app.ai.factory import AIServiceFactory

logger = logging.getLogger(__name__)
router = APIRouter()


class AIConfigUpdate(BaseModel):
    """AI 配置更新体

    - provider: 供应商（glm-4v/qwen-vl/gpt-4o/jiaorong）
    - api_key: API Key，传空串("")表示不修改（保留原值）
    - api_base_url / model: 传空串表示清空
    """

    provider: Optional[str] = None
    api_key: Optional[str] = None
    api_base_url: Optional[str] = None
    model: Optional[str] = None


def _require_admin(user: User) -> None:
    """仅系统管理员可配置"""
    if user.role != UserRole.admin:
        raise ForbiddenException("仅系统管理员可配置 AI 参数")


@router.get("/ai-config")
async def get_ai_config(user: User = Depends(get_current_user)):
    """获取当前 AI 配置（脱敏）+ 运行时状态"""
    _require_admin(user)
    masked = await system_config_service.get_ai_config_masked()
    status = AIServiceFactory.get_status()
    return ApiResponse.success(data={**masked, "status": status})


@router.put("/ai-config")
async def update_ai_config(
    payload: AIConfigUpdate, user: User = Depends(get_current_user)
):
    """保存 AI 配置并热更新运行时（无需重启服务）"""
    _require_admin(user)
    try:
        saved = await system_config_service.save_ai_config(payload.model_dump())
    except ValueError as e:
        raise ValidationException(str(e))

    # 热更新：写入 settings 单例并 reset，下次识别请求即用新配置
    await AIServiceFactory.sync_runtime_config()
    status = AIServiceFactory.get_status()
    return ApiResponse.success(
        data={**saved, "status": status},
        message="AI 配置已保存并热更新",
    )
