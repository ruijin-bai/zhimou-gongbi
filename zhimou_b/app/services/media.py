"""现场照片：原件不可改写（sha256 留证），另生成缩略图与发给模型的压缩件。

压缩件去除 EXIF（含 GPS），只把像素发给交融，满足最小数据发送原则。
"""
from __future__ import annotations

import hashlib
import io
from datetime import datetime
from pathlib import Path

from PIL import ExifTags, Image, ImageOps, UnidentifiedImageError

from ..config import settings
from ..db import insert, now_iso, one

MAX_UPLOAD = 25 * 1024 * 1024
AI_EDGE = 1280
THUMB_EDGE = 420


class MediaError(ValueError):
    pass


def _exif(img: Image.Image) -> tuple[str | None, bool]:
    try:
        exif = img.getexif()
    except Exception:  # noqa: BLE001 — 损坏的 EXIF 不影响照片入库
        return None, False
    taken = None
    sub = exif.get_ifd(ExifTags.IFD.Exif) if hasattr(ExifTags, "IFD") else {}
    raw = sub.get(36867) or exif.get(306)  # DateTimeOriginal / DateTime
    if raw:
        try:
            taken = datetime.strptime(str(raw).strip(), "%Y:%m:%d %H:%M:%S").isoformat(timespec="minutes")
        except ValueError:
            taken = None
    has_gps = bool(exif.get_ifd(ExifTags.IFD.GPSInfo)) if hasattr(ExifTags, "IFD") else False
    return taken, has_gps


def dhash(img: Image.Image) -> str:
    """64 位差值哈希：识别同一张照片被重复/跨日使用（压缩、缩放后仍相近）。"""
    small = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    px = small.tobytes()
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (1 if px[row * 9 + col] > px[row * 9 + col + 1] else 0)
    return f"{bits:016x}"


def hamming(a: str | None, b: str | None) -> int:
    if not a or not b:
        return 64
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def save_photo(conn, project_id: int, user_id: int, filename: str, raw: bytes, purpose: str = "log") -> dict:
    if not raw:
        raise MediaError("空文件")
    if len(raw) > MAX_UPLOAD:
        raise MediaError("单张照片不超过 25MB")
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except (UnidentifiedImageError, OSError):
        raise MediaError("无法识别的图片格式（支持 JPG/PNG/WEBP/HEIC 转出的 JPG）") from None
    if img.width * img.height > 60_000_000:
        raise MediaError("图片像素过大")
    taken_at, has_gps = _exif(img)
    sha = hashlib.sha256(raw).hexdigest()
    existing = one(conn, "SELECT * FROM media WHERE project_id=? AND sha256=? AND uploader_id=?", (project_id, sha, user_id))
    if existing:
        return existing
    day_dir = Path(str(project_id)) / datetime.now().strftime("%Y%m")
    abs_dir = settings.media_dir / day_dir
    abs_dir.mkdir(parents=True, exist_ok=True)
    ext = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}.get(img.format or "", ".jpg")
    orig = day_dir / f"{sha}{ext}"
    if not (settings.media_dir / orig).exists():
        (settings.media_dir / orig).write_bytes(raw)
    upright = ImageOps.exif_transpose(img).convert("RGB")
    ai_img = upright.copy()
    ai_img.thumbnail((AI_EDGE, AI_EDGE))
    ai_rel = day_dir / f"{sha}_ai.jpg"
    ai_img.save(settings.media_dir / ai_rel, "JPEG", quality=82)  # 新建图像不带 EXIF
    th = upright.copy()
    th.thumbnail((THUMB_EDGE, THUMB_EDGE))
    th_rel = day_dir / f"{sha}_t.jpg"
    th.save(settings.media_dir / th_rel, "JPEG", quality=78)
    media_id = insert(conn, "media", {
        "project_id": project_id, "uploader_id": user_id, "sha256": sha, "file": str(orig), "ai_file": str(ai_rel),
        "thumb": str(th_rel), "original_name": (filename or "")[:120], "width": upright.width, "height": upright.height,
        "taken_at": taken_at, "has_gps": 1 if has_gps else 0, "uploaded_at": now_iso(),
        "dhash": dhash(upright), "purpose": purpose if purpose in ("log", "safety", "rectify") else "log",
    })
    return one(conn, "SELECT * FROM media WHERE id=?", (media_id,))


def public(m: dict) -> dict:
    return {"id": m["id"], "thumb": f"/api/media/{m['id']}/thumb", "url": f"/api/media/{m['id']}/file",
            "taken_at": m.get("taken_at"), "name": m.get("original_name"), "sha256": m["sha256"][:12],
            "log_id": m.get("log_id"), "purpose": m.get("purpose"), "safety_status": m.get("safety_status")}
