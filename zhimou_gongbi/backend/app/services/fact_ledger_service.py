"""FactLedgerService — 实绩账本（T08）

三条必须守住的规则：

1. **未确认量不入账**。入账前置条件 = 来源日报已批准（submitted）+ 结构化量值存在 +
   单位存在。任何一条不满足就拒绝，而不是"先入账再补"。
2. **发布幂等**。`release_key` 唯一约束 + 冲突后重查：网络重试返回原记录，
   不产生第二笔实绩。同一任务/计量项/单位/发生日期的 natural key 也参与判重。
3. **更正不改历史**。冲正行抵消原行、替代行写正确值；原行永远保留可查（R06）。

编审分离（R05）在日报审批层已实现（编制人不能批准自己的日报）；本服务额外保证
"发布人不得是来源日报的编制人"，避免绕开审批层直接发布。
"""
import hashlib
import json
import logging
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable, List, Optional, Sequence

from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.time_utils import utcnow_naive
from app.core.ids import normalize_uuid
from app.services.standard_vocabulary_service import normalize_unit
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.fact_ledger import ActualEntry, ActualEntryKind, SourceKind, WorkTask, WorkTaskStatus
from app.models.warning import Warning, WarningStatus
from app.services.task_pricing_service import TaskPricingService, PRICE_SCALE, line_amount

logger = logging.getLogger(__name__)

# 允许的最小/最大量值范围：超出属异常复核范围，不静默截断也不默认放行（R09）
_QUANTITY_MIN = Decimal("-1000000000")
_QUANTITY_MAX = Decimal("1000000000")


def _to_decimal(value) -> Decimal:
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except (ValueError, ArithmeticError) as exc:
        raise ValidationException("数量或价格必须是有效数字") from exc
    if not result.is_finite():
        raise ValidationException("数量或价格必须是有限数字")
    return result


def build_release_key(work_task_id: str, metric_code: str, unit: str, occurrence_date: date,
                      source_log_id: Optional[str] = None, source_revision: Optional[int] = None) -> str:
    """来源日报及内容版本区分同任务同日的不同事实，摘要避免截断碰撞。"""
    if source_log_id:
        identity = [normalize_uuid(work_task_id), metric_code, normalize_unit(unit),
                    occurrence_date.isoformat(), normalize_uuid(source_log_id), source_revision]
        return "ae:" + hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()
    key = f"ae:{work_task_id}:{metric_code}:{unit}:{occurrence_date.isoformat()}"
    if len(key) <= 80:
        return key
    return "ae:" + hashlib.sha256(key.encode()).hexdigest()


