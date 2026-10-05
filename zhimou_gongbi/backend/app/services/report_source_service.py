"""ReportSourceService —— 报告来源冻结、证据包校验与更正传播（T13）

三条硬要求：

1. **可逐项跳回**：报告里每个来源对象都有行，能回读、能跳转（清单 T13 验收）。
2. **内容一致性可检**：记录引用时的 `content_sha256`；对影像则**重新计算文件字节摘要**比对。
   R14 明确要求"完整性校验含文件内容摘要，不能只校验图片 ID"；R15 同时要求不得把它说成
   法律签章或工程真实性证明 —— 本服务只报"内容是否一致"。
3. **更正要传播**：某条实绩被更正后，已发布且引用了该实绩的报告要被标为"已受影响"并生成新修订，
   **旧件不覆盖**（R06/R10）。
"""
import hashlib
import json
import logging
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

from sqlalchemy import Numeric, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException, NotFoundException, ValidationException
from app.core.time_utils import utcnow_naive
from app.core.upload_paths import upload_reference_path
from app.models.fact_ledger import ActualEntry, ActualEntryKind
from app.models.image import SiteImage
from app.models.report import MonthlyReport, ReportStatus, WeeklyReport
from app.models.report_source import ReportSource, ReportSourceKind

logger = logging.getLogger(__name__)

# 报告类型 -> ORM 模型
_REPORT_MODELS = {"weekly": WeeklyReport, "monthly": MonthlyReport}


