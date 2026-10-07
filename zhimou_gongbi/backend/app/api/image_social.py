from uuid import UUID
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import timedelta
from app.core.time_utils import utcnow_naive
from app.dependencies import get_db
from app.core.permissions import assert_project_access, require_permission
from app.core.permission_codes import Permissions
from app.core.exceptions import NotFoundException, ForbiddenException, ValidationException, ConflictException
from app.models.image import SiteImage
from app.models.image_social import ImageLike, ImageComment
from app.models.user import User
from app.models.daily_log import DailyLog, DailyLogImage
from app.models.issue import Issue
from app.schemas.common import ApiResponse

router = APIRouter()


@router.get('/records/mobile')
async def mobile_records(project_id: UUID, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=50),
                         q: str = Query('', max_length=200), kind: str = '全部', days: int | None = Query(None, ge=1, le=365),
                         ascending: bool = False, db: AsyncSession = Depends(get_db),
                         user: User = Depends(require_permission(Permissions.IMAGES_VIEW))):
    await assert_project_access(user, str(project_id), db)
    from app.models.workpoint import Workpoint
    has_log = select(DailyLogImage.id).join(DailyLog, DailyLog.id == DailyLogImage.daily_log_id).where(
        DailyLogImage.image_id == SiteImage.id, DailyLog.project_id == str(project_id)).exists()
    has_issue = select(Issue.id).where(Issue.project_id == str(project_id), or_(
        Issue.rectification_image_id == SiteImage.id, Issue.review_image_id == SiteImage.id)).exists()
    filters = [SiteImage.project_id == str(project_id), SiteImage.uploaded_by == str(user.id)]
    if q.strip():
        filters.append(or_(SiteImage.original_filename.contains(q.strip(), autoescape=True),
                          select(Workpoint.id).where(Workpoint.id == SiteImage.workpoint_id,
                              Workpoint.name.contains(q.strip(), autoescape=True)).exists()))
    if days:
        filters.append(SiteImage.created_at >= utcnow_naive()-timedelta(days=days))
    if kind == '日报材料': filters.append(has_log)
    elif kind == '整改证据': filters.append(has_issue)
    elif kind == '现场采集': filters.extend([~has_log, ~has_issue])
    elif kind != '全部': raise ValidationException('资料分类不合法')
    total = await db.scalar(select(func.count()).select_from(SiteImage).where(*filters))
    order = (SiteImage.created_at.asc(), SiteImage.id.asc()) if ascending else (SiteImage.created_at.desc(), SiteImage.id.desc())
    images = (await db.scalars(select(SiteImage).where(*filters).order_by(*order).offset((page-1)*page_size).limit(page_size))).all()
    ids = [str(i.id) for i in images]
    logs = (await db.execute(select(DailyLogImage.image_id, DailyLog).join(DailyLog, DailyLog.id == DailyLogImage.daily_log_id)
                .where(DailyLogImage.image_id.in_(ids), DailyLog.project_id == str(project_id)))).all() if ids else []
    issues = (await db.scalars(select(Issue).where(Issue.project_id == str(project_id), or_(
                Issue.discovery_image_id.in_(ids), Issue.rectification_image_id.in_(ids), Issue.review_image_id.in_(ids))))).all() if ids else []
    items = []
    for i in images:
        related_logs = [{'id': str(r.id), 'date': r.date.isoformat(), 'status': r.status.value,
                         'workpoint_id': str(r.workpoint_id), 'task_id': str(r.work_task_id) if r.work_task_id else None}
                        for image_id, r in logs if str(image_id) == str(i.id)]
        related_issues = [{'id': str(r.id), 'title': r.title, 'status': r.status.value,
                           'kind': '整改证据' if str(r.rectification_image_id)==str(i.id) else '复查证据' if str(r.review_image_id)==str(i.id) else '发现影像'} for r in issues
                         if str(i.id) in (str(r.discovery_image_id), str(r.rectification_image_id), str(r.review_image_id))]
        items.append({'id': str(i.id), 'project_id': str(i.project_id), 'uploaded_by': str(i.uploaded_by),
                      'workpoint_id': str(i.workpoint_id) if i.workpoint_id else '', 'original_filename': i.original_filename,
                      'file_type': i.file_type, 'capture_time': i.capture_time, 'created_at': i.created_at.isoformat()+'Z',
                      'recognition_status': i.recognition_status.value, 'logs': related_logs, 'issues': related_issues,
                      'kinds': (['日报材料'] if related_logs else []) + (['整改证据'] if any(r['kind']!='发现影像' for r in related_issues) else []) or ['现场采集']})
    return ApiResponse.success(data={'items': items, 'total': total, 'page': page, 'has_more': page*page_size < total})


