"""Field-record sync, scoped downloads and explicit draft/issue references."""
import hashlib
import io
import json
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated
from fastapi import APIRouter, Depends, Form, File, UploadFile, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import settings
from app.dependencies import get_db
from app.core.permissions import assert_project_access, require_permission
from app.core.exceptions import ForbiddenException, NotFoundException, ConflictException, ValidationException
from app.core.upload_paths import upload_reference_path
from app.models.scene_record import SceneRecord, SceneRecordImage, SceneRecordLink
from app.models.image import SiteImage
from app.models.daily_log import DailyLog
from app.models.issue import Issue
from app.models.workpoint import Workpoint
from app.models.user import User
from app.schemas.common import ApiResponse
from app.services.notification_service import mutation_savepoint

router = APIRouter()
class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')
    project_id: uuid.UUID
    workpoint_id: uuid.UUID
    title: str = Field(max_length=100)
    note: str = Field(max_length=2000)
    recorded_at: datetime
    record_date: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    image_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30)
class LinkInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: str = Field(pattern='^(daily|issue)$')
    target_id: uuid.UUID

async def scoped(db, user, record_id):
    row = await db.get(SceneRecord, str(record_id))
    if not row: raise NotFoundException('现场记录不存在')
    await assert_project_access(user, str(row.project_id), db)
    return row

async def output(db, row):
    ids = list(await db.scalars(select(SceneRecordImage.image_id).where(SceneRecordImage.record_id == row.id)))
    images = list(await db.scalars(select(SiteImage).where(SiteImage.id.in_(ids)))) if ids else []
    links = list(await db.scalars(select(SceneRecordLink).where(SceneRecordLink.record_id == row.id)))
    return {'id': str(row.id), 'project_id': str(row.project_id), 'owner_id': str(row.owner_id),
        'workpoint_id': str(row.workpoint_id), 'title': row.title, 'note': row.note,
        'recorded_at': row.recorded_at.isoformat() + 'Z', 'record_date': row.record_date,
        'content_sha256': row.content_sha256,
        'images': [{'id': str(i.id), 'name': i.original_filename, 'type': i.file_type} for i in images],
        'documents': [{k: v for k, v in d.items() if k != 'path'} for d in row.documents],
        'links': [{'kind': 'daily' if l.daily_log_id else 'issue', 'target_id': str(l.daily_log_id or l.issue_id)} for l in links]}

@router.get('')
async def records(project_id: uuid.UUID, daily_log_id: uuid.UUID | None = None, issue_id: uuid.UUID | None = None,
                  page: int = Query(1, ge=1), db: AsyncSession = Depends(get_db),
                  user: User = Depends(require_permission('images:view'))):
    await assert_project_access(user, str(project_id), db)
    query = select(SceneRecord).where(SceneRecord.project_id == str(project_id))
    if daily_log_id or issue_id:
        query = query.join(SceneRecordLink, SceneRecordLink.record_id == SceneRecord.id)
        if daily_log_id: query = query.where(SceneRecordLink.daily_log_id == str(daily_log_id))
        if issue_id: query = query.where(SceneRecordLink.issue_id == str(issue_id))
    else: query = query.where(SceneRecord.owner_id == user.id)
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    rows = list(await db.scalars(query.order_by(SceneRecord.created_at.desc(), SceneRecord.id).offset((page-1)*30).limit(30)))
    return ApiResponse.success(data={'items': [await output(db, row) for row in rows], 'total': total})

@router.get('/{record_id}')
async def detail(record_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_permission('images:view'))):
    return ApiResponse.success(data=await output(db, await scoped(db, user, record_id)))

