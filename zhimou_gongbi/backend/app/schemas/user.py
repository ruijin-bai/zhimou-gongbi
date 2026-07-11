"""用户相关 Schema"""
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field

from app.models.user import UserRole


class UserBase(BaseModel):
    """用户基础信息"""
    username: str = Field(..., min_length=2, max_length=50)
    full_name: str = Field(..., min_length=1, max_length=100)
    role: UserRole = UserRole.technician


class UserCreate(UserBase):
    """创建用户"""
    password: str = Field(..., min_length=6, max_length=128)
    project_id: Optional[str] = None


class UserUpdate(BaseModel):
    """更新用户"""
    full_name: Optional[str] = None
    role: Optional[UserRole] = None
    is_active: Optional[bool] = None
    project_id: Optional[str] = None


class UserResponse(BaseModel):
    """用户响应"""
    id: str
    username: str
    full_name: str
    role: UserRole
    is_active: bool
    project_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ResetPasswordRequest(BaseModel):
    """重置密码请求"""
    new_password: str = Field(..., min_length=6, max_length=128)
