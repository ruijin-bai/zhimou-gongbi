"""Real files + isolated SQLite + registered ASGI routes, synthetic only.

No dotenv/business DB/App lifespan/model network. Historical bytes deliberately
diverge from the copy; every read must still use the copy and preserve DB hashes.
"""
import asyncio
from contextlib import asynccontextmanager
from datetime import date, datetime
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
import uuid
import zipfile

import httpx
from fastapi import FastAPI
from PIL import Image
import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app import models
from app.api import images as image_api
from app.config import settings
from app.core.exceptions import AppException, app_exception_handler
from app.database import Base
from app.dependencies import get_current_user, get_db
from app.models.image import SiteImage
from app.models.project import Project
from app.models.report import WeeklyReport
from app.models.report_source import ReportSource
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.services.export_service import ExportService
from app.services.file_storage_service import LocalFileStorage
from app.services.joint_evidence_service import _read_image
from app.services.report_ledger_service import content_digest, record_payload
from app.services.report_service import _image_on_disk
from app.services.report_source_service import ReportSourceService


def png(colour):
    buffer=io.BytesIO(); Image.new('RGB',(2,2),colour).save(buffer,format='PNG')
    return buffer.getvalue()


@asynccontextmanager
async def world(tmp_path, monkeypatch):
    original,copied=tmp_path/'historical',tmp_path/'copied'
    original.mkdir(); copied.mkdir()
    first,diverged=png('blue'),png('red')
    for folder in [original,copied]:
        (folder/'photo.png').write_bytes(first); (folder/'thumb.png').write_bytes(first)
    monkeypatch.setattr(settings,'UPLOAD_REFERENCE_ROOT',str(original))
    monkeypatch.setattr(settings,'UPLOAD_DIR',str(copied))
    engine=create_async_engine('sqlite+aiosqlite:///:memory:')
    async with engine.begin() as conn: await conn.run_sync(Base.metadata.create_all)
    factory=async_sessionmaker(engine,expire_on_commit=False)
    try:
        async with factory() as db:
            user=User(username='SYN-'+uuid.uuid4().hex,password_hash='synthetic-unused',full_name='合成管理员',role=UserRole.admin)
            project=Project(name='合成复制定位项目',code='SYN-'+uuid.uuid4().hex)
            db.add_all([user,project]); await db.flush()
            wp=Workpoint(project_id=project.id,name='合成部位',code='SYN-'+uuid.uuid4().hex)
            db.add(wp); await db.flush()
            image=SiteImage(project_id=project.id,workpoint_id=wp.id,uploaded_by=user.id,
                file_path=str(original/'photo.png'),thumbnail_path=str(original/'thumb.png'),
                original_filename='photo.png',file_type='png',file_size=len(first),source_kind='synthetic',
                content_sha256=hashlib.sha256(first).hexdigest(),created_at=datetime(2026,10,1,10),capture_time=datetime(2026,10,1,10))
            report=WeeklyReport(project_id=project.id,week_start=date(2026,9,28),week_end=date(2026,10,4))
            db.add_all([image,report]); await db.flush()
            frozen=record_payload(image)
            source=ReportSource(project_id=project.id,report_kind='weekly',report_id=report.id,
                source_kind='image',source_id=image.id,content_sha256=image.content_sha256,
                file_path=image.file_path,note=json.dumps({'snapshot':frozen,'snapshot_sha256':content_digest(frozen)},ensure_ascii=False))
            db.add(source); await db.commit()
            frozen_image=content_digest(record_payload(image)); frozen_source=content_digest(record_payload(source))
            # The old file now disagrees with the report. Reading it would fail.
            (original/'photo.png').write_bytes(diverged); (original/'thumb.png').write_bytes(diverged)
            yield SimpleNamespace(db=db,image=image,source=source,report=report,user=user,project=project,wp=wp,
                original=original,copied=copied,first=first,diverged=diverged,
                frozen_image=frozen_image,frozen_source=frozen_source)
    finally:
        await engine.dispose()


