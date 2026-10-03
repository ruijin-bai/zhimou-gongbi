"""Read-only, project-scoped strict method comparison inspection."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.permission_codes import Permissions
from app.core.permissions import assert_project_access, require_permission
from app.dependencies import get_db
from app.models.project import Project
from app.models.user import User
from app.schemas.common import ApiResponse
from app.services.method_comparison_service import inspect_documents, read_uploads


router = APIRouter()


@router.post("/inspect", response_model=ApiResponse[dict], openapi_extra={
    "requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
        "type": "object", "required": ["set", "manifest", "results"], "additionalProperties": False,
        "properties": {key: {"type": "string", "format": "binary"} for key in ("set", "manifest", "results")},
        "description": "仅本地 JSON 声明。set 支持 JSON/JSONL；manifest/results 须为 JSON。每文件最多 3 MiB、总请求最多 10 MiB；最多 200 样本、600 方法记录，不截断。内存重算，不保存、不调用模型，冻结校验不认证来源或独立标注。",
    }}}},
})
async def inspect_comparison(
    request: Request, response: Response, project_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission(Permissions.RECOGNITION_VIEW)),
):
    await assert_project_access(user, project_id, db)
    project = await db.get(Project, project_id)
    if project is None or not project.is_active:
        raise HTTPException(404, "项目不存在或未启用", headers={"Cache-Control": "private, no-store"})
    parts = await read_uploads(request)
    data = await run_in_threadpool(inspect_documents, parts, project_id)
    response.headers["Cache-Control"] = "private, no-store"
    return ApiResponse.success(data=data)
