"""P6 计划对齐服务 — 导入 XER、自动对齐分项、算计划 vs 实际偏差。

硬规矩（与全系统一致）：
- 实际侧一律从**已发布日报**聚合，口径铁律是 ``output_value_published_at IS NOT NULL``
  （审批通过才计入，**不是 status=='submitted'**，否则历史数据会算出两套账）。
- 单位不一致**不许硬凑**：作业 quantity_unit 与日报 quantity_unit 不同，actual_quantity 置 null，
  并在 note 说明，但 actual_percent / actual_value 仍照常给。
- 所有「没数据 / 算不出」的情况必须在 note / notes 里**如实说明**，绝不伪造 0 或编造单价。
- 项目隔离：所有查询都带 project_id，不跨项目读数据。
"""
import hashlib
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException, ValidationException
from app.core.ids import normalize_uuid
from app.core.permissions import assert_project_access
from app.models.daily_log import DailyLog
from app.models.p6 import P6Import, P6Task
from app.models.user import User
from app.models.warning import Warning
from app.models.workpoint import Workpoint
from app.core.time_utils import utcnow_naive
from app.services.standard_vocabulary_service import normalize_unit
from app.utils.xer_parser import (
    build_wbs_path,
    decode_xer_bytes,
    grab,
    parse_decimal,
    parse_p6_date,
    parse_xer,
)


# --------------------------------------------------------------------------- #
# 通用助手
# --------------------------------------------------------------------------- #
def _f(value, digits: int = 3) -> Optional[float]:
    """转 float 并四舍五入；None / 非法返回 None。"""
    if value is None:
        return None
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def _same_unit(left: Optional[str], right: Optional[str]) -> bool:
    left, right = normalize_unit(left), normalize_unit(right)
    if not left or not right:
        return False
    return left.casefold() == right.casefold()


def _normalize_text(s: Optional[str]) -> str:
    """名称归一化：小写、去括号备注、去标点/空白，保留中英文与数字。"""
    if not s:
        return ""
    s = str(s).lower()
    s = re.sub(r"\(.*?\)", " ", s)   # 去掉括号备注
    s = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", s)  # 仅留字母/数字/中文
    return re.sub(r"\s+", " ", s).strip()


# 名称互为包含的最小长度，避免 "a" 命中 "alpha" 这类噪声
_NAME_CONTAIN_MIN = 4


def _parse_bool(value: Optional[str]) -> Optional[bool]:
    """P6 的布尔/标记字段解析。**取不到就返回 None（未知）**，不默认 False。"""
    if value is None:
        return None
    s = str(value).strip().lower()
    if s in ("1", "y", "yes", "true", "t"):
        return True
    if s in ("0", "n", "no", "false", "f"):
        return False
    return None


def _calendar_name_map(tables: dict) -> Dict[str, str]:
    """从 CALENDAR 表抽 {clndr_id: 日历名}。缺表返回空字典（不猜）。"""
    rows = tables.get("CALENDAR") or []
    result: Dict[str, str] = {}
    for row in rows:
        cid = grab(row, "clndr_id")
        if not cid:
            continue
        name = grab(row, "clndr_name", "calendar_name", "name")
        if name:
            result[cid] = name
    return result


def _extract_data_date(tables: dict, fallback):
    """仅采信导出的数据日期；计划起止与本机导入日期不能冒充数据日期。"""
    for table, fields in (
        ("PROJECT", ("last_recalc_date", "sum_data_date")),
    ):
        rows = tables.get(table) or []
        if not rows:
            continue
        value = grab(rows[0], *fields)
        parsed = parse_p6_date(value)
        if parsed is not None:
            return parsed
    return None


def _extract_baseline_name(tables: dict) -> Optional[str]:
    """基线名：XER 里可能在 PROJECT 的 base/基线字段，或独立基线表。取不到返回 None。"""
    project_rows = tables.get("PROJECT") or []
    if project_rows:
        name = grab(project_rows[0], "base_name", "baseline_name", "base_proj_name")
        if name:
            return name
    for table in ("BASELINE", "PROJECTBASELINE"):
        rows = tables.get(table) or []
        if rows:
            name = grab(rows[0], "base_name", "baseline_name", "name")
            if name:
                return name
    return None


# --------------------------------------------------------------------------- #
# 导入
# --------------------------------------------------------------------------- #
def _import_summary(imp: P6Import) -> dict:
    return {
        "id": str(imp.id),
        "project_id": str(imp.project_id),
        "file_name": imp.file_name,
        "xer_project_name": imp.xer_project_name,
        "task_count": imp.task_count,
        "aligned_count": imp.aligned_count,
        "imported_at": imp.imported_at.isoformat() if imp.imported_at else None,
        "sha256": imp.sha256,
        "replaced_import_id": None,
        "network_metadata": imp.network_metadata,
    }