@pytest.mark.parametrize('state,verdict',[('valid','intact'),('changed','changed'),('missing','changed')])
def test_frozen_metadata_and_integrity_use_copy(tmp_path,monkeypatch,state,verdict):
    async def scenario():
        async with world(tmp_path,monkeypatch) as w:
            if state=='changed': (w.copied/'photo.png').write_bytes(w.diverged)
            if state=='missing': (w.copied/'photo.png').unlink()
            result=await ReportSourceService.verify_integrity(w.db,report_kind='weekly',report_id=w.report.id)
            assert result['verdict']==verdict, result
            assert content_digest(record_payload(w.image))==w.frozen_image
            assert content_digest(record_payload(w.source))==w.frozen_source
            assert w.image.file_path==str(w.original/'photo.png')
            assert (w.original/'photo.png').read_bytes()==w.diverged
    asyncio.run(scenario())


def test_registered_image_http_serves_copy_then_404_without_fallback(tmp_path,monkeypatch):
    async def scenario():
        async with world(tmp_path,monkeypatch) as w:
            api=FastAPI(); api.include_router(image_api.router,prefix='/images')
            api.add_exception_handler(AppException,app_exception_handler)
            async def db_dependency(): yield w.db
            async def user_dependency(): return w.user
            api.dependency_overrides[get_db]=db_dependency
            api.dependency_overrides[get_current_user]=user_dependency
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api),base_url='http://synthetic.invalid') as client:
                for kind in ['file','thumbnail']:
                    response=await client.get(f'/images/{w.image.id}/{kind}')
                    assert response.status_code==200 and response.content==w.first
                await LocalFileStorage().delete_file(w.image.file_path)
                response=await client.get(f'/images/{w.image.id}/file')
                assert response.status_code==404 and (w.original/'photo.png').read_bytes()==w.diverged
                assert content_digest(record_payload(w.image))==w.frozen_image
    asyncio.run(scenario())


def test_report_package_keeps_frozen_logical_path_and_uses_copy_bytes(tmp_path,monkeypatch):
    async def scenario():
        async with world(tmp_path,monkeypatch) as w:
            payload=await ExportService.export_report_package(w.report.id,'weekly',w.db)
            with zipfile.ZipFile(io.BytesIO(payload)) as package:
                name=f'images/{w.image.id}.png'
                assert package.read(name)==w.first
                manifest=json.loads(package.read('manifest.json'))
                assert manifest['integrity']['verdict']=='intact'
                mapping=next(m for m in manifest['file_mapping'] if m.get('source_id')==str(w.image.id))
                assert mapping['source_path']==str(w.original/'photo.png') and mapping['packaged']
            assert content_digest(record_payload(w.image))==w.frozen_image
            assert content_digest(record_payload(w.source))==w.frozen_source
    asyncio.run(scenario())


def test_joint_read_and_report_existence_use_copy_without_mutation(tmp_path,monkeypatch):
    async def scenario():
        async with world(tmp_path,monkeypatch) as w:
            log_id=str(uuid.uuid4())
            context={'project_id':str(w.project.id),'daily_log_id':log_id,'as_of':'2026-10-01',
                'sources':[{'source_kind':'daily_log','source_id':log_id,'data':{'workpoint_id':str(w.wp.id)}}]}
            result=_read_image(w.image,context,datetime(2026,10,2))
            assert w.first in result or (isinstance(result,dict) and result.get('bytes')==w.first), type(result)
            assert _image_on_disk(w.image)
            (w.copied/'photo.png').unlink(); (w.copied/'thumb.png').unlink()
            assert not _image_on_disk(w.image) and (w.original/'photo.png').exists()
            assert content_digest(record_payload(w.image))==w.frozen_image
    asyncio.run(scenario())


def test_recognition_provider_receives_copy_path_and_bytes(tmp_path,monkeypatch):
    from app.ai.factory import AIServiceFactory
    from app.services.recognition_service import RecognitionService
    from tests.test_recognition_methods import SyntheticProvider
    async def scenario():
        async with world(tmp_path,monkeypatch) as w:
            provider=SyntheticProvider()
            monkeypatch.setattr(AIServiceFactory,'get_active_provider',lambda:provider)
            await RecognitionService.recognize_single(str(w.image.id),w.db,w.user)
            assert len(provider.vision)==1 and provider.vision[0]['bytes']==w.first
            assert Path(provider.vision[0]['path'])==w.copied/'photo.png'
            assert w.image.file_path==str(w.original/'photo.png')
            assert (w.original/'photo.png').read_bytes()==w.diverged
    asyncio.run(scenario())
