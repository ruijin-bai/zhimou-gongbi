"""P6 进度计划对齐路由。

接口契约（前端按此并行开发，严格一致）：
- POST   /p6/imports            (multipart file + project_id)  权限 p6:manage → 201
- GET    /p6/imports?project_id= → 列表
- GET    /p6/imports/{import_id} → 详情（含 task_total/aligned_total/excluded_total）
- DELETE /p6/imports/{import_id} → 204（仅无引用批次可删除）   权限 p6:manage
- GET    /p6/tasks?project_id=&import_id=&aligned=&q= → 作业列表
- POST   /p6/alignments          (items:[{task_id,workpoint_id,excluded}]) 权限 p6:manage
- GET    /p6/variance?project_id=&import_id=&as_of= → 计划 vs 实际偏差

硬约束：权限码只从 Permissions 常量引用；静态路由注册在 /{import_id} 之前；
项目隔离（所有查询带 project_id）；Python 侧 ID 比较用 normalize_uuid。
"""
from datetime import date, datetime, time
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenException, ValidationException
from app.core.ids import normalize_uuid
from app.core.permission_codes import Permissions
from app.core.permissions import assert_project_access, effective_project_id, require_permission
from app.dependencies import get_db
from app.models.p6 import P6Import
from app.models.user import User
from app.schemas.common import ApiResponse
from app.services import p6_service as svc
from app.services import p6_network_service as network_svc

router = APIRouter()


# --------------------------------------------------------------------------- #
# 项目解析助手（强制项目隔离）
# --------------------------------------------------------------------------- #
async def _require_project_id(user: User, project_id: Optional[UUID], db: AsyncSession) -> str:
    if project_id is not None:
        await assert_project_access(user, project_id, db)
        return str(project_id)
    eff = await effective_project_id(user, project_id, db)
    if eff is None:
        raise ForbiddenException("无权限访问该项目或用户未分配项目")
    return str(eff)


async def _fill_imported_by_names(db: AsyncSession, imports: List[dict]) -> None:
    ids = [i["imported_by"] for i in imports if i.get("imported_by")]
    if not ids:
        return
    from app.models.user import User as U
    rows = (await db.execute(select(U.id, U.full_name).where(U.id.in_(ids)))).all()
    name_map = {normalize_uuid(r.id): r.full_name for r in rows}
    for i in imports:
        i["imported_by_name"] = name_map.get(normalize_uuid(i.get("imported_by")))


# --------------------------------------------------------------------------- #
# 导入 / 列表 / 详情 / 删除
# --------------------------------------------------------------------------- #
@router.post("/imports", status_code=status.HTTP_201_CREATED)
async def create_import(
    file: UploadFile = File(...),
    project_id: UUID = Form(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.P6_MANAGE)),
):
    """导入 P6 .xer：同项目同内容复用原批次，不覆盖已有作业及映射。"""
    await assert_project_access(user, project_id, db)
    raw = await file.read()
    if not raw:
        return ApiResponse.error(message="文件为空", code=400)
    try:
        result = await svc.import_xer(
            db, str(project_id), raw, file.filename or "upload.xer", str(user.id),
        )
    except ValueError as exc:
        return ApiResponse.error(message=str(exc), code=422)
    return ApiResponse.success(data=result, message="P6 计划导入成功")


@router.get("/imports")
async def list_imports(
    project_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.P6_VIEW)),
):
    pid = await _require_project_id(user, project_id, db)
    imports = await svc.list_imports(db, pid)
    await _fill_imported_by_names(db, imports)
    return ApiResponse.success(data=imports)


@router.get("/tasks")
async def list_tasks(
    project_id: UUID = Query(...),
    import_id: Optional[UUID] = Query(None),
    aligned: str = Query("all", pattern="^(all|yes|no)$"),
    q: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.P6_VIEW)),
):
    pid = await _require_project_id(user, project_id, db)
    items = await svc.list_tasks(
        db, pid, str(import_id) if import_id else None, aligned, q,
    )
    return ApiResponse.success(data=items)