async def _import_xer_impl(
    db: AsyncSession,
    project_id: str,
    raw_bytes: bytes,
    file_name: str,
    user_id: Optional[str],
) -> dict:
    """解析 XER 文本、落库 P6Import/P6Task、自动对齐，返回导入摘要。

    幂等：同一 project + 同一 sha256 再导入返回原批次，保留作业 ID 与已确认映射。
    不同内容新增来源快照，不覆盖旧计划。
    """
    text = decode_xer_bytes(raw_bytes)
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    tables = parse_xer(text, source_sha256=sha256)
    from app.services import p6_network_service as network_svc

    # XER 项目名
    xer_project_name: Optional[str] = None
    project_rows = tables.get("PROJECT") or []
    if project_rows:
        xer_project_name = grab(project_rows[0], "proj_name", "proj_short_name", "name")

    # WBS 路径表
    wbs_rows = tables.get("PROJWBS") or []
    wbs_path_map = build_wbs_path(wbs_rows)

    task_rows = tables.get("TASK") or []
    if not task_rows:
        raise ValueError("XER 中未解析到 TASK 表，请确认文件为 P6 标准 .xer 导出")
    source_ids = [grab(row, "task_id") for row in task_rows]
    if any(not source_id for source_id in source_ids) or len(set(source_ids)) != len(source_ids):
        raise ValidationException("计划源作业ID缺失或重复，无法固定关系出处；请重新导出，不会自动编造ID")

    # ---- 幂等：复用同项目、同内容的来源快照，不重建其作业 ----
    from app.models.project import Project
    await db.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    existing = (
        await db.execute(
            select(P6Import).where(
                P6Import.project_id == project_id,
                P6Import.sha256 == sha256,
            )
        )
    ).scalars().first()
    if existing is not None:
        await network_svc.capture(db, existing, tables, source='legacy_sha_replay', source_sha256=sha256)
        return _import_summary(existing)

    # ---- 构造导入批次 ----
    imp = P6Import(
        project_id=project_id,
        file_name=file_name,
        xer_project_name=xer_project_name,
        sha256=sha256,
        task_count=len(task_rows),
        aligned_count=0,
        imported_by=user_id,
        imported_at=utcnow_naive(),
    )
    db.add(imp)
    await db.flush()  # 拿到 imp.id

    tasks: List[P6Task] = []
    for rec in task_rows:
        tid = grab(rec, "task_id")
        wbs_id = grab(rec, "wbs_id")
        planned_qty = parse_decimal(grab(rec, "target_work_qty", "target_qty", "work_qty"))
        duration_hr = parse_decimal(grab(rec, "target_drtn_hr_cnt", "drtn_hr_cnt", "target_drtn_hr_cnt"))
        duration_days = None
        # P6工时不能固定除以8当日历工期，原小时由来源快照另行保存。
        phys_pct = parse_decimal(grab(rec, "phys_complete_pct", "phys_pct", "complete_pct"))
        target_start = parse_p6_date(grab(rec, "target_start_date"))
        target_end = parse_p6_date(grab(rec, "target_end_date"))
        actual_start = parse_p6_date(grab(rec, "act_start_date"))
        actual_end = parse_p6_date(grab(rec, "act_end_date"))
        baseline_start = parse_p6_date(grab(rec, "base_start_date"))
        baseline_end = parse_p6_date(grab(rec, "base_end_date"))
        # 计划侧回退顺序**必须排除实际日期**：原实现把 act_start_date 当 target_start_date
        # 的回退值，等于用"实际开工"覆盖"计划开工"，计划本身被实际改写（R07 违规）。
        planned_start = target_start or baseline_start
        planned_end = target_end or baseline_end
        total_float = parse_decimal(grab(rec, "total_float_hr_cnt", "total_float_hr"))
        free_float = parse_decimal(grab(rec, "free_float_hr_cnt", "free_float_hr"))
        remaining_hr = parse_decimal(grab(rec, "remain_drtn_hr_cnt", "remaining_duration_hr_cnt"))
        critical_raw = grab(rec, "critical", "is_critical", "critical_flag")

        t = P6Task(
            import_id=imp.id,
            project_id=project_id,
            task_id=tid,
            task_code=grab(rec, "task_code"),
            task_name=grab(rec, "task_name"),
            wbs_path=wbs_path_map.get(wbs_id) if wbs_id else None,
            planned_start=planned_start,
            planned_end=planned_end,
            planned_duration_days=duration_days,
            planned_quantity=Decimal(str(planned_qty)) if planned_qty is not None else None,
            quantity_unit=grab(rec, "qty_unit", "quantity_unit", "target_qty_uom"),
            phys_complete_pct=Decimal(str(phys_pct)) if phys_pct is not None else None,
            baseline_start=baseline_start,
            baseline_end=baseline_end,
            target_start=target_start,
            target_end=target_end,
            actual_start=actual_start,
            actual_end=actual_end,
            calendar_id=grab(rec, "clndr_id"),
            total_float_hours=Decimal(str(total_float)) if total_float is not None else None,
            free_float_hours=Decimal(str(free_float)) if free_float is not None else None,
            remaining_duration_hours=Decimal(str(remaining_hr)) if remaining_hr is not None else None,
            is_critical=_parse_bool(critical_raw),
        )
        tasks.append(t)
    db.add_all(tasks)
    await db.flush()
    await network_svc.capture(db, imp, tables, source_sha256=sha256)

    # 来源能力标记：缺字段就必须显示"缺数据"，不能凭开始/结束日期宣称关键路径分析完成
    calendar_name_map = _calendar_name_map(tables)
    for task in tasks:
        if task.calendar_id and task.calendar_id in calendar_name_map:
            task.calendar_name = calendar_name_map[task.calendar_id]
    imp.has_calendar_data = bool(calendar_name_map)
    imp.has_relation_data = bool(tables.get("TASKPRED"))
    imp.has_float_data = any(task.total_float_hours is not None or task.is_critical is not None for task in tasks)
    imp.data_date = _extract_data_date(tables, imp.imported_at)
    imp.baseline_name = _extract_baseline_name(tables)
    await db.flush()

    # ---- 自动对齐 ----
    aligned_count = await _auto_align(db, project_id, tasks)
    imp.aligned_count = aligned_count
    await db.flush()

    return _import_summary(imp)


# --------------------------------------------------------------------------- #
async def import_xer(db, project_id, raw_bytes, file_name, user_id):
    async with db.begin_nested():
        return await _import_xer_impl(db, project_id, raw_bytes, file_name, user_id)


