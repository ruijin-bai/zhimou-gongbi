"""C02-A: 固定计划、净账本及依赖出处的只读管理解释。"""
from collections import defaultdict, deque
from datetime import date, datetime, time, timezone
from math import isfinite

from sqlalchemy import select

from app.core.exceptions import NotFoundException, ValidationException
from app.core.ids import normalize_uuid
from app.core.time_utils import utcnow_naive
from app.models.p6 import P6Import, P6Task, P6SourceRelation, P6SourceCalendar
from app.schemas.p6_risk import P6RiskAssessment
from app.services import p6_network_service, p6_service
from app.services.warning_rules import get_rule
from app.services.standard_vocabulary_service import normalize_unit


_EVENTS = {"FS": ("完成", "开始"), "SS": ("开始", "开始"),
           "FF": ("完成", "完成"), "SF": ("开始", "完成")}
# Oracle P6 TASK_TYPE mapping: Start/Finish Milestone, never inferred from names.
# https://docs.oracle.com/cd/E75426_01/English/Mapping_and_Schema/p6_pro_prime_import_export_data_map_prime_sync/p6_pro_prime_import_export_data_map_prime_sync.pdf
_MILESTONES = {"TT_Mile": "start", "TT_FinMile": "finish"}
_ACTIVITY_TYPES = {"TT_Task", "TT_Rsrc", "TT_LOE", "TT_WBS"}


def parse_fact_cutoff(value):
    """日期取UTC日末；精确ISO时刻保留精度，无时区的时刻明确按UTC解释。"""
    if value is None:
        return utcnow_naive()
    try:
        stamp = (datetime.combine(date.fromisoformat(value), time.max) if len(value) == 10
                 else datetime.fromisoformat(value.replace("Z", "+00:00")))
    except (ValueError, TypeError):
        raise ValidationException("fact_cutoff应为YYYY-MM-DD或ISO UTC时刻")
    return stamp.astimezone(timezone.utc).replace(tzinfo=None) if stamp.tzinfo else stamp


def _number(value):
    if value is None:
        return None
    number = float(value)
    return number if isfinite(number) else None


def _milestone(task):
    row = (task.source_snapshot or {}).get("row") or {}
    names = row.get("field_names", [])
    kind = (row.get("fields") or {}).get("task_type")
    if names.count("task_type") > 1:
        return None, None
    if kind in _MILESTONES:
        return True, _MILESTONES[kind]
    return (False, None) if kind in _ACTIVITY_TYPES else (None, None)


def _paths(tasks, relations, selected_id, limit):
    """有界拓扑联系及一条可回读路径；不传播未经计算的延误。"""
    by_id = {normalize_uuid(t.id): t for t in tasks}
    adjacency, graph = defaultdict(list), defaultdict(set)
    unresolved = 0
    for relation in relations:
        pred, succ = normalize_uuid(relation.predecessor_task_id), normalize_uuid(relation.successor_task_id)
        if relation.parse_status != "resolved":
            unresolved += 1
        if pred not in by_id or succ not in by_id or relation.relation_type not in _EVENTS:
            if relation.parse_status == "resolved":
                unresolved += 1
            continue
        adjacency[pred].append(relation)
        graph[pred].add(succ)
    cyclic, _ = p6_network_service._cycles(graph)
    root = normalize_uuid(selected_id)
    visited, queue, paths = {root}, deque([(root, [])]), []
    truncated = False
    while queue:
        node, path = queue.popleft()
        for relation in adjacency[node]:
            target = normalize_uuid(relation.successor_task_id)
            if target in visited:
                continue
            if len(paths) >= limit:
                truncated = True
                continue
            visited.add(target)
            before, after = _EVENTS[relation.relation_type]
            lag = _number(relation.lag_hours)
            step = {"relation_id": str(relation.id), "predecessor_id": str(relation.predecessor_task_id),
                    "successor_id": str(relation.successor_task_id), "relation_type": relation.relation_type,
                    "lag_hours": lag, "statement": f"前作业{before}关联后作业{after}；" +
                    (f"来源滞后 {lag:g} 小时" if lag is not None else "来源未提供滞后小时，须核对")}
            current_path = path + [step]
            task = by_id[target]
            milestone, milestone_type = _milestone(task)
            starts = current_path[0]["relation_type"] in ("SS", "SF")
            implication = ("该路径从前作业开始事件出发，完成落后不能直接判定后继延期；请核对开始事实与原计划。"
                           if starts else "该后继与前作业完成事件存在依赖联系；请核对交接与原计划，延期天数尚未判定。")
            if len(current_path) > 1:
                implication += "这是一条多跳图路径，中间事件及其他约束须逐条核验；延期天数尚未判定。"
            if milestone:
                implication += "此节点为明确导出的里程碑，需单独核对节点确认条件。"
            paths.append({"p6_task_id": str(task.id), "task_code": task.task_code,
                          "task_name": task.task_name, "is_milestone": milestone,
                          "milestone_type": milestone_type, "path": current_path, "implication": implication})
            queue.append((target, current_path))
    return paths, {"has_cycle": bool(cyclic), "truncated": truncated,
                   "unresolved_relation_count": unresolved}


