"""认证路由 — /auth/login /auth/refresh /auth/me"""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.models.user import User
from app.schemas.common import ApiResponse
from app.schemas.auth import LoginRequest
from app.services.auth_service import AuthService

router = APIRouter()


@router.post("/login")
async def login(request: LoginRequest, db: AsyncSession = Depends(get_db)):
    """用户登录"""
    result = await AuthService.login(request.username, request.password, db)
    return ApiResponse.success(data=result, message="登录成功")


@router.post("/refresh")
async def refresh_token(user: User = Depends(get_current_user)):
    """刷新 Token"""
    result = await AuthService.refresh_token(user)
    return ApiResponse.success(data=result, message="Token已刷新")


@router.get("/me")
async def get_me(user: User = Depends(get_current_user)):
    """获取当前用户信息"""
    result = await AuthService.get_current_user_info(user)
    return ApiResponse.success(data=result)
