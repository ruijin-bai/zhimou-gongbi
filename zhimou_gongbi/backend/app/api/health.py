"""健康检查路由 — /health"""
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db
from app.schemas.common import ApiResponse
from app.ai.factory import AIServiceFactory

router = APIRouter()


@router.get("")
async def health_check(db: AsyncSession = Depends(get_db)):
    """健康检查（数据库 + AI 服务状态）"""
    # 检查数据库连接
    db_status = "ok"
    try:
        await db.execute(text("SELECT 1"))
    except Exception as e:
        db_status = f"error: {str(e)}"

    # 获取 AI 服务状态
    ai_status = AIServiceFactory.get_status()

    return ApiResponse.success(data={
        "status": "healthy" if db_status == "ok" else "unhealthy",
        "database": db_status,
        "ai_service": ai_status,
        "version": "2.0.0",
    })
