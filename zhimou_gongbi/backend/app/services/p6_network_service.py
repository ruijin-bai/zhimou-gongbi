"""P6 固定批次的原始网络出处；只做有界拓扑阅读，不重算 CPM。

capture 必须由正常导入事务调用，ParsedXer 侧车和文件 SHA 是必要输入。
日历保留工作时段/例外日原文，尚未解码，任何小时均不换算为天。
"""
from collections import defaultdict, deque
from decimal import Decimal, InvalidOperation

from sqlalchemy import select, update
from sqlalchemy.orm.attributes import set_committed_value

from app.core.exceptions import NotFoundException, ValidationException
from app.core.time_utils import utcnow_naive
from app.models.p6 import P6Import, P6Task, P6SourceRelation, P6SourceCalendar
from app.utils.xer_parser import ParsedXer, build_wbs_path, grab

RELATION_TYPES = {value: value for value in ("FS", "SS", "FF", "SF")}
RELATION_TYPES.update({f"PR_{value}": value for value in ("FS", "SS", "FF", "SF")})


def _number(raw, *, strict=False, label="小时"):
    if raw is None or not str(raw).strip():
        return None
    try:
        value = Decimal(str(raw).strip().replace(",", ""))
        if not value.is_finite() or abs(value) >= Decimal("1000000000000"):
            raise InvalidOperation
        # Numeric(18,6) 不允许把超精度原值悄悄四舍五入。
        if value != value.quantize(Decimal("0.000001")):
            raise InvalidOperation
        return value
    except (InvalidOperation, ValueError):
        if strict:
            raise ValidationException(f"{label}必须是可存储的有限数值（最多6位小数）")
        return None


def _text(raw, limit, reasons, reason):
    value = str(raw).strip() if raw is not None else None
    if value and len(value) > limit:
        reasons.append(reason)
        return None  # 完整字符串仍保留在 raw_fields，不截断为另一个ID。
    return value or None


def _cycles(adjacency):
    """迭代式循环检查，返回含循环的作业，不依赖递归深度。"""
    color, cyclic, samples = {}, set(), []
    for start in adjacency:
        if color.get(start):
            continue
        path, positions = [start], {start: 0}
        color[start] = 1
        stack = [(start, iter(adjacency.get(start, ())))]
        while stack:
            node, children = stack[-1]
            child = next(children, None)
            if child is None:
                stack.pop(); color[node] = 2; positions.pop(node, None); path.pop()
            elif color.get(child) == 1:
                loop = path[positions[child]:]
                cyclic.update(loop)
                if len(samples) < 50:
                    samples.append(loop)
            elif not color.get(child):
                color[child] = 1; positions[child] = len(path); path.append(child)
                stack.append((child, iter(adjacency.get(child, ()))))
    return cyclic, samples


def _encoded_number(value):
    return str(value) if value is not None else None


