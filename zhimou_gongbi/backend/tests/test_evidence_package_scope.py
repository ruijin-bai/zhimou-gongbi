"""隔离内存库及合成文件：已审核台账导出范围、截点、缺项与文件变更。"""
import asyncio
import hashlib
import io
import json
import zipfile
from datetime import date, datetime

import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
import app.models  # noqa: F401
from app.database import Base
from app.config import settings
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.image import SiteImage
from app.services.export_service import ExportService
from app.core.exceptions import ValidationException


def test_approved_package_matches_scope_and_discloses_missing_files(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, 'UPLOAD_DIR', str(tmp_path))
    async def run():
        engine = create_async_engine('sqlite+aiosqlite:///:memory:')
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with async_sessionmaker(engine, expire_on_commit=False)() as db:
                project = Project(name='Synthetic package', code='SYN-PACKAGE')
                user = User(username='synthetic', password_hash='unused', full_name='Synthetic', role=UserRole.admin)
                db.add_all([project, user]); await db.flush()
                point = Workpoint(project_id=project.id, name='Synthetic part', code='PART')
                db.add(point); await db.flush()
                logs = []
                for status, published in [(DailyLogStatus.submitted, datetime(2026, 10, 1)), (DailyLogStatus.draft, None), (DailyLogStatus.submitted, datetime(2026, 10, 3)), (DailyLogStatus.submitted, None)]:
                    log = DailyLog(project_id=project.id, workpoint_id=point.id, created_by=user.id, date=date(2026, 10, 1), status=status, output_value_published_at=published, process='Synthetic only', source_kind='synthetic')
                    db.add(log); logs.append(log)
                await db.flush()
                ids = []
                for name, actual, expected in [('intact.bin', b'original', b'original'), ('changed.bin', b'changed', b'original'), ('missing.bin', None, b'original')]:
                    path = tmp_path / name
                    if actual is not None: path.write_bytes(actual)
                    image = SiteImage(project_id=project.id, workpoint_id=point.id, uploaded_by=user.id, file_path=str(path), original_filename=name, content_sha256=hashlib.sha256(expected).hexdigest(), source_kind='synthetic')
                    db.add(image); await db.flush(); ids.append(str(image.id))
                    db.add(DailyLogImage(daily_log_id=logs[0].id, image_id=image.id))
                await db.commit()
                payload = await ExportService.export_evidence_package(str(project.id), db, str(point.id), date(2026, 10, 1), date(2026, 10, 1), record_scope='approved_records', fact_cutoff=datetime(2026, 10, 2, 23, 59, 59, 999999))
                with zipfile.ZipFile(io.BytesIO(payload)) as package:
                    manifest = json.loads(package.read('manifest.json'))
                    assert [row['id'] for row in manifest['daily_logs']] == [str(logs[0].id)]
                    assert manifest['issues'] == []
                    assert manifest['frozen'] is False
                    assert manifest['fact_cutoff'] == '2026-10-02T23:59:59.999999'
                    assert {row['source_id'] for row in manifest['missing']} == set(ids[1:])
                    assert len([name for name in package.namelist() if name.startswith('images/')]) == 1
                    record = json.loads(package.read(f'records/{logs[0].id}.json'))
                    assert record['process'] == 'Synthetic only'
                    for row in manifest['file_mapping']:
                        if row['packaged']: assert hashlib.sha256(package.read(row['archive_path'])).hexdigest() == row['sha256']
                legacy = await ExportService.export_evidence_package(str(project.id), db)
                with zipfile.ZipFile(io.BytesIO(legacy)) as package:
                    assert len(json.loads(package.read('manifest.json'))['daily_logs']) == 4
                with pytest.raises(ValidationException):
                    await ExportService.export_evidence_package(str(project.id), db, fact_cutoff=datetime(2026, 10, 1))
                with pytest.raises(ValidationException):
                    await ExportService.export_evidence_package(str(project.id), db, date_from=date(2026, 10, 2), date_to=date(2026, 10, 1))
        finally:
            await engine.dispose()
    asyncio.run(run())
