"""私有账单原件与独立人工核对；不把声明或附件自动升级为成效认证。"""
import hashlib
import io
import os
import re
import stat
import uuid
import warnings
from pathlib import Path

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.core.time_utils import utcnow_naive
from app.models.effect_attachment import EffectAttachment, EffectCostReview
from app.models.effect_measurement import EffectMeasurement
from app.schemas.effect_attachment import AttachmentUpload, CostAttachmentReview
from app.services.effect_measurement_service import EffectMeasurementService as Measurements, MANAGERS, _digest, _id, _json_value

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
MAX_ATTACHMENT_PIXELS = 25_000_000
MAX_ATTACHMENTS_PER_MEASUREMENT = 50
_EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "application/pdf": ".pdf"}
_ATTACHMENT_FIELDS = ("id", "project_id", "study_id", "measurement_id", "measurement_revision", "measurement_sha256",
    "study_version", "uploaded_by", "source_kind", "original_filename", "storage_key", "mime_type", "size_bytes",
    "page_count", "byte_sha256", "created_at")
_REVIEW_FIELDS = ("id", "project_id", "study_id", "attachment_id", "measurement_id", "measurement_revision",
    "measurement_sha256", "attachment_sha256", "byte_sha256", "study_version", "reviewed_by", "result",
    "observed_amount", "observed_currency", "page_numbers", "verification_basis", "note", "created_at")


def _snapshot(row, fields):
    return _json_value({field: getattr(row, field) for field in fields})