def explain(*, project_id, plan, task, item, tasks, relations, calendars, as_of, cutoff, limit):
    """纯解释：所有输入已在固定项目/批次/截点加载，无状态变更。"""
    known_at = plan.imported_at or plan.created_at
    plan_known = known_at is not None and known_at <= cutoff
    source = task.source_snapshot or {}
    captured = bool(source.get("sha256") and source.get("sha256") == plan.sha256)
    selected_id = str(task.id)
    reasons, missing, actions = [], [], []
    severity = "info"

    def reason(code, label, detail):
        reasons.append({"code": code, "label": label, "detail": detail})

    entry_ids = item.get("entry_ids", [])
    links = item.get("mappings", [])
    quantity = item.get("actual_quantity")
    state = "excluded" if task.excluded else "known" if quantity is not None else "incomparable" if entry_ids else "missing"
    if task.excluded:
        reason("TASK_EXCLUDED", "作业已被排除", "保留所选计划与关系出处，不对该作业生成落后结论。")
    if not plan_known:
        reason("PLAN_NOT_KNOWN", "该计划在事实截点尚未知", "保持所选批次，不换用其他计划，也不纳入后续导出的关键性与实绩关联。")
        missing.append("事实截点之前可用的计划版本")
    elif not task.excluded:
        if not links:
            missing.append("经确认的施工任务与分配比例")
        if state == "missing":
            reason("FACT_MISSING", "当前实绩未知", "截点内没有可比较的已批准净实绩；未报不能当作零完成或已确认落后。")
            missing.append("同任务、同单位的批准实绩")
        elif state == "incomparable":
            reason("FACT_INCOMPARABLE", "实绩不能合计比较", "已有账本来源，但任务单位、计量项或来源类别不可合计，不硬算完成率。")
            missing.append("一致的任务单位、计量项与来源口径")
        if item.get("planned_quantity") is None or item.get("planned_quantity", 0) <= 0:
            missing.append("有效目标量与计量单位")
        finish = task.baseline_end or task.target_end or task.planned_end
        actual_percent = item.get("actual_percent")
        if finish and as_of > finish and actual_percent is not None and actual_percent < 100:
            finish_source = "基线" if task.baseline_end else "目标" if task.target_end else "计划"
            reason("P6_TASK_OVERDUE", "已过完成日且批准量未完成",
                   f"{finish_source}完成日 {finish.isoformat()}；批准净实绩完成率 {actual_percent:g}%。请核对交接和恢复安排。")
            severity = "critical" if task.is_critical is True and (
                plan.data_date is None or plan.data_date <= as_of) else "warning"
        elif finish is None:
            missing.append("明确的基线或目标完成日")
        rule = get_rule("P6_FLOAT_EXHAUSTED")
        total_float = _number(task.total_float_hours)
        if (total_float is not None and total_float <= rule.params["total_float_hours_max"]
                and (plan.data_date is None or plan.data_date <= as_of)):
            reason(rule.code, "P6导出浮时低于阈值",
                   f"P6导出总浮时 {total_float:g} 小时；规则 {rule.version} 阈值 {rule.params['total_float_hours_max']:g} 小时。此值未按现场量重新排程。")
            severity = "critical"

    if task.is_critical is None and task.total_float_hours is None:
        missing.append("P6导出的关键标记或浮时")
    if plan_known and task.is_critical is not None and task.total_float_hours is not None and (
        (task.is_critical and task.total_float_hours > 0) or (not task.is_critical and task.total_float_hours <= 0)
    ):
        reason("CRITICAL_CRITERIA_REVIEW", "关键判据需回查", "导出关键标记与浮时判据可能不同，两项原值均保留；请核对P6关键性设置。")
    calendar = next((c for c in calendars if c.source_calendar_id == task.calendar_id), None)
    calendar_status = "raw_only" if calendar else "missing"
    missing.append("已解码工作时段及例外日" if calendar else "该作业的工作日历出处")
    missing.append("按作业及单位明确的权威计划曲线")
    reason("PLAN_CURVE_UNAVAILABLE", "过程计划偏差待核",
           "日期线性百分比只作时间位置参考；未提供权威计划曲线，正式过程偏差、影响天数与完工预测保持未知。")
    if not captured:
        missing.append("该作业完整导出原行与来源摘要")
    if plan.data_date is None:
        missing.append("P6数据日期")
    elif plan.data_date > as_of:
        reason("PLAN_DATA_DATE_LATER", "P6数据日期晚于发生截点", "浮时及关键标记属于后续导出状态，不能冒充该发生日期时的现场预测。")

    successors, network = _paths(tasks, relations, task.id, limit) if plan_known else (
        [], {"has_cycle": False, "truncated": False, "unresolved_relation_count": 0})
    if network["has_cycle"] or network["truncated"] or network["unresolved_relation_count"]:
        missing.append("完整且可核验的作业关系范围")
        reason("NETWORK_REVIEW", "依赖范围需核对", "存在循环、未解析关系或结果截断；已显示路径仅为潜在联系，不能当作完整关键路径。")
    if missing:
        actions.append({"code": "VERIFY_INPUTS", "label": "补齐风险研判依据",
                        "detail": "按缺失项核对批准事实、任务分配、计划曲线与日历出处，再确认风险。",
                        "target_p6_task_ids": [selected_id]})
    if any(r["code"] == "P6_TASK_OVERDUE" for r in reasons):
        actions.append({"code": "REVIEW_COMPLETION", "label": "核对当前作业完成与交接",
                        "detail": "按本次批准实绩和完成日核对剩余工作、交接条件及责任人，记录可执行的恢复安排后独立复查。",
                        "target_p6_task_ids": [selected_id]})
    if successors:
        actions.append({"code": "COORDINATE_SUCCESSORS", "label": "核对后继交接安排",
                        "detail": "与对应责任人逐条核对开始/完成关系及滞后条件；先确认交接瓶颈，措施不会自动改计划。",
                        "target_p6_task_ids": [s["p6_task_id"] for s in successors]})
    milestones = [s["p6_task_id"] for s in successors if s["is_milestone"]]
    if milestones:
        actions.append({"code": "CHECK_MILESTONES", "label": "协调关联里程碑核验",
                        "detail": "核对节点责任人、确认条件和原P6约束；当前关联未证明里程碑延期或量化改善。",
                        "target_p6_task_ids": milestones})
    risk = any(r["code"] in ("P6_TASK_OVERDUE", "P6_FLOAT_EXHAUSTED") for r in reasons)
    headline = "先处理作业风险，再核对后继交接" if risk else "当前依据不足以判断过程进度风险"
    if task.excluded:
        headline = "该作业已排除，保留出处供核对"
    mapping_ids = [str(m["id"]) for m in links]
    units = {normalize_unit(m.get("unit")) for m in links}
    relation_ids = sorted({step["relation_id"] for s in successors for step in s["path"]})
    return P6RiskAssessment(project_id=str(project_id), import_id=str(plan.id), p6_task_id=selected_id,
        task_code=task.task_code, task_name=task.task_name, as_of=as_of,
        fact_cutoff=cutoff.replace(tzinfo=timezone.utc), headline=headline, severity=severity, reasons=reasons,
        actual={"target_quantity": item.get("planned_quantity"), "net_quantity": quantity,
                "unit": next(iter(units)) if len(units) == 1 and None not in units else None,
                "actual_percent": item.get("actual_percent"), "evidence_status": state},
        authority={"is_critical": task.is_critical if plan_known else None,
                   "total_float_hours": _number(task.total_float_hours) if plan_known else None,
                   "free_float_hours": _number(task.free_float_hours) if plan_known else None,
                   "calendar_status": calendar_status, "plan_known_at_cutoff": plan_known,
                   "source_verification": "captured" if captured else "legacy_unknown",
                   "planned_percent_reference": item.get("planned_percent")},
        successors=successors, network=network,
        evidence_refs={"source_sha256": plan.sha256, "data_date": plan.data_date,
                       "source_row_number": (source.get("row") or {}).get("table_row_number"),
                       "entry_ids": entry_ids, "mapping_ids": mapping_ids,
                       "work_task_ids": sorted({str(m["work_task_id"]) for m in links}),
                       "relation_ids": relation_ids},
        missing_inputs=list(dict.fromkeys(missing)), manager_actions=actions)


