"""Append-only measure decisions and independently reviewed implementation evidence."""
import json
from datetime import date, datetime, timezone
from decimal import Context, Decimal, localcontext

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.ids import normalize_uuid
from app.core.permission_codes import Permissions
from app.core.permissions import check_permission
from app.models.fact_ledger import TaskPlanMapping, WorkTask, WorkTaskStatus
from app.models.issue import Issue, IssueStatus
from app.models.operation_log import OperationLog
from app.models.p6 import P6Import, P6Task
from app.models.project import Project
from app.models.workpoint import Workpoint
from app.models.measure_decision import MeasureDecision, MeasureDecisionReview
from app.schemas.issue import IssueCreate, IssueUpdate
from app.schemas.measure_decision import DecisionCreate, DecisionReviewCreate
from app.services import p6_risk_service
from app.services.issue_service import IssueService, _validate_context
from app.services.ledger_statistics_service import LedgerStatisticsService
from app.services.notification_service import mutation_savepoint, project_user
from app.services.task_configuration_service import task_config_at
from app.services.standard_vocabulary_service import normalize_unit
from app.services.measures_comparison import comparison_snapshot, validate_comparison_selection, context_sha256


def _json(value):
    if hasattr(value, "model_dump"):
        value = value.model_dump()
    def encode(item):
        if isinstance(item, datetime):
            return (item.astimezone(timezone.utc) if item.tzinfo else item.replace(tzinfo=timezone.utc)).isoformat()
        if isinstance(item, date):
            return item.isoformat()
        if isinstance(item, Decimal):
            text = format(item, "f")
            return text.rstrip("0").rstrip(".") if "." in text else text
        return str(item)
    return json.loads(json.dumps(value, ensure_ascii=False, sort_keys=True, default=encode, allow_nan=False))


def _sha(value):
    return context_sha256(_json(value))


def _cutoff(value):
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValidationException("事实截点必须包含明确时区")
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _utc(value):
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


async def _project(db, project_id, actor_id, permission, *, lock=False):
    pid = normalize_uuid(project_id)
    actor = await project_user(db, pid, actor_id)
    if not check_permission(actor.role, permission):
        raise ForbiddenException(f"无权限：需要 {permission} 权限")
    query = select(Project).where(Project.id == pid).execution_options(populate_existing=True)
    project = await db.scalar(query.with_for_update() if lock else query)
    if project is None or not project.is_active:
        raise NotFoundException("项目不存在或已停用")
    return project, actor