async def capture(db, import_record, parsed, *, source="xer_import", source_sha256=None):
    """仅追加缺失出处，不 commit；旧批次重放不改变作业/映射/原导入时间。

    必须传上传原字节计算的 SHA，或带该 SHA 的 ParsedXer。普通 dict 无原行侧车
    不被当作可信出处。完整捕获再次调用为只读幂等返回。
    """
    sha = source_sha256 or getattr(parsed, "source_sha256", None)
    if not isinstance(parsed, ParsedXer) or not sha or sha != import_record.sha256 or (
        parsed.source_sha256 is not None and parsed.source_sha256 != sha
    ):
        raise ValidationException("网络出处必须来自当前批次同SHA的原始XER解析结果")
    if source not in {"xer_import", "legacy_sha_replay"}:
        raise ValidationException("未知的P6出处捕获方式")
    metadata = import_record.network_metadata or {}
    if metadata.get("capture_complete") and metadata.get("sha256") == sha:
        return metadata
    raw_rows = parsed.source_rows
    for table in ("TASK", "TASKPRED", "CALENDAR"):
        if len(raw_rows.get(table, [])) != len(parsed.get(table, [])):
            raise ValidationException(f"{table}缺少完整原行出处，不能补造")

    # 在任何来源写入前验证整个批次，非法 lag 交由导入外层事务整体回滚。
    lags = [_number(grab(row, "lag_hr_cnt", "lag_hours"), strict=True,
                    label=f"TASKPRED第{index + 1}行lag")
            for index, row in enumerate(parsed.get("TASKPRED", []))]
    now = utcnow_naive()
    with db.no_autoflush:
        tasks = (await db.execute(select(P6Task).where(
            P6Task.import_id == import_record.id, P6Task.project_id == import_record.project_id))).scalars().all()
        existing_relations = (await db.execute(select(P6SourceRelation).where(
            P6SourceRelation.import_id == import_record.id))).scalars().all()
        existing_calendars = (await db.execute(select(P6SourceCalendar).where(
            P6SourceCalendar.import_id == import_record.id))).scalars().all()
    by_external = {task.task_id: task for task in tasks}
    original_tasks = defaultdict(list)
    for index, row in enumerate(parsed.get("TASK", [])):
        original_tasks[grab(row, "task_id")].append((row, raw_rows["TASK"][index]))
    endpoint_map = {}
    task_reasons, unresolved_task_rows = [], []
    for external, rows in original_tasks.items():
        task = by_external.get(external)
        if not external or len(rows) != 1 or task is None:
            task_reasons.append({"reason": "missing_or_duplicate_task_source", "source_id": external})
            unresolved_task_rows.extend(raw for _, raw in rows)
            continue
        row, raw = rows[0]
        endpoint_map[(external, grab(row, "proj_id"))] = task
        values = {}
        if task.source_snapshot is None:
            values["source_snapshot"] = {"sha256": sha, "source": source,
                "captured_at": now.isoformat(), "row": raw}
        if task.planned_duration_hours is None:
            duration_raw = grab(row, "target_drtn_hr_cnt", "drtn_hr_cnt")
            duration = _number(duration_raw)
            if duration is not None:
                values["planned_duration_hours"] = duration
            elif duration_raw:
                task_reasons.append({"reason": "invalid_duration_hours", "source_id": external})
        if values:
            # onupdate时间不能把旧批次来源补全伪装成作业/映射更新。
            await db.execute(update(P6Task).where(P6Task.id == task.id).values(
                **values, updated_at=P6Task.updated_at).execution_options(synchronize_session="fetch"))

    def endpoint(external, source_project, reasons, side):
        if not external:
            reasons.append(f"missing_{side}_id"); return None
        if f"invalid_{side}_project" in reasons:
            reasons.append(f"unresolved_{side}"); return None
        if source_project is not None:
            task = endpoint_map.get((external, source_project))
        else:
            matches = [task for (key, _), task in endpoint_map.items() if key == external]
            task = matches[0] if len(matches) == 1 else None
        if task is None:
            reasons.append(f"unresolved_{side}")
        return task

    existing_row_ids = {row.source_row_number for row in existing_relations}
    relation_rows, semantic_counts = [], defaultdict(int)
    for index, row in enumerate(parsed.get("TASKPRED", [])):
        semantic_counts[(grab(row, "pred_task_id"), grab(row, "task_id"),
                         grab(row, "pred_proj_id"), grab(row, "proj_id"),
                         grab(row, "pred_type"), grab(row, "lag_hr_cnt", "lag_hours"))] += 1
    for index, row in enumerate(parsed.get("TASKPRED", [])):
        raw = raw_rows["TASKPRED"][index]
        reasons = []
        pred = _text(grab(row, "pred_task_id"), 128, reasons, "invalid_predecessor_id")
        succ = _text(grab(row, "task_id"), 128, reasons, "invalid_successor_id")
        pred_project = _text(grab(row, "pred_proj_id"), 128, reasons, "invalid_predecessor_project")
        succ_project = _text(grab(row, "proj_id"), 128, reasons, "invalid_successor_project")
        relation_raw = _text(grab(row, "pred_type"), 128, reasons, "invalid_relation_type")
        relation_type = RELATION_TYPES.get((relation_raw or "").upper())
        if relation_type is None:
            reasons.append("unknown_relation_type")
        predecessor = endpoint(pred, pred_project, reasons, "predecessor")
        successor = endpoint(succ, succ_project, reasons, "successor")
        lag = lags[index]
        if lag is None:
            reasons.append("missing_lag")
        semantic = (grab(row, "pred_task_id"), grab(row, "task_id"), grab(row, "pred_proj_id"),
                    grab(row, "proj_id"), grab(row, "pred_type"), grab(row, "lag_hr_cnt", "lag_hours"))
        if semantic_counts[semantic] > 1:
            reasons.append("duplicate_relation")
        record = P6SourceRelation(project_id=import_record.project_id, import_id=import_record.id,
            source_row_number=raw["table_row_number"],
            source_relation_id=_text(grab(row, "task_pred_id"), 128, reasons, "invalid_relation_id"),
            predecessor_source_id=pred, successor_source_id=succ,
            predecessor_source_project_id=pred_project, successor_source_project_id=succ_project,
            predecessor_task_id=predecessor.id if predecessor else None,
            successor_task_id=successor.id if successor else None,
            relation_type_raw=relation_raw, relation_type=relation_type,
            lag_raw=grab(row, "lag_hr_cnt", "lag_hours"), lag_hours=lag,
            parse_status="resolved" if not reasons else "partial", reasons=reasons,
            raw_fields=raw, captured_at=now)
        relation_rows.append(record)
        if record.source_row_number not in existing_row_ids:
            db.add(record)

    calendar_groups = defaultdict(list)
    for index, row in enumerate(parsed.get("CALENDAR", [])):
        # 没有ID的行分别保存；重复ID聚合完整原行并降级，不任取一条。
        key = grab(row, "clndr_id") or ("missing", index)
        calendar_groups[key].append((row, raw_rows["CALENDAR"][index]))
    existing_calendar_ids = {row.source_calendar_id for row in existing_calendars if row.source_calendar_id}
    existing_calendar_rows = {row.source_row_number for row in existing_calendars}
    for rows in calendar_groups.values():
        row, raw = rows[0]
        reasons = ["calendar_worktimes_not_decoded"]
        calendar_id = _text(grab(row, "clndr_id"), 128, reasons, "invalid_calendar_id")
        duplicate = len(rows) > 1
        if duplicate:
            reasons.append("duplicate_calendar_id")
        if not calendar_id:
            reasons.append("missing_calendar_id")
        numbers = {}
        for field, candidates in (("day_hours", ("day_hr_cnt",)), ("week_hours", ("week_hr_cnt",)),
                                   ("month_hours", ("month_hr_cnt",)), ("year_hours", ("year_hr_cnt",))):
            number_raw = grab(row, *candidates)
            number = _number(number_raw) if not duplicate else None
            if number_raw and number is None:
                reasons.append(f"unknown_{field}")
            numbers[field] = number
        if calendar_id in existing_calendar_ids or raw["table_row_number"] in existing_calendar_rows:
            continue
        db.add(P6SourceCalendar(project_id=import_record.project_id, import_id=import_record.id,
            source_row_number=raw["table_row_number"], source_calendar_id=calendar_id,
            name=_text(grab(row, "clndr_name"), 255, reasons, "invalid_calendar_name") if not duplicate else None,
            base_calendar_id=_text(grab(row, "base_clndr_id"), 128, reasons, "invalid_base_calendar_id"),
            calendar_type_raw=_text(grab(row, "clndr_type"), 128, reasons, "invalid_calendar_type"),
            **numbers, calendar_data_raw=grab(row, "clndr_data") if not duplicate else None,
            parse_status="raw_only", reasons=reasons, raw_fields={"rows": [entry[1] for entry in rows]}, captured_at=now))

    adjacency = defaultdict(set)
    for row in relation_rows:
        if row.predecessor_task_id and row.successor_task_id and row.relation_type:
            adjacency[str(row.predecessor_task_id)].add(str(row.successor_task_id))
    cyclic, samples = _cycles(adjacency)
    for record in relation_rows:
        if str(record.predecessor_task_id) in cyclic and str(record.successor_task_id) in cyclic:
            if record.source_row_number not in existing_row_ids:
                record.reasons = [*record.reasons, "network_cycle"]
                record.parse_status = "partial"
    wbs = build_wbs_path(parsed.get("PROJWBS", []))
    metadata = {"schema_version": 1, "source": source, "sha256": sha, "captured_at": now.isoformat(),
        "capture_complete": True, "task_rows": len(parsed.get("TASK", [])),
        "relation_rows": len(relation_rows), "calendar_rows": len(parsed.get("CALENDAR", [])),
        "resolved_relation_rows": sum(not row.reasons for row in relation_rows),
        "relations_with_unknown_type": sum(row.relation_type is None for row in relation_rows),
        "relations_with_unresolved_endpoint": sum(not row.predecessor_task_id or not row.successor_task_id for row in relation_rows),
        "relations_with_missing_lag": sum(row.lag_hours is None for row in relation_rows),
        "duplicate_relation_rows": sum("duplicate_relation" in row.reasons for row in relation_rows),
        "calendar_status": "raw_only" if calendar_groups else "missing",
        "network_status": "missing" if not relation_rows else
            ("partial" if any(row.reasons for row in relation_rows) or task_reasons else "resolved"),
        "task_issues": task_reasons, "unresolved_task_rows": unresolved_task_rows,
        "wbs_issues": getattr(wbs, "issues", []),
        "cycle_task_ids": sorted(cyclic), "cycle_samples": samples,
        "wbs_rows": raw_rows.get("PROJWBS", []),
        "notes": ["仅保存并读取P6导出关系；未重算CPM或关键路径。",
                  "日历工作时段和例外日尚未解码，工期/lag保留小时，不转换成天。"]}
    await db.execute(update(P6Import).where(P6Import.id == import_record.id).values(
        network_metadata=metadata, updated_at=P6Import.updated_at).execution_options(synchronize_session="fetch"))
    # 调用方可在同一Session再次重放；原对象不应残留旧metadata再捕获一次。
    set_committed_value(import_record, "network_metadata", metadata)
    await db.flush()
    return metadata


