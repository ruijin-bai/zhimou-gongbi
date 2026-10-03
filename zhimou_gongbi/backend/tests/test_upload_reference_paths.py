"""Copied-instance path isolation using synthetic directories only."""
import asyncio
import os
from pathlib import Path

import pytest

from app.config import settings
from app.core.upload_paths import upload_reference_path, validate_upload_relocation
from app.services.file_storage_service import LocalFileStorage


@pytest.fixture
def roots(tmp_path, monkeypatch):
    original, copied = tmp_path / 'original', tmp_path / 'copied'
    original.mkdir(); copied.mkdir()
    monkeypatch.setattr(settings, 'UPLOAD_REFERENCE_ROOT', str(original))
    monkeypatch.setattr(settings, 'UPLOAD_DIR', str(copied))
    return original, copied


@pytest.mark.parametrize('style', ['absolute','slashes','relative','upload_alias','root_name_alias','current_copy'])
def test_declared_reference_locates_only_copy(roots, style):
    original, copied = roots
    (copied/'section').mkdir()
    physical = copied/'section'/'工程.png'; physical.write_bytes(b'SYNTHETIC-COPY')
    raw = {'absolute':str(original/'section'/'工程.png'), 'slashes':str(original/'section'/'工程.png').replace('\\','/'),
        'relative':'section/工程.png','upload_alias':'/uploads/section/工程.png',
        'root_name_alias':'original/section/工程.png','current_copy':str(physical)}[style]
    assert upload_reference_path(raw) == str(physical.resolve())
    assert raw != str(physical) or style == 'current_copy'


@pytest.mark.parametrize('raw', ['../escape.png','uploads/../escape.png','section/../../escape.png',
    'C:drive-relative.png','//server/share/photo.png','\\\\server\\share\\photo.png',
    'https://example.invalid/photo.png','section/file.png:stream','section/NUL.png','section/file.','section/file ',
    'section/\x00photo.png','section/\nphoto.png','uploads',''])
def test_invalid_reference_never_resolves(roots, raw):
    assert upload_reference_path(raw) is None


def test_missing_copy_does_not_use_existing_original(roots):
    original, copied = roots
    old = original/'only-original.png'; old.write_bytes(b'SYNTHETIC-ORIGINAL')
    located = upload_reference_path(str(old))
    assert located == str(copied/'only-original.png') and not Path(located).exists()
    assert old.read_bytes() == b'SYNTHETIC-ORIGINAL'


def test_other_absolute_root_and_prefix_collision_are_rejected(roots):
    original, _ = roots
    assert upload_reference_path(str(original.with_name('original-other')/'photo.png')) is None


def test_source_is_lexical_only_never_stat_or_resolved(roots, monkeypatch):
    original, copied = roots
    old_stat, old_resolve = Path.stat, Path.resolve
    def guard_stat(self, *a, **kw):
        if self == original or original in self.parents: raise AssertionError('historical root inspected')
        return old_stat(self,*a,**kw)
    def guard_resolve(self,*a,**kw):
        if self == original or original in self.parents: raise AssertionError('historical root resolved')
        return old_resolve(self,*a,**kw)
    monkeypatch.setattr(Path,'stat',guard_stat); monkeypatch.setattr(Path,'resolve',guard_resolve)
    validate_upload_relocation()
    assert upload_reference_path(str(original/'missing.png')) == str(copied/'missing.png')


@pytest.mark.parametrize('target', ['same','child','parent','missing','relative'])
def test_bad_target_refused_before_storage_constructor(roots, monkeypatch, target):
    original, copied = roots
    value = {'same':original,'child':original/'nested','parent':original.parent,'missing':copied/'absent','relative':Path('relative')}[target]
    monkeypatch.setattr(settings,'UPLOAD_DIR',str(value))
    with pytest.raises(RuntimeError,match='上传副本定位配置无效'): LocalFileStorage()
    assert not (copied/'absent').exists()


def test_hardlink_to_original_refused(roots):
    original, copied = roots
    old=original/'shared.png'; old.write_bytes(b'SYNTHETIC-ORIGINAL')
    os.link(old,copied/'shared.png')
    assert upload_reference_path(str(old)) is None
    assert old.read_bytes()==b'SYNTHETIC-ORIGINAL'


def test_junction_component_refused(roots, monkeypatch):
    original,copied=roots
    old=getattr(Path,'is_junction',lambda p: False)
    monkeypatch.setattr(Path,'is_junction',lambda p: p==copied/'linked' or old(p),raising=False)
    assert upload_reference_path(str(original/'linked'/'photo.png')) is None


def test_copy_delete_and_new_upload_leave_original_intact(roots):
    original,copied=roots
    old=original/'photo.png'; old.write_bytes(b'SYNTHETIC-ORIGINAL')
    (copied/'photo.png').write_bytes(b'SYNTHETIC-COPY')
    storage=LocalFileStorage()
    async def exercise():
        await storage.delete_file(str(old))
        uploaded=await storage.save_file(b'SYNTHETIC-NEW','new.png','部位','2026-10-03')
        assert Path(uploaded).is_relative_to(copied) and Path(uploaded).read_bytes()==b'SYNTHETIC-NEW'
        with pytest.raises(OSError): await storage.save_file(b'NO','new.png','部位','../../escape')
    asyncio.run(exercise())
    assert not (copied/'photo.png').exists() and old.read_bytes()==b'SYNTHETIC-ORIGINAL'


def test_default_mode_preserves_legacy_locator_behavior(monkeypatch):
    monkeypatch.setattr(settings,'UPLOAD_REFERENCE_ROOT',None)
    for raw in [None,'','relative.png','D:/historical/photo.png']:
        assert upload_reference_path(raw)==raw
    validate_upload_relocation()


def test_invalid_relocation_refused_before_main_database_startup(roots,monkeypatch):
    from app.main import app, lifespan
    import app.database as database
    calls=[]
    async def reject_database():
        calls.append('database')
        raise AssertionError('database startup attempted')
    monkeypatch.setattr(settings,'UPLOAD_REFERENCE_ROOT','')
    monkeypatch.setattr(database,'init_db',reject_database)
    async def exercise():
        with pytest.raises(RuntimeError,match='上传副本定位配置无效'):
            async with lifespan(app): pass
    asyncio.run(exercise())
    assert calls==[]