async def context(db, *, project_id, import_id, p6_task_id, as_of, fact_cutoff, actor_id):
    project, _ = await _project(db, project_id, actor_id, Permissions.P6_VIEW)
    cutoff = _cutoff(fact_cutoff)
    risk = await p6_risk_service.assess(db, project_id=project.id, import_id=import_id,
        p6_task_id=p6_task_id, as_of=as_of, fact_cutoff=cutoff)
    plan = await db.get(P6Import, normalize_uuid(import_id))
    activity = await db.get(P6Task, normalize_uuid(p6_task_id))
    options = []
    if not activity.excluded and (plan.imported_at or plan.created_at) <= cutoff:
        mappings = (await db.execute(select(TaskPlanMapping).where(
            TaskPlanMapping.project_id == project.id, TaskPlanMapping.import_id == plan.id,
            TaskPlanMapping.p6_task_id == activity.id, TaskPlanMapping.confirmed_at <= cutoff,
            or_(TaskPlanMapping.superseded_at > cutoff,
                (TaskPlanMapping.superseded_at.is_(None) & TaskPlanMapping.is_active.is_(True)))
        ).order_by(TaskPlanMapping.work_task_id, TaskPlanMapping.version_number))).scalars().all()
        task_refs = {}
        for mapping in mappings:
            task_refs.setdefault(str(mapping.work_task_id), []).append({
                "id": str(mapping.id), "version": mapping.version_number,
                "confirmed_at": _utc(mapping.confirmed_at), "allocation_ratio": str(mapping.allocation_ratio)})
        # Legacy task mapping is usable only with its actual confirmation time;
        # any explicit mapping history takes precedence, including withdrawals.
        if activity.work_task_id and activity.mapping_status == "confirmed" and activity.mapping_confirmed_at and activity.mapping_confirmed_at <= cutoff:
            explicit = await db.scalar(select(TaskPlanMapping.id).where(
                TaskPlanMapping.p6_task_id == activity.id,
                TaskPlanMapping.project_id == project.id, TaskPlanMapping.import_id == plan.id,
                TaskPlanMapping.work_task_id == activity.work_task_id,
                TaskPlanMapping.confirmed_at <= cutoff).limit(1))
            if explicit is None:
                task_refs[str(activity.work_task_id)] = [{"id": None, "version": None,
                    "confirmed_at": _utc(activity.mapping_confirmed_at), "kind": "legacy_confirmed"}]
        for task_id, refs in sorted(task_refs.items()):
            task = await db.get(WorkTask, normalize_uuid(task_id))
            if task is None or normalize_uuid(task.project_id) != normalize_uuid(project.id):
                continue
            wp = await db.get(Workpoint, normalize_uuid(task.workpoint_id))
            if wp is None or normalize_uuid(wp.project_id) != normalize_uuid(project.id):
                continue
            config = await task_config_at(db, task, cutoff, exact_numbers=True)
            if config is None or config.get("status") != "open":
                continue
            ledger = await LedgerStatisticsService.snapshot(db, project_id=project.id,
                work_task_id=task.id, as_of=as_of, fact_cutoff=cutoff)
            source = task.source_kind.value if task.source_kind else "legacy_unknown"
            unit, metric = normalize_unit(config.get("unit")), config.get("metric_code")
            actuals = ledger["actuals"]
            remaining = None
            target = config.get("target_quantity")
            if (target is not None and len(actuals) == 1 and not ledger["approved_logs_without_ledger"]
                and actuals[0]["unit"] == unit and actuals[0]["metric_code"] == metric
                and actuals[0]["source_kind"] == source):
                remaining = max(Decimal(0), Decimal(str(target)) - actuals[0]["net_quantity"])
            options.append({"id": str(task.id), "workpoint_id": str(task.workpoint_id),
                "name": config.get("process_name") or config.get("process_code"),
                "code": config.get("process_code"), "unit": unit, "metric_code": metric,
                "source_kind": source, "remaining_quantity": str(remaining) if remaining is not None else None,
                "precision_gaps": config.get("precision_gaps", []),
                "configuration": config, "mappings": refs, "ledger": ledger})
    result = _json({"project_id": str(project.id), "import_id": str(plan.id),
        "p6_task_id": str(activity.id), "as_of": as_of.isoformat(), "fact_cutoff": _utc(cutoff),
        "risk": risk.model_dump(mode="json"), "task_options": options})
    result["context_sha256"] = _sha(result)
    return result


def _audit(db, row, actor, action, detail):
    db.add(OperationLog(entity_type="measure_decision", entity_id=row.id, operator_id=actor.id,
        action=action, remark=json.dumps(_json(detail), ensure_ascii=False, sort_keys=True)))


async def _detail(db, row):
    result = _json({column.name: getattr(row, column.name) for column in row.__table__.columns})
    result["issue"] = await IssueService.get_issue(str(row.issue_id), db)
    rows = (await db.execute(select(MeasureDecisionReview).where(MeasureDecisionReview.decision_id == row.id)
        .order_by(MeasureDecisionReview.created_at, MeasureDecisionReview.id))).scalars().all()
    result["reviews"] = [_json({column.name: getattr(review, column.name)
        for column in review.__table__.columns}) for review in rows]
    return result


async def _load(db, decision_id, actor_id):
    row = await db.get(MeasureDecision, normalize_uuid(decision_id))
    if row is None:
        raise NotFoundException("处置决定不存在")
    await _project(db, row.project_id, actor_id, Permissions.ISSUES_VIEW)
    return row


async def get_decision(db, *, decision_id, actor_id):
    return await _detail(db, await _load(db, decision_id, actor_id))


async def list_decisions(db, *, project_id, actor_id, import_id=None, p6_task_id=None):
    project, _ = await _project(db, project_id, actor_id, Permissions.ISSUES_VIEW)
    conditions = [MeasureDecision.project_id == project.id]
    for name, value in (("import_id", import_id), ("p6_task_id", p6_task_id)):
        if value is not None:
            conditions.append(getattr(MeasureDecision, name) == value)
    rows = (await db.execute(select(MeasureDecision).where(*conditions)
        .order_by(MeasureDecision.created_at.desc(), MeasureDecision.id))).scalars().all()
    return [await _detail(db, row) for row in rows]