class FactLedgerService:
    """实绩账本读写。所有写入口都走这里，不提供"原地改量"的方法。"""

    # ---------------- 任务 ----------------

    @staticmethod
    async def create_work_task(
        db: AsyncSession,
        *,
        project_id: str,
        workpoint_id: str,
        process_code: str,
        unit: Optional[str],
        metric_code: str = "quantity",
        process_name: Optional[str] = None,
        target_quantity=None,
        owner_id: Optional[str] = None,
        created_by: Optional[str] = None,
        source_kind: SourceKind = SourceKind.legacy_unknown,
        unit_price=None,
        currency: Optional[str] = None,
        price_basis: Optional[str] = None,
    ) -> WorkTask:
        if not (process_code or "").strip():
            raise ValidationException("工序编码不能为空：同部位不同工序必须可区分")
        if target_quantity is not None and not (unit or "").strip():
            raise ValidationException("有目标量时必须配置计量单位")
        if (unit_price is None) != (currency is None):
            raise ValidationException("单价与币种必须成对")
        if unit_price is not None and (not (unit or "").strip() or not (price_basis or "").strip()):
            raise ValidationException("计价必须有单位和价格依据")
        from app.models.workpoint import Workpoint
        wp = await db.get(Workpoint, workpoint_id)
        if wp is None:
            raise NotFoundException("施工部位不存在")
        if normalize_uuid(wp.project_id) != normalize_uuid(project_id):
            raise ForbiddenException("施工部位与任务不属于同一项目")
        task = WorkTask(
            project_id=project_id,
            workpoint_id=workpoint_id,
            process_code=process_code.strip(),
            process_name=process_name,
            metric_code=metric_code or "quantity",
            unit=normalize_unit(unit),
            target_quantity=None if target_quantity is None else _to_decimal(target_quantity),
            owner_id=owner_id,
            status=WorkTaskStatus.open,
            source_kind=source_kind,
            created_by=created_by,
            unit_price=None if unit_price is None else _to_decimal(unit_price),
            currency=currency,
            price_basis=price_basis,
        )
        try:
            async with db.begin_nested():
                db.add(task)
                await db.flush()
        except IntegrityError as exc:
            raise ConflictException(
                "该部位下同一工序与计量项已存在任务；一个部位可以有多个任务，但工序+计量项不能重复"
            ) from exc
        return task

    @staticmethod
    async def get_work_task(work_task_id: str, db: AsyncSession, *, lock=False) -> WorkTask:
        query = select(WorkTask).where(WorkTask.id == work_task_id)
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        task = (await db.execute(query)).scalar_one_or_none()
        if task is None:
            raise NotFoundException("计量任务不存在")
        return task

    # ---------------- 发布 ----------------

    @staticmethod
    async def release_actual_entry(
        db: AsyncSession,
        *,
        work_task_id: str,
        quantity,
        occurrence_date: date,
        released_by: str,
        source_log_id: Optional[str] = None,
        metric_code: Optional[str] = None,
        unit: Optional[str] = None,
        evidence_image_ids: Optional[Sequence[str]] = None,
        unit_price=None,
        currency: Optional[str] = None,
        source_kind: Optional[SourceKind] = None,
    ) -> ActualEntry:
        """把一条已确认的量值发布进账本。

        前置条件（不满足即拒绝，不做"先入账后补"）：
        - 任务存在且为 open；
        - 数量与单位成对，单位与任务单位一致；
        - 量值在合法范围内（超出报异常复核，不截断、不放行）；
        - 若给出来源日报：日报必须已批准，且**发布人不得是该日报的编制人**；
        - 单价与币种成对；无单价则本行不产生正式金额。
        """
        task = await FactLedgerService.get_work_task(work_task_id, db, lock=True)
        if task.status != WorkTaskStatus.open:
            raise ValidationException("任务已关闭，不再接受新的实绩")

        metric = (metric_code or task.metric_code or "quantity").strip()
        # 注意区分"没传单位"与"传了空单位"：None 才回退到任务单位，
        # 显式空字符串必须报错——否则"忘了带单位"会被静默补上任务单位。
        resolved_unit = normalize_unit(task.unit if unit is None else unit)
        if not resolved_unit:
            raise ValidationException("单位不能为空：缺单位的量值不可入账")
        if resolved_unit != normalize_unit(task.unit):
            raise ValidationException(
                f"单位与任务不一致（任务为 {task.unit}，本次为 {resolved_unit}）："
                "跨单位不得相加，请先确认计量单位"
            )

        value = _to_decimal(quantity)
        if value < _QUANTITY_MIN or value > _QUANTITY_MAX:
            raise ValidationException("数量超出合法范围，属异常复核范围，请核实后再发布")
        if value != value.quantize(Decimal(".001")):
            raise ValidationException("账本数量最多保留三位小数，请核对原始工程量，不自动舍入")

        if (unit_price is None) != (currency is None):
            raise ValidationException("单价与币种必须成对提供：缺依据不出正式金额")

        source_log = None
        if source_log_id:
            source_log = (
                await db.execute(select(DailyLog).where(DailyLog.id == source_log_id))
            ).scalar_one_or_none()
            if source_log is None:
                raise NotFoundException("来源日报不存在")
            if normalize_uuid(source_log.project_id) != normalize_uuid(task.project_id):
                raise ForbiddenException("来源日报与计量任务不属于同一项目")
            if source_log.status != DailyLogStatus.submitted:
                raise ValidationException("来源日报尚未批准：未确认量不入账")
            if normalize_uuid(source_log.created_by) == normalize_uuid(released_by):
                raise ForbiddenException("发布人不得是该日报的编制人（编审分离）")

        revision = int(source_log.version or 1) if source_log else None
        key = build_release_key(str(task.id), metric, resolved_unit, occurrence_date,
                                str(source_log.id) if source_log else None, revision)
        price = None if unit_price is None else _to_decimal(unit_price)
        if price is not None and (price < 0 or price >= Decimal("1000000000000")):
            raise ValidationException("单价超出合法范围")
        price = price.quantize(PRICE_SCALE, rounding=ROUND_HALF_UP) if price is not None else None
        pricing_basis = {"source": "work_task" if price == task.unit_price and currency == task.currency else "explicit_release",
            "work_task_id": str(task.id), "basis": task.price_basis if price == task.unit_price and currency == task.currency else None,
            "configured_at": task.updated_at.isoformat() if task.updated_at else None,
            "policy_version": "valuation-v1", "rounding": {"price": "HALF_UP_6", "amount": "HALF_UP_2_PER_ENTRY"}}
        resolved = await TaskPricingService.resolve(db, task, occurrence_date)
        if resolved is not None:
            # Existing daily approval supplies the legacy task price. It cannot override a confirmed version.
            if unit_price is not None and (_to_decimal(unit_price) != task.unit_price or currency != task.currency):
                raise ValidationException("任务已有版本化价格，不能通过发布参数另行覆盖")
            price, currency, pricing_basis = resolved["price"], resolved["currency"], resolved["basis"]
        try:
            kind = source_kind or (SourceKind(source_log.source_kind) if source_log else task.source_kind) or SourceKind.legacy_unknown
        except ValueError:
            kind = SourceKind.legacy_unknown

        def check_replay(existing):
            same = (_to_decimal(existing.quantity) == value
                    and normalize_unit(existing.unit) == resolved_unit
                    and existing.metric_code == metric
                    and normalize_uuid(existing.source_log_id) == normalize_uuid(source_log.id if source_log else None)
                    and existing.source_revision == revision
                    and existing.unit_price == price and existing.currency == currency
                    and existing.source_kind == kind)
            if evidence_image_ids is not None:
                same = same and sorted(json.loads(existing.evidence_image_ids or "[]")) == sorted(str(i) for i in evidence_image_ids)
            if not same:
                raise ConflictException("同一发布键载荷不同，不允许改写历史量、价格或来源；请走更正流程")
            return existing

        existing = (
            await db.execute(select(ActualEntry).where(ActualEntry.release_key == key))
        ).scalars().first()
        if existing is not None:
            if (existing.pricing_basis or {}).get("source") == "task_price_version":
                # Retry returns the originally frozen price, even after a later configuration revision.
                price, currency = existing.unit_price, existing.currency
            return check_replay(existing)

        if evidence_image_ids is None and source_log is not None:
            evidence_image_ids = [str(i) for i in (await db.execute(select(DailyLogImage.image_id)
                .where(DailyLogImage.daily_log_id == source_log.id))).scalars().all()]

        entry = ActualEntry(
            project_id=task.project_id,
            work_task_id=task.id,
            metric_code=metric,
            quantity=value,
            unit=resolved_unit,
            occurrence_date=occurrence_date,
            kind=ActualEntryKind.original,
            source_kind=kind,
            source_log_id=source_log.id if source_log else None,
            source_revision=revision,
            evidence_image_ids=json.dumps(list(evidence_image_ids), ensure_ascii=False) if evidence_image_ids else None,
            unit_price=price,
            currency=currency,
            pricing_basis=pricing_basis,
            amount_snapshot=line_amount(value, price),
            release_key=key,
            released_by=released_by,
        )
        try:
            async with db.begin_nested():
                db.add(entry)
                await db.flush()
        except IntegrityError as exc:
            # 并发同键：唯一约束兜底 → 回滚本次并返回已存在的那一行
            dup = (
                await db.execute(select(ActualEntry).where(ActualEntry.release_key == key))
            ).scalars().first()
            if dup is None:
                raise
            logger.info("实绩发布幂等收敛：%s", key)
            return check_replay(dup)
        from app.services.scan_run_service import ScanRunService
        await ScanRunService.event(db, entry.project_id, 'actual:' + str(entry.id), 'actual_published')
        return entry

    # ---------------- 更正 ----------------

    @staticmethod
    async def correct_actual_entry(
        db: AsyncSession,
        *,
        entry_id: str,
        reason: str,
        corrected_by: str,
        new_quantity=None,
        new_unit_price=None,
        new_currency: Optional[str] = None,
        propagate_reports: bool = True,
    ) -> dict:
        """正式更正：冲正原行 +（可选）写入替代行。原行永不改动。

        与 2026-09-23 的日报更正能力并存：日报层更正解决"填报文档写错了"，
        账本层更正解决"已经进入统计的实绩错了"。两者都以保留历史为前提。
        """
        if not (reason or "").strip():
            raise ValidationException("更正必须填写原因（将写入审计轨迹）")

        original = (await db.execute(select(ActualEntry).where(ActualEntry.id == entry_id).with_for_update())).scalar_one_or_none()
        if original is None:
            raise NotFoundException("实绩记录不存在")
        if original.kind == ActualEntryKind.reversal:
            raise ValidationException("冲正行不可再次更正")
        already = (
            await db.execute(
                select(ActualEntry).where(
                    ActualEntry.corrects_entry_id == original.id,
                    ActualEntry.kind == ActualEntryKind.reversal,
                )
            )
        ).scalars().first()
        if already is not None:
            raise ConflictException("该实绩已被冲正，请勿重复更正")

        value = None if new_quantity is None else _to_decimal(new_quantity)
        if value is not None and (value < _QUANTITY_MIN or value > _QUANTITY_MAX):
            raise ValidationException("替代数量超出合法范围，请核实后再更正")
        if value is not None and value != value.quantize(Decimal(".001")):
            raise ValidationException("替代数量最多保留三位小数，不自动舍入")
        price = (None if original.unit_price is None else _to_decimal(original.unit_price)) if new_unit_price is None else _to_decimal(new_unit_price)
        if price is not None and (price < 0 or price >= Decimal("1000000000000")):
            raise ValidationException("替代单价超出合法范围")
        price = price.quantize(PRICE_SCALE, rounding=ROUND_HALF_UP) if price is not None else None
        curr = original.currency if new_currency is None else new_currency
        if (price is None) != (curr is None):
            raise ValidationException("单价与币种必须成对提供")
        key_digest = hashlib.sha256(str(original.id).encode()).hexdigest()
        reversal = ActualEntry(
            project_id=original.project_id,
            work_task_id=original.work_task_id,
            metric_code=original.metric_code,
            quantity=-_to_decimal(original.quantity),
            unit=original.unit,
            occurrence_date=original.occurrence_date,
            kind=ActualEntryKind.reversal,
            corrects_entry_id=original.id,
            correction_reason=reason.strip(),
            source_kind=original.source_kind,
            source_log_id=original.source_log_id,
            source_revision=original.source_revision,
            evidence_image_ids=original.evidence_image_ids,
            unit_price=original.unit_price,
            amount_snapshot=-original.amount_snapshot if original.amount_snapshot is not None else None,
            currency=original.currency,
            pricing_basis=original.pricing_basis,
            release_key=f"rev:{key_digest}",
            released_by=corrected_by,
        )
        replacement = None
        if new_quantity is not None:
            replacement = ActualEntry(
                project_id=original.project_id,
                work_task_id=original.work_task_id,
                metric_code=original.metric_code,
                quantity=value,
                unit=original.unit,
                occurrence_date=original.occurrence_date,
                kind=ActualEntryKind.replacement,
                corrects_entry_id=original.id,
                correction_reason=reason.strip(),
                source_kind=original.source_kind,
                source_log_id=original.source_log_id,
                source_revision=original.source_revision,
                evidence_image_ids=original.evidence_image_ids,
                unit_price=price,
                amount_snapshot=line_amount(value, price),
                currency=curr,
                pricing_basis=original.pricing_basis if price == original.unit_price and curr == original.currency else {
                    "source": "correction", "original_basis": original.pricing_basis,
                    "policy_version": "valuation-v1", "unit_price": str(price) if price is not None else None,
                    "currency": curr, "rounding": {"price": "HALF_UP_6", "amount": "HALF_UP_2_PER_ENTRY"},
                    "reason": reason.strip(), "corrected_by": corrected_by},
                release_key=f"rep:{key_digest}",
                released_by=corrected_by,
            )
        try:
            async with db.begin_nested():
                db.add(reversal)
                if replacement is not None:
                    db.add(replacement)
                await db.flush()
                report_impact = None
                if propagate_reports:
                    from app.services.report_source_service import ReportSourceService
                    report_impact = await ReportSourceService.propagate_correction(db,
                        original_entry_id=str(original.id), correction_reason=reason.strip(), actor_id=corrected_by)
        except IntegrityError as exc:
            raise ConflictException("该实绩的更正行已存在，请勿重复更正") from exc

        from app.services.scan_run_service import ScanRunService
        for published in (reversal, replacement):
            if published is not None:
                await ScanRunService.event(db, published.project_id, 'actual:' + str(published.id), 'actual_published')
        return {
            "original_id": str(original.id),
            "reversal_id": str(reversal.id),
            "replacement_id": str(replacement.id) if replacement else None,
            "reason": reason.strip(),
            "report_impact": report_impact,
        }

    # ---------------- 聚合查询 ----------------

    @staticmethod
    async def net_quantity(
        db: AsyncSession,
        *,
        work_task_id: Optional[str] = None,
        project_id: Optional[str] = None,
        as_of: Optional[date] = None,
        fact_cutoff=None,
    ) -> List[dict]:
        """按 `(work_task_id, metric_code, unit)` 汇总净量。

        - `as_of`：只统计发生日期 <= as_of 的实绩（历史重现口径）。
        - `fact_cutoff`：只统计在 cutoff 之前**已入账**的行（已知事实截点）。
          两者都不给就不做截断，但调用方必须自己判断这意味着"当前口径"。
        - 单位不同不合并：返回多行，由调用方判断"无法比较"。
        """
        from app.services.ledger_statistics_service import LedgerStatisticsService
        rows = await LedgerStatisticsService.read_entries(db, project_id=project_id, work_task_id=work_task_id,
                                                         as_of=as_of, fact_cutoff=fact_cutoff)
        return LedgerStatisticsService.summarize_rows(rows)["actuals"]

    @staticmethod
    async def task_output_value(db: AsyncSession, *, work_task_id: str, as_of=None, fact_cutoff=None) -> dict:
        """任务金额汇总。**只累计有单价依据的行**；缺依据的行单列，不补零。"""
        from app.services.ledger_statistics_service import LedgerStatisticsService
        rows = await LedgerStatisticsService.read_entries(db, work_task_id=work_task_id,
                                                         as_of=as_of, fact_cutoff=fact_cutoff)
        stats = LedgerStatisticsService.summarize_rows(rows)
        return {
            "work_task_id": work_task_id,
            "total_amount": stats["total_amount"], "currency": stats["currency"],
            "amounts": stats["amounts"],
            "priced_entries": stats["entry_count"] - stats["entries_without_price"],
            "entries_without_price": stats["entries_without_price"],
        }

    # ---------------- 任务中心视图（T14） ----------------

    @staticmethod
    async def task_center(
        db: AsyncSession,
        *,
        project_id: str,
        as_of: Optional[date] = None,
        fact_cutoff: Optional[datetime] = None,
        include_closed: bool = False,
        limit: int = 200,
        task_ids: Optional[List[str]] = None,
    ) -> dict:
        """把"一个任务"需要的上下文放到**一处**：计划依据 / 确认实绩 / 证据 / 待办 / 报告去向。

        为什么在后端聚合而不是前端拼：这些数据分散在账本、影像、预警、报告四张表里，
        前端逐个拉会退化成 N+1 请求，而且"同一个任务的量到底算哪几个数"会各页面各写一套。
        口径在这里给一次（`as_of` + `fact_cutoff` 显式传入），前端只负责展示。

        缺数据时**明确给 None 与 reasons**，不补零、不假装正常。
        """
        from app.models.fact_ledger import TaskPlanMapping
        from app.models.p6 import P6Task, P6Import
        from app.models.issue import Issue
        from app.services.task_configuration_service import task_config_at
        conditions = [WorkTask.project_id == project_id]
        if task_ids is not None:
            conditions.append(WorkTask.id.in_(task_ids))
        if not include_closed and fact_cutoff is None:
            conditions.append(WorkTask.status == WorkTaskStatus.open)
        tasks = (
            await db.execute(select(WorkTask).where(*conditions).order_by(WorkTask.workpoint_id, WorkTask.process_code).limit(limit))
        ).scalars().all()

        configs = {}
        for task in tasks:
            config = await task_config_at(db, task, fact_cutoff)
            if config is not None and (include_closed or config.get("status") == "open"):
                configs[str(task.id)] = config
        tasks = [task for task in tasks if str(task.id) in configs]
        if not tasks:
            return {
                "project_id": project_id,
                "as_of": as_of.isoformat() if as_of else None,
                "fact_cutoff": fact_cutoff.isoformat() if fact_cutoff else None,
                "items": [],
                "summary": {"task_count": 0, "with_actual": 0, "without_actual": 0},
                "notes": [
                    "当前口径下没有施工任务。先配置位置、工序和计量单位，再关联计划作业；旧日报仍可回查。",
                ],
            }

        task_ids = [task.id for task in tasks]
        mapping_scope = [TaskPlanMapping.work_task_id.in_(task_ids),
            TaskPlanMapping.project_id == project_id, P6Task.project_id == project_id,
            P6Import.project_id == project_id]
        if fact_cutoff is None:
            mapping_scope.append(TaskPlanMapping.is_active.is_(True))
        else:
            mapping_scope += [TaskPlanMapping.confirmed_at <= fact_cutoff,
                TaskPlanMapping.superseded_at.is_(None) | (TaskPlanMapping.superseded_at > fact_cutoff)]
        plan_rows = (await db.execute(select(TaskPlanMapping, P6Task, P6Import).join(
            P6Task, P6Task.id == TaskPlanMapping.p6_task_id).join(P6Import,
            P6Import.id == TaskPlanMapping.import_id).where(*mapping_scope,
                P6Task.import_id == TaskPlanMapping.import_id))).all()
        plans_by_task, tasks_by_activity = {}, {}
        for mapping, activity, batch in plan_rows:
            key = str(mapping.work_task_id)
            plans_by_task.setdefault(key, []).append({
                "mapping_id": str(mapping.id), "version_number": mapping.version_number,
                "p6_task_id": str(activity.id), "import_id": str(batch.id),
                "task_code": activity.task_code or activity.task_id, "task_name": activity.task_name,
                "allocation_ratio": float(mapping.allocation_ratio), "source_sha256": batch.sha256,
                "file_name": batch.file_name, "confirmed_at": mapping.confirmed_at.isoformat(),
            })
            tasks_by_activity.setdefault(str(activity.id), set()).add(key)

        # 实绩：按任务 + 计量项 + 单位分组（跨单位不相加，R08）
        entry_conditions = [ActualEntry.work_task_id.in_(task_ids), ActualEntry.project_id == project_id]
        if as_of is not None:
            entry_conditions.append(ActualEntry.occurrence_date <= as_of)
        if fact_cutoff is not None:
            entry_conditions.append(ActualEntry.released_at <= fact_cutoff)
        rows = await FactLedgerService.net_quantity(db, project_id=project_id, as_of=as_of, fact_cutoff=fact_cutoff)
        by_task: Dict[str, list] = {}
        for row in rows:
            by_task.setdefault(row["work_task_id"], []).append({
                "metric_code": row["metric_code"], "unit": row["unit"],
                "source_kind": row["source_kind"],
                "net_quantity": float(row["net_quantity"]), "entry_count": row["entry_count"],
            })

        # 证据：该任务来源日报绑定的影像数 + 是否有人工确认过的 AI 观察
        evidence_rows = (
            await db.execute(
                select(ActualEntry.work_task_id, ActualEntry.source_log_id, ActualEntry.evidence_image_ids)
                .where(*entry_conditions)
            )
        ).all()
        evidence_by_task: Dict[str, dict] = {}
        log_ids = set()
        for work_task_id, source_log_id, image_ids_json in evidence_rows:
            bucket = evidence_by_task.setdefault(str(work_task_id), {"logs": set(), "images": set()})
            if source_log_id:
                bucket["logs"].add(str(source_log_id))
                log_ids.add(source_log_id)
            if image_ids_json:
                try:
                    for image_id in json.loads(image_ids_json):
                        bucket["images"].add(str(image_id))
                except (TypeError, ValueError):
                    pass
        # 历史没有影像发布快照的行不凭当前绑定反推过去；新发布均冻结影像ID。

        # 待办：该项目的未闭环预警，按对象 id（P6 作业 id / 分项）关联到任务
        warnings = (
            await db.execute(
                select(Warning, Issue.work_task_id, Issue.id).outerjoin(Issue,
                    (Issue.id == Warning.linked_issue_id) & (Issue.project_id == project_id))
                .where(
                    Warning.project_id == project_id,
                    Warning.status.notin_([WarningStatus.closed, WarningStatus.dismissed]),
                )
            )
        ).all()
        warnings_by_task: Dict[str, list] = {}
        for warning, issue_task_id, legal_issue_id in warnings:
            linked = set()
            if issue_task_id and str(issue_task_id) in configs:
                linked.add(str(issue_task_id))
            elif warning.subject_type == "p6_task":
                linked.update(tasks_by_activity.get(str(warning.subject_id), set()))
                if not linked:
                    try:
                        refs = json.loads(warning.evidence_refs or "{}")
                    except (ValueError, TypeError):
                        refs = {}
                    if isinstance(refs, dict) and refs.get("import_id"):
                        linked.update(str(mapping.work_task_id) for mapping, activity, batch in plan_rows
                            if str(batch.id) == str(refs["import_id"]) and activity.task_id == str(warning.subject_id))
            elif warning.subject_type == "work_task" and str(warning.subject_id) in configs:
                linked.add(str(warning.subject_id))
            elif warning.subject_type == "workpoint":
                linked.update(str(task.id) for task in tasks if str(task.workpoint_id) == str(warning.subject_id))
            for key in linked:
                warnings_by_task.setdefault(key, []).append({
                    "id": str(warning.id), "issue_id": str(legal_issue_id) if legal_issue_id else None,
                    "title": warning.title,
                    "severity": warning.severity.value if hasattr(warning.severity, "value") else str(warning.severity),
                    "status": warning.status.value if hasattr(warning.status, "value") else str(warning.status),
                    "evidence_sufficient": bool(warning.evidence_sufficient),
                    "association_basis": "rectification_task" if issue_task_id else warning.subject_type,
                })

        items = []
        with_actual = 0
        for task in tasks:
            key = str(task.id)
            config = configs[key]
            metrics = by_task.get(key, [])
            evidence = evidence_by_task.get(key, {"logs": set(), "images": set()})
            todo = warnings_by_task.get(key, [])
            reasons: list[str] = []
            if not metrics:
                reasons.append("该任务还没有已发布的实绩（账本为空）")
            if config.get("target_quantity") is None:
                reasons.append("任务没有目标量：无法计算完成率")
            if todo:
                with_actual += 1 if metrics else 0
            items.append({
                "work_task_id": key,
                "project_id": str(task.project_id),
                "workpoint_id": str(task.workpoint_id) if task.workpoint_id else None,
                "process_code": task.process_code,
                "process_name": config.get("process_name"),
                "metric_code": task.metric_code,
                "unit": config.get("unit"),
                "status": config.get("status"),
                "source_kind": task.source_kind.value if task.source_kind else None,
                # 计划依据
                "target_quantity": config.get("target_quantity"),
                "plans": plans_by_task.get(key, []),
                "pricing": {"unit_price": config.get("unit_price"), "currency": config.get("currency"),
                            "basis": config.get("price_basis")},
                "config_known": True,
                # 确认实绩（按计量项/单位分组，可能多行）
                "actuals": metrics,
                "actual_total": (
                    round(metrics[0]["net_quantity"], 3) if len(metrics) == 1
                    and metrics[0]["metric_code"] == task.metric_code
                    and normalize_unit(metrics[0]["unit"]) == normalize_unit(config.get("unit")) else None
                ),
                # 证据
                "evidence": {
                    "daily_log_count": len(evidence["logs"]),
                    "image_count": len(evidence["images"]),
                    "has_evidence": bool(evidence["logs"]),
                },
                # 待办（预警）
                "todos": todo,
                # 报告去向：本期报告按项目聚合，任务级通过来源反查（T13）
                "report_hint": "报告按项目/周期聚合；任务级去向见报告的来源清单（/reports/{kind}/{id}/sources）",
                # 数据缺口，明确列出而不是补零
                "data_gaps": reasons,
            })

        return {
            "project_id": project_id,
            "as_of": as_of.isoformat() if as_of else None,
            "fact_cutoff": fact_cutoff.isoformat() if fact_cutoff else None,
            "items": items,
            "summary": {
                "task_count": len(items),
                "with_actual": sum(1 for item in items if item["actuals"]),
                "without_actual": sum(1 for item in items if not item["actuals"]),
                "without_evidence": sum(1 for item in items if not item["evidence"]["has_evidence"]),
                "with_todos": sum(1 for item in items if item["todos"]),
            },
            "notes": [
                "实绩只统计已发布账本行；未确认/未发布不计入（R04）。",
                "跨单位不相加：按计量项与单位分行给出（R08）。",
                "P6关联按计划版本与确认截点列出；各版本用于比较，不叠加成施工实绩。",
                "待办显示当前处置状态；日期截点只约束实绩和计划关联，不重建旧处置状态。",
                "数据缺口以 data_gaps 明确列出，缺值不补零。",
            ],
        }