def _linked(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _type(raw):
    if not raw or len(raw) > MAX_ATTACHMENT_BYTES:
        raise HTTPException(422, "附件为空或超过10MiB，未保存")
    if raw.startswith(b"%PDF-"):
        try:
            from pypdf import PdfReader
        except ImportError:
            raise HTTPException(503, "PDF校验器不可用，请稍后重试") from None
        try:
            document = PdfReader(io.BytesIO(raw), strict=True)
            if document.is_encrypted:
                raise ValueError("encrypted")
            page_count = len(document.pages)
            if not 1 <= page_count <= 500:
                raise ValueError("page count")
            # 遍历页字典检验结构；不执行PDF脚本，也不解析外部URL。
            for page in document.pages:
                _ = page.mediabox
            return "application/pdf", page_count
        except Exception:
            raise HTTPException(422, "PDF原件不可解析、已加密或页数超限") from None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as decoded:
                if decoded.format not in {"PNG", "JPEG"} or getattr(decoded, "n_frames", 1) != 1:
                    raise ValueError("format")
                if decoded.width * decoded.height > MAX_ATTACHMENT_PIXELS:
                    raise ValueError("pixels")
                kind = "image/png" if decoded.format == "PNG" else "image/jpeg"
                decoded.load()
        return kind, 1
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise HTTPException(422, "只接受有效PDF或非动画PNG/JPEG原件") from None


def _root():
    raw = settings.EFFECT_ATTACHMENT_DIR
    if (not isinstance(raw, str) or not raw or "\x00" in raw or raw.startswith(("\\\\", "//"))
            or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", raw)):
        raise HTTPException(503, "附件存储范围不可用")
    configured = Path(raw)
    try:
        if _linked(configured):
            raise OSError("link")
        root = configured.resolve()
        if any(_linked(parent) for parent in configured.parents):
            raise OSError("linked parent")
        if root.is_relative_to(Path(settings.UPLOAD_DIR).resolve()):
            raise OSError("public upload root")
        return root
    except (OSError, RuntimeError):
        raise HTTPException(503, "附件存储范围不可用") from None


def _path(row):
    root = _root()
    expected = str(row.project_id) + "/" + str(row.id) + _EXTENSIONS.get(row.mime_type, "")
    if row.storage_key != expected or row.mime_type not in _EXTENSIONS:
        raise HTTPException(409, "附件归档标识已变化")
    path = root / expected
    try:
        if _linked(path) or _linked(path.parent) or not path.resolve().is_relative_to(root):
            raise OSError("outside")
    except (OSError, RuntimeError):
        raise HTTPException(409, "附件归档范围校验未通过") from None
    return path


def _read(row):
    path = _path(row)
    try:
        if not path.is_file():
            raise OSError("not regular")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise OSError("not regular")
            raw = source.read(MAX_ATTACHMENT_BYTES + 1)
    except OSError:
        raise HTTPException(409, "附件原件不可取得，请重新归档并核对") from None
    if len(raw) != row.size_bytes or hashlib.sha256(raw).hexdigest() != row.byte_sha256:
        raise HTTPException(409, "附件原件字节已变化，原核对结论不可沿用")
    kind, pages = _type(raw)
    if kind != row.mime_type or pages != row.page_count:
        raise HTTPException(409, "附件原件类型或页数已变化")
    return raw


def _verify_attachment(row, study, measurement):
    snapshot = _snapshot(row, _ATTACHMENT_FIELDS)
    if (snapshot != row.snapshot or _digest(snapshot) != row.attachment_sha256
            or row.project_id != study.project_id or row.study_id != study.id or row.measurement_id != measurement.id
            or row.measurement_revision != measurement.revision or row.measurement_sha256 != measurement.measurement_sha256
            or row.source_kind != measurement.source_kind or row.study_version > study.version
            or row.study_version <= measurement.study_version):
        raise HTTPException(409, "附件的精确测量归属或不可变记录校验未通过")


def _verify_review(row, attachment, measurement, study):
    snapshot = _snapshot(row, _REVIEW_FIELDS)
    if (snapshot != row.snapshot or _digest(snapshot) != row.review_sha256
            or row.project_id != study.project_id or row.study_id != study.id or row.attachment_id != attachment.id
            or row.measurement_id != measurement.id or row.measurement_revision != measurement.revision
            or row.measurement_sha256 != measurement.measurement_sha256 or row.attachment_sha256 != attachment.attachment_sha256
            or row.byte_sha256 != attachment.byte_sha256 or row.reviewed_by in {attachment.uploaded_by, measurement.operator_id}
            or row.study_version > study.version or row.study_version <= attachment.study_version):
        raise HTTPException(409, "费用核对记录或精确附件绑定校验未通过")


def _public_attachment(row):
    return {key: value for key, value in row.snapshot.items() if key != "storage_key"} | {
        "attachment_sha256": row.attachment_sha256, "certified_cost": False, "verified_actual_cost": None}


class EffectAttachmentService:
    @staticmethod
    async def _lookup(db, actor, project_id, attachment_id, *, current=False):
        actor, project = await Measurements._gate(db, actor, project_id)
        row = await db.get(EffectAttachment, _id(attachment_id, "attachment_id"), populate_existing=True)
        if row is None or row.project_id != project:
            raise HTTPException(404, "附件不属于所请求项目")
        actor, study = await Measurements._study(db, actor, project, row.study_id)
        measurement = await Measurements._measurement(db, study, row.measurement_id, current=current)
        _verify_attachment(row, study, measurement)
        return actor, study, measurement, row

    @classmethod
    async def upload(cls, db, actor, project_id, study_id, measurement_id, data, file):
        data = AttachmentUpload.model_validate(data)
        actor, study = await Measurements._study(db, actor, project_id, study_id)
        Measurements._writer(actor)
        if study.status != "frozen":
            raise HTTPException(409, "只可向进行中的冻结研究追加附件")
        measurement = await Measurements._measurement(db, study, measurement_id)
        if actor.id != measurement.operator_id and actor.role not in MANAGERS:
            raise HTTPException(403, "只有原操作人或项目经理可上传这条记录的附件")
        if measurement.measurement_sha256 != data.expected_measurement_sha256:
            raise HTTPException(409, "测量版本摘要已变化，请刷新")
        count = await db.scalar(select(func.count()).select_from(EffectAttachment).where(EffectAttachment.measurement_id == measurement.id))
        if count >= MAX_ATTACHMENTS_PER_MEASUREMENT:
            raise HTTPException(422, "每个测量版本最多50份附件")
        raw = await file.read(MAX_ATTACHMENT_BYTES + 1)
        kind, page_count = _type(raw)
        attachment_id = uuid.uuid4()
        filename = str(getattr(file, "filename", "") or "附件").replace("\\", "/").split("/")[-1]
        filename = re.sub(r"[\x00-\x1f\x7f]", "", filename).strip()[:255] or "附件"
        row = EffectAttachment(id=attachment_id, project_id=study.project_id, study_id=study.id,
            measurement_id=measurement.id, measurement_revision=measurement.revision,
            measurement_sha256=measurement.measurement_sha256, study_version=data.expected_version + 1,
            uploaded_by=actor.id, source_kind=measurement.source_kind, original_filename=filename,
            storage_key=str(study.project_id) + "/" + str(attachment_id) + _EXTENSIONS[kind],
            mime_type=kind, size_bytes=len(raw), page_count=page_count, byte_sha256=hashlib.sha256(raw).hexdigest(),
            created_at=utcnow_naive())
        row.snapshot = _snapshot(row, _ATTACHMENT_FIELDS)
        row.attachment_sha256 = _digest(row.snapshot)
        path = _path(row)
        await Measurements._cas(db, study, data.expected_version)
        created = False
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if _linked(path.parent) or not path.parent.resolve().is_relative_to(_root()):
                raise OSError("linked storage")
            with path.open("xb") as destination:
                created = True
                destination.write(raw)
            db.add(row)
            result = _public_attachment(row) | {"study_version": study.version,
                "cost_evidence_status": "attached_unreviewed", "all_reviews": []}
            await db.commit()
        except Exception as exc:
            try:
                await db.rollback()
            except Exception:
                # 数据库连接失效也不能跳过本次已创建文件的清理。
                pass
            if created:
                try:
                    if (path.is_file() and not _linked(path) and not _linked(path.parent)
                            and path.resolve().is_relative_to(path.parent.parent)):
                        path.unlink()
                except OSError:
                    pass
            if isinstance(exc, HTTPException): raise
            if isinstance(exc, IntegrityError):
                raise HTTPException(409, "附件写入冲突，请刷新研究版本后重试") from None
            raise HTTPException(503, "附件归档未完成，本次未登记成功") from None
        return result

    @classmethod
    async def download(cls, db, actor, project_id, attachment_id):
        _, _, _, row = await cls._lookup(db, actor, project_id, attachment_id)
        raw = _read(row)
        return {"bytes": raw, "mime_type": row.mime_type, "filename": str(row.id) + _EXTENSIONS[row.mime_type],
            "byte_sha256": row.byte_sha256}

    @classmethod
    async def list_attachments(cls, db, actor, project_id, study_id, measurement_id):
        _, study = await Measurements._study(db, actor, project_id, study_id)
        read_version = study.version
        measurement = await Measurements._measurement(db, study, measurement_id, current=False)
        latest = await db.scalar(select(EffectMeasurement.id).where(EffectMeasurement.study_id == study.id,
            EffectMeasurement.logical_id == measurement.logical_id).order_by(EffectMeasurement.revision.desc()).limit(1))
        rows = (await db.execute(select(EffectAttachment).where(EffectAttachment.project_id == study.project_id,
            EffectAttachment.study_id == study.id, EffectAttachment.measurement_id == measurement.id)
            .order_by(EffectAttachment.study_version, EffectAttachment.id).execution_options(populate_existing=True))).scalars().all()
        output = []
        for row in rows:
            _verify_attachment(row, study, measurement)
            reviews = (await db.execute(select(EffectCostReview).where(EffectCostReview.attachment_id == row.id,
                EffectCostReview.project_id == study.project_id).order_by(EffectCostReview.study_version, EffectCostReview.id)
                .execution_options(populate_existing=True))).scalars().all()
            for review in reviews: _verify_review(review, row, measurement, study)
            try:
                _read(row); available = True
            except HTTPException:
                available = False
            current = latest == measurement.id
            status = "unavailable" if not available else "superseded_revision" if not current else reviews[-1].result if reviews else "attached_unreviewed"
            output.append(_public_attachment(row) | {"current_revision": current, "original_available": available,
                "cost_evidence_status": "human_checked_consistent" if status == "consistent" else status,
                "all_reviews": [{**review.snapshot, "review_sha256": review.review_sha256,
                    "current_match": available and current and review.id == reviews[-1].id} for review in reviews]})
        current_study = await Measurements.get_study(db, actor, project_id, study_id)
        if current_study["version"] != read_version:
            raise HTTPException(409, "研究在凭证读取期间发生变化，请重载后再核对精确版本")
        return output

    @classmethod
    async def review(cls, db, actor, project_id, attachment_id, data):
        data = CostAttachmentReview.model_validate(data)
        actor, study, measurement, attachment = await cls._lookup(db, actor, project_id, attachment_id, current=True)
        Measurements._manager(actor)
        if study.status != "frozen": raise HTTPException(409, "已关闭研究不能追加核对")
        if actor.id in {attachment.uploaded_by, measurement.operator_id}:
            raise HTTPException(403, "费用核对须由上传人和原操作人之外的独立经理完成")
        if measurement.measurement_sha256 != data.expected_measurement_sha256 or attachment.byte_sha256 != data.expected_byte_sha256:
            raise HTTPException(409, "精确测量或附件字节摘要冲突")
        _read(attachment)
        if any(page > attachment.page_count for page in data.page_numbers):
            raise HTTPException(422, "核对页码超出原件范围")
        if data.result == "consistent" and (measurement.actual_cost is None or measurement.currency is None
                or data.observed_amount != measurement.actual_cost or data.observed_currency != measurement.currency):
            raise HTTPException(422, "一致结论需要原费用已明确，且金额和币种逐项一致")
        row = EffectCostReview(id=uuid.uuid4(), project_id=study.project_id, study_id=study.id,
            attachment_id=attachment.id, measurement_id=measurement.id, measurement_revision=measurement.revision,
            measurement_sha256=measurement.measurement_sha256, attachment_sha256=attachment.attachment_sha256,
            byte_sha256=attachment.byte_sha256, study_version=data.expected_version + 1, reviewed_by=actor.id,
            created_at=utcnow_naive(), **data.model_dump(exclude={"expected_version", "expected_measurement_sha256", "expected_byte_sha256"}))
        row.snapshot = _snapshot(row, _REVIEW_FIELDS); row.review_sha256 = _digest(row.snapshot)
        await Measurements._cas(db, study, data.expected_version)
        db.add(row)
        response = {**row.snapshot, "review_sha256": row.review_sha256, "study_version": study.version,
            "certified_cost": False, "verified_actual_cost": None, "evidence_status": "human_check_declared"}
        await Measurements._commit(db, study)
        return response