def _task_data(task):
    snapshot = task.source_snapshot
    export_conflict = task.is_critical is not None and task.total_float_hours is not None and (
        (task.is_critical and task.total_float_hours > 0) or (not task.is_critical and task.total_float_hours <= 0))
    return {"id": str(task.id), "task_id": task.task_id, "task_code": task.task_code,
        "task_name": task.task_name, "calendar_id": task.calendar_id,
        "planned_duration_hours": _encoded_number(task.planned_duration_hours),
        "source_snapshot": snapshot,
        "criticality": {"basis": "p6_export", "is_critical": task.is_critical,
            "total_float_hours": _encoded_number(task.total_float_hours),
            "free_float_hours": _encoded_number(task.free_float_hours),
            "remaining_duration_hours": _encoded_number(task.remaining_duration_hours),
            "source_verification": "captured" if snapshot else "legacy_unknown",
            "potential_conflict": export_conflict,
            "note": "关键标记和浮时均为P6导出值；关键判据可能不同，冲突需回查原计划，系统未重算CPM。"}}


def _relation_data(row):
    return {"id": str(row.id), "source_row_number": row.source_row_number,
        "predecessor_task_id": str(row.predecessor_task_id) if row.predecessor_task_id else None,
        "successor_task_id": str(row.successor_task_id) if row.successor_task_id else None,
        "predecessor_source_id": row.predecessor_source_id, "successor_source_id": row.successor_source_id,
        "relation_type": row.relation_type, "relation_type_raw": row.relation_type_raw,
        "lag_hours": _encoded_number(row.lag_hours), "lag_raw": row.lag_raw,
        "parse_status": row.parse_status, "reasons": row.reasons, "raw_fields": row.raw_fields,
        "captured_at": row.captured_at.isoformat()}