@router.put('/{record_id}')
async def sync(record_id: uuid.UUID, record: Annotated[str, Form()], files: list[UploadFile] = File(default=[]),
               db: AsyncSession = Depends(get_db), user: User = Depends(require_permission('images:upload'))):
    try: data = Input.model_validate_json(record)
    except ValueError: raise ValidationException('现场记录格式不正确') from None
    try: datetime.strptime(data.record_date, '%Y-%m-%d')
    except ValueError: raise ValidationException('记录日期无效') from None
    await assert_project_access(user, str(data.project_id), db)
    wp = await db.get(Workpoint, str(data.workpoint_id))
    if not wp or str(wp.project_id) != str(data.project_id): raise ValidationException('施工部位不属于当前项目')
    if len(files) + len(data.image_ids) > 30: raise ValidationException('每条记录最多30个附件')
    if len(set(data.image_ids)) != len(data.image_ids): raise ValidationException('影像引用重复')
    for image_id in data.image_ids:
        image = await db.get(SiteImage, str(image_id))
        if not image or str(image.project_id) != str(data.project_id) or str(image.workpoint_id) != str(data.workpoint_id) or str(image.uploaded_by) != str(user.id):
            raise ForbiddenException('附件账号、项目或部位不一致')
        if not image.capture_time or image.capture_time.date().isoformat() != data.record_date:
            raise ValidationException('影像日期与记录日期不一致')
    documents, contents = [], []
    for file in files:
        name = Path(file.filename or '').name
        ext = Path(name).suffix.lower()
        content = await file.read(50*1024*1024 + 1)
        if not content or len(content) > 50*1024*1024: raise ValidationException('资料必须非空且不超过50MB')
        valid = ext == '.pdf' and content.startswith(b'%PDF-') or ext == '.doc' and content.startswith(bytes.fromhex('D0CF11E0A1B11AE1'))
        if ext == '.docx':
            try:
                with zipfile.ZipFile(io.BytesIO(content)) as package: valid = 'word/document.xml' in package.namelist() and '[Content_Types].xml' in package.namelist()
            except zipfile.BadZipFile: valid = False
        if not valid: raise ValidationException('仅支持文件内容有效的Word或PDF资料')
        digest = hashlib.sha256(content).hexdigest()
        documents.append({'id': str(len(documents)), 'name': name, 'bytes': len(content), 'sha256': digest, 'type': ext[1:]})
        contents.append(content)
    if not data.note.strip() and not data.image_ids and not documents: raise ValidationException('记录不能为空')
    payload = data.model_dump(mode='json')
    digest = hashlib.sha256(json.dumps({'record': payload, 'documents': documents}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    existing = await db.get(SceneRecord, str(record_id))
    if existing:
        if str(existing.owner_id) != str(user.id) or str(existing.project_id) != str(data.project_id): raise ForbiddenException('记录不属于当前账号或项目')
        if existing.content_sha256 != digest: raise ConflictException('服务器记录已存在且内容不同，请保留原记录并另存新版本')
        return ApiResponse.success(data=await output(db, existing))
    paths = []
    try:
        async with mutation_savepoint(db):
            row = SceneRecord(id=str(record_id), project_id=str(data.project_id), owner_id=user.id,
                workpoint_id=str(data.workpoint_id), title=data.title or '现场记录', note=data.note,
                recorded_at=data.recorded_at.astimezone(timezone.utc).replace(tzinfo=None) if data.recorded_at.tzinfo else data.recorded_at,
                record_date=data.record_date, content_sha256=digest, documents=[])
            db.add(row); await db.flush()
            folder = Path(settings.UPLOAD_DIR).resolve() / 'scene-documents' / str(record_id) / uuid.uuid4().hex
            if contents: folder.mkdir(parents=True, exist_ok=False)
            for doc, content in zip(documents, contents):
                path = folder / (doc['id'] + '.' + doc['type'])
                path.write_bytes(content); paths.append(path); doc['path'] = str(path)
            row.documents = documents
            db.add_all(SceneRecordImage(record_id=row.id, image_id=str(i)) for i in data.image_ids)
            await db.flush()
    except Exception as exc:
        for path in paths: path.unlink(missing_ok=True)
        if isinstance(exc, IntegrityError): raise ConflictException('并发同步冲突，请按原记录重试') from exc
        raise
    return ApiResponse.success(data=await output(db, row))

@router.get('/{record_id}/files/{file_id}')
async def file(record_id: uuid.UUID, file_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(require_permission('images:view'))):
    row = await scoped(db, user, record_id)
    doc = next((d for d in row.documents if d['id'] == file_id), None)
    path = upload_reference_path(doc['path']) if doc else None
    if not path or not Path(path).is_file(): raise NotFoundException('资料不存在')
    if hashlib.sha256(Path(path).read_bytes()).hexdigest() != doc['sha256']: raise ConflictException('资料内容校验失败')
    return FileResponse(path, filename=doc['name'], media_type='application/pdf' if doc['type'] == 'pdf' else 'application/octet-stream')

@router.post('/{record_id}/links')
async def link(record_id: uuid.UUID, data: LinkInput, db: AsyncSession = Depends(get_db), user: User = Depends(require_permission('images:upload'))):
    row = await scoped(db, user, record_id)
    if str(row.owner_id) != str(user.id): raise ForbiddenException('仅记录本人可建立引用')
    column = SceneRecordLink.daily_log_id if data.kind == 'daily' else SceneRecordLink.issue_id
    target = await db.scalar(select(DailyLog if data.kind == 'daily' else Issue).where((DailyLog.id if data.kind == 'daily' else Issue.id) == str(data.target_id)).with_for_update())
    if not target or str(target.project_id) != str(row.project_id) or str(target.workpoint_id) != str(row.workpoint_id): raise ForbiddenException('关联目标项目或部位不一致')
    previous = await db.scalar(select(SceneRecordLink).where(SceneRecordLink.record_id == row.id, column == str(data.target_id)))
    if previous: return ApiResponse.success(data=await output(db, row))
    if data.kind == 'daily':
        if str(target.created_by) != str(user.id): raise ForbiddenException('只能引用到本人日报')
        if target.status.value not in ('draft', 'returned'): raise ConflictException('日报已提交，不能追加附件引用')
        if target.date.isoformat() != row.record_date: raise ValidationException('记录日期与日报不一致')
        from app.models.daily_log import DailyLogImage
        scene_images = set(await db.scalars(select(SceneRecordImage.image_id).where(SceneRecordImage.record_id == row.id)))
        diary_images = set(await db.scalars(select(DailyLogImage.image_id).where(DailyLogImage.daily_log_id == target.id)))
        if not scene_images.issubset(diary_images): raise ValidationException('请先将记录影像明确引用到本日报，再关联现场记录')
    else:
        if target.status.value == 'closed': raise ConflictException('事项已闭合，不能追加资料')
        if str(target.owner_id) != str(user.id) and str(target.created_by) != str(user.id): raise ForbiddenException('仅责任人或登记人可引用事项')
    try:
        async with mutation_savepoint(db):
            db.add(SceneRecordLink(record_id=row.id, actor_id=user.id,
                daily_log_id=str(data.target_id) if data.kind == 'daily' else None,
                issue_id=str(data.target_id) if data.kind == 'issue' else None))
            await db.flush()
    except IntegrityError as exc: raise ConflictException('关联已被并发保存，请重新读取') from exc
    return ApiResponse.success(data=await output(db, row))
