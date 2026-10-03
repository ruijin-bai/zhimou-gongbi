"""Locate copied uploads without rewriting frozen database evidence.

Relocation is explicit and opt-in. The historical root is parsed lexically and
never inspected. Invalid or missing references never fall back to that root.
"""
from pathlib import Path, PurePosixPath, PureWindowsPath
import re

from app.config import settings


def _lexical(raw):
    if not isinstance(raw, str) or not raw or any(ord(c) < 32 for c in raw):
        raise ValueError('Invalid upload reference')
    value = raw.replace('\\', '/')
    if value.startswith('//') or any(p == '..' for p in value.split('/')):
        raise ValueError('Invalid upload reference')
    path = PureWindowsPath(value) if re.match(r'^[A-Za-z]:', value) else PurePosixPath(value)
    if isinstance(path, PureWindowsPath) and not path.is_absolute():
        raise ValueError('Drive-relative upload reference')
    return path


def _roots():
    source = _lexical(settings.UPLOAD_REFERENCE_ROOT)
    if not source.is_absolute() or source == type(source)(source.anchor):
        raise ValueError('Historical upload root must be bounded and absolute')
    target = Path(settings.UPLOAD_DIR)
    if not target.is_absolute() or target == Path(target.anchor):
        raise ValueError('Copied upload root must be bounded and absolute')
    target_lexical = _lexical(str(target))
    if type(source) is type(target_lexical) and (source.is_relative_to(target_lexical) or target_lexical.is_relative_to(source)):
        raise ValueError('Historical and copied upload roots must not overlap')
    for part in (target, *target.parents):
        if part.is_symlink() or getattr(part, 'is_junction', lambda: False)():
            raise ValueError('Copied upload root must not contain links')
    if not target.is_dir():
        raise ValueError('Copied upload root must already exist')
    return source, target.resolve()


def validate_upload_relocation():
    """Run before DB/App startup. Never stat or resolve the historical root."""
    if settings.UPLOAD_REFERENCE_ROOT is not None:
        try:
            _roots()
        except (OSError, ValueError, RuntimeError):
            raise RuntimeError('上传副本定位配置无效；未启动应用或访问历史文件') from None


def upload_reference_path(raw):
    """Return a physical copied path, or None; default mode preserves old behavior."""
    if settings.UPLOAD_REFERENCE_ROOT is None:
        return raw
    if not raw:
        return None
    try:
        source, target = _roots()
        path = _lexical(raw)
        target_lexical = _lexical(str(target))
        if path.is_absolute():
            if type(path) is type(target_lexical) and path.is_relative_to(target_lexical):
                relative = path.relative_to(target_lexical)
            elif type(path) is type(source) and path.is_relative_to(source):
                relative = path.relative_to(source)
            elif isinstance(path, PurePosixPath) and path.parts[:2] == ('/', 'uploads'):
                relative = PurePosixPath(*path.parts[2:])
            else:
                return None
        else:
            parts = path.parts
            if parts and parts[0].casefold() in {'uploads', source.name.casefold()}:
                parts = parts[1:]
            relative = PurePosixPath(*parts)
        if not relative.parts or any(':' in p or p.endswith(('.', ' ')) or re.fullmatch(r'(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', p, re.I) for p in relative.parts):
            return None
        supplied = target.joinpath(*relative.parts)
        for part in (supplied, *supplied.parents):
            if part == target:
                break
            if part.is_symlink() or getattr(part, 'is_junction', lambda: False)():
                return None
        resolved = supplied.resolve()
        if not resolved.is_relative_to(target) or resolved == target:
            return None
        if resolved.exists() and (not resolved.is_file() or resolved.stat().st_nlink != 1):
            return None
        return str(resolved)
    except (OSError, ValueError, RuntimeError, TypeError):
        return None
