"""系统配置路由 — AI 模型/API 配置（仅系统管理员可访问）

- GET  /system/ai-config  → 返回脱敏配置 + 当前运行时状态
- PUT  /system/ai-config  → 保存配置并热更新（无需重启）
"""
import logging
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.models.user import User
from app.core.exceptions import ValidationException
from app.core.permission_codes import Permissions
from app.core.permissions import require_permission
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


@router.get("/ai-config")
async def get_ai_config(
    user: User = Depends(require_permission(Permissions.SYSTEM_CONFIG_MANAGE)),
):
    """获取当前 AI 配置（脱敏）+ 运行时状态"""
    masked = await system_config_service.get_ai_config_masked()
    status = AIServiceFactory.get_status()
    return ApiResponse.success(data={**masked, "status": status})


@router.put("/ai-config")
async def update_ai_config(
    payload: AIConfigUpdate,
    user: User = Depends(require_permission(Permissions.SYSTEM_CONFIG_MANAGE)),
):
    """保存 AI 配置并热更新运行时（无需重启服务）

    管理员域端点必须挂 require_permission（供权限矩阵测试静态扫描）。
    此前用函数内 `if user.role != admin` 手写判断——行为正确，但脱离权限体系，
    矩阵测试扫不到，属于约定漂移。
    """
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
