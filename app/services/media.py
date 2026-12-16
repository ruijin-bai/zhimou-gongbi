"""现场照片：原件不可改写（sha256 留证），另生成缩略图与发给模型的压缩件。

压缩件去除 EXIF（含 GPS），只把像素发给交融，满足最小数据发送原则。
手机定位（经纬度、精度、地点/部位）另存为结构化字段，随原件留在本地库，不发给模型。
"""
from __future__ import annotations

import hashlib
import io
import re
from collections import OrderedDict
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock

from PIL import ExifTags, Image, ImageOps, UnidentifiedImageError

from ..config import settings
from ..db import insert, now_iso, one

MAX_UPLOAD = 25 * 1024 * 1024
AI_EDGE = 1280
THUMB_EDGE = 420
PURPOSES = ("log", "safety", "rectify", "ticket", "conceal", "talk")
NO_SAFETY_SCAN = ("ticket", "conceal", "talk")   # talk：现场圈讨论组的照片，只是交流，不做隐患识别


class MediaError(ValueError):
    pass


# 只复用解码结论。每次从文件重新取摘要，即使路径、尺寸、修改时间均未改变。
_decoded: OrderedDict[str, tuple[int, int]] = OrderedDict()
_decode_lock = Lock()


def _checked_image(m: dict, edge: int = 0) -> bytes | None:
    """按登记摘要核对原件。edge 非零时从同一份已核字节导出去定位预览。"""
    if not m or not m.get("file") or not isinstance(m.get("sha256"), str) or len(m["sha256"]) != 64:
        return None
    try:
        name = Path(m["file"])
        root = settings.media_dir.resolve(strict=True)
        if name.anchor or ".." in name.parts:
            return None
        path = (root / name).resolve(strict=True)
        if root not in path.parents or not path.is_file():
            return None
        size = path.stat().st_size
        if not 0 < size <= MAX_UPLOAD:
            return None
        with path.open("rb") as f:
            raw = f.read(size + 1)
        sha = hashlib.sha256(raw).hexdigest()
        if len(raw) != size or sha != m["sha256"].lower():
            return None
        with _decode_lock:
            dims = _decoded.get(sha)
        if not dims or edge:
            with Image.open(io.BytesIO(raw)) as img:
                if img.width * img.height > 60_000_000:
                    return None
                img.verify()
            with Image.open(io.BytesIO(raw)) as img:
                img.load()  # JPEG 单靠 verify 不能发现截断，须完整解码
                dims = img.size[::-1] if img.getexif().get(274) in (5, 6, 7, 8) else img.size
                if edge:
                    preview = ImageOps.exif_transpose(img).convert("RGB")
                    preview.thumbnail((edge, edge))
                    buf = io.BytesIO()
                    preview.save(buf, "JPEG", quality=82 if edge == AI_EDGE else 78)
                    raw = buf.getvalue()
            with _decode_lock:
                _decoded[sha] = dims
                if len(_decoded) > 2048:
                    _decoded.popitem(last=False)
        if any(m.get(k) not in (None, n) for k, n in zip(("width", "height"), dims)):
            return None
        return raw
    except (OSError, ValueError, RuntimeError, TypeError, SyntaxError, EOFError, Image.DecompressionBombError):
        return None


def original_bytes(m: dict) -> bytes | None:
    """仅供本地留证核验。原始字节可能含定位，不可直接作预览。"""
    return _checked_image(m)


def original_valid(m: dict) -> bool:
    return original_bytes(m) is not None


def thumbnail_bytes(m: dict, *, full: bool = False) -> bytes | None:
    return _checked_image(m, AI_EDGE if full else THUMB_EDGE)


