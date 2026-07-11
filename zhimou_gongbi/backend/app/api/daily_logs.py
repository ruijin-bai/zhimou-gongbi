from uuid import UUID
"""日报管理路由 — /daily-logs CRUD + submit/approve/return"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.core.permissions import require_permission
from app.models.user import User
from app.models.daily_log import DailyLogStatus
from app.schemas.common import ApiResponse
from app.schemas.daily_log import DailyLogCreate, DailyLogUpdate, ReturnRequest, BindImagesRequest
from app.services.daily_log_service import DailyLogService

router = APIRouter()


@router.get("")
async def list_daily_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    project_id: Optional[UUID] = None,
    workpoint_id: Optional[str] = None,
    status: Optional[DailyLogStatus] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """日报列表"""
    result = await DailyLogService.list_daily_logs(db, page, page_size, workpoint_id, status, project_id=project_id)
    return ApiResponse.success(data=result)


@router.post("")
async def create_daily_log(
    data: DailyLogCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """创建日报草稿"""
    result = await DailyLogService.create_daily_log(data, str(user.id), db)
    return ApiResponse.success(data=result, message="日报草稿创建成功")


@router.post("/from-recognition")
async def create_from_recognition(
    data: dict,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """根据识别结果生成日报草稿"""
    result = await DailyLogService.create_from_recognition(
        data.get("image_ids", []), data.get("workpoint_id", ""), data.get("date", ""), str(user.id), db
    )
    return ApiResponse.success(data=result, message="AI生成日报草稿成功")


@router.get("/{log_id}")
async def get_daily_log(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """日报详情"""
    result = await DailyLogService.get_daily_log(log_id, db)
    return ApiResponse.success(data=result)


@router.patch("/{log_id}")
async def update_daily_log(
    log_id: str,
    data: DailyLogUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """更新日报"""
    result = await DailyLogService.update_daily_log(log_id, data, str(user.id), db)
    return ApiResponse.success(data=result, message="日报已保存")


@router.delete("/{log_id}")
async def delete_daily_log(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """删除日报"""
    await DailyLogService.delete_daily_log(log_id, db)
    return ApiResponse.success(message="日报删除成功")


@router.post("/{log_id}/submit")
async def submit_daily_log(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """提交复核"""
    result = await DailyLogService.submit_daily_log(log_id, str(user.id), db)
    return ApiResponse.success(data=result, message="日报已提交复核")


@router.post("/{log_id}/approve")
async def approve_daily_log(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:approve")),
):
    """审核通过"""
    result = await DailyLogService.approve_daily_log(log_id, str(user.id), db)
    return ApiResponse.success(data=result, message="日报审核通过")


@router.post("/{log_id}/return")
async def return_daily_log(
    log_id: str,
    data: ReturnRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("daily_logs:return")),
):
    """退回修改"""
    result = await DailyLogService.return_daily_log(log_id, data.reason, str(user.id), db)
    return ApiResponse.success(data=result, message="日报已退回")


@router.post("/{log_id}/images")
async def bind_images(
    log_id: str,
    data: BindImagesRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """绑定影像"""
    await DailyLogService.bind_images(log_id, data.image_ids, db)
    return ApiResponse.success(message="影像绑定成功")


@router.delete("/{log_id}/images/{image_id}")
async def unbind_image(
    log_id: str,
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """解绑影像"""
    await DailyLogService.unbind_image(log_id, image_id, db)
    return ApiResponse.success(message="影像解绑成功")


@router.get("/{log_id}/images")
async def get_bound_images(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """获取日报绑定的影像"""
    result = await DailyLogService.get_bound_images(log_id, db)
    return ApiResponse.success(data=result)
