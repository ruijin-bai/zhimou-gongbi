"""分部分项管理路由 — /workpoints 分部分项树 CRUD（注入项目过滤 + 越权校验）

方案 A：节点即分部分项。新增 GET /workpoints/tree（返回已组装的嵌套树），
POST/PATCH/DELETE /workpoints 适配新字段与权限；移除原 /workpoints/{id}/parts
两个废弃路由。写接口 + 树读取沿用 effective_project_id / assert_project_access。
"""
from uuid import UUID
from typing import Optional

from fastapi import APIRouter, Depends, Query, UploadFile, File, Form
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
from app.services.boq_service import import_boq_to_tree, build_template_excel, preview_boq as preview_boq_excel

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
    include_empty: bool = Query(False, description="是否返回尚无合同值、日报实绩和进度的空节点"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """项目产值汇总（合计 + 分部分项明细；最小可用，非 BOQ 四表 / 填报）"""
    eff = await effective_project_id(user, project_id, db)
    if not eff:
        raise ValidationException("请先选择项目")
    result = await WorkpointService.get_output_value_summary(db, str(eff), include_empty=include_empty)
    return ApiResponse.success(data=result)


@router.get("")
async def list_workpoints(
    status: Optional[str] = None,
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """分部分项平列表（父节点下拉选择用；注入后端强制 project 过滤）"""
    eff = await effective_project_id(user, project_id, db)
    result = await WorkpointService.list_workpoints(db, status, str(eff) if eff else None)
    return ApiResponse.success(data=result)


@router.post("")
async def create_workpoint(
    data: WorkpointCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """创建分部分项节点（基于 user_project_links 授权归属；admin 可显式指定项目）

    F-01：废弃的 user.project_id 标量不再信任；统一用 effective_project_id 解析
    实际生效项目，非 admin 未解析到授权项目时显式 assert_project_access 拒绝，
    杜绝指定任意 project_id 跨项目植入分部分项。落库 project_id 始终来自解析结果。
    """
    eff = await effective_project_id(user, data.project_id, db)
    if user.role == UserRole.admin:
        if not eff:
            raise ValidationException("请先指定项目后再创建分部分项")
    else:
        # 非 admin：解析不到授权项目时，对原始 body 的 project_id 显式校验，
        # 未指定或非授权均触发 403，闭环跨项目写入防护。
        if not eff:
            await assert_project_access(user, data.project_id, db)
    # 始终以解析结果覆盖 body，确保落库 project_id 来自 effective_project_id
    data.project_id = str(eff)
    result = await WorkpointService.create_node(data, db)
    return ApiResponse.success(data=result, message="分部分项创建成功")


@router.get("/boq-template")
async def download_boq_template(
    user: User = Depends(get_current_user),
):
    """下载工程量清单导入模板（含示例，管理员据此准备 Excel）"""
    from fastapi.responses import Response
    data = build_template_excel()
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=boq-template.xlsx; filename*=UTF-8''boq-template.xlsx"},
    )


@router.post("/boq-import")
async def import_boq(
    project_id: str = Form(...),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """上传工程量清单 Excel → 生成/更新分部分项树（国标划分：单项→单位→分部→分项→检验批）"""
    await assert_project_access(user, project_id, db)
    data = await file.read()
    if not data:
        raise ValidationException("上传文件为空")
    result = await import_boq_to_tree(project_id, data, db, file.filename or "")
    return ApiResponse.success(
        data=result,
        message=f"清单导入完成：新建 {result['created']} 项，更新 {result['updated']} 项",
    )


@router.post("/boq-preview")
async def preview_boq(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """清单解析预览：自动识别列映射 + 解析结果（供前端编辑纠错后提交）"""
    data = await file.read()
    if not data:
        raise ValidationException("上传文件为空")
    preview = preview_boq_excel(data, file.filename or "")
    return ApiResponse.success(data=preview, message=f"已识别 {len(preview['items'])} 条清单项，请核对后导入")


@router.post("/boq-import-items")
async def import_boq_items(
    data: dict,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """按人工纠错后的清单项导入（预览→编辑→确认 流程）"""
    project_id = data.get("project_id")
    items = data.get("items", [])
    if not project_id or not items:
        raise ValidationException("缺少 project_id 或 items")
    await assert_project_access(user, str(project_id), db)
    result = await import_boq_to_tree(str(project_id), items=items, db=db)
    return ApiResponse.success(
        data=result,
        message=f"清单导入完成：新建 {result['created']} 项，更新 {result['updated']} 项",
    )


@router.patch("/{workpoint_id}")
async def update_workpoint(
    workpoint_id: str,
    data: WorkpointUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """更新分部分项节点（含改父防环；校验归属）"""
    wp = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
    if not wp:
        raise NotFoundException("分部分项不存在")
    await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
    result = await WorkpointService.update_node(workpoint_id, data, db)
    return ApiResponse.success(data=result, message="分部分项更新成功")


@router.delete("/{workpoint_id}")
async def delete_workpoint(
    workpoint_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """删除分部分项节点（自引用 CASCADE 级联删除整棵子树；校验归属）"""
    wp = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
    if not wp:
        raise NotFoundException("分部分项不存在")
    await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
    deleted = await WorkpointService.delete_node(workpoint_id, db)
    return ApiResponse.success(data={"deleted": deleted}, message=f"已删除 {deleted} 个分部分项节点")


@router.post("/{workpoint_id}/rollup-progress")
async def rollup_progress(
    workpoint_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """可选：按子节点工程量加权自动折算父节点形象进度%（非阻断辅助）"""
    wp = (await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))).scalar_one_or_none()
    if not wp:
        raise NotFoundException("分部分项不存在")
    await assert_project_access(user, str(wp.project_id) if wp.project_id else None, db)
    result = await WorkpointService.rollup_progress(workpoint_id, db)
    return ApiResponse.success(data=result, message="进度折算完成")
