"""WarningService —— 预警扫描、生命周期与事务性通知（T10）

## 扫描

输入是 P6 偏差清单（`p6_service.compute_variance` 的 items），输出是写入/更新的预警行。
幂等靠 `dedup_key = 规则版本 + 对象 + 口径`：同一口径重复扫描不会产生第二条预警。

## 生命周期

`open → acknowledged → in_progress → pending_review → closed`，允许
- `dismiss`（证据不足/误报，必须写原因）；
- 从 `pending_review` 退回 `in_progress`、从 `closed` 重开 —— 两者都 `round + 1`，历史轮次保留。

硬规则：**同一责任人不得独立复查自己的处置**（提交复查的人不能是关闭的人）。
这与 R05「复核人不能是编制人」同源：自查自纠等于没查。

## 通知

`enqueue_notification` 与业务变更**同一个事务**写 outbox；提交后由 `deliver_pending` 投递。
唯一键 `(event_key, channel, recipient_ref)` 保证同一事件同一渠道同一收件人只投一次 ——
重试不会二次打扰，这也是"同事件多次重试只产生一次有效通知"的实现方式。
"""
import hashlib
import inspect
import json
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence

from sqlalchemy import and_, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.time_utils import utcnow_naive
from app.models.warning import (
    OutboxDelivery, OutboxStatus, Warning, WarningEvent, WarningSeverity, WarningStatus,
)
from app.services.warning_rules import EVIDENCE_MISSING, EVIDENCE_OK, get_rule

logger = logging.getLogger(__name__)

# 允许的流转。刻意不提供"任意状态直接跳到 closed"的路径
_ALLOWED_TRANSITIONS: Dict[WarningStatus, Sequence[WarningStatus]] = {
    WarningStatus.open: (WarningStatus.acknowledged, WarningStatus.dismissed),
    WarningStatus.acknowledged: (WarningStatus.in_progress, WarningStatus.dismissed),
    WarningStatus.in_progress: (WarningStatus.pending_review, WarningStatus.dismissed),
    WarningStatus.pending_review: (WarningStatus.closed, WarningStatus.in_progress),
    WarningStatus.closed: (WarningStatus.in_progress,),
    WarningStatus.dismissed: (WarningStatus.in_progress,),
}

_ACTION_TO_STATUS = {
    "acknowledge": WarningStatus.acknowledged,
    "start": WarningStatus.in_progress,
    "submit_review": WarningStatus.pending_review,
    "close": WarningStatus.closed,
    "reopen": WarningStatus.in_progress,
    "return_review": WarningStatus.in_progress,
    "dismiss": WarningStatus.dismissed,
}

# 最多重试次数（超过标记 failed，等待人工介入而不是无限打扰）
MAX_DELIVERY_ATTEMPTS = 3


def _naive_utc(value):
    if value is not None and value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


