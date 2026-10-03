"""用户相关 Schema"""
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field, ConfigDict

from app.models.user import UserRole


class UserBase(BaseModel):
    """用户基础信息"""
    username: str = Field(..., min_length=2, max_length=50)
    full_name: str = Field(..., min_length=1, max_length=100)
    role: UserRole = UserRole.technician


class UserCreate(UserBase):
    """创建用户"""
    password: str = Field(..., min_length=6, max_length=128)
    project_id: Optional[str] = None  # «deprecated»：保留兼容，新调用请传 project_ids
    project_ids: Optional[List[str]] = None  # 新增：多项目ID列表


class UserUpdate(BaseModel):
    """更新用户"""
    full_name: Optional[str] = None
    role: Optional[UserRole] = None
    is_active: Optional[bool] = None
    project_id: Optional[str] = None  # «deprecated»：保留兼容，新调用请传 project_ids
    project_ids: Optional[List[str]] = None  # 新增：多项目ID列表


class UserResponse(BaseModel):
    """用户响应"""
    id: str
    username: str
    full_name: str
    role: UserRole
    is_active: bool
    project_id: Optional[str] = None  # «deprecated»：保留兼容，取 project_ids[0] 或 null
    project_ids: List[str] = []  # 新增：多项目 ID 列表
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ResetPasswordRequest(BaseModel):
    """重置密码请求"""
    new_password: str = Field(..., min_length=6, max_length=128)