async def by_issue(db, *, issue_id, actor_id):
    issue = await db.get(Issue, normalize_uuid(issue_id))
    if issue is None:
        raise NotFoundException("问题不存在")
    await _project(db, issue.project_id, actor_id, Permissions.ISSUES_VIEW)
    row = await db.scalar(select(MeasureDecision).where(MeasureDecision.issue_id == issue.id,
        MeasureDecision.project_id == issue.project_id))
    return await _detail(db, row) if row is not None else None


async def create_decision(db, *, data, actor_id):
    data = DecisionCreate.model_validate(data.model_dump() if isinstance(data, DecisionCreate) else data)
    request_sha = _sha(data)
    try:
        async with mutation_savepoint(db):
            project, actor = await _project(db, data.project_id, actor_id, Permissions.ISSUES_DISPATCH, lock=True)
            old = await db.scalar(select(MeasureDecision).where(MeasureDecision.project_id == project.id,
                MeasureDecision.created_by == actor.id, MeasureDecision.request_id == data.request_id))
            if old is not None:
                if old.request_sha256 != request_sha:
                    raise ConflictException("同一请求标识对应不同决定内容")
                return await _detail(db, old)
            # Configuration/mapping writers lock import then task. Read the
            # frozen context only after acquiring those same resource locks.
            await db.scalar(select(P6Import).where(P6Import.id == data.import_id,
                P6Import.project_id == project.id).with_for_update())
            task = await db.scalar(select(WorkTask).where(WorkTask.id == data.work_task_id,
                WorkTask.project_id == project.id).with_for_update().execution_options(populate_existing=True))
            if task is None:
                raise ValidationException("所选施工任务不属于当前项目")
            if task.status != WorkTaskStatus.open:
                raise ConflictException("已关闭施工任务不能登记新决定")
            frozen = await context(db, project_id=project.id, import_id=data.import_id,
                p6_task_id=data.p6_task_id, as_of=data.as_of, fact_cutoff=data.fact_cutoff, actor_id=actor.id)
            if frozen["context_sha256"] != data.expected_context_sha256:
                raise ConflictException("研判上下文已变化，请重新加载并确认")
            selected = next((t for t in frozen["task_options"] if t["id"] == str(data.work_task_id)), None)
            if selected is None:
                raise ValidationException("必须明确选择本截点有效确认映射的施工任务")
            if data.quantity_basis == "frozen_task":
                if (selected["remaining_quantity"] is None or normalize_unit(data.comparison.unit) != selected["unit"]
                    or data.comparison.remaining_quantity != Decimal(selected["remaining_quantity"])):
                    raise ValidationException("剩余量必须精确对应所选任务同单位同来源的截点目标与批准净量")
            if data.supersedes_decision_id:
                prior = await db.get(MeasureDecision, data.supersedes_decision_id)
                if prior is None or normalize_uuid(prior.project_id) != normalize_uuid(project.id) or normalize_uuid(prior.work_task_id) != normalize_uuid(task.id):
                    raise ValidationException("调整决定必须属于本项目同一施工任务")
            try:
                comparison = comparison_snapshot(data.comparison,
                    quantity_basis=data.quantity_basis, quantity_note=data.quantity_note)
                validate_comparison_selection(comparison, data.selected_option_id)
            except ValueError as exc:
                raise ValidationException(str(exc)) from exc
            issue_data = data.issue.model_dump(mode="json")
            issue = await IssueService.create_issue(IssueCreate(**issue_data, project_id=str(project.id),
                workpoint_id=str(task.workpoint_id), work_task_id=str(task.id)), str(actor.id), db, deduplicate=False)
            row = MeasureDecision(project_id=project.id, workpoint_id=task.workpoint_id, work_task_id=task.id,
                import_id=data.import_id, p6_task_id=data.p6_task_id, issue_id=issue["id"],
                as_of=data.as_of, fact_cutoff=_cutoff(data.fact_cutoff), context_snapshot=frozen,
                context_sha256=frozen["context_sha256"], comparison_snapshot=_json(comparison),
                selected_option_id=data.selected_option_id, selection_reason=data.selection_reason,
                quantity_basis=data.quantity_basis, quantity_note=data.quantity_note,
                review_goal=data.review_goal, created_by=actor.id, request_id=data.request_id,
                request_sha256=request_sha, supersedes_decision_id=data.supersedes_decision_id)
            db.add(row)
            await db.flush()
            _audit(db, row, actor, "create", {"issue_id": issue["id"], "context_sha256": row.context_sha256,
                "comparison_sha256": _sha(comparison), "request_sha256": request_sha})
            await db.flush()
            return await _detail(db, row)
    except IntegrityError as exc:
        raise ConflictException("决定请求与其他操作冲突，请按原请求重试") from exc