def _sha256_file(path: str) -> Optional[str]:
    """重算文件字节摘要；文件不存在或读失败返回 None（**不假装通过**）。"""
    try:
        from app.config import settings
        path = upload_reference_path(path)
        if not path:
            return None
        resolved, root = Path(path).resolve(), Path(settings.UPLOAD_DIR).resolve()
        if not resolved.is_relative_to(root):
            return None
        digest = hashlib.sha256()
        with open(resolved, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _daily_log_digest(log) -> str:
    """冻结日报列内容；数值规范化，避免同一数值因 ORM 小数位数不同误报。"""
    payload = {}
    for column in log.__table__.columns:
        value = getattr(log, column.key)
        if value is not None and isinstance(column.type, Numeric):
            value = format(Decimal(str(value)).normalize(), "f")
        elif hasattr(value, "value"):
            value = value.value
        elif hasattr(value, "isoformat"):
            value = value.isoformat()
        payload[column.key] = value
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class ReportSourceService:
    @staticmethod
    async def freeze_record(db, *, report_kind, report_id, project_id, report_revision, item):
        """完整冻结记录；影像的主摘要仍是文件字节摘要，元数据另存摘要。"""
        from app.services.report_ledger_service import content_digest
        from app.core.ids import normalize_uuid
        data = item["data"]
        from app.services.report_upgrade_sources_service import source_project_id
        source_project = await source_project_id(db, item["source_kind"], data)
        if normalize_uuid(source_project) != normalize_uuid(project_id):
            raise ValidationException("报告来源跨项目，不能冻结")
        expected = data.get("content_sha256") if item["source_kind"] == ReportSourceKind.image else item["content_sha256"]
        note = json.dumps({"snapshot": data, "snapshot_sha256": content_digest(data)}, ensure_ascii=False, sort_keys=True)
        existing = (await db.execute(select(ReportSource).where(ReportSource.report_kind == report_kind,
            ReportSource.report_id == report_id, ReportSource.source_kind == item["source_kind"],
            ReportSource.source_id == item["source_id"]))).scalar_one_or_none()
        if existing:
            if existing.content_sha256 != expected or existing.note != note:
                raise ConflictException("报告来源内容已冻结，不能覆盖")
            return False
        captured = data.get("occurrence_date") or data.get("date") or data.get("capture_time") or data.get("created_at")
        db.add(ReportSource(project_id=project_id, report_kind=report_kind, report_id=report_id,
            report_revision=report_revision, source_kind=item["source_kind"], source_id=item["source_id"],
            source_version=data.get("version") or data.get("source_revision") or data.get("version_number"), content_sha256=expected,
            file_path=data.get("file_path"), captured_at=datetime.fromisoformat(captured) if captured else None, note=note))
        return True

    # ------------------------------------------------------------------ #
    # 冻结来源
    # ------------------------------------------------------------------ #

    @staticmethod
    async def copy_sources(
        db: AsyncSession, *, report_kind: str, previous_report_id: str,
        report_id: str, report_revision: int,
    ) -> int:
        """继承原修订的冻结来源，不重新读取或签署当前源对象。"""
        rows = (await db.execute(
            select(ReportSource).where(
                ReportSource.report_kind == report_kind,
                ReportSource.report_id == previous_report_id,
            )
        )).scalars().all()
        for row in rows:
            db.add(ReportSource(
                project_id=row.project_id, report_kind=report_kind,
                report_id=report_id, report_revision=report_revision,
                source_kind=row.source_kind, source_id=row.source_id,
                source_version=row.source_version, content_sha256=row.content_sha256,
                file_path=row.file_path, captured_at=row.captured_at, note=row.note,
            ))
        await db.flush()
        return len(rows)

    @staticmethod
    async def freeze_sources(
        db: AsyncSession,
        *,
        report_kind: str,
        report_id: str,
        project_id: str,
        report_revision: int,
        daily_logs: Sequence = (),
        images: Sequence = (),
        actual_entries: Sequence = (),
        plan_tasks: Sequence = (),
    ) -> dict:
        """把本次生成引用的源对象逐条落库（幂等：同对象重复引用只留一行）。"""
        if report_kind not in _REPORT_MODELS:
            raise ValidationException("report_kind 只能是 weekly 或 monthly")

        created = 0

        async def _put(source_kind: str, source_id: str, version, sha256, file_path, captured_at, note=None):
            nonlocal created
            existing = (
                await db.execute(
                    select(ReportSource).where(
                        ReportSource.report_kind == report_kind,
                        ReportSource.report_id == report_id,
                        ReportSource.source_kind == source_kind,
                        ReportSource.source_id == source_id,
                    )
                )
            ).scalars().first()
            if existing is not None:
                # 同一报告的既有快照不可被后来的内容刷新；新修订有自己的 report_id。
                if (existing.report_revision != report_revision or existing.source_version != version
                        or (existing.content_sha256 and existing.content_sha256 != sha256)):
                    raise ConflictException("既有报告来源已冻结，不能覆盖；请创建新修订")
                return
            db.add(ReportSource(
                project_id=project_id,
                report_kind=report_kind,
                report_id=report_id,
                report_revision=report_revision,
                source_kind=source_kind,
                source_id=source_id,
                source_version=version,
                content_sha256=sha256,
                file_path=file_path,
                captured_at=captured_at,
                note=note,
            ))
            created += 1

        for log in daily_logs:
            await _put(
                ReportSourceKind.daily_log, str(log.id), getattr(log, "version", None),
                _daily_log_digest(log), None, getattr(log, "date", None),
            )
        for image in images:
            await _put(
                ReportSourceKind.image, str(image.id),
                getattr(image, "version", None),
                getattr(image, "content_sha256", None),
                getattr(image, "file_path", None),
                getattr(image, "capture_time", None) or getattr(image, "created_at", None),
            )
        for entry in actual_entries:
            from app.services.report_ledger_service import frozen_record
            created += int(await ReportSourceService.freeze_record(db, report_kind=report_kind, report_id=report_id,
                project_id=project_id, report_revision=report_revision, item=frozen_record(entry))
            )
        for task in plan_tasks:
            from app.services.report_ledger_service import frozen_record
            created += int(await ReportSourceService.freeze_record(db, report_kind=report_kind, report_id=report_id,
                project_id=project_id, report_revision=report_revision, item=frozen_record(task))
            )

        try:
            await db.flush()
        except IntegrityError as exc:
            # 交由调用方回滚整个生成事务，不能服务内部回滚后继续宣称生成成功。
            raise ConflictException("来源冻结并发冲突，请重试") from exc
        return {"created": created}

    @staticmethod
    async def list_sources(
        db: AsyncSession, *, report_kind: str, report_id: str
    ) -> List[dict]:
        rows = (
            await db.execute(
                select(ReportSource)
                .where(
                    ReportSource.report_kind == report_kind,
                    ReportSource.report_id == report_id,
                )
                .order_by(ReportSource.source_kind, ReportSource.captured_at)
            )
        ).scalars().all()
        return [
            {
                "source_kind": row.source_kind,
                "source_id": str(row.source_id),
                "source_version": row.source_version,
                "content_sha256": row.content_sha256,
                "captured_at": row.captured_at.isoformat() if row.captured_at else None,
                "note": row.note,
                # 前端据此跳回原记录
                "link": ReportSourceService.source_link(row.source_kind, str(row.source_id)),
            }
            for row in rows
        ]

    @staticmethod
    def source_link(source_kind: str, source_id: str) -> str:
        """逐项跳回原记录的前端路径（报告里"能被追问"的关键）。"""
        from app.services.report_upgrade_sources_service import UPGRADE_MODELS
        if source_kind in UPGRADE_MODELS:
            return ""  # New source consumers show immutable frozen details; never route a history/capture ID as a P6 ID.
        if source_kind == ReportSourceKind.daily_log:
            return f"/daily-logs/{source_id}"
        if source_kind == ReportSourceKind.image:
            return f"/images?focus={source_id}"
        if source_kind == ReportSourceKind.actual_entry:
            return f"/project-control?ledger={source_id}"
        return f"/project-control?plan={source_id}"

    # ------------------------------------------------------------------ #
    # 证据包完整性
    # ------------------------------------------------------------------ #

    @staticmethod
    async def verify_integrity(
        db: AsyncSession, *, report_kind: str, report_id: str, include_optional_images: bool = True
    ) -> dict:
        """逐条校验来源是否仍然一致：文件字节摘要 + 记录是否仍存在。

        返回的 `verdict` 明确区分三种情况，不允许含糊成"通过/失败"：
        - `intact`：全部一致；
        - `changed`：有源文件字节被改动 / 记录被删（**报告已不能原样重现**）；
        - `unverifiable`：没有摘要或文件不可读，无法判定（**不等于通过**）。
        """
        sources = (
            await db.execute(
                select(ReportSource).where(
                    ReportSource.report_kind == report_kind,
                    ReportSource.report_id == report_id,
                )
            )
        ).scalars().all()

        changed: List[dict] = []
        unverifiable: List[dict] = []
        from app.services.report_ledger_service import content_digest
        report_model = _REPORT_MODELS.get(report_kind)
        report = (await db.execute(select(report_model).where(report_model.id == report_id))).scalar_one_or_none() if report_model else None
        if report is not None and report.ledger_snapshot:
            snapshot = dict(report.ledger_snapshot)
            expected = snapshot.pop("content_sha256", None)
            if not expected:
                unverifiable.append({"source_id": report_id, "reason": "账本统计快照缺完整摘要，无法判定"})
            elif content_digest(snapshot) != expected:
                changed.append({"source_id": report_id, "reason": "报告账本统计快照与生成时摘要不一致"})
        value_report = (report.ledger_snapshot or {}).get("value_report") if report else None
        if value_report:
            expected_sources = {(item["source_kind"], item["source_id"]) for item in report.ledger_snapshot.get("records", [])
                if include_optional_images or item["source_kind"] != "image"}
            actual_sources = {(item.source_kind, str(item.source_id)) for item in sources
                if include_optional_images or item.source_kind != "image"}
            for kind, key in sorted(expected_sources - actual_sources):
                unverifiable.append({"source_id": key, "source_kind": kind, "reason": "该报告冻结来源行缺失，无法校验"})
        if not sources and not value_report:
            unverifiable.append({"source_id": "", "reason": "没有冻结的来源，无法判定内容一致性"})
        intact = 0
        for source in sources:
            if not include_optional_images and source.source_kind == ReportSourceKind.image:
                continue
            from app.services.report_ledger_service import content_digest, record_payload, payload_at_frozen_schema
            try:
                frozen = json.loads(source.note or "null")
            except (TypeError, ValueError):
                frozen = None
            if isinstance(frozen, dict) and "snapshot" in frozen:
                payload_hash = content_digest(frozen["snapshot"])
                expected = frozen["snapshot"].get("content_sha256") if source.source_kind == ReportSourceKind.image else payload_hash
                if payload_hash != frozen.get("snapshot_sha256") or expected != source.content_sha256:
                    changed.append({"source_id": str(source.source_id), "reason": "冻结的完整来源载荷与其摘要不一致"})
                    continue
            if source.source_kind == ReportSourceKind.image:
                image = (await db.execute(select(SiteImage).where(SiteImage.id == source.source_id))).scalar_one_or_none()
                if image is None:
                    changed.append({"source_id": str(source.source_id), "reason": "来源影像记录已不存在"})
                    continue
                if isinstance(frozen, dict) and frozen.get("snapshot_sha256") != content_digest(payload_at_frozen_schema(image, frozen.get("snapshot"))):
                    changed.append({"source_id": str(source.source_id), "reason": "来源影像元数据与冻结时不一致"})
                    continue
                from app.config import settings
                located = upload_reference_path(source.file_path)
                if source.content_sha256 and source.file_path and (not located or not Path(located).resolve().is_relative_to(Path(settings.UPLOAD_DIR).resolve())):
                    unverifiable.append({"source_id": str(source.source_id), "reason": "文件路径越出允许的影像根目录，未读取原件"})
                    continue
                if not source.content_sha256:
                    unverifiable.append({
                        "source_id": str(source.source_id),
                        "reason": "引用时未记录内容摘要（历史记录），无法比对字节",
                    })
                    continue
                if not source.file_path:
                    unverifiable.append({
                        "source_id": str(source.source_id), "reason": "缺少文件路径",
                    })
                    continue
                current = _sha256_file(source.file_path)
                if current is None:
                    changed.append({
                        "source_id": str(source.source_id),
                        "reason": "文件缺失或不可读：证据包已不完整",
                    })
                    continue
                if current != source.content_sha256:
                    changed.append({
                        "source_id": str(source.source_id),
                        "reason": "文件字节与引用时不一致（图片被替换或修改过）",
                        "expected_sha256": source.content_sha256,
                        "current_sha256": current,
                    })
                    continue
                intact += 1
                continue
            if source.source_kind == ReportSourceKind.daily_log:
                from app.models.daily_log import DailyLog

                log = (await db.execute(select(DailyLog).where(DailyLog.id == source.source_id))).scalar_one_or_none()
                if log is None:
                    changed.append({"source_id": str(source.source_id), "reason": "来源日报已被删除"})
                elif source.source_version is not None and log.version != source.source_version:
                    changed.append({"source_id": str(source.source_id), "reason": "来源日报版本与冻结时不一致"})
                elif not source.content_sha256:
                    unverifiable.append({"source_id": str(source.source_id), "reason": "引用时未记录日报内容摘要，无法判定"})
                elif (content_digest(payload_at_frozen_schema(log, frozen.get("snapshot"))) if isinstance(frozen, dict) and isinstance(frozen.get("snapshot"), dict) else _daily_log_digest(log)) != source.content_sha256:
                    changed.append({"source_id": str(source.source_id), "reason": "来源日报内容与冻结时不一致"})
                else:
                    intact += 1
                continue
            from app.services.report_ledger_service import SOURCE_MODELS, content_digest, record_payload
            model = SOURCE_MODELS.get(source.source_kind)
            if model is None:
                unverifiable.append({"source_id": str(source.source_id), "reason": "来源类型或历史计划身份未确定，无法判定"})
                continue
            record = (await db.execute(select(model).where(model.id == source.source_id))).scalar_one_or_none()
            if record is None:
                changed.append({"source_id": str(source.source_id), "reason": "来源记录已不存在"})
            elif not source.content_sha256:
                unverifiable.append({"source_id": str(source.source_id), "reason": "引用时缺完整内容摘要，无法判定"})
            elif content_digest(payload_at_frozen_schema(record, frozen.get("snapshot") if isinstance(frozen, dict) else None)) != source.content_sha256:
                changed.append({"source_id": str(source.source_id), "reason": "来源完整内容与冻结时不一致"})
            else:
                intact += 1

        if changed:
            verdict = "changed"
        elif unverifiable:
            verdict = "unverifiable"
        else:
            verdict = "intact"
        return {
            "report_kind": report_kind,
            "report_id": report_id,
            "verdict": verdict,
            "total_sources": len(sources),
            "intact": intact,
            "changed": changed,
            "unverifiable": unverifiable,
            "limits": [
                "本校验只证明内容是否与引用时一致，不构成工程真实性证明、法律签章或第三方认证（R15）。",
                "历史来源若未记录摘要或该类来源未实现内容比对，只能标为无法判定，不得当作通过。",
            ],
        }

    # ------------------------------------------------------------------ #
    # 更正传播
    # ------------------------------------------------------------------ #

    @staticmethod
    async def package_manifest(db, *, report_kind, report):
        from app.services.report_ledger_service import SOURCE_MODELS, content_digest, record_payload, payload_at_frozen_schema
        rows = list((await db.execute(select(ReportSource).where(ReportSource.report_kind == report_kind,
            ReportSource.report_id == report.id).order_by(ReportSource.source_kind, ReportSource.source_id))).scalars())
        items = []
        for row in rows:
            try:
                note = json.loads(row.note or "null")
            except (TypeError, ValueError):
                note = None
            frozen = note.get("snapshot") if isinstance(note, dict) else None
            model = SOURCE_MODELS.get(row.source_kind)
            current = (await db.execute(select(model).where(model.id == row.source_id))).scalar_one_or_none() if model else None
            current_data = record_payload(current) if current is not None else None
            matched = current is not None and content_digest(payload_at_frozen_schema(current, frozen)) == row.content_sha256
            if frozen is None and matched:
                frozen = current_data
            items.append({"source_kind": row.source_kind, "source_id": str(row.source_id),
                "source_version": row.source_version, "content_sha256": row.content_sha256,
                "frozen_data": frozen, "current_data": current_data,
                "snapshot_sha256": content_digest(frozen) if frozen is not None else None,
                "materialization": "frozen_payload" if isinstance(note, dict) else "content_hash_matches" if matched else "unavailable",
                "provenance_kind": (frozen or current_data or {}).get("source_kind", "legacy_unknown"),
                "file_path": row.file_path, "captured_at": row.captured_at.isoformat() if row.captured_at else None,
                "record_exists": current is not None, "link": ReportSourceService.source_link(row.source_kind, str(row.source_id))})
        data = record_payload(report)
        return {"schema_version": 2, "report_kind": report_kind, "report_id": str(report.id),
            "revision_number": report.revision_number, "revision_of_id": str(report.revision_of_id) if report.revision_of_id else None,
            "report": {"data": data, "content_sha256": content_digest(data)}, "sources": items,
            "ledger_snapshot": report.ledger_snapshot, "metric_version": report.metric_version,
            "as_of": report.as_of.isoformat() if report.as_of else None,
            "fact_cutoff": report.fact_cutoff.isoformat() if report.fact_cutoff else None,
            "integrity": await ReportSourceService.verify_integrity(db, report_kind=report_kind, report_id=str(report.id)),
            "correction_impact": await ReportSourceService.correction_impact(db, report_kind=report_kind, report_id=str(report.id)),
            "file_mapping": [], "missing": (report.ledger_snapshot or {}).get("missing_sources", []),
            "limits": ["历史缺完整载荷/摘要时标为不可取得；当前记录不能冒充冻结原件。"]}

    @staticmethod
    async def find_reports_referencing(
        db: AsyncSession, *, actual_entry_ids: Iterable[str]
    ) -> List[dict]:
        """反查引用了这些实绩行的报告（用于更正后定位受影响报告）。"""
        ids = [str(item) for item in actual_entry_ids]
        if not ids:
            return []
        rows = (
            await db.execute(
                select(ReportSource).where(
                    ReportSource.source_kind == ReportSourceKind.actual_entry,
                    ReportSource.source_id.in_(ids),
                )
            )
        ).scalars().all()
        return [
            {
                "report_kind": row.report_kind,
                "report_id": str(row.report_id),
                "report_revision": row.report_revision,
                "source_id": str(row.source_id),
            }
            for row in rows
        ]

    @staticmethod
    async def propagate_correction(db: AsyncSession, *, original_entry_id: str, correction_reason: str, actor_id: str) -> dict:
        """同外层更正保存点只 flush。人工待提交稿保留并明确列入待人工修订，不阻断实绩更正。"""
        affected = await ReportSourceService.find_reports_referencing(db, actual_entry_ids=[original_entry_id])
        if not affected:
            return {"affected": 0, "affected_reports": [], "created_revisions": [], "existing_revisions": [],
                    "needs_manual_revision": [], "note": "没有已发布报告引用该实绩"}
        corrections = list((await db.execute(select(ActualEntry).where(
            ActualEntry.corrects_entry_id == original_entry_id))).scalars())
        event = {"original_entry_id": original_entry_id, "correction_entry_ids": sorted(str(row.id) for row in corrections)}
        created, existing, manual, skipped, groups = [], [], [], [], {}
        formal = []
        for item in affected:
            model = _REPORT_MODELS[item["report_kind"]]
            report = (await db.execute(select(model).where(model.id == item["report_id"]))).scalar_one_or_none()
            if report is None or report.status != ReportStatus.submitted:
                skipped.append({**item, "reason": "报告不存在或为草稿；未宣称自动更新，请明确重算草稿"})
                continue
            formal.append(item)
            period = report.week_start if item["report_kind"] == "weekly" else report.month
            groups[(item["report_kind"], str(report.project_id), str(period), report.scope_key)] = report
        if groups and not corrections:
            raise ValidationException("尚无冲正/替代行，不能生成已更正报告")
        from app.services.report_ledger_service import ReportLedgerService
        from app.services.report_service import _create_report_revision
        from sqlalchemy import delete
        cutoff = max([utcnow_naive(), *[row.released_at for row in corrections]])
        async with db.begin_nested():
            for (kind, project_id, _period, scope_key), report in groups.items():
                model = _REPORT_MODELS[kind]
                period_col = model.week_start if kind == "weekly" else model.month
                period_value = report.week_start if kind == "weekly" else report.month
                latest = (await db.execute(select(model).where(model.project_id == report.project_id,
                    period_col == period_value, model.scope_key == scope_key).order_by(model.revision_number.desc())
                    .limit(1).with_for_update())).scalar_one()
                marker = (latest.ledger_snapshot or {}).get("correction")
                frozen_corrections = set((await db.execute(select(ReportSource.source_id).where(
                    ReportSource.report_kind == kind, ReportSource.report_id == latest.id,
                    ReportSource.source_kind == ReportSourceKind.actual_entry,
                    ReportSource.source_id.in_(event["correction_entry_ids"])))).scalars()) if marker else set()
                covers_event = marker and set(event["correction_entry_ids"]).issubset({str(i) for i in frozen_corrections})
                if covers_event:
                    existing.append({"report_kind": kind, "original_report_id": str(report.id), "new_revision_id": str(latest.id),
                                     "new_revision_number": latest.revision_number})
                    continue
                if latest.status != ReportStatus.submitted:
                    manual.append({"report_kind": kind, "original_report_id": str(report.id), "draft_report_id": str(latest.id),
                                   "reason": "已有未提交修订，已保留其人工内容；实绩更正合法入账，但该稿未自动重算，须核对并显式重算。"})
                    continue
                reason = f"实绩更正传播：{correction_reason}（原实绩 {original_entry_id}）"
                draft = await _create_report_revision(model, str(latest.id), reason, db)
                await db.execute(delete(ReportSource).where(ReportSource.report_kind == kind, ReportSource.report_id == draft.id))
                await ReportLedgerService.recalculate(db, draft, kind, fact_cutoff=cutoff,
                    correction={**event, "actor_id": actor_id, "reason": correction_reason})
                created.append({"report_kind": kind, "original_report_id": str(latest.id), "new_revision_id": str(draft.id),
                                "new_revision_number": draft.revision_number, "reason": reason})
            await db.flush()
        return {"affected": len(affected), "affected_reports": formal, "created_revisions": created,
                "existing_revisions": existing, "needs_manual_revision": manual, "skipped": skipped, "actor_id": actor_id,
                "note": "旧件保留；新稿重算净账本并冻结新来源；已有人工稿只提示待人工处理，不假称已更新。"}

    @staticmethod
    async def correction_impact(db, *, report_kind, report_id):
        ids = list((await db.execute(select(ReportSource.source_id).where(ReportSource.report_kind == report_kind,
            ReportSource.report_id == report_id, ReportSource.source_kind == ReportSourceKind.actual_entry))).scalars())
        corrections = list((await db.execute(select(ActualEntry).where(ActualEntry.corrects_entry_id.in_(ids),
            ActualEntry.id.notin_(ids)))).scalars()) if ids else []
        return {"report_id": report_id, "report_kind": report_kind, "affected": bool(corrections),
                "corrections": [{"id": str(row.id), "original_entry_id": str(row.corrects_entry_id),
                                 "released_at": row.released_at.isoformat(), "reason": row.correction_reason} for row in corrections],
                "note": "影响为动态反查；旧报告数字与文件保留，需查看新修订或核对已有人工草稿。"}
