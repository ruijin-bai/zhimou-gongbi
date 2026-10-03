"""来源清册 —— 让"演示数据 vs 真实采集"变成可核查的数字（R13）

## 为什么需要这个端点

评分材料里最容易被问倒的一句是"你这些数据里有多少是真的"。此前只能靠人翻列表，
而且**"不在演示清单里"经常被误当成"就是真实的"** —— 这两件事根本不是一回事。

这个端点只做一件诚实的事：按来源性质给出现有记录的**分布**，并显式标注
"哪些计入真实成效"。它不推断、不补齐、不把未知算成真实。
"""
import logging

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional
from uuid import UUID

from app.core.permissions import effective_project_id, assert_project_access, require_permission
from app.core.permission_codes import Permissions
from app.core.source_kind import (
    ALLOWED_SOURCE_KINDS, SOURCE_KIND_HINTS, SOURCE_KIND_LABELS, is_real_source, normalize_source_kind,
)
from app.dependencies import get_db, get_current_user
from app.models.daily_log import DailyLog
from app.models.image import SiteImage
from app.models.user import User
from app.schemas.common import ApiResponse
from app.schemas.source_mapping import SourceMappingRevision
from app.services import source_mapping_service as mapping_svc

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/sources")
async def source_mappings(
    project_id: UUID = Query(...),
    include_history: bool = Query(True),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    with db.no_autoflush:
        await assert_project_access(user, project_id, db)
        result = await mapping_svc.list_mappings(db, str(project_id), include_history=include_history)
    return ApiResponse.success(data=result)


@router.get("/sources/targets")
async def source_mapping_targets(
    project_id: UUID = Query(...),
    target_type: str = Query(..., pattern="^(work_task|workpoint|p6_task)$"),
    q: Optional[str] = Query(None, max_length=200),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    with db.no_autoflush:
        await assert_project_access(user, project_id, db)
        result = await mapping_svc.list_targets(db, str(project_id), target_type, q)
    return ApiResponse.success(data=result)


@router.post("/sources")
async def append_source_mapping(
    data: SourceMappingRevision,
    project_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.P6_MANAGE)),
):
    """manager/admin人工治理；外部来源关联不是P6任务的实绩分配规则。"""
    await assert_project_access(user, project_id, db)
    result = await mapping_svc.append_revision(db, str(project_id), data, str(user.id))
    return ApiResponse.success(data=result, message="已追加来源关联治理修订，旧版本保留")


def _zero_counts() -> dict:
    return {kind: 0 for kind in ALLOWED_SOURCE_KINDS}


@router.get("/summary")
async def provenance_summary(
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """当前授权项目范围内的来源分布。

    返回结构刻意包含 `counts_as_real` 与 `caveats`：调用方不需要自己判断
    "未知算不算真实"，口径由这里给出，避免各页面各写一套。
    """
    eff = await effective_project_id(user, project_id, db)
    scope_project = str(eff) if eff else None

    async def _counts(model):
        query = select(model.source_kind, func.count()).group_by(model.source_kind)
        if scope_project:
            query = query.where(model.project_id == scope_project)
        rows = (await db.execute(query)).all()
        counts = _zero_counts()
        for value, count in rows:
            counts[normalize_source_kind(value)] += count
        return counts

    daily_counts = await _counts(DailyLog)
    image_counts = await _counts(SiteImage)

    real_daily = sum(v for k, v in daily_counts.items() if is_real_source(k))
    real_images = sum(v for k, v in image_counts.items() if is_real_source(k))

    return ApiResponse.success(data={
        "project_id": scope_project,
        "scope": "current_project" if scope_project else "all_authorized_projects",
        "daily_logs": daily_counts,
        "site_images": image_counts,
        "real_totals": {"daily_logs": real_daily, "site_images": real_images},
        "total": {
            "daily_logs": sum(daily_counts.values()),
            "site_images": sum(image_counts.values()),
        },
        "definitions": {
            kind: {
                "label": SOURCE_KIND_LABELS[kind],
                "hint": SOURCE_KIND_HINTS[kind],
                "counts_as_real": is_real_source(kind),
            }
            for kind in ALLOWED_SOURCE_KINDS
        },
        "caveats": [
            "来源未知不等于伪造：它只表示当前缺少可判定来源证据，未核实。",
            "不在演示清单里也不能自动判为真实采集；两者是不同问题。",
            "只有 real_capture 计入真实成效；演示与合成数据不得用于真实试点或效益口径。",
        ],
    })