# 自动对齐
# --------------------------------------------------------------------------- #
async def _auto_align(db: AsyncSession, project_id: str, tasks: List[P6Task]) -> int:
    """按优先级对齐：① task_code == workpoint.code（精确，high）② 名称归一化相等/互为包含（medium）。
    只在同一 project 内匹配。低置信度如实标注，不许虚报 high。返回对齐成功数。
    """
    wp_rows = (
        await db.execute(
            select(Workpoint).where(Workpoint.project_id == project_id)
        )
    ).scalars().all()

    code_map: Dict[str, str] = {}
    name_map: Dict[str, str] = []
    norm_name_to_wp: Dict[str, str] = {}
    for wp in wp_rows:
        if wp.code:
            code_map.setdefault(_normalize_text(wp.code), str(wp.id))
    # 名称映射：保留 (normalized_name, wp_id, raw_name) 供包含判断
    wp_name_index = []
    for wp in wp_rows:
        n = _normalize_text(wp.name)
        if n:
            norm_name_to_wp.setdefault(n, str(wp.id))
            wp_name_index.append((n, str(wp.id)))

    aligned = 0
    for t in tasks:
        t.workpoint_id = None
        t.align_method = "none"
        t.align_confidence = None

        code = _normalize_text(t.task_code)
        if code and code in code_map:
            t.workpoint_id = code_map[code]
            t.align_method = "code_exact"
            t.align_confidence = "high"
            aligned += 1
            continue

        name = _normalize_text(t.task_name)
        if name:
            if name in norm_name_to_wp:
                t.workpoint_id = norm_name_to_wp[name]
                t.align_method = "name_match"
                t.align_confidence = "medium"
                aligned += 1
                continue
            # 互为包含（长度兜底，避免噪声）
            for wn, wid in wp_name_index:
                if len(wn) >= _NAME_CONTAIN_MIN and len(name) >= _NAME_CONTAIN_MIN:
                    if wn in name or name in wn:
                        t.workpoint_id = wid
                        t.align_method = "name_match"
                        t.align_confidence = "medium"
                        aligned += 1
                        break
    return aligned


# --------------------------------------------------------------------------- #
# 列表 / 详情 / 删除
# --------------------------------------------------------------------------- #
async def list_imports(db: AsyncSession, project_id: str) -> List[dict]:
    rows = (
        await db.execute(
            select(
                P6Import.id, P6Import.file_name, P6Import.xer_project_name,
                P6Import.task_count, P6Import.aligned_count, P6Import.imported_at,
                P6Import.imported_by, P6Import.sha256, P6Import.network_metadata,
            )
            .where(P6Import.project_id == project_id)
            .order_by(P6Import.imported_at.desc())
        )
    ).all()
    out = []
    for r in rows:
        out.append({
            "id": str(r.id),
            "file_name": r.file_name,
            "xer_project_name": r.xer_project_name,
            "task_count": r.task_count,
            "aligned_count": r.aligned_count,
            "imported_at": r.imported_at.isoformat() if r.imported_at else None,
            "imported_by_name": None,  # 由路由层替换为用户名
            "sha256": r.sha256, "network_metadata": r.network_metadata,
        })
    return out


async def get_import(db: AsyncSession, import_id: str, project_id: str) -> Optional[dict]:
    imp = (
        await db.execute(select(P6Import).where(P6Import.id == import_id))
    ).scalars().first()
    if imp is None or normalize_uuid(imp.project_id) != normalize_uuid(project_id):
        return None
    task_total, aligned_total, excluded_total = await _import_task_counts(db, import_id)
    base = {
        "id": str(imp.id),
        "file_name": imp.file_name,
        "xer_project_name": imp.xer_project_name,
        "task_count": imp.task_count,
        "aligned_count": imp.aligned_count,
        "imported_at": imp.imported_at.isoformat() if imp.imported_at else None,
        "imported_by_name": None,
        "task_total": task_total,
        "aligned_total": aligned_total,
        "excluded_total": excluded_total,
        "sha256": imp.sha256, "network_metadata": imp.network_metadata,
    }
    return base


async def _import_task_counts(db: AsyncSession, import_id: str):
    rows = (
        await db.execute(
            select(
                func.count().label("n"),
                func.sum(case((P6Task.workpoint_id.isnot(None), 1), else_=0)).label("aligned"),
                func.sum(case((P6Task.excluded.is_(True), 1), else_=0)).label("excluded"),
            ).where(P6Task.import_id == import_id)
        )
    ).first()
    if rows is None:
        return 0, 0, 0
    return (rows.n or 0), (rows.aligned or 0), (rows.excluded or 0)


async def delete_import(db: AsyncSession, import_id: str) -> None:
    imp = (
        await db.execute(select(P6Import).where(P6Import.id == import_id))
    ).scalars().first()
    if imp is None:
        return
    mapped_task = await db.scalar(
        select(P6Task.id).where(
            P6Task.import_id == imp.id,
            or_(P6Task.work_task_id.isnot(None), P6Task.mapping_status == "confirmed"),
        ).limit(1)
    )
    # plan_version 为字符串；兼容已有带横线与紧凑 UUID，不因预警关闭而删除来源。
    plan_key = normalize_uuid(imp.id).replace("-", "").lower()
    warning = await db.scalar(
        select(Warning.id).where(
            func.lower(func.replace(Warning.plan_version, "-", "")) == plan_key,
        ).limit(1)
    )
    from app.models.fact_ledger import TaskPlanMapping
    mapping = await db.scalar(select(TaskPlanMapping.id).where(TaskPlanMapping.import_id == imp.id).limit(1))
    if mapped_task is not None or warning is not None or mapping is not None:
        raise ConflictException("该计划批次已有任务映射或预警引用，不能删除；请保留来源批次")
    await db.delete(imp)  # 级联删 tasks
    await db.flush()


