"""Low-burden acceptance with atomic batches, receipts and original diary review."""
import hashlib
import json

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.ids import normalize_uuid
from app.core.permission_codes import Permissions
from app.core.permissions import assert_project_access, check_permission
from app.core.time_utils import project_date, utcnow_naive
from app.models.capture_record import CaptureRecord, CaptureItem, CaptureRevision, CaptureRequestReceipt
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.fact_ledger import WorkTask, WorkTaskStatus
from app.models.image import SiteImage
from app.models.project import Project
from app.models.user import UserRole
from app.models.workpoint import Workpoint
from app.schemas.daily_log import DailyLogCreate, DailyLogUpdate
from app.services.daily_log_service import DailyLogService, _transition_savepoint
from app.services.standard_vocabulary_service import normalize_unit

POLICY = "low-burden-v1"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str).encode()).hexdigest()


def same(a, b):
    return normalize_uuid(a) == normalize_uuid(b)


def item_view(item):
    return {"id": str(item.id), "item_index": item.item_index, "kind": item.kind, "state": item.state,
        "work_task_id": str(item.work_task_id) if item.work_task_id else None,
        "workpoint_id": str(item.workpoint_id) if item.workpoint_id else None,
        "location_text": item.location_text, "process": item.process, "description": item.description,
        "quantity": str(item.quantity) if item.quantity is not None else None, "unit": item.unit,
        "confirmation_snapshot": item.confirmation_snapshot, "field_origins": item.source_spans,
        "clue_disposition": item.clue_disposition,
        "daily_log_id": str(item.daily_log_id) if item.daily_log_id else None,
        "issue_id": str(item.issue_id) if item.issue_id else None}


