"""Stage original histories without creating diaries; opening consumes pre-cutoff history once."""
import hashlib
import json
from datetime import date
from decimal import Decimal
from sqlalchemy import select, func, or_
from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.ids import normalize_uuid
from app.models.project import Project
from app.models.fact_ledger import WorkTask
from app.models.historical_value import HistoricalImportBatch, HistoricalPeriodValue, OpeningBalance, OpeningTaskQuantity
from app.services.standard_vocabulary_service import normalize_unit
from app.services.value_workbook_parser import money
from app.core.time_utils import utcnow_naive
from app.services.historical_calendar_service import business_history_view


def opening_years(sheet, *, prefer_cumulative=False, confirmed_zero_years=()):
    """Annual allocations use original amounts, never apportion a cross-year week."""
    opening = sheet["opening_preview"]
    if opening["raw_amount"] is None or opening["cutoff_date"] is None:
        return {}, False
    cutoff = date.fromisoformat(opening["cutoff_date"])
    years, complete = {}, True
    for period in sheet["periods"]:
        end, start = date.fromisoformat(period["period_end"]), date.fromisoformat(period["period_start"])
        if end > cutoff:
            continue
        if end.year != start.year or period["raw_amount"] is None:
            complete = False
            continue
        years[end.year] = years.get(end.year, Decimal(0)) + Decimal(period["raw_amount"])
    source_total = Decimal(opening["raw_amount"])
    if complete and prefer_cumulative:
        # Preserve all known prior-year amounts; explicitly selected cumulative basis resolves
        # the current-year source weekly/cumulative discrepancy without editing historical rows.
        prior = sum((value for year, value in years.items() if year < cutoff.year), Decimal(0))
        years[cutoff.year] = source_total - prior
    elif money(sum(years.values(), Decimal(0))) != money(source_total):
        complete = False
    allocations = {str(year): money(value) for year, value in sorted(years.items())}
    for year in confirmed_zero_years:
        if year > cutoff.year or Decimal(allocations.get(str(year), '0')) != 0:
            raise ValidationException('年度零生产确认与期初分年来源冲突')
        allocations[str(year)] = '0.00'
    if complete and str(cutoff.year) in allocations:
        # One rounding boundary for the project opening. Keep previous years' cents;
        # the current year receives the explicitly visible cent-rounding remainder.
        allocations[str(cutoff.year)] = money(Decimal(money(source_total)) - sum(
            (Decimal(v) for k, v in allocations.items() if k != str(cutoff.year)), Decimal(0)))
    return allocations, complete


