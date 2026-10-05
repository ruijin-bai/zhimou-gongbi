"""报告量值仅来自共享净账本；快照保留完整数据，而非重新解释历史日报。"""
import hashlib
import json
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import Numeric, func, select

from app.core.exceptions import ValidationException
from app.core.time_utils import utcnow_naive
from app.models.daily_log import DailyLog, DailyLogStatus, DailyLogImage
from app.models.fact_ledger import ActualEntry, WorkTask, TaskPlanMapping
from app.models.image import SiteImage
from app.models.p6 import P6Import, P6Task
from app.models.workpoint import Workpoint
from app.models.issue import Issue
from app.models.project import Project
from app.models.production_plan import WeeklyPlanTask
from app.services.ledger_statistics_service import LedgerStatisticsService
from app.utils.resource_observations import observe_resources, format_observations, material_kind
from app.services.report_upgrade_sources_service import UPGRADE_MODELS, IGNORED_FIELDS

METRIC_VERSION = "report-ledger-v2"
SOURCE_MODELS = {"daily_log": DailyLog, "image": SiteImage, "actual_entry": ActualEntry,
                 "p6_task": P6Task, "p6_import": P6Import,
                 "task_plan_mapping": TaskPlanMapping, "work_task": WorkTask, "plan_task": WeeklyPlanTask, "issue": Issue}
SOURCE_MODELS.update(UPGRADE_MODELS)
TABLE_KINDS = {model.__tablename__: kind for kind, model in SOURCE_MODELS.items()}