def parse_geo(lat, lon, acc=None, place: str | None = None) -> dict | None:
    """手机定位入库前校验：经纬度须在有效范围，精度缺失不补零；只有地点文字时保留文字；都没有返回 None。"""
    place = (place or "").strip()[:30]
    try:
        la, lo = float(lat), float(lon)
        ok = -90 <= la <= 90 and -180 <= lo <= 180 and not (la == 0 and lo == 0)
    except (TypeError, ValueError):
        ok = False
    if not ok:
        return {"lat": None, "lon": None, "acc": None, "place": place} if place else None
    try:
        ac = float(acc) if acc not in (None, "") else None
    except (TypeError, ValueError):
        ac = None
    if ac is not None and not (0 <= ac <= 100000):
        ac = None
    return {"lat": round(la, 6), "lon": round(lo, 6), "acc": round(ac) if ac is not None else None, "place": place}


def _gps_from_exif(img: Image.Image) -> dict | None:
    try:
        gps = img.getexif().get_ifd(ExifTags.IFD.GPSInfo)
        def deg(v):
            d, m, sec = (float(x) for x in v)
            return d + m / 60 + sec / 3600
        la, lo = deg(gps[2]), deg(gps[4])
        la = -la if str(gps.get(1, "N")).upper().startswith("S") else la
        lo = -lo if str(gps.get(3, "E")).upper().startswith("W") else lo
        return parse_geo(la, lo)
    except Exception:  # noqa: BLE001 — 没有或损坏的 GPS 信息按“无定位”处理
        return None


def _exif(img: Image.Image) -> tuple[str | None, bool]:
    try:
        exif = img.getexif()
    except Exception:  # noqa: BLE001 — 损坏的 EXIF 不影响照片入库
        return None, False
    taken = None
    sub = exif.get_ifd(ExifTags.IFD.Exif) if hasattr(ExifTags, "IFD") else {}
    original = sub.get(36867) or exif.get(36867)   # DateTimeOriginal
    raw = original or exif.get(306)               # DateTime
    offset_tag = 36881 if original else 36880      # OffsetTimeOriginal / OffsetTime
    offset = str(sub.get(offset_tag) or exif.get(offset_tag) or "").strip()
    if raw:
        try:
            stamp = datetime.strptime(str(raw).strip(), "%Y:%m:%d %H:%M:%S").isoformat(timespec="seconds")
            if not offset or re.fullmatch(r"[+-]\d\d:[0-5]\d", offset):
                taken = _taken_hint(stamp + offset, preserve_future=True)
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


# 严格识别记录精度。禁止截掉错误后缀，也不把日期猜成零点、分钟补成零秒。
_CAPTURE_TIME = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:?[0-5]\d)?"
)


def capture_time(value) -> tuple[datetime, timedelta] | None:
    """返回本次记录可确认的时间和精度。无偏移的旧值沿用服务器本地时间。"""
    if not isinstance(value, str) or not _CAPTURE_TIME.fullmatch(value):
        return None
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is None:
            stamp = stamp.astimezone()
        fraction = re.search(r"\.(\d+)", value)
        if fraction:
            return stamp, timedelta(microseconds=10 ** (6 - len(fraction[1])))
        return stamp, timedelta(seconds=1) if value[16:17] == ":" else timedelta(minutes=1)
    except (ValueError, OSError, OverflowError):
        return None


def _taken_hint(hint: str | None, *, preserve_future=False) -> str | None:
    """保留前端实传秒及偏移。整改时另标时钟异常，不能拿上传时刻覆盖拍摄值。"""
    raw = hint.strip() if isinstance(hint, str) else ""
    parsed = capture_time(raw)
    if not parsed or (not preserve_future and parsed[0] > datetime.now().astimezone() + timedelta(minutes=10)):
        return None
    return raw.replace(" ", "T")


