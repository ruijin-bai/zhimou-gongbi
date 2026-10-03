"""标准词表路由 — 自由文本 ↔ 标准清单条目

现场填报与 AI 识别产出的都是自由文本（「清表」「清除表土」「Clear 400mm topsoil」
是同一种工序）。本路由提供把文本匹配到标准条目的能力，供前端给出候选、由人确认。

⚠️ 只提供候选，不替人做决定：返回结果带 `source` 与 `score`，
且明确交代"当前词表里有没有 CWICR 官方数据"（没导入就不能让人以为在用国际标准）。
"""
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationException
from app.core.permissions import effective_project_id, require_permission
from app.dependencies import get_db
from app.models.user import User
from app.schemas.common import ApiResponse
from app.services.standard_vocabulary_service import StandardVocabularyService

router = APIRouter()


@router.get("/standard-items/match")
async def match_standard_items(
    text: str = Query(..., min_length=1, max_length=200, description="待匹配的自由文本"),
    project_id: Optional[UUID] = None,
    limit: int = Query(5, ge=1, le=20),
    min_score: float = Query(0.45, ge=0.0, le=1.0, description="最低相似度，宁缺毋滥"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:view")),
):
    """把一段自由文本匹配到标准清单条目（CWICR 条目优先，其次项目合同清单）"""
    # 搜索不能因共享会话中有待保存对象而隐式刷新业务记录。
    with db.no_autoflush:
        eff = await effective_project_id(user, project_id, db)
        result = await StandardVocabularyService.match(
            db, str(eff) if eff else None, text, limit=limit, min_score=min_score
        )
    return ApiResponse.success(data={
        **result, "scope": "candidates_only", "requires_confirmation": True,
        "writes_business_data": False, "unit_conversion_performed": False,
    })


@router.get("/stats")
async def vocabulary_stats(
    user: User = Depends(require_permission("daily_logs:view")),
):
    """词表规模 —— 对外说明"有没有在用标准词表"时的唯一依据"""
    return ApiResponse.success(data=StandardVocabularyService.stats())


@router.get("/units")
async def list_units(
    user: User = Depends(require_permission("daily_logs:view")),
):
    """内置规范单位清单（用于工程量单位下拉与写法校验）"""
    from app.services.standard_vocabulary_service import known_units

    return ApiResponse.success(data={"units": known_units()})


@router.post("/units/normalize")
async def normalize_units(
    payload: dict,
    user: User = Depends(require_permission("daily_logs:view")),
):
    """单位写法归一（m3/立方米/M3 → m³）。认不出的原样返回，不猜。"""
    values = payload.get("units")
    if not isinstance(values, list):
        raise ValidationException("请传入 units 数组")
    from app.services.standard_vocabulary_service import normalize_unit

    return ApiResponse.success(data={
        "normalized": [normalize_unit(v) for v in values],
        "known_units": StandardVocabularyService.stats()["builtin_units"],
    })