class WarningService:
    # ------------------------------------------------------------------ #
    # 扫描
    # ------------------------------------------------------------------ #

    @staticmethod
    def build_dedup_key(
        rule_code: str, rule_version: str, subject_id: str, as_of, *,
        project_id: str, plan_version=None, fact_cutoff=None, cutoff_mode="strict",
    ) -> str:
        stamp = as_of.date().isoformat() if hasattr(as_of, "date") else str(as_of)
        scope = json.dumps(
            [str(project_id), rule_code, rule_version, subject_id, stamp,
             str(plan_version) if plan_version is not None else None,
             fact_cutoff.isoformat() if hasattr(fact_cutoff, "isoformat") else fact_cutoff,
             cutoff_mode], ensure_ascii=False, separators=(",", ":"),
        )
        # 固定长度，避免项目/作业/口径拼接超过数据库列宽；旧预警保留原键及历史。
        return "warning:v2:" + hashlib.sha256(scope.encode("utf-8")).hexdigest()

    @staticmethod
    async def scan_from_variance(
        db: AsyncSession,
        *,
        project_id: str,
        variance: dict,
        plan_version: Optional[str] = None,
        as_of: Optional[datetime] = None,
        fact_cutoff: Optional[datetime] = None,
        cutoff_mode: str = "strict",
        owner_map: Optional[Dict[str, dict]] = None,
        live_scan: bool = False,
    ) -> dict:
        """把偏差清单转成预警。返回 {created, updated, skipped, warnings:[...]}。

        幂等：同一 (规则, 对象, 口径) 已存在时只更新可变量（严重度/详述/责任人），
        不新增行、不重置生命周期状态（否则已关闭的预警会被重新打开）。
        """
        owner_map = owner_map or {}
        stamp = _naive_utc(as_of) or datetime.combine(
            datetime.fromisoformat(variance.get("as_of", datetime.now().date().isoformat())).date(),
            datetime.min.time(),
        )
        fact_cutoff = _naive_utc(fact_cutoff)
        from app.services.project_configuration import reference as configuration_reference
        project_rule = await configuration_reference(db, project_id, 'progress', fact_cutoff)
        project_threshold = (project_rule['payload'] or {}).get('percent_gap_pp')
        created = 0
        updated = 0
        touched: List[str] = []

        for item in variance.get("items", []):
            source_task_id = str(item.get("task_id") or "")
            # 正常新预警按批次内 UUID 定位；源系统编号只能作为带版本的旧引用。
            internal_task_id = str(item.get("p6_task_id") or "")
            subject_id = internal_task_id or source_task_id
            if not subject_id:
                continue
            subject_label = item.get("task_name") or item.get("task_code") or subject_id
            candidates = WarningService._rules_for_item(item, as_of=stamp.date(), percent_gap_pp=project_threshold)
            for rule_code, severity, title, detail, sufficient in candidates:
                context = item.get("risk_context") or {}
                successors = context.get("successors") or []
                if successors:
                    names = [str(s.get("task_code") or "") + " " + str(s.get("task_name") or "后继作业")
                             for s in successors[:3]]
                    detail += "\n需核对后继交接：" + "、".join(names) + "。关联源自所选P6关系，尚未证明节点延误天数。"
                rule = get_rule(rule_code)
                if rule is None:
                    continue
                if rule_code == 'P6_PROGRESS_BEHIND' and project_rule['id']:
                    from dataclasses import replace
                    rule = replace(rule, version='cfg-' + hashlib.sha256(project_rule['id'].encode()).hexdigest()[:20], params={'percent_gap_pp': project_threshold})
                dedup = WarningService.build_dedup_key(
                    rule.code, rule.version, subject_id, stamp, project_id=project_id,
                    plan_version=plan_version, fact_cutoff=None if live_scan else fact_cutoff,
                    cutoff_mode=cutoff_mode,
                )
                refs = {
                    "project_rule_reference": project_rule if rule_code == 'P6_PROGRESS_BEHIND' else None,
                    "p6_task_id": internal_task_id or None,
                    "source_task_id": source_task_id or None,
                    "import_id": plan_version or (variance.get("import") or {}).get("id"),
                    "source_sha": (variance.get("import") or {}).get("sha256"),
                    "subject_reference": "internal_uuid" if internal_task_id else "legacy_external_id",
                    "task_code": item.get("task_code"), "workpoint_id": item.get("workpoint_id"),
                    "planned_finish": item.get("baseline_finish") or item.get("target_finish") or item.get("planned_finish"),
                    "planned_finish_source": "baseline" if item.get("baseline_finish") else "target" if item.get("target_finish") else "planned",
                    "entry_ids": item.get("entry_ids", []),
                    "risk_context": item.get("risk_context"), "scan_mode": "live" if live_scan else "fixed_cutoff",
                }
                serialized_refs = json.dumps(refs, ensure_ascii=False, sort_keys=True, default=str)
                existing = (
                    await db.execute(select(Warning).where(
                        Warning.project_id == project_id, Warning.dedup_key == dedup,
                    ).with_for_update().execution_options(populate_existing=True))
                ).scalars().first()
                if existing is not None:
                    # 只刷新可变量；状态与轮次保持不变（不重新打开已闭环的预警）
                    values = {"severity": WarningSeverity(severity), "detail": detail,
                        "evidence_sufficient": sufficient == EVIDENCE_OK, "subject_label": subject_label,
                        "evidence_refs": serialized_refs}
                    if live_scan:
                        values["fact_cutoff"] = fact_cutoff
                    changed = {key: value for key, value in values.items() if getattr(existing, key) != value}
                    if changed:
                        version = int(existing.version)
                        before = {key: getattr(existing, key) for key in changed}
                        cas = await db.execute(update(Warning).where(Warning.id == existing.id,
                            Warning.version == version).values(**changed, version=version + 1,
                            updated_at=utcnow_naive()).execution_options(synchronize_session=False))
                        if cas.rowcount != 1:
                            raise ConflictException("预警扫描上下文已变化，请刷新后重试")
                        await db.refresh(existing)
                        db.add(WarningEvent(warning_id=existing.id, round=existing.round, action="refresh",
                            from_status=existing.status.value, to_status=existing.status.value,
                            note=json.dumps({"version": existing.version, "before": before,
                                "after": changed}, ensure_ascii=False, default=str)))
                    updated += 1
                    touched.append(str(existing.id))
                    continue

                owner = owner_map.get(subject_id) or owner_map.get(source_task_id) or {}
                if owner.get("id"):
                    from app.services.notification_service import project_user
                    member = await project_user(db, project_id, owner["id"])
                    owner = {"id": member.id, "name": member.full_name}
                warning = Warning(
                    project_id=project_id,
                    rule_code=rule.code,
                    rule_version=rule.version,
                    rule_params=json.dumps(rule.params, ensure_ascii=False, sort_keys=True),
                    plan_version=plan_version,
                    as_of=stamp,
                    fact_cutoff=fact_cutoff,
                    subject_type="p6_task",
                    subject_id=subject_id,
                    subject_label=subject_label,
                    severity=WarningSeverity(severity),
                    title=title,
                    detail=detail,
                    evidence_refs=serialized_refs,
                    evidence_sufficient=sufficient == EVIDENCE_OK,
                    dedup_key=dedup,
                    owner_id=owner.get("id"),
                    owner_name=owner.get("name"),
                    status=WarningStatus.open,
                    round=1,
                )
                try:
                    async with db.begin_nested():
                        db.add(warning)
                        await db.flush()
                except IntegrityError:
                    # 并发扫描同一口径：唯一键兜底，跳过
                    continue
                db.add(WarningEvent(
                    warning_id=warning.id, round=1, action="create",
                    from_status=None, to_status=WarningStatus.open.value,
                    note=title,
                ))
                created += 1
                touched.append(str(warning.id))
                await WarningService.enqueue_notification(db, warning=warning,
                    event_key=f"{warning.id}:create:{warning.round}", deliver_in_app=True,
                    payload={"warning_id": str(warning.id), "title": warning.title, "action": "create",
                        "status": warning.status.value, "round": warning.round, "version": warning.version,
                        "route": f"/warnings?warning_id={warning.id}"})

        await db.flush()
        return {"created": created, "updated": updated, "warning_ids": sorted(set(touched))}

    @staticmethod
    def _rules_for_item(item: dict, *, as_of: date, percent_gap_pp=None) -> List[tuple]:
        """对一条偏差项判定命中哪些规则。返回 (code, severity, title, detail, evidence)。"""
        hits: List[tuple] = []
        if item.get("risk_scan_blocked"):
            return hits
        planned_percent = item.get("planned_percent")
        actual_percent = item.get("actual_percent")
        percent_gap = item.get("percent_gap")
        planned_finish = item.get("baseline_finish") or item.get("target_finish") or item.get("planned_finish")
        float_hours = item.get("total_float_hours")
        unit_mismatch = "单位不一致" in (item.get("note") or "")

        def parsed_date(value):
            try:
                return datetime.fromisoformat(str(value)).date() if value else None
            except ValueError:
                return None

        planned_start = parsed_date(item.get("baseline_start") or item.get("target_start"))
        started = planned_start <= as_of if planned_start else (
            isinstance(planned_percent, (int, float)) and planned_percent > 0
        )
        # 未知开始日期且计划完成度为零时，不能把未来作业当成漏报。
        if item.get("workpoint_id") and started and actual_percent is None:
            hits.append((
                "FACT_NOT_REPORTED", "warning",
                "应报未报：该作业没有已批准的现场实绩",
                "作业已对齐分项且计划已开始，但截止口径内没有已批准日报，"
                "属资料/采集问题而非已确认的工程落后。",
                EVIDENCE_MISSING,
            ))

        # 实际落后：逾期未完成
        finish_date = parsed_date(planned_finish)
        if actual_percent is not None and not unit_mismatch:
            if finish_date is not None and as_of > finish_date and actual_percent < 100:
                hits.append((
                    "P6_TASK_OVERDUE", "critical",
                    "作业已过计划完成日仍未完成",
                    f"计划完成日 {planned_finish}；批准实绩完成度 {actual_percent}%。"
                    "已过完成日且目标量未完成；日期线性参考不作为正式过程偏差。",
                    EVIDENCE_OK,
                ))
            rule = get_rule("P6_PROGRESS_BEHIND")
            threshold = rule.params["percent_gap_pp"] if percent_gap_pp is None else percent_gap_pp
            gap = -percent_gap if isinstance(percent_gap, (int, float)) else None
            if gap is not None and gap > threshold:
                hits.append((
                    "P6_PROGRESS_BEHIND", "warning",
                    "进度偏差超出阈值",
                    f"实际落后计划 {gap} 个百分点（阈值 {threshold:g}）。",
                    EVIDENCE_OK,
                ))

        # 浮时不足：只有 P6 确实给了浮时才判定，缺失不猜
        if isinstance(float_hours, (int, float)) and float_hours <= 8:
            hits.append((
                "P6_FLOAT_EXHAUSTED", "critical",
                "总浮时不足",
                f"P6 报出总浮时 {float_hours} 小时（阈值 ≤ 8），关键节点随时可能被拖。",
                EVIDENCE_OK,
            ))

        # 单位不一致：只提示，不折算
        if unit_mismatch:
            hits.append((
                "FACT_UNIT_INCOMPARABLE", "info",
                "单位不一致，无法比较数量",
                "计划单位与实绩单位不一致：不折算、不相加，请先统一计量单位。",
                EVIDENCE_MISSING,
            ))
        return hits

    # ------------------------------------------------------------------ #
    # 生命周期
    # ------------------------------------------------------------------ #

    @staticmethod
    async def get_warning(db: AsyncSession, warning_id: str) -> Warning:
        warning = (
            await db.execute(
                select(Warning)
                .options(selectinload(Warning.events))
                .where(Warning.id == warning_id)
            )
        ).scalars().first()
        if warning is None:
            raise NotFoundException("预警不存在")
        return warning

    @staticmethod
    async def transition(db: AsyncSession, *, warning_id: str, action: str, actor_id: str,
                         actor_name=None, note=None, owner_id=None, owner_name=None,
                         due_date=None, expected_version=None) -> Warning:
        from app.services.notification_service import project_user, mutation_savepoint
        from app.services.issue_service import _uuid
        async with mutation_savepoint(db):
            warning = await db.scalar(select(Warning).where(Warning.id == _uuid(warning_id, "预警"))
                .with_for_update().execution_options(populate_existing=True))
            if warning is None:
                raise NotFoundException("预警不存在")
            if warning.linked_issue_id:
                raise ConflictException("预警已登记为问题，请在问题台账办理", data={"issue_id": str(warning.linked_issue_id)})
            actor = await project_user(db, warning.project_id, actor_id)
            version = int(warning.version)
            if expected_version is not None and expected_version != version:
                raise ConflictException("预警版本已变化，请刷新后重试")
            target = _ACTION_TO_STATUS.get(action)
            current = WarningStatus(warning.status)
            if target is None:
                raise ValidationException(f"不支持的预警动作：{action}")
            if target not in _ALLOWED_TRANSITIONS.get(current, ()):
                raise ConflictException(f"当前状态 {current.value} 不允许执行 {action}（目标 {target.value}）")
            is_return = target == WarningStatus.in_progress and current in {
                WarningStatus.pending_review, WarningStatus.closed, WarningStatus.dismissed,
            }
            if action == "reopen" and current not in {WarningStatus.closed, WarningStatus.dismissed}:
                raise ConflictException("当前状态不允许重开")
            if action == "return_review" and current != WarningStatus.pending_review:
                raise ConflictException("当前状态不允许退回复查")
            text = (note or "").strip()
            if action == "close" and not text:
                raise ValidationException("关闭预警必须填写复查结论")
            if (is_return or action in {"dismiss", "close", "submit_review"}) and not text:
                raise ValidationException("提交复查、关闭、退回、重开或误报必须写明原因/结论")
            if action in {"close", "return_review"} or (action == "start" and current == WarningStatus.pending_review):
                submitter = await db.scalar(select(WarningEvent.actor_id).where(
                    WarningEvent.warning_id == warning.id, WarningEvent.action == "submit_review",
                    WarningEvent.round == warning.round,
                ).order_by(WarningEvent.created_at.desc(), WarningEvent.id.desc()).limit(1))
                if submitter is None and action == "close":
                    raise ValidationException("本轮缺少提交复查人，不能使用旧轮次记录补签")
                if str(submitter) == str(actor_id) or (warning.owner_id and str(warning.owner_id) == str(actor_id)):
                    raise ForbiddenException("同一责任人不得独立复查、关闭或退回自己的处置，请由他人复查")
            values = {"status": target, "version": version + 1, "updated_at": utcnow_naive()}
            if owner_id is not None:
                owner = await project_user(db, warning.project_id, owner_id)
                values.update(owner_id=owner.id, owner_name=owner.full_name)
            if due_date is not None:
                values["due_date"] = _naive_utc(due_date)
            if action == "acknowledge":
                values.update(acknowledged_by=actor.id, acknowledged_at=utcnow_naive())
            if action == "close":
                values.update(closed_by=actor.id, closed_at=utcnow_naive(), close_note=text)
            if is_return:
                values.update(round=int(warning.round) + 1, closed_by=None, closed_at=None, close_note=None)
            cas = await db.execute(update(Warning).where(Warning.id == warning.id, Warning.version == version,
                Warning.status == current).values(**values).execution_options(synchronize_session=False))
            if cas.rowcount != 1:
                raise ConflictException("预警已被其他人处理，请刷新后重试")
            await db.refresh(warning)
            db.add(WarningEvent(warning_id=warning.id, round=warning.round, action=action,
                from_status=current.value, to_status=target.value, actor_id=actor.id,
                actor_name=actor.full_name, note=text or None))
            await WarningService.enqueue_notification(db, warning=warning,
                event_key=f"{warning.id}:{action}:{warning.round}", deliver_in_app=True, payload={
                    "warning_id": str(warning.id), "title": warning.title, "action": action,
                    "status": target.value, "round": warning.round, "version": warning.version, "note": text,
                    "route": f"/warnings?focus={warning.id}",
                })
            await db.flush()
            return warning

    @staticmethod
    def _default_recipient(warning: Warning) -> Optional[str]:
        return str(warning.owner_id) if warning.owner_id else None

    @staticmethod
    async def enqueue_notification(
        db: AsyncSession,
        *,
        warning: Warning,
        event_key: str,
        channel: str = "in_app",
        recipient_ref: Optional[str] = None,
        payload: Optional[dict] = None,
        deliver_in_app: bool = False,
    ) -> Optional[OutboxDelivery]:
        """写入待投递（同事务）。已存在同一目标则直接返回既有行（不重复排队）。"""
        from app.services.notification_service import enqueue
        return await enqueue(db, project_id=warning.project_id, warning_id=warning.id,
            event_key=event_key, channel=channel,
            deliver_in_app=deliver_in_app,
            recipient_ref=recipient_ref or WarningService._default_recipient(warning), payload=payload or {})

    @staticmethod
    async def deliver_pending(
        db: AsyncSession,
        *,
        now: Optional[datetime] = None,
        limit: int = 50,
        sender=None,
    ) -> dict:
        """投递待发通知。

        `sender(delivery) -> receipt`：返回回执即成功，抛异常即失败。
        默认 sender 仅投递站内通知：行及 payload 进入本人可读收件箱，read_at 独立记录。
        """
        now = _naive_utc(now) or utcnow_naive()
        pending = (
            await db.execute(
                select(OutboxDelivery)
                .where(
                    OutboxDelivery.status == OutboxStatus.pending,
                    (OutboxDelivery.next_attempt_at.is_(None)) | (OutboxDelivery.next_attempt_at <= now),
                )
                .order_by(OutboxDelivery.created_at)
                .limit(limit).with_for_update(skip_locked=True)
            )
        ).scalars().all()

        delivered = 0
        failed = 0
        for delivery in pending:
            delivery.attempt = int(delivery.attempt or 0) + 1
            try:
                if sender is None:
                    if delivery.channel == "webhook":
                        from app.services.project_warning_delivery_service import deliver_configured_webhook
                        receipt = await deliver_configured_webhook(db, delivery)
                    elif delivery.channel != "in_app":
                        raise RuntimeError("外部渠道未配置投递器")
                    else:
                        from app.services.notification_service import project_user
                        await project_user(db, delivery.project_id, delivery.recipient_ref)
                        # 该行的 payload 通过本人收件箱读取；成功投递仍未读。
                        receipt = f"in_app:{delivery.id}"
                else:
                    receipt = sender(delivery)
                    if inspect.isawaitable(receipt):
                        receipt = await receipt
                if not isinstance(receipt, str) or not receipt.strip() or len(receipt) > 255:
                    raise RuntimeError("投递器未返回有效回执")
                delivery.status = OutboxStatus.delivered
                delivery.receipt = receipt
                delivery.delivered_at = now
                delivery.last_error = None
                delivery.next_attempt_at = None
                delivered += 1
            except Exception as exc:  # noqa: BLE001 —— 外部渠道异常不能影响其它投递
                delivery.last_error = str(exc)[:500]
                if delivery.attempt >= MAX_DELIVERY_ATTEMPTS:
                    delivery.status = OutboxStatus.failed
                    delivery.next_attempt_at = None
                else:
                    # 退避重试：1、2、4 分钟后
                    delay = timedelta(minutes=2 ** (delivery.attempt - 1))
                    delivery.next_attempt_at = now + delay
                failed += 1
        await db.flush()
        return {"delivered": delivered, "failed": failed, "visited": len(pending)}

    # ------------------------------------------------------------------ #
    # 查询
    # ------------------------------------------------------------------ #

    @staticmethod
    async def list_warnings(
        db: AsyncSession,
        *,
        project_id: str,
        status: Optional[str] = None,
        severity: Optional[str] = None,
        evidence_sufficient: Optional[bool] = None,
        owner_id: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict:
        conditions = [Warning.project_id == project_id]
        if status:
            conditions.append(Warning.status == WarningStatus(status))
        if severity:
            conditions.append(Warning.severity == WarningSeverity(severity))
        if evidence_sufficient is not None:
            conditions.append(Warning.evidence_sufficient.is_(bool(evidence_sufficient)))
        if owner_id:
            conditions.append(Warning.owner_id == owner_id)

        total = await db.scalar(select(func.count()).select_from(Warning).where(*conditions))
        rows = (
            await db.execute(
                select(Warning)
                .options(selectinload(Warning.events))
                .where(*conditions)
                # 证据不足单列：列表先按"是否证据充分"分组（证据不足靠前，需要补报），
                # 再按严重度、创建时间排序
                .order_by(
                    Warning.evidence_sufficient.asc(),
                    Warning.severity.desc(),
                    Warning.created_at.desc(),
                )
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).scalars().all()
        return {
            "items": [WarningService.to_dict(w) for w in rows],
            "total": total or 0,
            "page": page,
            "page_size": page_size,
            "counts": await WarningService.status_counts(db, project_id),
        }

    @staticmethod
    async def status_counts(db: AsyncSession, project_id: str) -> dict:
        rows = (
            await db.execute(
                select(Warning.status, func.count())
                .where(Warning.project_id == project_id)
                .group_by(Warning.status)
            )
        ).all()
        counts = {status.value: 0 for status in WarningStatus}
        for value, count in rows:
            key = value.value if hasattr(value, "value") else str(value)
            counts[key] = count
        insufficient = await db.scalar(
            select(func.count()).select_from(Warning).where(
                Warning.project_id == project_id,
                Warning.evidence_sufficient.is_(False),
                Warning.status.notin_([WarningStatus.closed, WarningStatus.dismissed]),
            )
        )
        counts["evidence_insufficient_open"] = insufficient or 0
        return counts

    @staticmethod
    def to_dict(w: Warning) -> dict:
        # 事件必须已预加载（列表查询用 selectinload）：在 async 会话里懒加载会
        # MissingGreenlet。这里显式判断，避免"本地能跑、线上 500"。
        loaded_events = w.__dict__.get("events")
        events = loaded_events if loaded_events is not None else []
        return {
            "id": str(w.id),
            "project_id": str(w.project_id) if w.project_id else None,
            "rule_code": w.rule_code,
            "rule_version": w.rule_version,
            "rule_params": json.loads(w.rule_params) if w.rule_params else None,
            "plan_version": w.plan_version,
            "as_of": w.as_of.isoformat() if w.as_of else None,
            "fact_cutoff": w.fact_cutoff.isoformat() if w.fact_cutoff else None,
            "subject_type": w.subject_type,
            "subject_id": w.subject_id,
            "subject_label": w.subject_label,
            "severity": w.severity.value if w.severity else None,
            "title": w.title,
            "detail": w.detail,
            "evidence_refs": json.loads(w.evidence_refs) if w.evidence_refs else None,
            "evidence_sufficient": bool(w.evidence_sufficient),
            # 证据不足必须能被前端一眼区分，不能只靠颜色
            "evidence_label": "证据充分" if w.evidence_sufficient else "证据不足/未报",
            "owner_id": str(w.owner_id) if w.owner_id else None,
            "owner_name": w.owner_name,
            "due_date": w.due_date.isoformat() if w.due_date else None,
            "linked_issue_id": str(w.linked_issue_id) if w.linked_issue_id else None,
            "status": w.status.value if w.status else None,
            "round": w.round,
            "version": w.version,
            "handling_source": "issue" if w.linked_issue_id else "warning",
            "acknowledged_at": w.acknowledged_at.isoformat() if w.acknowledged_at else None,
            "closed_at": w.closed_at.isoformat() if w.closed_at else None,
            "close_note": w.close_note,
            "created_at": w.created_at.isoformat() if w.created_at else None,
            "updated_at": w.updated_at.isoformat() if w.updated_at else None,
            "events": [
                {
                    "round": e.round,
                    "action": e.action,
                    "from_status": e.from_status,
                    "to_status": e.to_status,
                    "actor_id": str(e.actor_id) if e.actor_id else None,
                    "actor_name": e.actor_name,
                    "note": e.note,
                    "created_at": e.created_at.isoformat() if e.created_at else None,
                }
                for e in sorted(events, key=lambda e: (e.created_at or utcnow_naive()))
            ],
        }