# --------------------------------------------------------------------------- #
# 作业列表
# --------------------------------------------------------------------------- #
def _task_to_dict(t: P6Task, workpoint_name: Optional[str]) -> dict:
    return {
        "id": str(t.id),
        "task_id": t.task_id,
        "task_code": t.task_code,
        "task_name": t.task_name,
        "wbs_path": t.wbs_path,
        "planned_start": t.planned_start.isoformat() if t.planned_start else None,
        "planned_end": t.planned_end.isoformat() if t.planned_end else None,
        "planned_duration_days": t.planned_duration_days,
        "planned_duration_hours": _f(t.planned_duration_hours, 6),
        "source_status": "captured" if t.source_snapshot else "legacy_unknown",
        "planned_quantity": _f(t.planned_quantity, 3),
        "quantity_unit": t.quantity_unit,
        "phys_complete_pct": _f(t.phys_complete_pct, 2),
        "workpoint_id": normalize_uuid(t.workpoint_id) or None,
        "workpoint_name": workpoint_name,
        "align_method": t.align_method,
        "align_confidence": t.align_confidence,
        "excluded": bool(t.excluded),
    }


async def list_tasks(
    db: AsyncSession,
    project_id: str,
    import_id: Optional[str] = None,
    aligned: str = "all",
    q: Optional[str] = None,
) -> List[dict]:
    stmt = select(P6Task).where(P6Task.project_id == project_id)
    if import_id:
        stmt = stmt.where(P6Task.import_id == import_id)
    if aligned == "yes":
        stmt = stmt.where(P6Task.workpoint_id.isnot(None))
    elif aligned == "no":
        stmt = stmt.where(P6Task.workpoint_id.is_(None))
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            (P6Task.task_code.ilike(like)) | (P6Task.task_name.ilike(like))
        )
    stmt = stmt.order_by(P6Task.task_code, P6Task.task_id)
    tasks = (await db.execute(stmt)).scalars().all()

    wp_ids = {normalize_uuid(t.workpoint_id) for t in tasks if t.workpoint_id}
    wp_names: Dict[str, str] = {}
    if wp_ids:
        for wp in (await db.execute(
            select(Workpoint.id, Workpoint.name).where(Workpoint.id.in_(list(wp_ids)))
        )).all():
            wp_names[normalize_uuid(wp.id)] = wp.name
    return [_task_to_dict(t, wp_names.get(normalize_uuid(t.workpoint_id))) for t in tasks]


# --------------------------------------------------------------------------- #
# 手工对齐 / 排除
# --------------------------------------------------------------------------- #
async def update_alignments(db: AsyncSession, items: List[dict], user: User) -> dict:
    """批量更新对齐与排除标记。

    items: [{task_id(p6_tasks.id), workpoint_id(uuid|null), excluded(bool)}]
    - workpoint_id 非空 → align_method='manual'（置信度 high，人工决策权威）
    - workpoint_id 为空 → 解除对齐 align_method='none'
    - 授权预检在任何修改之前执行，任一越权整批拒绝
    - 已授权但 workpoint 与 task 不同项目，该条进 failed 且不中断其他条
    返回 {"updated": n, "failed": [{task_id, reason}]}
    """
    # 授权预检先于任何 ORM 变更：一批中只要混入越权作业或分项，整批拒绝。
    for item in items:
        raw_task_id = item.get("task_id")
        if raw_task_id:
            task = (
                await db.execute(select(P6Task).where(P6Task.id == raw_task_id))
            ).scalars().first()
            if task is not None:
                await assert_project_access(user, task.project_id, db)
        wp_id = item.get("workpoint_id")
        if wp_id:
            wp = (
                await db.execute(select(Workpoint).where(Workpoint.id == wp_id))
            ).scalars().first()
            if wp is not None:
                await assert_project_access(user, wp.project_id, db)

    updated = 0
    failed: List[dict] = []
    for item in items:
        raw_task_id = item.get("task_id")
        if not raw_task_id:
            failed.append({"task_id": raw_task_id, "reason": "缺少 task_id"})
            continue
        task = (
            await db.execute(select(P6Task).where(P6Task.id == raw_task_id))
        ).scalars().first()
        if task is None:
            failed.append({"task_id": raw_task_id, "reason": "作业不存在"})
            continue

        wp_id = item.get("workpoint_id")
        if wp_id:
            wp = (
                await db.execute(select(Workpoint).where(Workpoint.id == wp_id))
            ).scalars().first()
            if wp is None:
                failed.append({"task_id": raw_task_id, "reason": "分项不存在"})
                continue
            if normalize_uuid(wp.project_id) != normalize_uuid(task.project_id):
                failed.append({
                    "task_id": raw_task_id,
                    "reason": "分项与作业不属于同一项目",
                })
                continue
            task.workpoint_id = wp.id
            task.align_method = "manual"
            task.align_confidence = "high"
        else:
            task.workpoint_id = None
            task.align_method = "none"
            task.align_confidence = None

        task.excluded = bool(item.get("excluded", False))
        updated += 1

    await db.flush()
    return {"updated": updated, "failed": failed}


