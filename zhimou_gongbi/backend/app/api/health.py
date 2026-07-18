"""健康检查路由 — /health（仅返回最少信息，避免泄露配置，F-18）"""
from fastapi import APIRouter

from app.schemas.common import ApiResponse

router = APIRouter()


@router.get("")
async def health_check():
    """健康检查（不暴露数据库/AI/provider 等内部状态）"""
    return ApiResponse.success(data={"status": "ok"})