class CaptureService:
    @staticmethod
    async def items(db, record):
        return list((await db.execute(select(CaptureItem).where(CaptureItem.record_id == record.id)
            .order_by(CaptureItem.item_index))).scalars())

    @staticmethod
    async def view(db, record, *, summary=False):
        items = await CaptureService.items(db, record)
        if summary:
            visible = []
            for item in items:
                if item.state == "submitted_note" or item.state == "linked":
                    visible.append(item)
                elif item.daily_log_id:
                    log = await db.get(DailyLog, item.daily_log_id)
                    if log and log.status == DailyLogStatus.submitted:
                        visible.append(item)
            items = visible
        result = {"id": str(record.id), "record_id": str(record.id), "project_id": str(record.project_id),
            "version": record.version, "status": record.status, "occurrence_date": record.occurrence_date.isoformat(),
            "timezone": record.timezone, "source_kind": record.source_kind, "policy_version": record.policy_version,
            "created_by": str(record.created_by), "created_at": record.created_at.isoformat(),
            "items": [item_view(item) for item in items]}
        if summary:
            for item in result["items"]:
                item.pop("confirmation_snapshot", None)
                item.pop("field_origins", None)
                item.pop("clue_disposition", None)
        else:
            result.update(raw_text=record.raw_text, image_ids=record.image_ids or [], input_channel=record.input_channel,
                schema_version=record.schema_version, input_sha256=record.input_sha256,
                parse_run_id=str(record.parse_run_id) if record.parse_run_id else None)
            for item, value in zip(items, result['items']):
                value['field_origins'] = item.source_spans
            if record.parse_run_id:
                from app.models.ai_run import AIRun
                run = await db.get(AIRun,record.parse_run_id)
                if run and same(run.project_id,record.project_id):
                    result['ai_trace'] = {'run_id':str(run.id),'model':run.model,'provider':run.provider,
                        'prompt_version':run.prompt_version,'schema_version':run.schema_version,'usage':run.usage,
                        'attempts':run.attempts,'finished_at':run.finished_at.isoformat() if run.finished_at else None}
        return result

    @staticmethod
    async def load(db, record_id, user, *, write=False, lock=False):
        query = select(CaptureRecord).where(CaptureRecord.id == str(record_id)).execution_options(populate_existing=True)
        if lock:
            query = query.with_for_update()
        record = (await db.execute(query)).scalar_one_or_none()
        if not record:
            raise NotFoundException("采集记录不存在")
        await assert_project_access(user, str(record.project_id), db)
        if write and not check_permission(user.role, Permissions.DAILY_LOGS_EDIT):
            raise ForbiddenException("没有采集编辑权限")
        if not same(user.id, record.created_by) and not check_permission(user.role, Permissions.DAILY_LOGS_APPROVE):
            if not (not write and user.role == UserRole.viewer):
                raise ForbiddenException("仅编制人及本项目复核岗位可读取原始采集记录")
        return record

    @staticmethod
    async def validate_objects(db, record, items):
        for item in items:
            if item.workpoint_id:
                point = await db.get(Workpoint, item.workpoint_id)
                if not point or not same(point.project_id, record.project_id):
                    raise ForbiddenException("施工部位不属于当前项目")
            if item.work_task_id:
                task = await db.get(WorkTask, item.work_task_id)
                if not task or not same(task.project_id, record.project_id):
                    raise ForbiddenException("任务不属于当前项目")
                if item.workpoint_id and not same(task.workpoint_id, item.workpoint_id):
                    raise ValidationException("任务与施工部位不一致")
                if task.status != WorkTaskStatus.open:
                    raise ValidationException("任务已关闭，请更正任务或留待后台关联")
                item.workpoint_id = task.workpoint_id
        for image_id in record.image_ids or []:
            image = await db.get(SiteImage, image_id)
            if not image or not same(image.project_id, record.project_id):
                raise ForbiddenException("附件不属于当前项目")
            stamp = image.capture_time or image.created_at
            image_day = project_date(stamp, record.timezone) if record.timezone else stamp.date() if stamp else None
            if image_day is not None and image_day != record.occurrence_date:
                raise ValidationException("可选照片与施工日期不一致")

    @staticmethod
    def assign(item, data):
        for key in ("kind", "work_task_id", "workpoint_id", "location_text", "process", "description", "quantity", "unit"):
            value = getattr(data, key)
            setattr(item, key, str(value) if key.endswith("_id") and value is not None else value)
        item.unit = normalize_unit(item.unit)
        if item.source_spans:
            origins = json.loads(json.dumps(item.source_spans))
            for field, value in origins.get('fields',{}).items():
                current = getattr(item,field)
                equal = str(current) == str(value['proposed'])
                if field=='unit': equal=normalize_unit(current)==normalize_unit(value['proposed'])
                if field=='quantity' and current is not None and value['proposed'] is not None:
                    from decimal import Decimal
                    equal = current==Decimal(value['proposed'])
                value.update(origin='ai_proposal' if equal else 'human_edit',accepted=str(current) if current is not None else None)
            item.source_spans = origins
        else:
            item.source_spans = None

    @staticmethod
    async def revise(db, record, actor_id, action):
        await db.flush()
        snapshot = await CaptureService.view(db, record)
        record.input_sha256 = digest({"raw_text": record.raw_text, "date": str(record.occurrence_date),
            "images": record.image_ids, "items": snapshot["items"]})
        snapshot["input_sha256"] = record.input_sha256
        db.add(CaptureRevision(record_id=record.id, version=record.version, actor_id=actor_id,
            action=action, snapshot=snapshot))
        await db.flush()

    @staticmethod
    async def create(db, data, user):
        if not check_permission(user.role, Permissions.DAILY_LOGS_CREATE):
            raise ForbiddenException("没有采集创建权限")
        await assert_project_access(user, str(data.project_id), db)
        key = digest(data.model_dump(mode="json"))
        query = select(CaptureRecord).where(CaptureRecord.project_id == str(data.project_id),
            CaptureRecord.created_by == user.id, CaptureRecord.client_record_id == data.client_record_id)
        previous = (await db.execute(query)).scalar_one_or_none()
        if previous:
            if previous.creation_sha256 != key:
                raise ConflictException("同一客户端记录标识已用于不同内容")
            return await CaptureService.view(db, previous)
        project = await db.get(Project, str(data.project_id))
        if not project:
            raise NotFoundException("项目不存在")
        if data.timezone and data.timezone != project.timezone:
            raise ValidationException("施工日期时区须采用项目已配置的时区")
        ai_run = None
        if data.parse_run_id:
            from app.services.ai_run_service import AIRunService
            ai_run = await AIRunService.load(db, data.parse_run_id, user)
            if not same(ai_run.project_id,project.id) or not same(ai_run.actor_id,user.id):
                raise ForbiddenException('AI草稿不属于当前项目及编制人')
            if ai_run.reused_run_id:
                from app.models.ai_run import AIRun
                ai_run = await db.get(AIRun,ai_run.reused_run_id)
            if ai_run.state!='succeeded' or ai_run.capability!='capture_extract':
                raise ValidationException('AI草稿尚无可用结果，请人工填写')
        record = CaptureRecord(project_id=project.id, created_by=user.id, client_record_id=data.client_record_id,
            raw_text=data.raw_text, input_channel=data.input_channel, input_sha256=key, creation_sha256=key,
            occurrence_date=data.occurrence_date, timezone=project.timezone,
            source_kind={"production": "real_capture", "demo": "demo"}.get(project.data_environment, "legacy_unknown"),
            image_ids=[str(value) for value in data.image_ids], policy_version=POLICY,
            parse_run_id=ai_run.id if ai_run else None)
        try:
            async with _transition_savepoint(db):
                db.add(record)
                await db.flush()
                items = []
                for index, fields in enumerate(data.items):
                    item = CaptureItem(record_id=record.id, item_index=index)
                    CaptureService.assign(item, fields)
                    if ai_run:
                        proposed = (ai_run.output or {}).get('items',[])
                        original = proposed[index] if index < len(proposed) else {}
                        origins = {}
                        for field in ('kind','description','location_text','process','quantity','unit','work_task_id'):
                            accepted_value = getattr(item,field)
                            ai_value = original.get(field)
                            equal = str(accepted_value) == str(ai_value)
                            if field=='unit': equal = normalize_unit(accepted_value)==normalize_unit(ai_value)
                            if field=='quantity' and accepted_value is not None and ai_value is not None:
                                from decimal import Decimal
                                equal = accepted_value == Decimal(ai_value)
                            origins[field] = {'origin':'ai_proposal' if equal else 'human_edit',
                                'proposed':ai_value,'accepted':str(accepted_value) if accepted_value is not None else None}
                        item.source_spans = {'ai_run_id':str(ai_run.id),'input_sha256':ai_run.input_sha256,
                            'fields':origins,'text_span':original.get('text_span') if data.raw_text==ai_run.input_snapshot['raw_text'] else None}
                    db.add(item)
                    items.append(item)
                await CaptureService.validate_objects(db, record, items)
                await CaptureService.revise(db, record, user.id, "create")
        except IntegrityError:
            previous = (await db.execute(query)).scalar_one_or_none()
            if previous and previous.creation_sha256 == key:
                return await CaptureService.view(db, previous)
            raise ConflictException("采集创建冲突，请按客户端标识查询回执")
        return await CaptureService.view(db, record)

    @staticmethod
    async def claim(db, record, expected):
        result = await db.execute(update(CaptureRecord).where(CaptureRecord.id == record.id,
            CaptureRecord.version == expected).values(version=expected + 1, updated_at=utcnow_naive())
            .execution_options(synchronize_session=False))
        if result.rowcount != 1:
            raise ConflictException("采集版本已变化，请刷新后核对；当前输入未覆盖")
        record.version = expected + 1

    @staticmethod
    async def apply_items(db, record, fields, *, allow_confirmed=False):
        items = await CaptureService.items(db, record)
        by_id = {normalize_uuid(item.id): item for item in items}
        seen = set()
        for data in fields:
            if data.id is None:
                item = CaptureItem(record_id=record.id, item_index=len(items))
                db.add(item)
                items.append(item)
            else:
                key = normalize_uuid(data.id)
                if key in seen:
                    raise ValidationException("采集项重复")
                seen.add(key)
                item = by_id.get(key)
                if not item:
                    raise ForbiddenException("采集项不属于此记录")
                if item.state != "draft" and not (allow_confirmed and item.state == "confirmed"):
                    raise ConflictException("已受理项不可原地改写")
            CaptureService.assign(item, data)
        await CaptureService.validate_objects(db, record, items)
        await db.flush()
        return items

    @staticmethod
    async def patch(db, record_id, data, user):
        async with _transition_savepoint(db):
            record = await CaptureService.load(db, record_id, user, write=True, lock=True)
            if record.status == "committed":
                raise ConflictException("已受理采集包不可原地改写")
            await CaptureService.claim(db, record, data.expected_version)
            if record.status != "draft" and any(key in data.model_fields_set for key in ("raw_text", "occurrence_date", "image_ids")):
                raise ConflictException("部分项已受理，不能修改整包日期、原话或附件")
            for key in ("raw_text", "occurrence_date", "image_ids"):
                if key in data.model_fields_set:
                    value = getattr(data, key)
                    if key == "occurrence_date" and value is None:
                        raise ValidationException("施工日期不能为空")
                    setattr(record, key, [str(v) for v in value or []] if key == "image_ids" else value)
            await CaptureService.apply_items(db, record, data.items or [])
            await CaptureService.revise(db, record, user.id, "edit")
            return await CaptureService.view(db, record)

    @staticmethod
    async def receipt(db, record, request_id, sha):
        row = (await db.execute(select(CaptureRequestReceipt).where(CaptureRequestReceipt.record_id == record.id,
            CaptureRequestReceipt.request_id == request_id))).scalar_one_or_none()
        if row and row.input_sha256 != sha:
            raise ConflictException("同一请求标识已用于不同操作或内容")
        return row.result if row else None

    @staticmethod
    async def transfer(db, record, item, actor_id, *, submit):
        if item.kind in ("safety_clue", "quality_clue"):
            item.state = "pending_clue"
            return
        if not item.work_task_id:
            item.state = "pending_mapping" if item.kind == "quantity_report" and item.quantity is not None else "submitted_note"
            return
        task = await db.get(WorkTask, item.work_task_id)
        if not task.workpoint_id or (item.quantity is not None and normalize_unit(task.unit) != normalize_unit(item.unit)):
            item.state = "pending_mapping"
            return
        fields = dict(workpoint_id=str(task.workpoint_id), work_task_id=str(task.id), date=record.occurrence_date,
            construction_part=item.location_text, process=item.process, completion=item.description,
            quantity_done=item.quantity, quantity_unit=item.unit)
        if item.daily_log_id:
            await DailyLogService.update_daily_log(str(item.daily_log_id), DailyLogUpdate(**fields), actor_id, db)
        else:
            created = await DailyLogService.create_daily_log(DailyLogCreate(**fields, image_ids=record.image_ids),
                str(record.created_by), db)
            item.daily_log_id = created["id"]
        log = await db.get(DailyLog, item.daily_log_id)
        log.capture_item_id = item.id
        log.record_kind = item.kind
        log.capture_policy_version = POLICY
        log.source_kind = record.source_kind
        log.field_origin_snapshot = {"record_id": str(record.id), "record_version": record.version,
            "item_id": str(item.id), "origin": "human", "actor_id": str(actor_id),
            "ai_proposal":item.source_spans}
        if submit:
            await DailyLogService.submit_daily_log(str(log.id), str(actor_id), db)
            item.state = "pending_review"
        else:
            item.state = "confirmed"

    @staticmethod
    async def act(db, record_id, data, user, *, submit=True):
        if not check_permission(user.role, Permissions.DAILY_LOGS_SUBMIT if submit else Permissions.DAILY_LOGS_CREATE):
            raise ForbiddenException("没有采集提交权限")
        sha = digest({"action": "submit" if submit else "commit", **data.model_dump(mode="json")})
        async with _transition_savepoint(db):
            record = await CaptureService.load(db, record_id, user, write=True, lock=True)
            previous = await CaptureService.receipt(db, record, data.request_id, sha)
            if previous is not None:
                return previous
            await CaptureService.claim(db, record, data.expected_version)
            selected = [normalize_uuid(value) for value in data.selected_item_ids]
            if len(selected) != len(set(selected)):
                raise ValidationException("选择的采集项重复")
            if any(item.id is None or normalize_uuid(item.id) not in selected for item in data.items):
                raise ValidationException("提交字段须对应选中的已有采集项")
            items = await CaptureService.apply_items(db, record, data.items, allow_confirmed=submit)
            by_id = {normalize_uuid(item.id): item for item in items}
            if any(key not in by_id for key in selected):
                raise ForbiddenException("选择的采集项不属于此记录")
            for key in selected:
                item = by_id[key]
                if item.state != "draft" and not (submit and item.state == "confirmed"):
                    raise ConflictException("采集项已受理，请回查已有回执")
                snapshot = item_view(item)
                snapshot.pop("confirmation_snapshot", None)
                item.confirmation_snapshot = {**snapshot, "actor_id": str(user.id),
                    "record_version": record.version, "accepted_at": utcnow_naive().isoformat()}
                await CaptureService.transfer(db, record, item, str(user.id), submit=submit)
            record.status = "partially_committed" if any(item.state == "draft" for item in items) else "committed"
            await CaptureService.revise(db, record, user.id, "submit" if submit else "commit")
            result = await CaptureService.view(db, record)
            db.add(CaptureRequestReceipt(record_id=record.id, request_id=data.request_id, input_sha256=sha, result=result))
            await db.flush()
            return result

    @staticmethod
    async def map_item(db, item_id, data, user):
        if not check_permission(user.role, Permissions.DAILY_LOGS_APPROVE):
            raise ForbiddenException("后台关联仅限本项目复核岗位")
        async with _transition_savepoint(db):
            item = await db.get(CaptureItem, str(item_id))
            if not item:
                raise NotFoundException("采集项不存在")
            record = await CaptureService.load(db, item.record_id, user, write=True, lock=True)
            sha = digest({"action": "map", "item_id": str(item.id), **data.model_dump(mode="json")})
            previous = await CaptureService.receipt(db, record, data.request_id, sha)
            if previous is not None:
                return previous
            await CaptureService.claim(db, record, data.expected_record_version)
            if item.state not in ("pending_mapping", "submitted_note") or item.daily_log_id:
                raise ConflictException("采集项不在待关联状态")
            item.work_task_id = str(data.work_task_id)
            item.workpoint_id = None
            await CaptureService.validate_objects(db, record, [item])
            await CaptureService.transfer(db, record, item, str(user.id), submit=True)
            if item.state == "pending_mapping":
                raise ValidationException("任务单位与原填报单位不一致，不能直接关联或换算")
            await CaptureService.revise(db, record, user.id, "map")
            result = await CaptureService.view(db, record)
            db.add(CaptureRequestReceipt(record_id=record.id, request_id=data.request_id, input_sha256=sha, result=result))
            await db.flush()
            return result