# --------------------------------------------------------------------------- #
# 偏差计算
# --------------------------------------------------------------------------- #
async def _gather_actuals(
    db: AsyncSession,
    project_id: str,
    workpoint_ids: List[str],
    as_of: Optional[date] = None,
    fact_cutoff: Optional[datetime] = None,
) -> Dict[str, dict]:
    """聚合已发布日报：每分项 {qty, value, latest_percent, log_unit}。

    口径铁律：
    - 只认 output_value_published_at IS NOT NULL（审批通过才计入）；
    - `as_of`（发生日期截点）与 `fact_cutoff`（已知事实截点）都是**显式参数**：
      历史重现时不得纳入 as_of 之后发生的记录，也不得纳入 cutoff 之后才入账的记录（R07）。
      原实现完全不截断，等于任何历史时点的查询都会混入以后补录的信息。
    """
    result: Dict[str, dict] = {wid: {
        "qty": None, "qty_by_unit": {}, "unknown_unit_qty": False,
        "value": None, "latest_percent": None,
    } for wid in workpoint_ids}
    if not workpoint_ids:
        return result

    base_conditions = [
        DailyLog.project_id == project_id,
        DailyLog.workpoint_id.in_(workpoint_ids),
        DailyLog.output_value_published_at.isnot(None),
    ]
    if as_of is not None:
        base_conditions.append(DailyLog.date <= as_of)
    if fact_cutoff is not None:
        base_conditions.append(DailyLog.output_value_published_at <= fact_cutoff)

    agg_rows = (
        await db.execute(
            select(
                DailyLog.workpoint_id,
                DailyLog.quantity_unit,
                func.sum(DailyLog.quantity_done).label("qty"),
                func.sum(DailyLog.daily_output_value).label("value"),
            )
            .where(*base_conditions)
            .group_by(DailyLog.workpoint_id, DailyLog.quantity_unit)
        )
    ).all()
    for r in agg_rows:
        wid = normalize_uuid(r.workpoint_id)
        if wid in result:
            entry = result[wid]
            if r.value is not None:
                entry["value"] = (entry["value"] or 0.0) + float(r.value)
            if r.qty is not None:
                unit = normalize_unit(r.quantity_unit)
                if not unit:
                    entry["unknown_unit_qty"] = True
                else:
                    key = unit.casefold()
                    entry["qty_by_unit"][key] = entry["qty_by_unit"].get(key, 0.0) + float(r.qty)
    for entry in result.values():
        quantities = entry["qty_by_unit"]
        if len(quantities) == 1 and not entry["unknown_unit_qty"]:
            entry["qty"] = next(iter(quantities.values()))

    # 每个分项取 date 最大的一条日报，作为"最新完成度"与"最新单位"来源。
    # 一次查询同时供 latest_percent 与 log_unit 使用（原实现查了两遍同样条件的表）。
    latest_rows = (
        await db.execute(
            select(
                DailyLog.workpoint_id, DailyLog.date, DailyLog.completion_percent,
                DailyLog.quantity_unit,
            )
            .where(*base_conditions)
            .order_by(DailyLog.workpoint_id, DailyLog.date.desc())
        )
    ).all()
    best: Dict[str, tuple] = {}
    for r in latest_rows:
        wid = normalize_uuid(r.workpoint_id)
        if wid not in best:
            best[wid] = (r.date, r.completion_percent, r.quantity_unit)
    for wid, (_date, pct, unit) in best.items():
        if wid in result:
            if pct is not None:
                result[wid]["latest_percent"] = float(pct)
            result[wid]["log_unit"] = unit
    return result


