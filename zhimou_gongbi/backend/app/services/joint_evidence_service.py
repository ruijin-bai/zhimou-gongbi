"""本日报授权原件的有界冻结；摘要不是工程真实性或原件认证结论。"""
import hashlib
import io
import os
import re
import stat
import tempfile
import warnings
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from sqlalchemy import select

from app.ai.base_provider import (
    MAX_JOINT_IMAGES, MAX_JOINT_IMAGE_BYTES, MAX_JOINT_TOTAL_BYTES, MAX_JOINT_IMAGE_PIXELS,
)
from app.config import settings
from app.core.upload_paths import upload_reference_path
from app.models.image import SiteImage
from app.services.report_ledger_service import content_digest


class JointImagesUnavailable(ValueError):
    """面向用户只显示固定分类消息，不传播路径或原件内容。"""


@dataclass
class FrozenJointImages:
    images: list[dict]
    sources: list[dict]
    limits: list[str]


def _utc(value):
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value


def _read_image(row, context, cutoff):
    if str(row.project_id) != context["project_id"]:
        raise JointImagesUnavailable("影像项目不匹配")
    current = next(source for source in context["sources"] if source["source_kind"] == "daily_log"
        and source["source_id"] == context["daily_log_id"])
    if (str(row.workpoint_id) if row.workpoint_id else None) != current["data"]["workpoint_id"]:
        raise JointImagesUnavailable("影像部位不匹配")
    if row.created_at is None or _utc(row.created_at) > _utc(cutoff):
        raise JointImagesUnavailable("影像超出核查截点")
    captured = row.capture_time
    if captured and (_utc(captured) > _utc(cutoff) or _utc(captured).date().isoformat() != context["as_of"]):
        raise JointImagesUnavailable("已知拍摄时间与当日范围不匹配")
    raw_path = upload_reference_path(row.file_path)
    if not isinstance(raw_path, str) or not raw_path or "\x00" in raw_path or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", raw_path) or raw_path.startswith(("\\\\", "//")):
        raise JointImagesUnavailable("原件不是授权本地文件")
    try:
        supplied = Path(raw_path)
        path, root = supplied.resolve(), Path(settings.UPLOAD_DIR).resolve()
        if supplied.is_symlink() or path.is_symlink() or not path.is_relative_to(root) or not path.is_file():
            raise JointImagesUnavailable("原件不在授权上传范围")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise JointImagesUnavailable("原件不是普通文件")
            raw = source.read(MAX_JOINT_IMAGE_BYTES + 1)
    except (OSError, RuntimeError):
        raise JointImagesUnavailable("原件不可读取") from None
    if not raw or len(raw) > MAX_JOINT_IMAGE_BYTES:
        raise JointImagesUnavailable("原件为空或超过单图上限")
    actual = hashlib.sha256(raw).hexdigest()
    recorded = row.content_sha256
    if recorded is not None and (not re.fullmatch(r"[0-9a-fA-F]{64}", recorded) or recorded.lower() != actual):
        raise JointImagesUnavailable("原件与已保存摘要不一致")
    formats = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as decoded:
                if decoded.format not in formats or getattr(decoded, "n_frames", 1) != 1:
                    raise JointImagesUnavailable("原件类型不支持")
                if decoded.width * decoded.height > MAX_JOINT_IMAGE_PIXELS:
                    raise JointImagesUnavailable("原件像素超过上限")
                suffix = formats[decoded.format]
                decoded.load()
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise JointImagesUnavailable("原件不是可读的非动画图片") from None
    data = {"image_id": str(row.id), "byte_sha256": actual,
        "recorded_sha256": recorded, "capture_time": captured.isoformat() if captured else None,
        "capture_date_basis": "recorded_capture_time" if captured else "daily_log_binding_unverified",
        "source_kind": row.source_kind}
    source = {"source_kind": "image_input", "source_id": str(row.id), "source_version": actual,
        "content_sha256": content_digest(data), "authority": "invocation_bytes_unconfirmed", "data": data}
    return raw, suffix, source


class JointEvidenceService:
    @staticmethod
    @asynccontextmanager
    async def freeze(db, context):
        current = next(source for source in context["sources"] if source["source_kind"] == "daily_log"
            and source["source_id"] == context["daily_log_id"])
        image_ids = current["data"]["image_ids"]
        if not 1 <= len(image_ids) <= MAX_JOINT_IMAGES or len(set(image_ids)) != len(image_ids):
            raise JointImagesUnavailable("联合核查需1至16张明确绑定影像")
        rows = list((await db.execute(select(SiteImage).where(SiteImage.id.in_(image_ids))
            .execution_options(populate_existing=True))).scalars())
        indexed = {str(row.id): row for row in rows}
        if set(indexed) != set(image_ids):
            raise JointImagesUnavailable("部分绑定原件不存在")
        cutoff = datetime.fromisoformat(context["fact_cutoff"])
        total, checked = 0, []
        # 全部校验完才把任何图件交给模型。原文件变化不改变已校验的这份字节。
        for image_id in sorted(image_ids):
            raw, suffix, source = _read_image(indexed[image_id], context, cutoff)
            total += len(raw)
            if total > MAX_JOINT_TOTAL_BYTES:
                raise JointImagesUnavailable("原件合计超过总量上限")
            checked.append((raw, suffix, source))
        with tempfile.TemporaryDirectory(prefix="zhimou-joint-") as private_dir:
            images, sources, limits = [], [], []
            for number, (raw, suffix, source) in enumerate(checked):
                private_path = Path(private_dir) / (str(number) + suffix)
                private_path.write_bytes(raw)
                images.append({"path": str(private_path), "source_image_id": source["source_id"]})
                sources.append(source)
                if source["data"]["capture_time"] is None:
                    limits.append("图件 " + source["source_id"] + " 的拍摄时间未知，仅按本日报绑定声明为当日范围，仍待人工核实。")
                if source["data"]["recorded_sha256"] is None:
                    limits.append("图件 " + source["source_id"] + " 没有历史原件摘要，只证明本次读取字节，不能证明上传以来未变。")
            yield FrozenJointImages(images, sources, limits)

    @staticmethod
    def attach(record_context, *, state, sources=(), limits=()):
        """records 摘要保持v1；联合指纹额外绑定本次原件，而不保存本地路径。"""
        inputs = list(sources)
        return record_context | {"review_mode": "joint_images", "joint_input_state": state,
            "record_context_sha256": record_context["context_sha256"],
            "context_sha256": content_digest({"review_mode": "joint_images",
                "record_context_sha256": record_context["context_sha256"], "joint_input_state": state,
                "image_inputs": inputs}), "sources": [*record_context["sources"], *inputs],
            "limits": [record_context["limits"][0],
                "联合图件仅用于提出待人工核查的疑点；原件摘要和引用不证明施工真实性，不认证工程量。",
                record_context["limits"][2], *limits]}