@router.get("/variance")
async def variance(
    project_id: UUID = Query(...),
    import_id: Optional[UUID] = Query(None),
    as_of: Optional[str] = Query(None, description="基准日 YYYY-MM-DD（发生日期截点），默认今天"),
    fact_cutoff: Optional[str] = Query(
        None, description="UTC日期日末或精确ISO时刻：只统计此前已入账的记录（历史重现用）",
    ),
    cutoff_mode: str = Query(
        "strict", pattern="^(strict|include_late)$",
        description="strict=as_of 之后发生的一律不计（默认）；include_late=纳入之后补录但已批准的事实（结果不代表 as_of 当天状态）",
    ),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.P6_VIEW)),
):
    pid = await _require_project_id(user, project_id, db)
    as_of_date = None
    if as_of:
        try:
            as_of_date = date.fromisoformat(as_of)
        except ValueError:
            return ApiResponse.error(message="as_of 格式应为 YYYY-MM-DD", code=422)
    from app.services.p6_risk_service import parse_fact_cutoff
    cutoff_value = parse_fact_cutoff(fact_cutoff) if fact_cutoff else None
    try:
        result = await svc.compute_variance(
            db, pid, str(import_id) if import_id else None, as_of_date,
            fact_cutoff=cutoff_value, cutoff_mode=cutoff_mode,
        )
    except ValidationException as exc:
        return ApiResponse.error(message=str(exc), code=409)
    return ApiResponse.success(data=result)


@router.get("/imports/{import_id}/network")
async def get_network(
    import_id: UUID,
    project_id: UUID = Query(...),
    p6_task_id: Optional[UUID] = Query(None, description="当前批次内部作业UUID，非源P6 task_id"),
    limit: int = Query(200, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.P6_VIEW)),
):
    """固定批次的关系/日历出处与有界后续范围；不执行网络重算或数据修复。"""
    with db.no_autoflush:
        pid = await _require_project_id(user, project_id, db)
        data = await network_svc.get_network(db, pid, str(import_id),
            str(p6_task_id) if p6_task_id else None, limit=limit)
    return ApiResponse.success(data=data)


@router.get("/imports/{import_id}/risk")
async def get_risk(
    import_id: UUID,
    project_id: UUID = Query(...),
    p6_task_id: UUID = Query(..., description="所选批次内部作业UUID"),
    as_of: Optional[date] = Query(None, description="发生日期，YYYY-MM-DD；默认UTC今天"),
    fact_cutoff: Optional[str] = Query(None, description="YYYY-MM-DD取UTC日末，或精确ISO时刻；省略为请求UTC时刻"),
    limit: int = Query(200, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.P6_VIEW)),
):
    """只读关键节点研判；固定计划和双截点，不修改预警或批准实绩。"""
    from app.services.p6_risk_service import assess, parse_fact_cutoff
    with db.no_autoflush:
        pid = await _require_project_id(user, project_id, db)
        data = await assess(db, project_id=pid, import_id=str(import_id),
            p6_task_id=str(p6_task_id), as_of=as_of,
            fact_cutoff=parse_fact_cutoff(fact_cutoff),
            limit=limit)
    return ApiResponse.success(data=data.model_dump(mode="json"))


@router.get("/imports/{import_id}")
async def get_import(
    import_id: str,
    project_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.P6_VIEW)),
):
    pid = await _require_project_id(user, project_id, db)
    data = await svc.get_import(db, import_id, pid)
    if data is None:
        return ApiResponse.error(message="导入批次不存在或不属于该项目", code=404)
    await _fill_imported_by_names(db, [data])
    return ApiResponse.success(data=data)


@router.delete("/imports/{import_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_import(
    import_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.P6_MANAGE)),
):
    imp = (await db.execute(select(P6Import).where(P6Import.id == import_id))).scalars().first()
    if imp is None:
        return None
    await assert_project_access(user, imp.project_id, db)
    await svc.delete_import(db, import_id)
    return None


# --------------------------------------------------------------------------- #
# 手工对齐 / 排除
# --------------------------------------------------------------------------- #
@router.post("/alignments")
async def update_alignments(
    payload: dict,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.P6_MANAGE)),
):
    """批量更新对齐与排除标记。

    body: {"items":[{"task_id":<p6_tasks.id>,"workpoint_id":<uuid|null>,"excluded":true|false}]}
    校验：对每条作业及指定分项先做项目授权；任一越权整批 403 且无部分写入。
    已授权但跨项目的分项仍按原业务校验进入 failed。
    """
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list) or not items:
        return ApiResponse.error(message="items 不能为空", code=422)
    if any(not isinstance(item, dict) for item in items):
        return ApiResponse.error(message="items 每项必须为对象", code=422)
    result = await svc.update_alignments(db, items, user)
    return ApiResponse.success(data=result, message=f"已更新 {result['updated']} 条")