async def assess(db, *, project_id, import_id, p6_task_id, as_of=None, fact_cutoff=None, limit=200):
    cutoff = fact_cutoff or utcnow_naive()
    if cutoff.tzinfo:
        cutoff = cutoff.astimezone(timezone.utc).replace(tzinfo=None)
    as_of = as_of or utcnow_naive().date()
    with db.no_autoflush:
        plan = await db.scalar(select(P6Import).where(P6Import.id == import_id, P6Import.project_id == project_id))
        if plan is None:
            raise NotFoundException("所选P6批次不存在或不属于当前项目，不自动切换版本")
        tasks = (await db.execute(select(P6Task).where(P6Task.project_id == project_id,
            P6Task.import_id == plan.id).order_by(P6Task.task_id))).scalars().all()
        task = next((t for t in tasks if normalize_uuid(t.id) == normalize_uuid(p6_task_id)), None)
        if task is None:
            raise NotFoundException("作业不存在或不属于所选批次，请使用该批次内部作业ID")
        known_at = plan.imported_at or plan.created_at
        item = {}
        if known_at and known_at <= cutoff and not task.excluded:
            variance = await p6_service.compute_variance(db, project_id, str(plan.id), as_of,
                fact_cutoff=cutoff, cutoff_mode="strict")
            item = next((row for row in variance["items"] if normalize_uuid(row["p6_task_id"]) == normalize_uuid(task.id)), {})
        relations = (await db.execute(select(P6SourceRelation).where(P6SourceRelation.project_id == project_id,
            P6SourceRelation.import_id == plan.id).order_by(P6SourceRelation.source_row_number))).scalars().all()
        calendars = (await db.execute(select(P6SourceCalendar).where(P6SourceCalendar.project_id == project_id,
            P6SourceCalendar.import_id == plan.id).order_by(P6SourceCalendar.source_row_number))).scalars().all()
        return explain(project_id=project_id, plan=plan, task=task, item=item, tasks=tasks,
                       relations=relations, calendars=calendars, as_of=as_of, cutoff=cutoff,
                       limit=max(1, min(int(limit), 500)))