async def _legacy_variance_reference(
    db: AsyncSession,
    project_id: str,
    import_id: Optional[str] = None,
    as_of: Optional[date] = None,
    fact_cutoff: Optional[datetime] = None,
    cutoff_mode: str = "strict",
) -> dict:
    """计算 P6 计划 vs 现场实际的偏差清单。

    - `as_of`：口径截止的**发生日期**。只统计发生日期 <= as_of 的日报。
    - `fact_cutoff`：**已知事实截点**。只统计在此之前已入账的记录（历史重现用）。
    - `cutoff_mode`（补录口径，必须显式选择）：
      - `strict`：as_of 之后发生的一律不计（默认，历史重现口径）；
      - `include_late`：允许纳入 as_of 之后补录、但截止当前已批准的事实，并在 notes 中标注。

    没有任何导入时，返回明确说明（notes 标注「尚未导入 P6 计划」），绝不 500、绝不伪造。
    """
    as_of = as_of or date.today()
    if cutoff_mode not in ("strict", "include_late"):
        raise ValidationException("cutoff_mode 只能是 strict 或 include_late")
    notes: List[str] = [
        "口径：实际量/产值只认已审批发布（output_value_published_at 非空）的日报，未提交/未批准不计入。",
        f"日期口径：as_of={as_of.isoformat()}（发生日期截点）、"
        f"fact_cutoff={fact_cutoff.isoformat() if fact_cutoff else '未设置'}、"
        f"cutoff_mode={cutoff_mode}。",
    ]
    if cutoff_mode == "include_late":
        notes.append(
            "补录口径 include_late：纳入 as_of 之后补录但已批准的事实，"
            "因此结果不代表 as_of 当天的已知状态，不得用于历史重现结论。"
        )

    # 选定导入批次：显式 import_id 优先，否则取该项目最近一次导入
    imp = None
    if import_id:
        imp = (
            await db.execute(select(P6Import).where(P6Import.id == import_id))
        ).scalars().first()
        if imp is None or normalize_uuid(imp.project_id) != normalize_uuid(project_id):
            imp = None
    if imp is None:
        latest = (
            await db.execute(
                select(P6Import)
                .where(P6Import.project_id == project_id)
                .order_by(P6Import.imported_at.desc())
            )
        ).scalars().first()
        imp = latest

    if imp is None:
        notes.append("该项目尚未导入 P6 计划（.xer），无法计算计划 vs 实际偏差。请先导入 P6 进度计划。")
        return {
            "project_id": project_id,
            "as_of": as_of.isoformat(),
            "import": None,
            "summary": _empty_variance_summary(),
            "items": [],
            "notes": notes,
        }

    import_info = {
        "id": str(imp.id),
        "file_name": imp.file_name,
        "xer_project_name": imp.xer_project_name,
        "imported_at": imp.imported_at.isoformat() if imp.imported_at else None,
    }

    tasks = (
        await db.execute(
            select(P6Task)
            .where(P6Task.import_id == imp.id, P6Task.excluded.is_(False))
            .order_by(P6Task.task_code, P6Task.task_id)
        )
    ).scalars().all()

    # 预取对齐到的分项（单价 / 单位 / 名称）
    wp_ids = [normalize_uuid(t.workpoint_id) for t in tasks if t.workpoint_id]
    wp_map: Dict[str, Workpoint] = {}
    if wp_ids:
        for wp in (await db.execute(
            select(Workpoint).where(Workpoint.id.in_(wp_ids))
        )).scalars().all():
            wp_map[normalize_uuid(wp.id)] = wp

    # 补录口径：strict 时把 as_of 之后的事实也截掉（_gather_actuals 内部按传入的 as_of 截断）
    effective_as_of = as_of if cutoff_mode == "strict" else None
    actuals = await _gather_actuals(
        db, project_id, wp_ids, as_of=effective_as_of, fact_cutoff=fact_cutoff,
    )

    # ---- 同部位多作业的重复计入防护（R08）----
    # 实际量按 workpoint 聚合；若同一 workpoint 下有多条作业，逐条把"该部位实际量"
    # 全量写进每一项，项目合计就会成倍虚增。这里显式计算每条作业的分配比例：
    #   - 独占（该部位只有一条计入作业）：1
    #   - 多作业且作业已确认分配比例：按比例
    #   - 多作业但比例未确认：**不分配**（actual_quantity=None + 说明），
    #     绝不按条数平均摊派或重复计入（宁可不给数，也不给错数）。
    wp_task_counts: Dict[str, int] = {}
    for t in tasks:
        if t.workpoint_id:
            wid = normalize_uuid(t.workpoint_id)
            wp_task_counts[wid] = wp_task_counts.get(wid, 0) + 1
    allocation: Dict[str, tuple] = {}
    for t in tasks:
        if not t.workpoint_id:
            continue
        wid = normalize_uuid(t.workpoint_id)
        if wp_task_counts.get(wid, 0) <= 1:
            allocation[str(t.id)] = (1.0, None)
            continue
        if t.allocation_ratio is not None and (t.mapping_status == "confirmed"):
            allocation[str(t.id)] = (float(t.allocation_ratio), None)
        else:
            allocation[str(t.id)] = (
                None,
                f"该分项下有 {wp_task_counts[wid]} 条作业共用，实际量不重复计入；"
                "请先在计划对齐中人工确认分配比例后再看数量对比",
            )

    items: List[dict] = []
    status_counts = {"lagging": 0, "on_track": 0, "ahead": 0, "no_data": 0}

    # 用于 summary 总量同单位判定的基准单位
    planned_units = set()

    for t in tasks:
        ratio, alloc_note = allocation.get(str(t.id), (1.0, None))
        item = _build_variance_item(
            t, wp_map, actuals, as_of, notes,
            allocation_ratio=ratio, allocation_note=alloc_note,
        )
        items.append(item)
        status_counts[item["status"]] = status_counts.get(item["status"], 0) + 1
        if t.planned_quantity is not None or item["actual_quantity"] is not None:
            unit = normalize_unit(t.quantity_unit)
            planned_units.add(unit.casefold() if unit else None)

    # ---- summary 总量 ----
    unit_uniform = len(planned_units) <= 1 and None not in planned_units
    planned_quantity_total = None
    actual_quantity_total = None
    if unit_uniform:
        try:
            pq = sum(float(t.planned_quantity) for t in tasks if t.planned_quantity is not None)
            planned_quantity_total = round(pq, 3) if any(t.planned_quantity is not None for t in tasks) else None
        except (TypeError, ValueError):
            planned_quantity_total = None
        # ⚠️ 实际量合计必须用**逐条已分摊的值**（items 里的 actual_quantity），
        # 不能再用原始 workpoint 实际量按作业条数相加 —— 同部位多作业时那会把同一笔
        # 实际量重复计入 summary（R08）。全部未分摊时合计为 None（未知，不是 0）。
        allocated_quantities = [it["actual_quantity"] for it in items if it["actual_quantity"] is not None]
        if allocated_quantities:
            actual_quantity_total = round(sum(allocated_quantities), 3)
        else:
            actual_quantity_total = None
            if any(it["allocation_ratio"] is None for it in items):
                notes.append("存在同部位多作业且未确认分配比例，实际量合计不可得（避免重复计入）。")
    else:
        notes.append("各作业工程量单位不一致或缺失，未做工程量总量汇总（金额不受单位影响，照常汇总）。")

    planned_value_total = round(
        sum((it["planned_value"] or 0.0) for it in items), 2
    ) if any(it["planned_value"] is not None for it in items) else None
    actual_value_total = round(
        sum((it["actual_value"] or 0.0) for it in items), 2
    ) if any(it["actual_value"] is not None for it in items) else None

    summary = {
        "task_total": len(tasks),
        "aligned_total": sum(1 for t in tasks if t.workpoint_id),
        "excluded_total": 0,  # 已用 excluded.is_(False) 过滤，这里恒为 0 占位
        "lagging_count": status_counts["lagging"],
        "on_track_count": status_counts["on_track"],
        "ahead_count": status_counts["ahead"],
        "no_data_count": status_counts["no_data"],
        "planned_quantity_total": planned_quantity_total,
        "actual_quantity_total": actual_quantity_total,
        "planned_value_total": planned_value_total,
        "actual_value_total": actual_value_total,
    }
    summary["excluded_total"] = (
        await db.scalar(
            select(func.count()).where(P6Task.import_id == imp.id, P6Task.excluded.is_(True))
        )
    ) or 0

    return {
        "project_id": project_id,
        "as_of": as_of.isoformat(),
        "import": import_info,
        "summary": summary,
        "items": items,
        "notes": notes,
    }