def json_value(value):
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if hasattr(value, "value"):
        return value.value
    if isinstance(value, dict):
        return {str(key): json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def record_payload(record):
    payload = {}
    for column in record.__table__.columns:
        if column.key in IGNORED_FIELDS.get(record.__tablename__, set()):
            continue
        value = getattr(record, column.key)
        if value is not None and isinstance(column.type, Numeric):
            value = format(Decimal(str(value)).normalize(), "f")
        payload[column.key] = json_value(value)
    return payload


def payload_at_frozen_schema(record, frozen_data):
    """Compare the fields frozen by that report, not columns introduced by a later migration."""
    current = record_payload(record)
    if isinstance(frozen_data, dict):
        return {key: current.get(key) for key in frozen_data}
    return current


def content_digest(payload):
    return hashlib.sha256(json.dumps(json_value(payload), ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()


def frozen_record(record):
    payload = record_payload(record)
    return {"source_kind": TABLE_KINDS[record.__tablename__], "source_id": str(record.id),
            "data": payload, "content_sha256": content_digest(payload)}


def scalar(stats):
    actuals, amounts = stats.get("actuals", []), stats.get("amounts", [])
    single = actuals[0] if len(actuals) == 1 else None
    amount = amounts[0] if len(amounts) == 1 and not stats.get("entries_without_price") else None
    return {"quantity": Decimal(str(single["net_quantity"])) if single else None,
            "unit": single["unit"] if single else None,
            "amount": Decimal(str(amount["amount"])) if amount else None,
            "currency": amount["currency"] if amount else None,
            "work_task_id": single["work_task_id"] if single else None}


class ReportLedgerService:
    @staticmethod
    async def approved_logs(db, *, project_id, workpoint_id, start_date, as_of, fact_cutoff):
        conditions = [DailyLog.project_id == project_id, DailyLog.date >= start_date,
                      DailyLog.date <= as_of, DailyLog.status == DailyLogStatus.submitted,
                      (DailyLog.output_value_published_at.is_(None) |
                       (DailyLog.output_value_published_at <= fact_cutoff))]
        if workpoint_id:
            conditions.append(DailyLog.workpoint_id == workpoint_id)
        return list((await db.execute(select(DailyLog).where(*conditions).order_by(DailyLog.date, DailyLog.id))).scalars())

    @staticmethod
    async def capture(db, *, project_id, workpoint_id, start_date, as_of, fact_cutoff=None, next_month_after=None, report_kind=None):
        cutoff = fact_cutoff or utcnow_naive()
        if cutoff.tzinfo:
            cutoff = cutoff.astimezone(timezone.utc).replace(tzinfo=None)
        if as_of < start_date:
            raise ValidationException("as_of 不能早于报告期间起点")
        scope = {"project_id": project_id, "workpoint_id": workpoint_id, "as_of": as_of, "fact_cutoff": cutoff}
        current = await LedgerStatisticsService.snapshot(db, **scope, start_date=start_date)
        cumulative = await LedgerStatisticsService.snapshot(db, **scope)
        previous = await LedgerStatisticsService.snapshot(db, **{**scope, "as_of": start_date - timedelta(days=1),
            "start_date": start_date - timedelta(days=(as_of - start_date).days + 1)})
        entry_ids = cumulative["entry_ids"]
        entries = list((await db.execute(select(ActualEntry).where(ActualEntry.id.in_(entry_ids)))).scalars()) if entry_ids else []
        task_ids = {entry.work_task_id for entry in entries}
        task_conditions = [WorkTask.project_id == project_id]
        if workpoint_id:
            task_conditions.append(WorkTask.workpoint_id == workpoint_id)
        tasks = list((await db.execute(select(WorkTask).where(*task_conditions))).scalars())
        from app.services.task_configuration_service import task_config_at
        configs = {str(task.id): await task_config_at(db, task, cutoff) for task in tasks}
        task_map = {str(task.id): task for task in tasks}
        imp = (await db.execute(select(P6Import).where(P6Import.project_id == project_id,
            func.coalesce(P6Import.imported_at, P6Import.created_at) <= cutoff)
            .order_by(func.coalesce(P6Import.imported_at, P6Import.created_at).desc(), P6Import.id).limit(1))).scalar_one_or_none()
        plans, mappings = [], []
        p6 = {"basis": "actual_entries", "import": None, "items": [], "notes": ["截点之前无P6计划快照，计划偏差未知。"]}
        if imp is not None:
            from app.services.p6_service import compute_variance
            p6 = await compute_variance(db, project_id, import_id=str(imp.id), as_of=as_of, fact_cutoff=cutoff)
            mappings = list((await db.execute(select(TaskPlanMapping).where(
                TaskPlanMapping.project_id == project_id, TaskPlanMapping.import_id == imp.id,
                TaskPlanMapping.confirmed_at <= cutoff,
                (TaskPlanMapping.superseded_at.is_(None) | (TaskPlanMapping.superseded_at > cutoff)),
                *([TaskPlanMapping.work_task_id.in_(list(task_map))] if workpoint_id else [])))).scalars())
            plan_ids = {mapping.p6_task_id for mapping in mappings}
            plans = list((await db.execute(select(P6Task).where(P6Task.import_id == imp.id,
                *([P6Task.id.in_(plan_ids)] if workpoint_id else [])))).scalars())
            if workpoint_id:
                p6["items"] = [item for item in p6["items"] if item.get("p6_task_id") in {str(i) for i in plan_ids}]
        logs = await ReportLedgerService.approved_logs(db, **scope, start_date=start_date)
        source_log_ids = set(cumulative["daily_log_ids"]) | {str(log.id) for log in logs}
        source_log_ids.update(item["id"] for stats in (current, cumulative, previous)
                              for item in stats.get("approved_logs_without_ledger", []))
        source_logs = list((await db.execute(select(DailyLog).where(DailyLog.id.in_(source_log_ids),
            DailyLog.project_id == project_id))).scalars()) if source_log_ids else []
        image_ids = set(cumulative["image_ids"])
        if source_logs:
            image_ids.update(str(item) for item in (await db.execute(select(DailyLogImage.image_id).where(
                DailyLogImage.daily_log_id.in_([log.id for log in source_logs])))).scalars())
        images = list((await db.execute(select(SiteImage).where(SiteImage.id.in_(image_ids),
            SiteImage.project_id == project_id))).scalars()) if image_ids else []
        issues = list((await db.execute(select(Issue).where(Issue.project_id == project_id,
            Issue.created_at <= min(datetime.combine(as_of, time.max), cutoff),
            *([Issue.workpoint_id == workpoint_id] if workpoint_id else [])))).scalars())
        next_plans = []
        if next_month_after is not None:
            from app.utils.date_utils import get_month_range
            next_start = (next_month_after.replace(day=1) + timedelta(days=32)).replace(day=1)
            next_end = get_month_range(next_start)[1]
            next_plans = list((await db.execute(select(WeeklyPlanTask).where(
                WeeklyPlanTask.project_id == project_id, WeeklyPlanTask.week_start >= next_start,
                WeeklyPlanTask.week_start <= next_end, WeeklyPlanTask.created_at <= cutoff,
                *([WeeklyPlanTask.workpoint_id == workpoint_id] if workpoint_id else []))
                .order_by(WeeklyPlanTask.week_start, WeeklyPlanTask.name))).scalars())
        records = [frozen_record(record) for record in [*entries, *tasks, *plans, *mappings, *source_logs, *images, *issues, *next_plans, *([imp] if imp else [])]]
        from app.services.report_value_service import ReportValueService
        from app.services.progress_metrics_service import ProgressMetricsService
        from app.services.report_upgrade_sources_service import capture_upgrade_sources
        value_report = await ReportValueService.capture(db, project_id=project_id, workpoint_id=workpoint_id,
            start_date=start_date, as_of=as_of, fact_cutoff=cutoff)
        project = await db.get(Project, project_id)
        workpoint = await db.scalar(select(Workpoint).where(Workpoint.id == workpoint_id,
            Workpoint.project_id == project_id)) if workpoint_id else None
        kind = report_kind or ('monthly' if next_month_after is not None else 'weekly')
        if kind not in ('weekly', 'monthly'): raise ValidationException('报告类型无效')
        value_report['report_context'] = {'version': 'report-context-v1', 'report_kind': kind,
            'template_version': 'internal-value-'+kind+'-v1', 'metric_version': METRIC_VERSION,
            'project_name': project.name if project else None, 'project_code': project.code if project else None,
            'workpoint_name': workpoint.name if workpoint else None, 'timezone': project.timezone if project else None,
            'source_mode': project.data_environment if project else 'legacy_unknown',
            'reporting_calendar': {'version': 'project-report-week-v1',
                'weekly_report_end_weekday': project.weekly_report_end_weekday if project else None,
                'boundary': 'inclusive_start_and_end'}}
        value_report['content_sha256'] = content_digest({k:v for k,v in value_report.items() if k!='content_sha256'})
        physical_progress = await ProgressMetricsService.compute(db, project_id=project_id, as_of=as_of, fact_cutoff=cutoff)
        records.extend(await capture_upgrade_sources(db, project_id=project_id, as_of=as_of, fact_cutoff=cutoff,
            value_snapshot=value_report, physical_snapshot=physical_progress, source_logs=source_logs, source_issue_ids=[issue.id for issue in issues]))
        from app.services.report_field_notes_service import capture_field_notes
        field_notes, field_records = await capture_field_notes(db, project_id=project_id, start_date=start_date,
            as_of=as_of, fact_cutoff=cutoff, workpoint_id=workpoint_id)
        records.extend(frozen_record(record) for record in field_records)
        records = list({(item['source_kind'], item['source_id']): item for item in records}.values())
        records.sort(key=lambda item: (item["source_kind"], item["source_id"]))
        snapshot = json_value({"schema_version": 1, "metric_version": METRIC_VERSION, "basis": "actual_entries",
            "scope": {"project_id": str(project_id), "workpoint_id": str(workpoint_id) if workpoint_id else None,
                      "start_date": start_date, "as_of": as_of, "fact_cutoff": cutoff},
            "period": current, "cumulative": cumulative, "previous_period": previous,
            "p6": p6, "task_configuration": configs, "records": records,
            "value_report": value_report, "physical_progress": physical_progress,
            "field_notes": field_notes,
            "next_month_plan_ids": [str(plan.id) for plan in next_plans],
            "resource_observations": observe_resources(logs),
            "resource_basis": "逐条已批准日报观察；无身份、工时或班次依据，不合计人天/台班。历史无批准时间者仅作来源待核记录。",
            "missing_sources": [{"source_kind": "image", "source_id": i} for i in sorted(image_ids - {str(image.id) for image in images})],
            "limits": ["批准实绩不等于业主计量认证、支付或结算。", "金额按币种/来源分组；缺价条目单列，未知不补零。"]})
        snapshot["content_sha256"] = content_digest(snapshot)
        return snapshot

    @staticmethod
    def next_month_plan(snapshot):
        ids = set(snapshot.get("next_month_plan_ids", []))
        plans = [item["data"] for item in snapshot["records"] if item["source_kind"] == "plan_task" and item["source_id"] in ids]
        if not plans:
            if snapshot.get("value_report"):
                return ""
            return "截点前未录入下月周计划；下月目标未知。P6计划对照见冻结明细。"
        lines = ["【旧周计划参考】以下为独立录入目标，不代替P6工程归属或计价依据。"]
        for plan in sorted(plans, key=lambda item: (item["week_start"], item["name"])):
            bits = []
            if plan["target_quantity"] is not None:
                bits.append(f"计划 {plan['target_quantity']} {plan['quantity_unit']}")
            if plan["target_output_value"] is not None:
                bits.append(f"计划金额 {plan['target_output_value']}（原记录未提供币种）")
            if plan["owner_name"]:
                bits.append(f"责任人 {plan['owner_name']}")
            lines.append(f"· {plan['week_start']} 起：{plan['name']}（{'｜'.join(bits)}）")
        return "\n".join(lines)

    @staticmethod
    def metrics(snapshot):
        period, cumulative = scalar(snapshot["period"]), scalar(snapshot["cumulative"])
        config = snapshot.get("task_configuration", {}).get(period["work_task_id"]) if period["work_task_id"] else None
        target = Decimal(str(config["target_quantity"])) if config and config.get("target_quantity") is not None else None
        compatible = config and period["unit"] == config.get("unit")
        comparable = compatible and target is not None and target > 0 and period["work_task_id"] == cumulative["work_task_id"] and cumulative["quantity"] is not None
        return {"total_quantity": period["quantity"], "quantity_unit": period["unit"],
            "total_output_value": period["amount"], "cumulative_quantity": cumulative["quantity"] if
                period["work_task_id"] == cumulative["work_task_id"] else None,
            "cumulative_output_value": cumulative["amount"], "contract_quantity": target if compatible else None,
            "contract_value": None,
            "completion_percent": round(cumulative["quantity"] / target * 100) if comparable else None,
            "completion_percent_start": round((cumulative["quantity"] - period["quantity"]) / target * 100) if comparable else None,
            "target_quantity": None, "target_output_value": None, "plan_quantity_rate": None,
            "plan_output_rate": None, "plan_status": "no_plan" if not snapshot["p6"].get("items") else "no_data",
            "plan_comparison": json.dumps(snapshot["p6"].get("items", []), ensure_ascii=False)}

    @staticmethod
    def progress(snapshot, logs):
        if snapshot.get("value_report"):
            return "\n".join(f"{log.date.isoformat()}：{log.completion}" for log in logs if log.completion)
        source_labels = {"real_capture": "现场采集", "synthetic": "合成测试", "demo": "演示", "legacy_unknown": "来源待核"}
        task_names = {str(record["source_id"]): (
            str(record["data"].get("process_name") or "").strip(),
            str(record["data"].get("process_code") or "").strip())
            for record in snapshot.get("records", []) if record["source_kind"] == "work_task"}
        used_tasks = {str(item["work_task_id"]) for key in ("period", "cumulative", "previous_period")
                      for item in snapshot[key]["actuals"]}
        name_counts = {}
        for task_id in used_tasks:
            name, _ = task_names.get(task_id, ("", ""))
            if name:
                name_counts[name] = name_counts.get(name, 0) + 1
        lines = [f"【统计依据】净实绩账本；发生日期截至 {snapshot['scope']['as_of']}，已知事实截至 {snapshot['scope']['fact_cutoff']}。"]
        for label, key in (("本期", "period"), ("累计", "cumulative"), ("上期对照", "previous_period")):
            stats = snapshot[key]
            for item in stats["actuals"]:
                name, code = task_names.get(str(item["work_task_id"]), ("", ""))
                task_label = name or "任务名称待核"
                if code and (not name or (name_counts.get(name, 0) > 1 and code != name)):
                    task_label += f"（工序：{code}）"
                metric_label = "工程量" if item["metric_code"] == "quantity" else "计量口径待核"
                source_label = source_labels.get(item["source_kind"], "来源待核")
                lines.append(f"【{label}{metric_label}】{task_label}（{source_label}）：{item['net_quantity']} {item['unit']}")
            for amount in stats["amounts"]:
                source_label = source_labels.get(amount["source_kind"], "来源待核")
                lines.append(f"【{label}金额】{source_label}：{amount['amount']} {amount['currency']}")
            if not stats["entry_count"]:
                lines.append(f"【{label}账本】无已发布实绩，数量及金额未知。")
            if stats["entries_without_price"]:
                lines.append(f"【{label}价格缺口】{stats['entries_without_price']} 笔缺单价或币种；金额分组仅列有依据部分。")
            if stats.get("approved_logs_without_ledger"):
                lines.append(f"【{label}旧批准未入账】{len(stats['approved_logs_without_ledger'])} 份单列，不回填、不并入量值。")
        lines.append("【P6计划对照】" + ("按确认施工任务及分配比例，详见冻结明细；日期线性百分比仅为参考。" if snapshot["p6"].get("items") else "缺可用计划或明确关联，计划偏差未知。"))
        lines.append("【可选资源与文字依据】" + snapshot["resource_basis"])
        lines.extend(f"{log.date.isoformat()}: {log.completion or '无记录'}" for log in logs)
        return "\n".join(lines)

    @staticmethod
    async def breakdown(db, snapshot, logs):
        rows = [record["data"] for record in snapshot["records"] if record["source_kind"] == "actual_entry"]
        tasks = {record["source_id"]: record["data"] for record in snapshot["records"] if record["source_kind"] == "work_task"}
        wp_ids = {str(log.workpoint_id) for log in logs} | {tasks[row["work_task_id"]]["workpoint_id"] for row in rows
            if row["work_task_id"] in tasks and row["occurrence_date"] >= snapshot["scope"]["start_date"]}
        names = {str(point.id): point.name for point in (await db.execute(select(Workpoint).where(Workpoint.id.in_(wp_ids)))).scalars()}
        items = []
        for wp_id in sorted(wp_ids):
            wp_logs = [log for log in logs if str(log.workpoint_id) == wp_id]
            selected = [row for row in rows if tasks.get(row["work_task_id"], {}).get("workpoint_id") == wp_id
                        and row["occurrence_date"] >= snapshot["scope"]["start_date"]]
            normalized = [{**row, "quantity": Decimal(row["quantity"]), "unit_price": Decimal(row["unit_price"]) if row["unit_price"] is not None else None,
                           "amount_snapshot": Decimal(row["amount_snapshot"]) if row.get("amount_snapshot") is not None else None,
                           "evidence_image_ids": json.loads(row["evidence_image_ids"] or "[]")} for row in selected]
            stats = json_value(LedgerStatisticsService.summarize_rows(normalized))
            metrics = scalar(stats)
            observations = observe_resources(wp_logs)
            items.append({"workpoint_id": wp_id, "name": names.get(wp_id, "未命名分项"),
                "log_days": len({log.date for log in wp_logs}), "log_count": len(wp_logs),
                "person_days": None, "machinery_shifts": None, "resource_observations": observations,
                "quantity": json_value(metrics["quantity"]), "unit": metrics["unit"], "output_value": json_value(metrics["amount"]),
                "currency": metrics["currency"], "actuals": stats["actuals"], "amounts": stats["amounts"],
                "completion_percent": None, "plan_target_quantity": None, "plan_rate": None,
                "variance_quantity": None, "owner_name": None, "status": "no_data", "basis": "actual_entries"})
        return {"active_workpoints": len(items), "total_daily_logs": len(logs), "items": items}

    @staticmethod
    async def freeze(db, report_kind, report, snapshot):
        from app.services.report_source_service import ReportSourceService
        for item in snapshot["records"]:
            await ReportSourceService.freeze_record(db, report_kind=report_kind, report_id=str(report.id),
                project_id=str(report.project_id), report_revision=report.revision_number, item=item)
        await db.flush()

    @staticmethod
    async def recalculate(db, report, report_kind, *, fact_cutoff, correction):
        """仅用于更正自动修订；人工普通修订不走这里、不换来源口径。"""
        from app.services.report_service import ReportService, _source_snapshot, _compose_issues, _data_completeness
        from app.utils.date_utils import get_month_range
        from types import SimpleNamespace
        from app.services.report_text_service import generated_text
        text_keys = ("progress", "personnel_summary", "machinery_summary", "materials_summary", "issues_summary",
            "next_week_plan" if report_kind == "weekly" else "next_month_plan")
        previous_text = SimpleNamespace(ledger_snapshot=report.ledger_snapshot, **{key: getattr(report, key) for key in text_keys})
        start = report.week_start if report_kind == "weekly" else date.fromisoformat(f"{report.month}-01")
        end = report.week_end if report_kind == "weekly" else get_month_range(start)[1]
        as_of = report.as_of or end
        snapshot = await ReportLedgerService.capture(db, project_id=str(report.project_id),
            workpoint_id=str(report.workpoint_id) if report.workpoint_id else None,
            start_date=start, as_of=as_of, fact_cutoff=fact_cutoff,
            next_month_after=end if report_kind == "monthly" else None)
        snapshot["correction"] = correction
        snapshot.pop("content_sha256", None)
        snapshot["content_sha256"] = content_digest(snapshot)
        logs = await ReportLedgerService.approved_logs(db, project_id=str(report.project_id),
            workpoint_id=str(report.workpoint_id) if report.workpoint_id else None, start_date=start,
            as_of=as_of, fact_cutoff=fact_cutoff)
        for key, value in ReportLedgerService.metrics(snapshot).items():
            setattr(report, key, value)
        observations = snapshot["resource_observations"]
        report.total_person_days = observations["person_days"]
        report.total_machinery_days = observations["machinery_shifts"]
        report.personnel_summary = format_observations(observations, "personnel")
        report.machinery_summary = format_observations(observations, "machinery")
        report.materials_summary = format_observations(observations, "materials")
        report.materials_kind = material_kind(observations)
        report.progress = ReportLedgerService.progress(snapshot, logs)
        workpoint_id = str(report.workpoint_id) if report.workpoint_id else None
        issues = await ReportService._issue_breakdown(db, str(report.project_id), workpoint_id, start, as_of, fact_cutoff=fact_cutoff)
        report.issue_stats = json.dumps(issues, ensure_ascii=False)
        report.issues_summary = _compose_issues(issues, [f"{log.date}: {log.issues}" for log in logs if log.issues and log.issues != "无"])
        completeness = await _data_completeness(db, str(report.project_id), workpoint_id, start, as_of, logs)
        report.expected_days, report.reported_days = completeness["expected_days"], completeness["reported_days"]
        report.missing_dates = json.dumps(completeness["missing_dates"], ensure_ascii=False)
        images = [item for item in snapshot["records"] if item["source_kind"] == "image"]
        report.evidence = json.dumps({"records_count": len(images), "total_images": 0,
            "workpoint_count": len({item["data"].get("workpoint_id") for item in images}), "items": [],
            "verification_basis": "冻结影像记录；文件字节与可用性由来源校验/导出核验。"}, ensure_ascii=False)
        if report_kind == "monthly":
            report.next_month_plan = ReportLedgerService.next_month_plan(snapshot)
        text = generated_text(snapshot, {key: getattr(report, key) for key in text_keys}, previous_text)
        for key, value in text.items():
            setattr(report, key, value)
        report.workpoint_breakdown = json.dumps(await ReportLedgerService.breakdown(db, snapshot, logs), ensure_ascii=False) if not report.workpoint_id else None
        report.ledger_snapshot, report.as_of, report.fact_cutoff = snapshot, as_of, fact_cutoff
        report.metric_version, report.source_state = METRIC_VERSION, "captured"
        from app.services.report_narrative_evidence_service import mark_stale
        report.source_snapshot, report.source_cutoff_at = _source_snapshot(logs), utcnow_naive()
        report.ai_narrative = mark_stale(report.ai_narrative, "批准实绩更正已重算报告，旧AI保留为历史且不能直接采纳")
        await ReportLedgerService.freeze(db, report_kind, report, snapshot)
        return snapshot
