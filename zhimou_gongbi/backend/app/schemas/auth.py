"""认证相关 Schema"""
from typing import Optional

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    """登录请求"""
    username: str
    password: str


class DevLoginRequest(BaseModel):
    """开发期角色快捷登录请求（仅仿真演示账号）"""
    username: str = Field(min_length=1, max_length=64)


class TokenResponse(BaseModel):
    """Token 响应"""
    access_token: str
    token_type: str = "bearer"
    user: "UserBrief"


class UserBrief(BaseModel):
    """用户简要信息（嵌入Token）"""
    id: str
    username: str
    full_name: str
    role: str
    workbench_role: Optional[str] = None
    project_id: Optional[str] = None


class RefreshTokenRequest(BaseModel):
    """刷新Token请求"""
    refresh_token: str


# 前向引用更新
TokenResponse.model_rebuild()
