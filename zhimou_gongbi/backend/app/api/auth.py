"""认证路由 — /auth/login /auth/refresh /auth/me /auth/logout"""
from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.core.security import get_jti_and_exp, revoke_token
from app.models.user import User
from app.schemas.common import ApiResponse
from app.schemas.auth import DevLoginRequest, LoginRequest
from app.services.auth_service import AuthService
from app.services import dev_quick_login

router = APIRouter()


@router.post("/login")
async def login(
    request: LoginRequest,
    http_request: Request,
    db: AsyncSession = Depends(get_db),
):
    """用户登录"""
    client_ip = http_request.client.host if http_request.client else ""
    result = await AuthService.login(request.username, request.password, db, client_ip)
    return ApiResponse.success(data=result, message="登录成功")


@router.get("/dev-accounts")
async def dev_accounts(db: AsyncSession = Depends(get_db)):
    """开发期角色快捷登录可选账号（DEV_QUICK_LOGIN 关闭时 404）"""
    return ApiResponse.success(data=await dev_quick_login.list_accounts(db))


@router.post("/dev-login")
async def dev_login(request: DevLoginRequest, db: AsyncSession = Depends(get_db)):
    """开发期按角色免密登录：仅仿真演示账号，DEV_QUICK_LOGIN 关闭时 404"""
    return ApiResponse.success(data=await dev_quick_login.login(db, request.username), message="登录成功")


@router.post("/refresh")
async def refresh_token(
    user: User = Depends(get_current_user),
    authorization: str = Header(None),
):
    """刷新 Token（先吊销旧 token，防止旧 token 继续有效至自然过期）"""
    if authorization and authorization.startswith("Bearer "):
        jti, exp = get_jti_and_exp(authorization.split(" ")[1])
        if jti:
            revoke_token(jti, exp)
    result = await AuthService.refresh_token(user)
    return ApiResponse.success(data=result, message="Token已刷新")


@router.post("/logout")
async def logout(
    user: User = Depends(get_current_user),
    authorization: str = Header(None),
):
    """退出登录（吊销当前 token，使其立即失效）"""
    if authorization and authorization.startswith("Bearer "):
        jti, exp = get_jti_and_exp(authorization.split(" ")[1])
        if jti:
            revoke_token(jti, exp)
    return ApiResponse.success(message="已退出登录")


@router.get("/me")
async def get_me(user: User = Depends(get_current_user)):
    """获取当前用户信息"""
    result = await AuthService.get_current_user_info(user)
    return ApiResponse.success(data=result)
