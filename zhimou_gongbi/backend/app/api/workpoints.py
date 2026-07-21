"""工点管理路由 — /workpoints 分部分项树 CRUD（注入项目过滤 + 越权校验）

方案 A：节点即工点。新增 GET /workpoints/tree（返回已组装的嵌套树），
POST/PATCH/DELETE /workpoints 适配新字段与权限；移除原 /workpoints/{id}/parts
两个废弃路由。写接口 + 树读取沿用 effective_project_id / assert_project_access。
"""
from uuid import UUID
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.dependencies import get_db, get_current_user
from app.core.permissions import effective_project_id, assert_project_access
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.core.exceptions import NotFoundException, ValidationException, ForbiddenException
from app.schemas.common import ApiResponse
from app.schemas.workpoint import WorkpointCreate, WorkpointUpdate
from app.services.workpoint_service import WorkpointService

router = APIRouter()


@router.get("/tree")
async def get_tree(
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """分部分项工程树（服务端组装 children[]；注入后端强制 project 过滤）"""
    eff = await effective_project_id(user, project_id, db)
    result = await WorkpointService.get_tree(db, str(eff) if eff else None)
    return ApiResponse.success(data=result)


@router.get("/output-value-summary")
async def get_output_value_summary(
    project_id: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """项目产值汇总（合计 + 工点明细；最小可用，非 BOQ 四表 / 填报）"""
    eff = await effective_project_id(user, project_id, db)
    if not eff:
        raise ValidationException("请先选择项目")
    result = await WorkpointService.get_output_value_summary(db, str(eff))
    return ApiResponse.success(data=result)


@router.get("")
async def list_workpoints(
    status: Optional[str] = None,
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """工点平列表（父节点下拉选择用；注入后端强制 project 过滤）"""
    eff = await effective_project_id(user, project_id, db)
    result = await WorkpointService.list_workpoints(db, status, str(eff) if eff else None)
    return ApiResponse.success(data=result)


@router.post("")
async def create_workpoint(
    data: WorkpointCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """创建工点节点（基于 user_project_links 授权归属；admin 可显式指定项目）

    F-01：废弃的 user.project_id 标量不再信任；统一用 effective_project_id 解析
    实际生效项目，非 admin 未解析到授权项目时显式 assert_project_access 拒绝，
    杜绝指定任意 project_id 跨项目植入工点。落库 project_id 始终来自解析结果。
    """
    eff = await effective_project_id(user, data.project_id, db)
    if user.role == UserRole.admin:
        if not eff:
            raise ValidationException("请先指定项目后再创建工点")
    else:
        # 非 admin：解析不到授权项目时，对原始 body 的 project_id 显式校验，
        # 未指定或非授权均触发 403，闭环跨项目写入防护。
        if not eff:
            await assert_project_access(user, data.project_id, db)
    # 始终以解析结果覆盖 body，确保落库 project_id 来自 effective_project_id
    data.project_id = str(eff)
    result = await WorkpointService.create_node(data, db)
    return ApiResponse.success(data=result, message="工点创建成功")


@router.patch("/{workpoint_id}")
async def update_workpoint(
    workpoint_id: str,
    data: WorkpointUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """更新工点节点（含改父防环；校验归属）"""
    wp = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
    if not wp:
        raise NotFoundException("工点不存在")
    await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
    result = await WorkpointService.update_node(workpoint_id, data, db)
    return ApiResponse.success(data=result, message="工点更新成功")


@router.delete("/{workpoint_id}")
async def delete_workpoint(
    workpoint_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """删除工点节点（自引用 CASCADE 级联删除整棵子树；校验归属）"""
    wp = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
    if not wp:
        raise NotFoundException("工点不存在")
    await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
    await WorkpointService.delete_node(workpoint_id, db)
    return ApiResponse.success(message="工点删除成功")


@router.post("/{workpoint_id}/rollup-progress")
async def rollup_progress(
    workpoint_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """可选：按子节点工程量加权自动折算父节点形象进度%（非阻断辅助）"""
    wp = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
    if not wp:
        raise NotFoundException("工点不存在")
    await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
    result = await WorkpointService.rollup_progress(workpoint_id, db)
    return ApiResponse.success(data=result, message="进度折算完成")