def save_photo(conn, project_id: int, user_id: int, filename: str, raw: bytes, purpose: str = "log",
               taken_hint: str | None = None, geo: dict | None = None, scan: bool = True) -> dict:
    """scan=False：拍摄者选择只上传不识别，记为 skipped，不进安全Agent队列（不会被后台补扫/批量重识别捡走）。"""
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
    taken_at = taken_at or _taken_hint(taken_hint, preserve_future=purpose == "rectify")
    geo = geo or _gps_from_exif(img)
    sha = hashlib.sha256(raw).hexdigest()
    existing = one(conn, """SELECT m.* FROM media m JOIN users u ON u.id=m.uploader_id AND u.project_id=m.project_id
                    AND m.unit_company=u.company AND m.unit_role=u.role
                    WHERE m.project_id=? AND m.sha256=? AND m.uploader_id=?""", (project_id, sha, user_id))
    if existing:
        if not original_valid(existing):
            raise MediaError("同一照片的原件核验失败，已保留原记录，请重新拍摄或核实原件")
        if scan and existing["safety_status"] == "skipped" and purpose in ("log", "safety"):  # 同一张照片这次选了识别
            conn.execute("UPDATE media SET safety_status='pending' WHERE id=?", (existing["id"],))
            return one(conn, "SELECT * FROM media WHERE id=?", (existing["id"],))
        return existing
    day_dir = Path(str(project_id)) / datetime.now().strftime("%Y%m")
    abs_dir = settings.media_dir / day_dir
    abs_dir.mkdir(parents=True, exist_ok=True)
    ext = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}.get(img.format or "", ".jpg")
    orig = day_dir / f"{sha}{ext}"
    path = settings.media_dir / orig
    if settings.media_dir.resolve() not in path.resolve().parents:
        raise MediaError("照片保存目录异常")
    # 不用重复上传修复其他人的原件，避免静默恢复历史验收的效力。
    if path.exists() or one(conn, "SELECT 1 FROM media WHERE file=?", (str(orig),)):
        if not original_valid({"file": str(orig), "sha256": sha}):
            raise MediaError("同名原件核验失败，已保留原记录，请重新拍摄或核实原件")
    else:
        try:
            with path.open("xb") as f:
                f.write(raw)
        except FileExistsError:
            raise MediaError("照片已在上传，请刷新后核对") from None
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
        "geo_lat": geo["lat"] if geo else None, "geo_lon": geo["lon"] if geo else None, "geo_acc": geo["acc"] if geo else None,
        "geo_place": geo["place"] if geo else "", "dhash": dhash(upright), "purpose": purpose if purpose in PURPOSES else "log",
        # 票据/隐蔽验收照片不进安全Agent识别队列
        "safety_status": "na" if purpose in NO_SAFETY_SCAN else "pending" if scan else "skipped",
    })
    return one(conn, "SELECT * FROM media WHERE id=?", (media_id,))


def geo_of(row: dict) -> dict | None:
    """照片/随手记行里的定位；坐标与地点都没有时返回 None（前端显示“未取得定位”，不补默认值）。"""
    place = row.get("geo_place") or ""
    if row.get("geo_lat") is None or row.get("geo_lon") is None:
        return {"lat": None, "lon": None, "acc": None, "place": place} if place else None
    return {"lat": row["geo_lat"], "lon": row["geo_lon"], "acc": row.get("geo_acc"), "place": place}


def late_upload(m: dict) -> bool:
    """即使按最早上传和最晚拍摄计算，也相差超过十分钟才标为补传。"""
    taken = capture_time(m.get("taken_at"))
    received = capture_time(m.get("uploaded_at"))
    return bool(taken and received and received[0] - taken[0] >= timedelta(minutes=10) + taken[1])


def public(m: dict) -> dict:
    """保留拍摄时间、接收时间及可确认的补传标记。"""
    return {"geo": geo_of(m), "id": m["id"], "thumb": f"/api/media/{m['id']}/thumb", "url": f"/api/media/{m['id']}/file",
            "taken_at": m.get("taken_at"), "uploaded_at": m.get("uploaded_at"), "late_upload": late_upload(m),
            "name": m.get("original_name"), "sha256": (m.get("sha256") or "")[:12],
            "log_id": m.get("log_id"), "purpose": m.get("purpose"), "safety_status": m.get("safety_status")}