def _difference(actual, expected):
    left, right = Decimal(str(actual)), Decimal(str(expected))
    precision = max(left.adjusted(), right.adjusted(), 0) - min(left.as_tuple().exponent, right.as_tuple().exponent, 0) + 4
    with localcontext(Context(prec=max(40, precision))):
        return left - right


def _review_snapshot(decision, issue, data, ledger):
    original = decision.comparison_snapshot
    option = next(item for item in original["results"] if item["option_id"] == decision.selected_option_id)
    selected = next(item for item in decision.context_snapshot["task_options"] if item["id"] == str(decision.work_task_id))
    actuals, gaps = ledger["actuals"], ["本区间仅为基线之后的观察；真实实施起止时点尚未独立证明，不能认定因果效果"]
    quantity_matches = (len(actuals) == 1 and actuals[0]["unit"] == normalize_unit(original["input"]["unit"])
        and actuals[0]["unit"] == selected["unit"]
        and actuals[0]["metric_code"] == selected["metric_code"]
        and actuals[0]["source_kind"] == selected["source_kind"]
        and actuals[0]["source_kind"] != "legacy_unknown"
        and actuals[0]["net_quantity"] == Decimal(original["input"]["remainingQuantity"])
        and not ledger["approved_logs_without_ledger"])
    if not quantity_matches:
        gaps.append("观察区间批准净量与原假设量、单位、计量项或来源不一致或缺失")
    prod = total = cost = None
    if quantity_matches:
        if data.production_shifts is not None:
            prod = _difference(data.production_shifts, option["production_shifts"])
            if data.preparation_shifts is not None:
                reported_total = _difference(data.production_shifts, data.preparation_shifts.copy_negate())
                total = _difference(reported_total, option["total_shifts"])
        if (data.cost_scope == "incremental_same_basis" and data.cost_amount is not None
            and option["incremental_cost"] is not None and data.currency == option["currency"]):
            cost = _difference(data.cost_amount, option["incremental_cost"])
    if prod is None or total is None:
        gaps.append("生产或准备作业日未取得完整同量对照")
    if cost is None:
        gaps.append("实际费用或原增量费用缺失、币种不一致或工程量不可比")
    if data.cost_scope != "incremental_same_basis":
        gaps.append("费用口径未确认为同口径增量费用，岗位总费用或未确认费用不计算增量差额")
    if data.assessment == "observed_improvement" and not any(value is not None and value < 0 for value in (prod, total, cost)):
        raise ValidationException("缺少可定位的同口径改善依据，请选择证据不足或未改善")
    if data.assessment == "not_improved" and all(value is None for value in (prod, total, cost)):
        raise ValidationException("缺少同口径对照依据，请明确选择证据不足")
    return _json({"version": "measure_review_v1", "decision": {"id": str(decision.id),
        "context_sha256": decision.context_sha256, "selected_option_id": decision.selected_option_id},
        "issue_before": {"version": issue.version, "round": issue.round},
        "observation": {"start_date": data.start_date, "end_date": data.end_date,
            "fact_cutoff": _utc(_cutoff(data.fact_cutoff)), "ledger": ledger},
        "reported": {**data.model_dump(include={"production_shifts", "preparation_shifts", "cost_amount",
            "currency", "cost_scope", "resource_note", "measurement_basis"}), "authority": "operator_reported"},
        "comparison": {"comparable": quantity_matches, "quantity_matches": quantity_matches,
            "production_shifts_delta": prod, "total_shifts_delta": total, "cost_delta": cost,
            "gaps": gaps, "notice": "差额仅为原假设与岗位观察之差；不证明因果收益，销项不等于改善证明"}})