async def compute_variance(db, project_id, import_id=None, as_of=None, fact_cutoff=None, cutoff_mode="strict"):
    from app.services.p6_ledger_service import compute
    return await compute(db, project_id, import_id=import_id, as_of=as_of or date.today(),
                         fact_cutoff=fact_cutoff, cutoff_mode=cutoff_mode)


def _empty_variance_summary() -> dict:
    return {
        "task_total": 0,
        "aligned_total": 0,
        "excluded_total": 0,
        "lagging_count": 0,
        "on_track_count": 0,
        "ahead_count": 0,
        "no_data_count": 0,
        "planned_quantity_total": None,
        "actual_quantity_total": None,
        "planned_value_total": None,
        "actual_value_total": None,
    }


def _build_variance_item(
    t: P6Task,
    wp_map: Dict[str, Workpoint],
    actuals: Dict[str, dict],
    as_of: date,
    notes: List[str],
    allocation_ratio: Optional[float] = 1.0,
    allocation_note: Optional[str] = None,
) -> dict:
    wp = wp_map.get(normalize_uuid(t.workpoint_id)) if t.workpoint_id else None
    wp_name = wp.name if wp else None
    wp_unit = wp.quantity_unit if wp else None
    wp_price = float(wp.unit_price) if (wp and wp.unit_price is not None) else None

    # ---- 实际侧 ----
    act = actuals.get(normalize_uuid(t.workpoint_id), {}) if t.workpoint_id else {}
    actual_percent = act.get("latest_percent")
    actual_value_full = act.get("value")
    log_unit = act.get("log_unit")

    actual_quantity_full = act.get("qty")
    unit_mismatch = False
    quantity_note = None
    if "qty_by_unit" in act:
        quantities = act["qty_by_unit"]
        unit_key = normalize_unit(t.quantity_unit)
        unit_key = unit_key.casefold() if unit_key else None
        if act["unknown_unit_qty"]:
            actual_quantity = None
            quantity_note = "存在缺单位的已发布量，不能判断归属计量项；数量待人工核定"
        elif not unit_key:
            actual_quantity = None
            quantity_note = "计划缺少计量单位，不能进行数量对比"
        elif unit_key in quantities:
            actual_quantity = quantities[unit_key]
            if len(quantities) > 1:
                quantity_note = f"同部位含多个单位，仅统计与计划一致的 {t.quantity_unit}；其他单位分别保留"
        else:
            actual_quantity = None
            unit_mismatch = bool(quantities)
            if not quantities:
                quantity_note = "没有可确认的同单位已发布工程量，不以零代替未知"
    elif t.workpoint_id and t.quantity_unit and not _same_unit(t.quantity_unit, log_unit):
        # 单位不一致：actual_quantity 置 null，如实说明；percent/value 仍照常
        unit_mismatch = True
        actual_quantity = None
    else:
        actual_quantity = actual_quantity_full

    # 同部位多作业：按确认过的分配比例折算；比例未确认时不给数（避免重复计入）
    if allocation_ratio is None:
        actual_quantity = None
        actual_value = None
    else:
        actual_value = round(actual_value_full * allocation_ratio, 2) if actual_value_full is not None else None
        if actual_quantity is not None:
            actual_quantity = round(actual_quantity * allocation_ratio, 3)

    # ---- 计划侧 ----
    # 关键口径（原实现错误）：phys_complete_pct 是 P6 报出的"实物完成%"，属**实际侧**，
    # 不能当计划完成度用（R07 / 01 §7.1）。计划完成度必须按基线/目标日期与工期推算。
    planned_quantity = _f(t.planned_quantity, 3)
    planned_percent: Optional[float] = None
    planned_percent_basis = ""
    basis_start = t.baseline_start or t.target_start or t.planned_start
    basis_end = t.baseline_end or t.target_end or t.planned_end
    if basis_start and basis_end:
        if as_of >= basis_end:
            planned_percent = 100.0
        elif as_of <= basis_start:
            planned_percent = 0.0
        else:
            total_days = (basis_end - basis_start).days
            elapsed = (as_of - basis_start).days
            if total_days > 0:
                planned_percent = round(min(max(elapsed / total_days, 0.0), 1.0) * 100, 1)
        planned_percent_basis = (
            "基线" if (t.baseline_start or t.baseline_end)
            else ("目标" if (t.target_start or t.target_end) else "计划日期")
        )
        planned_percent_basis += "日期线性推算，非 S 曲线"
    else:
        planned_percent_basis = "缺少基线/目标日期，无法推算计划完成度"

    # P6 自报的实物完成度单独作为**实际侧参考值**返回，绝不与计划完成度混用
    p6_reported_actual_percent = _f(t.phys_complete_pct, 2)

    # ---- 偏差 ----
    quantity_gap = (round(actual_quantity - planned_quantity, 3)
                    if (actual_quantity is not None and planned_quantity is not None) else None)
    percent_gap = (round(actual_percent - planned_percent, 1)
                   if (actual_percent is not None and planned_percent is not None) else None)

    # ---- 计划产值 / 实际产值 / 偏差 ----
    planned_value = None
    if planned_quantity is not None and wp_price is not None:
        planned_value = round(planned_quantity * wp_price, 2)
    value_gap = (round(actual_value - planned_value, 2)
                 if (actual_value is not None and planned_value is not None) else None)

    # ---- 预测完成 / 工期偏差 ----
    forecast_finish = None
    schedule_gap_days = None
    forecast_note = ""
    if allocation_ratio is None:
        forecast_note = "同部位多作业未确认分配比例，不做完工预测"
    elif (planned_quantity is not None and actual_quantity is not None
            and t.planned_start is not None and planned_quantity > 0
            and actual_quantity > 0 and as_of >= t.planned_start):
        days_elapsed = max((as_of - t.planned_start).days, 1)
        rate = actual_quantity / days_elapsed
        if rate > 0:
            remaining = planned_quantity - actual_quantity
            if remaining <= 0:
                forecast_finish = t.planned_start
            else:
                forecast_finish = as_of + timedelta(days=remaining / rate)
            if t.planned_end is not None:
                schedule_gap_days = (forecast_finish - t.planned_end).days
        else:
            forecast_note = "无法推算（实际速率为 0）"
    elif t.workpoint_id is None:
        forecast_note = "未对齐分项，无法推算"
    else:
        forecast_note = "无法推算（缺少计划量/实际量）"

    # ---- 状态判定 ----
    status, note_parts = _classify_status(
        workpoint_id=t.workpoint_id,
        actual_percent=actual_percent,
        planned_percent=planned_percent,
        percent_gap=percent_gap,
        as_of=as_of,
        planned_finish=t.planned_end,
    )

    # 收集 note
    if allocation_note:
        note_parts.append(allocation_note)
    if quantity_note:
        note_parts.append(quantity_note)
    if unit_mismatch:
        note_parts.append(
            f"单位不一致（计划 {t.quantity_unit} / 实际 {log_unit or '无'}），不做数量对比，仅对比百分比与产值"
        )
    if planned_percent_basis:
        note_parts.append(f"计划完成度依据：{planned_percent_basis}")
    if not _has_float_data(t):
        note_parts.append("该次导入无浮时/关键标记字段，不判断关键路径影响")
    if planned_value is None and wp is not None and planned_quantity is not None:
        note_parts.append("该分项无单价，未编造计划产值")
    if forecast_note:
        note_parts.append(forecast_note)

    return {
        "task_id": t.task_id,
        "task_code": t.task_code,
        "task_name": t.task_name,
        "wbs_path": t.wbs_path,
        "workpoint_id": normalize_uuid(t.workpoint_id) or None,
        "workpoint_name": wp_name,
        "quantity_unit": t.quantity_unit,
        "planned_quantity": planned_quantity,
        "actual_quantity": actual_quantity,
        "quantity_gap": quantity_gap,
        "planned_percent": planned_percent,
        "actual_percent": actual_percent,
        "percent_gap": percent_gap,
        # P6 自报的实物完成度单独返回，绝不与 planned_percent 混用（原实现把两者当同一个数）
        "p6_reported_actual_percent": p6_reported_actual_percent,
        "allocation_ratio": allocation_ratio,
        # 基线 / 目标 / 实际日期分别表达（R07）
        "baseline_start": t.baseline_start.isoformat() if t.baseline_start else None,
        "baseline_finish": t.baseline_end.isoformat() if t.baseline_end else None,
        "target_start": t.target_start.isoformat() if t.target_start else None,
        "target_finish": t.target_end.isoformat() if t.target_end else None,
        "p6_actual_start": t.actual_start.isoformat() if t.actual_start else None,
        "p6_actual_finish": t.actual_end.isoformat() if t.actual_end else None,
        "planned_finish": t.planned_end.isoformat() if t.planned_end else None,
        "forecast_finish": forecast_finish.isoformat() if forecast_finish else None,
        "schedule_gap_days": schedule_gap_days,
        "planned_value": planned_value,
        "actual_value": round(actual_value, 2) if actual_value is not None else None,
        "value_gap": value_gap,
        # 关键路径相关：字段缺失就是 None（未知），不凭日期猜
        "is_critical": t.is_critical,
        "total_float_hours": _f(t.total_float_hours, 2),
        "remaining_duration_hours": _f(t.remaining_duration_hours, 2),
        "calendar_name": t.calendar_name,
        "status": status,
        "note": "；".join(note_parts) if note_parts else None,
    }


