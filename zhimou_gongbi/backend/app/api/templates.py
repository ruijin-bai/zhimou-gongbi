"""日报模板路由 — 管理端 CRUD + 编辑端取生效栏目"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.core.permission_codes import Permissions
from app.core.permissions import require_admin, require_permission
from app.models.user import User
from app.schemas.common import ApiResponse
from app.schemas.daily_log_template import DailyLogTemplateCreate, DailyLogTemplateUpdate
from app.services.template_service import TemplateService

router = APIRouter(dependencies=[Depends(require_permission(Permissions.TEMPLATES_VIEW))])


@router.get("")
async def list_templates(
    include_inactive: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    # 原为 require_admin：前端「项目配置」页对项目经理开放却会被 403。
    # 模板列表属配置读取，下放到 templates:manage（admin / 项目经理 / 管理层）。
    user: User = Depends(require_permission(Permissions.TEMPLATES_MANAGE)),
):
    """模板列表（管理端）"""
    items = await TemplateService.list_templates(db, include_inactive=include_inactive)
    return ApiResponse.success(data=items)


@router.get("/active")
async def get_active_template(
    project_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """获取项目应使用的日报栏目配置（编辑端调用，无模板时回退内置默认）"""
    tpl = await TemplateService.get_active_for_project(project_id, db)
    return ApiResponse.success(data=tpl)


@router.post("")
async def create_template(
    data: DailyLogTemplateCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """新建模板（管理端）"""
    tpl = await TemplateService.create_template(data, db)
    return ApiResponse.success(data=tpl, message="模板创建成功")


@router.patch("/{template_id}")
async def update_template(
    template_id: str,
    data: DailyLogTemplateUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """更新模板（管理端）"""
    tpl = await TemplateService.update_template(template_id, data, db)
    return ApiResponse.success(data=tpl, message="模板更新成功")


@router.delete("/{template_id}")
async def delete_template(
    template_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """删除模板（管理端）"""
    await TemplateService.delete_template(template_id, db)
    return ApiResponse.success(message="模板删除成功")
