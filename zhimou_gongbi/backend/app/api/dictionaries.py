"""项目数据字典路由 — /projects/{project_id}/dictionaries

分包队伍 / 工程量单位 / 工序名称的项目词表；不改写历史日报。
"""
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permission_codes import Permissions
from app.core.permissions import assert_project_access, require_permission
from app.dependencies import get_db
from app.models.user import User
from app.schemas.common import ApiResponse
from app.services.dictionary_service import DictionaryService

router = APIRouter()


class DictionaryUpdate(BaseModel):
    values: List[str] = Field(default_factory=list)
    expected_revision: int = Field(ge=0, strict=True)


class DictionaryMerge(BaseModel):
    source: str = Field(min_length=1, max_length=200)
    target: str = Field(min_length=1, max_length=200)
    expected_revision: int = Field(ge=0, strict=True)


@router.get("/{project_id}/dictionaries")
async def get_dictionaries(
    project_id: UUID,
    category: Optional[str] = Query(default=None, description="crew/unit/process；留空返回全部"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.DAILY_LOGS_VIEW)),
):
    """只读获取已维护词表；缺失类别返回空，不创建默认词条。"""
    with db.no_autoflush:
        await assert_project_access(user, str(project_id), db)
        data = await DictionaryService.get_dictionaries(db, str(project_id), category)
    return ApiResponse.success(data=data)


@router.get("/{project_id}/dictionaries/config-view")
async def dictionary_config_view(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.DAILY_LOGS_VIEW)),
):
    with db.no_autoflush:
        await assert_project_access(user, str(project_id), db)
        result = await DictionaryService.get_config_view(db, str(project_id))
    return ApiResponse.success(data=result)


@router.put("/{project_id}/dictionaries/{category}")
async def update_dictionary(
    project_id: UUID,
    category: str,
    data: DictionaryUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.PROJECTS_MANAGE)),
):
    """管理员维护一个类别的词表；已保存日报、影像、签名和报告保持原样。"""
    await assert_project_access(user, str(project_id), db)
    result = await DictionaryService.update_dictionary(db, str(project_id), category, data.values, str(user.id), expected_revision=data.expected_revision)
    return ApiResponse.success(data=result, message="词表已更新")


@router.post("/{project_id}/dictionaries/{category}/merge")
async def merge_dictionary_value(
    project_id: UUID,
    category: str,
    data: DictionaryMerge,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.PROJECTS_MANAGE)),
):
    """旧路径兼容：只替换当前项目词表，不修改任何历史日报或其证据。"""
    await assert_project_access(user, str(project_id), db)
    result = await DictionaryService.merge_value(
        db, str(project_id), category, data.source, data.target, str(user.id),
        expected_revision=data.expected_revision,
    )
    return ApiResponse.success(
        data=result, message="仅更新项目词表；已保存日报、影像、签名和报告保持原样，不进行单位换算。",
    )
