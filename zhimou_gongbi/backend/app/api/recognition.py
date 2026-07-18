"""AI 识别路由 — /recognition recognize/results/status（经 image.project_id 校验归属）"""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.core.exceptions import NotFoundException
from app.core.permissions import assert_project_access
from app.models.user import User
from app.models.recognition import RecognitionResult
from app.models.image import SiteImage
from app.schemas.common import ApiResponse
from app.schemas.recognition import RecognizeRequest, RecognizeBatchRequest, RecognitionResultUpdate
from app.services.recognition_service import RecognitionService

router = APIRouter()


@router.get("/status")
async def get_ai_status(user: User = Depends(get_current_user)):
    """获取 AI 服务状态"""
    result = RecognitionService.get_status()
    return ApiResponse.success(data=result)


@router.post("/recognize")
async def recognize(
    request: RecognizeRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """识别单张影像（校验影像归属，越权 403）"""
    result = await RecognitionService.recognize_single(request.image_id, db, user)
    return ApiResponse.success(data=result, message="识别完成")


@router.post("/recognize-batch")
async def recognize_batch(
    request: RecognizeBatchRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """批量识别（逐张校验归属）"""
    result = await RecognitionService.recognize_batch(request.image_ids, db, user)
    return ApiResponse.success(data=result, message=f"批量识别完成（{len(request.image_ids)}张）")


@router.get("/results/{image_id}")
async def get_result(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """获取识别结果（校验影像归属，越权 403）"""
    result = await RecognitionService.get_result(image_id, db, user)
    return ApiResponse.success(data=result)


@router.patch("/results/{result_id}")
async def update_result(
    result_id: str,
    data: RecognitionResultUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """更新识别结果（人工校核）"""
    # F-06：经 result → image 解析归属项目，越权返回 403
    res = await db.execute(select(RecognitionResult).where(RecognitionResult.id == result_id))
    rec = res.scalar_one_or_none()
    if not rec:
        raise NotFoundException("识别结果不存在")
    img_res = await db.execute(select(SiteImage).where(SiteImage.id == rec.image_id))
    img = img_res.scalar_one_or_none()
    await assert_project_access(user, str(img.project_id) if img and img.project_id else None, db)
    result = await RecognitionService.update_result(result_id, data, db)
    return ApiResponse.success(data=result, message="识别结果已更新")