def _has_float_data(t: P6Task) -> bool:
    """该作业是否携带浮时/关键标记。缺字段时不得宣称关键路径分析完成（01 §7.1）。"""
    return t.total_float_hours is not None or t.is_critical is not None


def _classify_status(
    workpoint_id,
    actual_percent,
    planned_percent,
    percent_gap,
    as_of: date,
    planned_finish,
) -> tuple:
    """返回 (status, note_parts)。

    规则（硬约束）：
    - lagging = percent_gap < -10 或（as_of > planned_finish 且 actual_percent < 100）
    - on_track = |percent_gap| ≤ 10（且未逾期）
    - ahead = percent_gap > 10
    - no_data = 数据不足以判断（绝不因为没有数据就显示 0 或编造）
    """
    note_parts: List[str] = []
    if workpoint_id is None:
        return "no_data", ["未与系统分项对齐，无对比基准"]
    if actual_percent is None or planned_percent is None:
        return "no_data", ["缺少计划或实际完成度，无法判定进度状态"]

    overdue = planned_finish is not None and as_of > planned_finish
    if percent_gap is not None and percent_gap < -10:
        return "lagging", [f"实际落后计划 {abs(percent_gap):.1f} 个百分点"]
    if overdue and actual_percent < 100:
        return "lagging", ["已过计划完成日且实物完成度未满 100%"]
    if percent_gap is not None and percent_gap > 10:
        return "ahead", [f"实际领先计划 {percent_gap:.1f} 个百分点"]
    if percent_gap is not None and abs(percent_gap) <= 10:
        if overdue:
            note_parts.append("已逾期但偏差在 ±10% 内")
        return "on_track", note_parts
    return "no_data", ["无法判定进度状态"]