def canonical_hash(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def batch_dict(row):
    return {"id": str(row.id), "project_id": str(row.project_id), "state": row.state,
        "source_sha256": row.source_sha256, "mapping_sha256": row.mapping_sha256,
        "file_name": row.file_name, "staged_by": str(row.staged_by), "staged_at": row.staged_at.isoformat(),
        "activated_at": row.activated_at.isoformat() if row.activated_at else None,
        "mapping": row.mapping, "reconciliation": row.reconciliation}


class HistoricalValueService:
    @staticmethod
    async def activate(db, *, batch_id, data, actor_id):
        from app.config import settings
        if not settings.HISTORICAL_IMPORT_APPLY_ENABLED:
            raise ForbiddenException("历史接入当前仅允许预览与映射，最终写入开关尚未开启")
        batch = await db.get(HistoricalImportBatch, batch_id)
        if batch is None:
            raise NotFoundException("历史批次不存在")
        await db.execute(select(Project.id).where(Project.id == batch.project_id).with_for_update())
        await db.refresh(batch)
        if batch.state == "activated":
            return batch_dict(batch)
        if batch.state != "staged" or batch.reconciliation["activation_blockers"]:
            raise ConflictException("历史批次仍有未处理的来源差异，不能启用期初")
        current = (await db.execute(select(OpeningBalance).where(OpeningBalance.project_id == batch.project_id,
            OpeningBalance.superseded_at.is_(None)).execution_options(populate_existing=True))).scalars().all()
        scopes = batch.mapping["scopes"]
        target_scopes = {m["scope_key"] for m in scopes}
        existing = {r.scope_key: r for r in current if r.scope_key in target_scopes}
        expected = {normalize_uuid(r.id) for r in existing.values()}
        if expected != {normalize_uuid(v) for v in data.supersedes_opening_ids}:
            raise ConflictException("当前期初已存在或已变化，须明确引用被替代的版本；不得重复叠加")
        source_sheets = {s["sheet"]: s for s in batch.preview["sheets"]}
        project = await db.get(Project, str(batch.project_id), populate_existing=True)
        if any(m.get("business_week_end_weekday") is not None and m["business_week_end_weekday"] != project.weekly_report_end_weekday for m in scopes):
            raise ConflictException("项目报告周界已变化，须保存与当前配置一致的新接入批次")
        cutoffs = {business_history_view(source_sheets[m["sheet"]], m)["opening_preview"]["cutoff_date"] for m in scopes}
        cutoffs |= {r.cutoff_date.isoformat() for r in current if r.scope_key not in target_scopes}
        if len(cutoffs) != 1 or None in cutoffs:
            raise ValidationException("同项目活动期初须使用同一业务截点；不能按上传日或混合截点累计")
        used_tasks = set((await db.execute(select(OpeningTaskQuantity.work_task_id).join(OpeningBalance,
            OpeningBalance.id == OpeningTaskQuantity.opening_id).where(OpeningBalance.project_id == batch.project_id,
                OpeningBalance.superseded_at.is_(None), ~OpeningBalance.scope_key.in_(target_scopes)))).scalars().all())
        now = utcnow_naive()
        async with db.begin_nested():
            for mapping in scopes:
                sheet = business_history_view(source_sheets[mapping["sheet"]], mapping)
                preview = sheet["opening_preview"]
                old = existing.get(mapping["scope_key"])
                version = (await db.scalar(select(func.max(OpeningBalance.version_number)).where(
                    OpeningBalance.project_id == batch.project_id, OpeningBalance.scope_key == mapping["scope_key"])) or 0) + 1
                years, complete = opening_years(sheet, prefer_cumulative=mapping["mismatch_resolution"] == "use_source_cumulative",
                    confirmed_zero_years=mapping.get("confirmed_zero_production_years", []))
                opening = OpeningBalance(batch_id=batch.id, project_id=batch.project_id, scope_key=mapping["scope_key"], version_number=version,
                    cutoff_date=date.fromisoformat(preview["cutoff_date"]), currency=mapping["currency"],
                    amount=Decimal(preview["amount"]) if preview["amount"] is not None else None, year_allocations=years,
                    allocation_complete=complete, source={"source_sha256": batch.source_sha256, "sheet": sheet["sheet"],
                        "amount_source": preview["amount_source"], "raw_amount": preview["raw_amount"],
                        "history_included_in_opening": True, "coverage_from": sheet["periods"][0]["period_start"],
                        "resolution": mapping["mismatch_resolution"], "resolution_note": mapping["resolution_note"],
                        "original_cutoff_date": preview.get("original_cutoff_date", preview["cutoff_date"]),
                        "business_calendar": preview.get("business_calendar"),
                        "confirmed_zero_production_years": mapping.get("confirmed_zero_production_years", []),
                        "zero_production_note": mapping.get("zero_production_note")},
                    activated_by=actor_id, activated_at=now, supersedes_id=old.id if old else None)
                if old:
                    old.superseded_at = now
                db.add(opening); await db.flush()
                quantities = {q["source_key"]: q for q in preview["quantity_items"]}
                for link in mapping["task_links"]:
                    q = quantities.get(link["source_key"])
                    if q is None:
                        continue  # unknown source quantity is not zero
                    task = (await db.execute(select(WorkTask).where(WorkTask.id == link["work_task_id"]).with_for_update()
                        .execution_options(populate_existing=True))).scalar_one_or_none()
                    if task is None or normalize_uuid(task.project_id) != normalize_uuid(batch.project_id):
                        raise ForbiddenException("期初任务已移出项目，不能继续接入")
                    if normalize_unit(task.unit) != normalize_unit(q["unit"]) or task.id in used_tasks:
                        raise ConflictException("期初单位已变化或任务已在其他范围计入；不能重复累计")
                    used_tasks.add(task.id)
                    db.add(OpeningTaskQuantity(opening_id=opening.id, work_task_id=task.id, quantity=q["quantity"],
                        unit=normalize_unit(q["unit"]), source={"source_sha256": batch.source_sha256, "sheet": sheet["sheet"], **q}))
            batch.state = "activated"; batch.activated_by = actor_id; batch.activated_at = now
            await db.flush()
        return batch_dict(batch)

    @staticmethod
    async def active_openings(db, project_id, *, fact_cutoff=None):
        cutoff = fact_cutoff or utcnow_naive()
        return (await db.execute(select(OpeningBalance).where(OpeningBalance.project_id == project_id,
            OpeningBalance.activated_at <= cutoff, or_(OpeningBalance.superseded_at.is_(None), OpeningBalance.superseded_at > cutoff))
            .order_by(OpeningBalance.scope_key))).scalars().all()

    @staticmethod
    async def stage(db, *, project_id, data, preview, actor_id):
        project = (await db.execute(select(Project).where(Project.id == project_id).with_for_update())).scalar_one_or_none()
        if project is None:
            raise NotFoundException("项目不存在")
        if preview.get("source_sha256") != data.source_sha256 or preview.get("schema_version") != "history-preview-v1":
            raise ConflictException("文件摘要与解析预览不一致，不能使用客户端自行拼造的结果")
        mapping = data.model_dump(mode="json", exclude={"request_id"})
        # Preserve the canonical hash of pre-calendar request retries.
        for scope in mapping["scopes"]:
            if scope.get("business_week_end_weekday") is None:
                scope.pop("business_week_end_weekday", None); scope.pop("business_calendar_note", None)
            if not scope.get("confirmed_zero_production_years"):
                scope.pop("confirmed_zero_production_years", None); scope.pop("zero_production_note", None)
        digest = canonical_hash(mapping)
        old = (await db.execute(select(HistoricalImportBatch).where(HistoricalImportBatch.project_id == project.id,
            HistoricalImportBatch.request_id == data.request_id))).scalar_one_or_none()
        if old:
            if old.source_sha256 != data.source_sha256 or old.mapping_sha256 != digest:
                raise ConflictException("同一历史接入请求内容已变化；请保存新的批次版本")
            return batch_dict(old)
        duplicate = (await db.execute(select(HistoricalImportBatch).where(HistoricalImportBatch.project_id == project.id,
            HistoricalImportBatch.source_sha256 == data.source_sha256, HistoricalImportBatch.mapping_sha256 == digest))).scalar_one_or_none()
        if duplicate:
            return batch_dict(duplicate)
        sheet_lookup = {s["sheet"]: s for s in preview["sheets"]}
        if len({m.sheet for m in data.scopes}) != len(data.scopes) or len({m.scope_key for m in data.scopes}) != len(data.scopes):
            raise ValidationException("同一批次的工作表和范围标识不能重复")
        links, reconciliation = {}, {"scopes": [], "activation_blockers": []}
        for scope in data.scopes:
            source = sheet_lookup.get(scope.sheet)
            if source is None:
                raise ValidationException("选择的工作表不在原文件解析结果中")
            source = business_history_view(source, scope.model_dump(mode='json'))
            if scope.business_week_end_weekday is not None and scope.business_week_end_weekday != project.weekly_report_end_weekday:
                raise ValidationException("历史业务结算日须与项目周报配置一致")
            source_keys = {i["source_key"]: i for i in source["items"]}
            if len({r.source_key for r in scope.task_links}) != len(scope.task_links):
                raise ValidationException("同一原表行不能关联两次")
            tasks = set()
            for link in scope.task_links:
                item = source_keys.get(link.source_key)
                if item is None:
                    raise ValidationException("任务映射必须引用当前工作表的原表行")
                task = await db.get(WorkTask, str(link.work_task_id))
                if task is None or normalize_uuid(task.project_id) != normalize_uuid(project.id):
                    raise ForbiddenException("历史工程量任务不属于当前项目")
                if normalize_unit(task.unit) != normalize_unit(item["unit"]):
                    raise ValidationException("历史工程量与任务单位不一致，不能静默换算或合并")
                if normalize_uuid(task.id) in tasks or normalize_uuid(task.id) in links.values():
                    raise ValidationException("多个原表行不能重复计入同一任务期初，请先核定量的对应关系")
                tasks.add(normalize_uuid(task.id)); links[link.source_key] = normalize_uuid(task.id)
            gaps = [g for g in source["gaps"] if g["code"] != "currency_confirmation_required"]
            fatal = [g for g in gaps if g["code"] != "cumulative_period_mismatch"]
            mismatches = [g for g in gaps if g["code"] == "cumulative_period_mismatch"]
            if fatal or mismatches and scope.mismatch_resolution == "pending":
                reconciliation["activation_blockers"].append({"scope_key": scope.scope_key, "gaps": fatal + mismatches})
            opening = source["opening_preview"]
            if opening["cutoff_date"] is None:
                reconciliation["activation_blockers"].append({"scope_key": scope.scope_key, "gaps": [{"code": "opening_cutoff_missing"}]})
            reconciliation["scopes"].append({"sheet": scope.sheet, "scope_key": scope.scope_key, "currency": scope.currency,
                "cutoff_date": opening["cutoff_date"], "original_cutoff_date": opening.get("original_cutoff_date", opening["cutoff_date"]),
                "business_calendar": opening.get("business_calendar"),
                "confirmed_zero_production_years": scope.confirmed_zero_production_years, "zero_production_note": scope.zero_production_note,
                "opening_amount": opening["amount"], "mapped_quantity_items": len(scope.task_links),
                "known_quantity_items": opening["known_quantity_items"], "source_gaps": source["gaps"],
                "business_periods": [{"granularity": p["granularity"],
                    "original_period_start": p.get("original_period_start", p["period_start"]),
                    "original_period_end": p.get("original_period_end", p["period_end"]),
                    "period_start": p["period_start"], "period_end": p["period_end"], "original_amount": p["amount"],
                    "selected_report_amount": p.get("selected_report_amount"), "selected_report_basis": p.get("selected_report_basis"),
                    "report_amount": p.get("selected_report_amount") if p.get("selected_report_amount") is not None else
                        None if Decimal(p.get("cumulative_vs_period_cent_delta") or "0") != 0 else p["amount"]}
                    for p in source["periods"]],
                "row_reconciliation_differences": source["row_reconciliation_differences"], "resolution": scope.mismatch_resolution,
                "resolution_note": scope.resolution_note, "no_daily_logs_or_approvals_created": True})
        row = HistoricalImportBatch(project_id=project.id, request_id=data.request_id, source_sha256=data.source_sha256,
            mapping_sha256=digest, file_name=preview["file_name"], parser_version=preview["parser_version"], state="staged",
            preview=preview, mapping=mapping, reconciliation=reconciliation, staged_by=actor_id)
        async with db.begin_nested():
            db.add(row); await db.flush()
            for scope in data.scopes:
                source = business_history_view(sheet_lookup[scope.sheet], scope.model_dump(mode='json'))
                periods = {p.get("original_period_end", p["period_end"]): p for p in source["periods"]}
                for period in source["periods"]:
                    db.add(HistoricalPeriodValue(batch_id=row.id, project_id=project.id, scope_key=scope.scope_key,
                        source_key=f'{scope.sheet}:summary', kind="value_summary", granularity=period["granularity"],
                        period_start=date.fromisoformat(period["period_start"]), period_end=date.fromisoformat(period["period_end"]),
                        currency=scope.currency, amount=Decimal(period["amount"]) if period["amount"] is not None else None,
                        source={"source_sha256": data.source_sha256, "sheet": scope.sheet, **period}))
                for item in source["items"]:
                    for values in item["periods"]:
                        quantity = values["quantity"]["raw_decimal"]
                        if quantity is None:
                            continue
                        period = periods[values["period_end"]]
                        db.add(HistoricalPeriodValue(batch_id=row.id, project_id=project.id, scope_key=scope.scope_key,
                            source_key=item["source_key"], kind="task_quantity", granularity=period["granularity"],
                            period_start=date.fromisoformat(period["period_start"]), period_end=date.fromisoformat(period["period_end"]),
                            work_task_id=links.get(item["source_key"]), quantity=quantity, unit=normalize_unit(item["unit"]),
                            source={"source_sha256": data.source_sha256, "sheet": scope.sheet, "row": item["source_row"], **values,
                                "business_period_start": period["period_start"], "business_period_end": period["period_end"],
                                "business_calendar": period.get("business_calendar")}))
            await db.flush()
        return batch_dict(row)