async def create_review(db, *, decision_id, data, actor_id):
    data = DecisionReviewCreate.model_validate(data.model_dump() if isinstance(data, DecisionReviewCreate) else data)
    row = await _load(db, decision_id, actor_id)
    request_sha = _sha(data)
    try:
        async with mutation_savepoint(db):
            # Take the same first lock as ordinary issue transitions. Waiting
            # reviewers must re-read the CAS version after the winning commit.
            issue = await db.scalar(select(Issue).where(Issue.id == row.issue_id)
                .with_for_update().execution_options(populate_existing=True))
            _, actor = await _project(db, row.project_id, actor_id,
                Permissions.ISSUES_CLOSE if data.action == "approve_review" else Permissions.ISSUES_REVIEW)
            previous = await db.scalar(select(MeasureDecisionReview).where(
                MeasureDecisionReview.decision_id == row.id, MeasureDecisionReview.created_by == actor.id,
                MeasureDecisionReview.request_id == data.request_id))
            if previous is not None:
                if previous.request_sha256 != request_sha or normalize_uuid(previous.decision_id) != normalize_uuid(row.id):
                    raise ConflictException("同一复查请求标识对应不同内容")
                return await _detail(db, row)
            if data.expected_context_sha256 != row.context_sha256:
                raise ConflictException("复查决定摘要不匹配，请刷新")
            if (data.start_date <= row.as_of or _cutoff(data.fact_cutoff) < row.fact_cutoff
                or data.end_date > _cutoff(data.fact_cutoff).date()):
                raise ValidationException("须选择基线之后的观察区间，且观察日期与事实截点一致")
            if (issue is None or issue.status != IssueStatus.resolved or issue.version != data.expected_issue_version
                or issue.round != data.expected_issue_round):
                raise ConflictException("事项版本、轮次或待复查状态已变化，请刷新")
            if any(normalize_uuid(ident) == normalize_uuid(actor.id) for ident in (issue.owner_id, issue.review_submitted_by) if ident):
                raise ForbiddenException("责任人或提交人不得独立复查自己的处置")
            for name in ("project_id", "work_task_id", "workpoint_id"):
                if normalize_uuid(getattr(issue, name)) != normalize_uuid(getattr(row, name)):
                    raise ConflictException("关联事项上下文与原决定不一致")
            await _validate_context(db, row.project_id, {"workpoint_id": row.workpoint_id,
                "work_task_id": row.work_task_id, "review_image_id": data.review_image_id})
            ledger = await LedgerStatisticsService.snapshot(db, project_id=row.project_id, work_task_id=row.work_task_id,
                start_date=data.start_date, as_of=data.end_date, fact_cutoff=_cutoff(data.fact_cutoff))
            snapshot = _review_snapshot(row, issue, data, ledger)
            review = MeasureDecisionReview(decision_id=row.id, project_id=row.project_id, issue_id=issue.id,
                issue_version=issue.version, issue_round=issue.round, context_sha256=row.context_sha256,
                action=data.action, assessment=data.assessment, note=data.note, review_image_id=data.review_image_id,
                start_date=data.start_date, end_date=data.end_date, fact_cutoff=_cutoff(data.fact_cutoff),
                production_shifts=data.production_shifts, preparation_shifts=data.preparation_shifts,
                cost_amount=data.cost_amount, currency=data.currency, resource_note=data.resource_note,
                measurement_basis=data.measurement_basis,
                snapshot=snapshot, created_by=actor.id, request_id=data.request_id, request_sha256=request_sha)
            db.add(review)
            await db.flush()
            action = "close" if data.action == "approve_review" else "return"
            update = IssueUpdate(expected_version=issue.version,
                **({"review_note": data.note, "review_image_id": str(data.review_image_id) if data.review_image_id else None} if action == "close" else {"reason": data.note}))
            await IssueService._change(str(issue.id), update, db, user_id=str(actor.id), action=action,
                _decision_review_id=review.id)
            _audit(db, row, actor, data.action, {"review_id": str(review.id), "snapshot_sha256": _sha(snapshot),
                "issue_version": review.issue_version, "issue_round": review.issue_round})
            await db.flush()
            return await _detail(db, row)
    except IntegrityError as exc:
        raise ConflictException("本轮事项复查与其他操作冲突，请刷新或按原请求重试") from exc