async def get_network(db, project_id, import_id, p6_task_id=None, *, limit=200):
    """只读固定批次；后续范围为有界图可达性，不是工期影响/关键路径。"""
    limit = max(1, min(int(limit), 500))
    with db.no_autoflush:
        imp = (await db.execute(select(P6Import).where(P6Import.id == import_id,
            P6Import.project_id == project_id))).scalar_one_or_none()
        if imp is None:
            raise NotFoundException("导入批次不存在或不属于该项目")
        tasks = (await db.execute(select(P6Task).where(P6Task.import_id == imp.id,
            P6Task.project_id == project_id).order_by(P6Task.task_id))).scalars().all()
        relations = (await db.execute(select(P6SourceRelation).where(P6SourceRelation.import_id == imp.id,
            P6SourceRelation.project_id == project_id).order_by(P6SourceRelation.source_row_number))).scalars().all()
        calendars = (await db.execute(select(P6SourceCalendar).where(P6SourceCalendar.import_id == imp.id,
            P6SourceCalendar.project_id == project_id).order_by(P6SourceCalendar.source_row_number))).scalars().all()
    by_id = {str(task.id): task for task in tasks}
    selected = by_id.get(str(p6_task_id)) if p6_task_id else None
    if p6_task_id and selected is None:
        raise NotFoundException("作业不存在或不属于当前项目/批次；请使用内部作业ID")
    adjacency = defaultdict(set)
    for row in relations:
        pred, succ = str(row.predecessor_task_id), str(row.successor_task_id)
        if pred in by_id and succ in by_id and row.relation_type:
            adjacency[pred].add(succ)
    cyclic, _ = _cycles(adjacency)
    reachable, truncated = [], False
    if selected:
        visited, queue = {str(selected.id)}, deque(sorted(adjacency.get(str(selected.id), ())))
        while queue:
            task_id = queue.popleft()
            if task_id in visited:
                continue
            if len(reachable) >= limit:
                truncated = True; break
            visited.add(task_id); reachable.append(_task_data(by_id[task_id]))
            queue.extend(sorted(adjacency.get(task_id, ())))
    relevant_relations = [row for row in relations if not selected or
        str(row.predecessor_task_id) == str(selected.id) or str(row.successor_task_id) == str(selected.id)]
    relevant_calendars = [row for row in calendars if not selected or row.source_calendar_id == selected.calendar_id]
    metadata = imp.network_metadata
    notes = list((metadata or {}).get("notes", []))
    if metadata is None:
        notes.append("历史批次未保存关系/日历原行出处；仅可查看已有导出字段，不补造网络。")
    if selected and selected.calendar_id and not relevant_calendars:
        notes.append("作业引用的日历未保存在此批次，不能解释工作时段或换算工期。")
    notes.append("后续范围只按已解析关系做拓扑阅读；未知关系、外部端点和循环均不推算影响天数。")
    return {"project_id": str(project_id), "import_id": str(imp.id), "sha256": imp.sha256,
        "source_status": "captured" if metadata else "legacy_unknown", "metadata": metadata,
        "selected_task": _task_data(selected) if selected else None,
        "tasks": [_task_data(task) for task in tasks[:limit]], "task_total": len(tasks),
        "tasks_truncated": len(tasks) > limit,
        "relations": [_relation_data(row) for row in relevant_relations[:limit]],
        "relation_total": len(relevant_relations), "relations_truncated": len(relevant_relations) > limit,
        "calendars": [{"id": str(row.id), "source_calendar_id": row.source_calendar_id, "name": row.name,
            "day_hours": _encoded_number(row.day_hours), "week_hours": _encoded_number(row.week_hours),
            "month_hours": _encoded_number(row.month_hours), "year_hours": _encoded_number(row.year_hours),
            "calendar_data_raw": row.calendar_data_raw, "parse_status": row.parse_status,
            "reasons": row.reasons, "raw_fields": row.raw_fields, "captured_at": row.captured_at.isoformat()}
            for row in relevant_calendars[:limit]],
        "downstream": {"basis": "bounded_topology", "items": reachable, "limit": limit,
            "truncated": truncated, "has_cycle": bool(cyclic), "impact_days": None,
            "critical_path": None}, "notes": notes}