async def image_access(image_id, user, db):
    image = await db.get(SiteImage, str(image_id))
    if not image:
        raise NotFoundException('影像不存在')
    await assert_project_access(user, image.project_id, db)
    return image


class LikeInput(BaseModel):
    liked: bool


class CommentInput(BaseModel):
    id: UUID
    body: str = Field(min_length=1, max_length=500)
    parent_id: UUID | None = None


@router.get('/{image_id}/social')
async def social(image_id: UUID, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=50),
                 db: AsyncSession = Depends(get_db), user: User = Depends(require_permission(Permissions.IMAGES_VIEW))):
    await image_access(image_id, user, db)
    count = await db.scalar(select(func.count()).select_from(ImageLike).where(ImageLike.image_id == str(image_id)))
    liked = await db.get(ImageLike, (str(image_id), str(user.id))) is not None
    total = await db.scalar(select(func.count()).select_from(ImageComment).where(ImageComment.image_id == str(image_id)))
    rows = (await db.execute(select(ImageComment, User).join(User, User.id == ImageComment.author_id)
                            .where(ImageComment.image_id == str(image_id)).order_by(ImageComment.created_at, ImageComment.id)
                            .offset((page-1)*page_size).limit(page_size))).all()
    return ApiResponse.success(data={'liked': liked, 'likes': count, 'total': total, 'page': page,
        'comments': [{'id': str(c.id), 'author_id': str(c.author_id), 'name': u.full_name or u.username,
                      'parent_id': str(c.parent_id) if c.parent_id else None, 'body': '' if c.deleted else c.body,
                      'deleted': c.deleted, 'created_at': c.created_at.isoformat()+'Z'} for c, u in rows]})


@router.put('/{image_id}/like')
async def like(image_id: UUID, data: LikeInput, db: AsyncSession = Depends(get_db),
               user: User = Depends(require_permission(Permissions.IMAGES_UPLOAD))):
    image = await image_access(image_id, user, db)
    new_like = False
    row = await db.get(ImageLike, (str(image_id), str(user.id)))
    if data.liked and row is None:
        try:
            async with db.begin_nested():
                db.add(ImageLike(image_id=str(image_id), user_id=str(user.id)))
                await db.flush()
                new_like = True
        except IntegrityError:
            if await db.get(ImageLike, (str(image_id), str(user.id))) is None:
                raise ConflictException('点赞结果待确认，请刷新')
    elif not data.liked and row is not None:
        await db.delete(row)
    from app.services.notification_service import project_user
    from app.core.exceptions import AppException
    if new_like:
        try: await project_user(db, image.project_id, image.uploaded_by)
        except AppException: new_like = False
    if new_like and str(image.uploaded_by) != str(user.id):
        from app.services.notification_service import enqueue
        # One summary per image and UTC day, rather than one notification per liker.
        await enqueue(db, project_id=image.project_id, event_key=f"image-like:{image.id}:{utcnow_naive().date()}",
            recipient_ref=image.uploaded_by, deliver_in_app=True,
            payload={"kind": "image", "preference_category": "likes", "title": "现场影像收到点赞", "image_id": str(image.id)})
    await db.commit()
    return ApiResponse.success(data={'liked': data.liked})


