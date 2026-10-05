"""P6 的实际侧只读取任务账本；日期插值保留为参考，不能替代 P6 排程。"""
from decimal import Decimal
from sqlalchemy import select

from app.core.exceptions import ValidationException
from app.core.ids import normalize_uuid
from app.models.fact_ledger import TaskPlanMapping, WorkTask
from app.models.p6 import P6Import, P6Task
from app.models.workpoint import Workpoint
from app.services.ledger_statistics_service import LedgerStatisticsService
from app.services.standard_vocabulary_service import normalize_unit
from app.services.task_configuration_service import task_config_at as _config_at
from app.services.p6_node_progress import node_progress


async def compute(db, project_id, *, import_id, as_of, fact_cutoff, cutoff_mode):
    from app.services.p6_service import _build_variance_item, _empty_variance_summary
    if cutoff_mode not in ("strict", "include_late"):
        raise ValidationException("cutoff_mode 只能是 strict 或 include_late")
    query = select(P6Import).where(P6Import.project_id == project_id)
    if import_id:
        query = query.where(P6Import.id == import_id)
    imp = (await db.execute(query.order_by(P6Import.imported_at.desc()).limit(1))).scalar_one_or_none()
    if import_id and imp is None:
        raise ValidationException("所选计划版本不存在或不属于当前项目；不会自动换用另一版本")
    notes = ["实际口径：仅采用已批准发布的 ActualEntry；旧批准日报未入账时单列，不能按名称或工点猜配。",
             f"发生日期 as_of={as_of.isoformat()}；已知事实截点 fact_cutoff={fact_cutoff.isoformat() if fact_cutoff else '未设置'}；{cutoff_mode}。",
             "日期线性完成率仅供观察时间位置，非P6计划曲线；无排程依据不输出完工预测或关键路径损失天数。"]
    if cutoff_mode == "include_late":
        notes.append("include_late明确纳入发生截点之后的事实，不能当作as_of当天的历史状态。")
    snapshot = await LedgerStatisticsService.snapshot(db, project_id=project_id,
        as_of=as_of if cutoff_mode == "strict" else None, fact_cutoff=fact_cutoff)
    empty = {"project_id": str(project_id), "as_of": as_of.isoformat(),
             "fact_cutoff": fact_cutoff.isoformat() if fact_cutoff else None,
             "cutoff_mode": cutoff_mode, "basis": "actual_entries", "import": None,
             "summary": _empty_variance_summary(), "items": [], "notes": notes,
             "approved_logs_without_ledger": snapshot["approved_logs_without_ledger"]}
    if imp is None:
        notes.append("尚未导入P6计划；已确认事实仍保留在施工任务账本。")
        return empty
    tasks = (await db.execute(select(P6Task).where(P6Task.import_id == imp.id,
        P6Task.excluded.is_(False)).order_by(P6Task.task_code, P6Task.task_id))).scalars().all()
    condition = [TaskPlanMapping.project_id == project_id, TaskPlanMapping.import_id == imp.id]
    if fact_cutoff:
        condition += [TaskPlanMapping.confirmed_at <= fact_cutoff,
                      (TaskPlanMapping.superseded_at.is_(None) | (TaskPlanMapping.superseded_at > fact_cutoff))]
    else:
        condition.append(TaskPlanMapping.is_active.is_(True))
    pairs = (await db.execute(select(TaskPlanMapping, WorkTask).join(WorkTask,
        WorkTask.id == TaskPlanMapping.work_task_id).where(*condition))).all()
    mapped = {}
    for mapping, task in pairs:
        config = await _config_at(db, task, fact_cutoff)
        if config is not None:
            mapped.setdefault(normalize_uuid(mapping.p6_task_id), []).append((mapping, task, config))
    raw_rows = await LedgerStatisticsService.read_entries(db, project_id=project_id,
        as_of=as_of if cutoff_mode == "strict" else None, fact_cutoff=fact_cutoff)
    wp_map = {normalize_uuid(w.id): w for w in (await db.execute(select(Workpoint).where(
        Workpoint.project_id == project_id))).scalars().all()}
    items, allocated_rows = [], []
    for task in tasks:
        links = mapped.get(normalize_uuid(task.id), [])
        item = _build_variance_item(task, wp_map, {}, as_of, [])
        item.update({"p6_task_id": str(task.id), "import_id": str(imp.id),
            "actual_basis": "actual_entries", "planned_percent_basis": "date_linear_reference",
            "critical_basis": "p6_export", "source_sha256": imp.sha256,
            "planned_quantity_reference": item["planned_quantity"], "quantity_basis": "confirmed_work_tasks",
            "planned_quantity": None, "actual_quantity": None, "quantity_gap": None,
            "actual_percent": None, "percent_gap": None, "percent_gap_reference": None,
            "planned_value": None, "actual_value": None, "value_gap": None,
            "forecast_finish": None, "schedule_gap_days": None, "currency": None,
            "allocation_ratio": None, "status": "no_data"})
        rows, plan_units, metric_codes, target_total, target_known = [], set(), set(), Decimal(0), bool(links)
        planned_amounts = {}
        for mapping, stable, config in links:
            ratio = Decimal(mapping.allocation_ratio)
            plan_units.add(normalize_unit(config.get("unit")))
            metric_codes.add(config.get("metric_code"))
            target = config.get("target_quantity")
            if target is None:
                target_known = False
            else:
                target_total += Decimal(str(target)) * ratio
            if target is not None and config.get("unit_price") is not None and config.get("currency"):
                planned_amounts[config["currency"]] = planned_amounts.get(config["currency"], Decimal(0)) + Decimal(str(target)) * Decimal(str(config["unit_price"])) * ratio
            for raw in raw_rows:
                if normalize_uuid(raw["work_task_id"]) == normalize_uuid(stable.id):
                    row = dict(raw)
                    row["quantity"] *= ratio
                    rows.append(row)
        allocated_rows.extend(rows)
        stats = LedgerStatisticsService.summarize_rows(rows)
        groups = {}
        for group in stats["actuals"]:
            key = (group["unit"], group["metric_code"], group["source_kind"])
            groups[key] = groups.get(key, Decimal(0)) + group["net_quantity"]
        unit = next(iter(plan_units)) if len(plan_units) == 1 else None
        compatible_plan = bool(unit) and len(metric_codes) == 1 and next(iter(metric_codes)) == "quantity"
        if target_known and compatible_plan:
            item["planned_quantity"] = float(target_total)
        if len(groups) == 1 and compatible_plan:
            key, value = next(iter(groups.items()))
            if key[0] == unit and key[1] == "quantity":
                item["actual_quantity"] = float(value)
        if item["planned_quantity"] is not None and item["actual_quantity"] is not None:
            item["quantity_gap"] = round(item["actual_quantity"] - item["planned_quantity"], 3)
            if target_total > 0:
                item["actual_percent"] = round(float(Decimal(str(item["actual_quantity"])) / target_total * 100), 2)
        if item["actual_percent"] is not None and item["planned_percent"] is not None:
            item["percent_gap_reference"] = round(item["actual_percent"] - item["planned_percent"], 2)
        # 只凭已过截止日期且经确认量未完成，才给“逾期未完成”；过程曲线偏差仍未知。
        if task.planned_end and as_of > task.planned_end and item["actual_percent"] is not None:
            item["status"] = "lagging" if item["actual_percent"] < 100 else "on_track"
        item["quantity_unit"] = unit or task.quantity_unit
        item["actual_groups"] = [{"unit": k[0], "metric_code": k[1], "source_kind": k[2],
                                  "net_quantity": float(v)} for k, v in groups.items()]
        item["amounts"] = [{**a, "amount": float(a["amount"])} for a in stats["amounts"]]
        item["source_kinds"] = stats["source_kinds"]
        item["entry_ids"] = stats["entry_ids"]
        item["image_ids"] = stats["image_ids"]
        item["daily_log_ids"] = stats["daily_log_ids"]
        item["mappings"] = [{"id": str(m.id), "version": m.version_number,
            "work_task_id": str(s.id), "workpoint_id": str(s.workpoint_id),
            "allocation_ratio": float(m.allocation_ratio), "confirmed_at": m.confirmed_at.isoformat(),
            "target_quantity": c.get("target_quantity"), "unit": c.get("unit")} for m, s, c in links]
        item["planned_amounts"] = [{"currency": c, "amount": float(v.quantize(Decimal("0.01")))} for c, v in sorted(planned_amounts.items())]
        if stats["total_amount"] is not None:
            item["actual_value"] = float(stats["total_amount"])
            item["currency"] = stats["currency"]
        if len(planned_amounts) == 1 and item["currency"] in planned_amounts and target_known:
            item["planned_value"] = float(planned_amounts[item["currency"]])
            item["value_gap"] = round(item["actual_value"] - item["planned_value"], 2)
        explanation = ["基线/目标日期线性百分比为参考，计划曲线偏差及完工预测未判定。"]
        if not links:
            explanation.append("尚未确认施工任务及分配比例；旧工点对齐不代表事实计量关联，请人工确认分配比例。")
        elif not compatible_plan or not target_known:
            explanation.append("施工任务单位/目标量/计量项不完整或不可合计，完成率未知。")
        if len(groups) > 1:
            explanation.append("实际含不同单位、计量项或来源类别，分别显示，不能混算完成率。")
        if not rows:
            explanation.append("当前截点没有已发布实绩，不以零代替未知。")
        if stats["entries_without_price"]:
            explanation.append("部分实绩缺价格/币种，金额仅含有依据部分。")
        if task.is_critical is None and task.total_float_hours is None:
            explanation.append("来源缺浮时/关键标记，不判断关键路径影响。")
        item["note"] = "；".join(explanation)
        item['node_progress']=node_progress(imp,task,as_of=as_of,fact_cutoff=fact_cutoff,actual_percent=item.get('actual_percent'))
        items.append(item)
    stats = LedgerStatisticsService.summarize_rows(allocated_rows)
    units = {normalize_unit(i["quantity_unit"]) for i in items}
    comparable = bool(items) and len(units) == 1 and None not in units and len(stats["source_kinds"]) <= 1
    summary = _empty_variance_summary()
    summary.update({"task_total": len(tasks), "aligned_total": sum(bool(i["mappings"]) for i in items),
        "excluded_total": sum(bool(t.excluded) for t in (await db.execute(select(P6Task).where(P6Task.import_id == imp.id))).scalars().all()),
        "actual_value_total": float(stats["total_amount"]) if stats["total_amount"] is not None else None,
        "planned_value_total": None, "amounts": [{**a, "amount": float(a["amount"])} for a in stats["amounts"]],
        "currency": stats["currency"], "source_kinds": stats["source_kinds"]})
    for status in ("lagging", "on_track", "ahead", "no_data"):
        summary[status + "_count"] = sum(i["status"] == status for i in items)
    for key in ("planned_quantity", "actual_quantity"):
        summary[key + "_total"] = round(sum(i[key] for i in items), 3) if comparable and all(i[key] is not None for i in items) else None
    empty.update({"import": {"id": str(imp.id), "file_name": imp.file_name,
        "xer_project_name": imp.xer_project_name, "sha256": imp.sha256,
        "imported_at": imp.imported_at.isoformat() if imp.imported_at else None}, "summary": summary, "items": items})
    return empty