@router.post('/{image_id}/comments')
async def comment(image_id: UUID, data: CommentInput, db: AsyncSession = Depends(get_db),
                  user: User = Depends(require_permission(Permissions.IMAGES_UPLOAD))):
    image = await image_access(image_id, user, db)
    body = data.body.strip()
    if not body:
        raise ValidationException('评论不能为空')
    existing = await db.get(ImageComment, str(data.id))
    if existing:
        if str(existing.image_id) != str(image_id) or str(existing.author_id) != str(user.id) or existing.body != body or str(existing.parent_id or '') != str(data.parent_id or ''):
            raise ConflictException('评论重试内容与原记录不一致')
        return ApiResponse.success(data={'id': str(existing.id)})
    if data.parent_id:
        parent = await db.get(ImageComment, str(data.parent_id))
        if not parent or str(parent.image_id) != str(image_id) or parent.deleted:
            raise ValidationException('回复对象不存在或已删除')
    db.add(ImageComment(id=str(data.id), image_id=str(image_id), author_id=str(user.id),
                        parent_id=str(data.parent_id) if data.parent_id else None, body=body))
    try:
        await db.flush()
        from app.services.notification_service import enqueue
        recipients = {str(image.uploaded_by)}
        if data.parent_id: recipients.add(str(parent.author_id))
        recipients.discard(str(user.id))
        for recipient in recipients:
            from app.services.notification_service import project_user
            from app.core.exceptions import AppException
            try: await project_user(db, image.project_id, recipient)
            except AppException: continue
            await enqueue(db, project_id=image.project_id, event_key=f"image-comment:{data.id}",
                recipient_ref=recipient, deliver_in_app=True,
                payload={"kind": "image", "preference_category": "comments", "title": "现场影像收到评论或回复", "image_id": str(image.id)})
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ConflictException('评论正在提交，请按原内容重试')
    return ApiResponse.success(data={'id': str(data.id)})


@router.delete('/{image_id}/comments/{comment_id}')
async def remove_comment(image_id: UUID, comment_id: UUID, db: AsyncSession = Depends(get_db),
                         user: User = Depends(require_permission(Permissions.IMAGES_UPLOAD))):
    await image_access(image_id, user, db)
    row = await db.get(ImageComment, str(comment_id))
    if not row or str(row.image_id) != str(image_id):
        raise NotFoundException('评论不存在')
    if str(row.author_id) != str(user.id):
        raise ForbiddenException('只能删除本人的评论')
    row.deleted = True
    await db.commit()
    return ApiResponse.success(data={'id': str(row.id), 'deleted': True})


@router.get('/{image_id}/usage')
async def usage(image_id: UUID, db: AsyncSession = Depends(get_db),
                user: User = Depends(require_permission(Permissions.IMAGES_VIEW))):
    image = await image_access(image_id, user, db)
    logs = (await db.scalars(select(DailyLog).join(DailyLogImage, DailyLogImage.daily_log_id == DailyLog.id)
                            .where(DailyLogImage.image_id == str(image_id), DailyLog.project_id == image.project_id))).all()
    issues = (await db.scalars(select(Issue).where(Issue.project_id == image.project_id,
                    or_(Issue.discovery_image_id == str(image_id), Issue.rectification_image_id == str(image_id), Issue.review_image_id == str(image_id))))).all()
    return ApiResponse.success(data={'logs': [{'id': str(r.id), 'date': r.date.isoformat(), 'status': r.status.value,
                        'workpoint_id': str(r.workpoint_id), 'task_id': str(r.work_task_id) if r.work_task_id else None} for r in logs],
        'issues': [{'id': str(r.id), 'title': r.title, 'status': r.status.value,
                    'kind': '整改证据' if str(r.rectification_image_id) == str(image_id) else '复查证据' if str(r.review_image_id) == str(image_id) else '发现影像'} for r in issues]})
