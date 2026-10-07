"""DailyLogService — 日报 CRUD + 状态流转 + 影像绑定"""
import json
import logging
import re
from datetime import date as date_type, datetime, timezone
from decimal import Decimal, InvalidOperation
from contextlib import asynccontextmanager
from typing import Any, List, Optional

from sqlalchemy import select, func, and_, case
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.exc import OperationalError

from app.core.exceptions import ConflictException, NotFoundException, ValidationException, ForbiddenException
from app.core.ids import normalize_uuid as _norm_uuid
from app.core.source_kind import normalize_source_kind, source_kind_meta
from app.models.daily_log import DailyLog, DailyLogFieldValue, DailyLogImage, DailyLogStatus
from app.models.image import SiteImage
from app.models.operation_log import OperationLog
from app.schemas.daily_log import DailyLogCreate, DailyLogUpdate
from app.services.archive_service import ArchiveService
from app.services.daily_fact_service import DailyFactService
from app.services.standard_vocabulary_service import normalize_unit
from app.services.recognition_service import RecognitionService
from app.services.template_service import TemplateService
from app.core.time_utils import utcnow_naive

logger = logging.getLogger(__name__)

# 从识别文本解析结构化数量（"施工组8人"→8；"挖掘机×2"→2），让 AI 草稿带真实数字
_PERSON_RE = re.compile(r"(\d+)\s*人")
_MACHINE_UNIT_RE = re.compile(r"(\d+)\s*[台套辆]")
_MULT_RE = re.compile(r"×\s*(\d+)")
_QTY_RE = re.compile(r"([\d.]+)\s*([m㎡t根片延米kg吨方]+)")
_CORE_FIELDS = {
    "weather", "crew", "construction_part", "process", "personnel", "machinery", "materials",
    "completion", "issues", "next_day_plan", "personnel_count", "machinery_count", "quantity_done",
    "quantity_unit", "completion_percent", "daily_output_value",
}


def _parse_personnel_count(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    total = sum(int(m) for m in _PERSON_RE.findall(text))
    return total or None


def _parse_machinery_count(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    total = sum(int(m) for m in _MACHINE_UNIT_RE.findall(text)) + sum(int(m) for m in _MULT_RE.findall(text))
    return total or None


def _parse_quantity(text: Optional[str]):
    """从材料/完成文本解析「数值 单位」，返回 (quantity, unit) 或 (None, None)。

    单位过一遍标准词表归一（m3 / 立方米 / M3 → m³）：
    不归一的话，同一工序的工程量会散成三种单位写法，累计时口径就断了。
    认不出的单位原样返回 —— 单位猜错会让工程量出现数量级错误，比"不规范"严重得多。
    """
    if not text:
        return None, None
    m = _QTY_RE.search(text)
    if m:
        return float(m.group(1)), normalize_unit(m.group(2))
    return None, None


def _auto_output_value(quantity_done, unit_price):
    """BOQ 认价：产值 = 工程量 × 单价（有单价时作为权威口径，覆盖手填产值）"""
    if quantity_done is not None and unit_price is not None:
        return (Decimal(str(quantity_done)) * Decimal(str(unit_price))).quantize(Decimal("0.01"))
    return None


def _log_content_dict(log) -> dict:
    """日报内容快照（版本留痕用）"""
    return {
        "date": log.date.isoformat() if log.date else None,
        "workpoint_id": str(log.workpoint_id) if log.workpoint_id else None,
        "work_task_id": str(log.work_task_id) if log.work_task_id else None,
        "ai_observation_refs": log.ai_observation_refs or [],
        "confirmed_facts": log.confirmed_facts,
        "weather": log.weather,
        "crew": log.crew,
        "construction_part": log.construction_part,
        "process": log.process,
        "personnel": log.personnel,
        "machinery": log.machinery,
        "materials": log.materials,
        "completion": log.completion,
        "issues": log.issues,
        "next_day_plan": log.next_day_plan,
        "personnel_count": log.personnel_count,
        "machinery_count": log.machinery_count,
        "quantity_done": float(log.quantity_done) if log.quantity_done is not None else None,
        "quantity_unit": log.quantity_unit,
        "completion_percent": log.completion_percent,
        "daily_output_value": float(log.daily_output_value) if log.daily_output_value is not None else None,
        "field_values": {v.field_key: _field_value_to_python(v) for v in log.__dict__.get("field_values", [])},
        "template_snapshot": log.template_snapshot,
    }


def _field_value_to_python(value: DailyLogFieldValue) -> Any:
    if value.field_type == "number":
        return float(value.value_number) if value.value_number is not None else None
    if value.field_type == "date":
        return value.value_date.isoformat() if value.value_date else None
    if value.field_type == "boolean":
        return bool(value.value_boolean) if value.value_boolean is not None else None
    if value.field_type == "multiselect":
        return value.value_json or []
    return value.value_text


def _is_blank(value: Any) -> bool:
    return value is None or value == "" or value == []


async def _template_snapshot(project_id: Any, db: AsyncSession) -> tuple[Optional[str], int, dict]:
    template = await TemplateService.get_active_for_project(str(project_id) if project_id else None, db)
    fields = template.get("sections") or []
    return template.get("id"), int(template.get("version") or 1), {
        "name": template.get("name", "默认模板"),
        "fields": fields,
    }


async def _validate_image_bindings(
    log: DailyLog, image_ids: List[str], db: AsyncSession
) -> List[SiteImage]:
    """日报证据必须属于同一项目、同一分项和同一施工日期。

    ⚠️ 所有 Python 侧 ID 比较都必须经 _norm_uuid（定义在 app/core/ids.py）：
    库内是无连字符 hex，而 ORM 结果与外部入参可能是带连字符形式，裸比字符串会把
    同一张影像误判为「不存在」（422）或「不属于本项目」（403）。

    返回**需要补充分项**的影像列表：现场先拍照、后填日报是常态，拍照时允许不指定分项；
    这类影像在绑定到日报时归属到该日报的分项——技术员主动选它，等于声明归属。
    ⚠️ 分项**不同**的影像仍然拒绝：只放开"未指定（NULL）"这一种，不放宽越权校验。
    """
    if not image_ids:
        return []
    unique_ids = list(dict.fromkeys(_norm_uuid(image_id) for image_id in image_ids))
    images = (await db.execute(select(SiteImage).where(SiteImage.id.in_(unique_ids)))).scalars().all()
    found = {_norm_uuid(image.id) for image in images}
    missing = [image_id for image_id in unique_ids if image_id not in found]
    if missing:
        raise ValidationException(f"影像不存在或已被删除：{', '.join(missing)}")

    unassigned: List[SiteImage] = []
    for image in images:
        if _norm_uuid(image.project_id) != _norm_uuid(log.project_id):
            raise ValidationException("日报只能绑定本项目影像")
        if image.workpoint_id is None:
            # 拍照时未指定分项：允许绑定，绑定后补全为该日报的分项
            unassigned.append(image)
        elif _norm_uuid(image.workpoint_id) != _norm_uuid(log.workpoint_id):
            raise ValidationException("日报只能绑定当前分项影像")
        evidence_time = image.capture_time or image.created_at
        if evidence_time and log.date and evidence_time.date() != log.date:
            raise ValidationException("日报只能绑定施工日期当天的影像")
    return unassigned


async def _sync_field_values(
    log: DailyLog, values: dict[str, Any], db: AsyncSession, *, source: str = "manual"
) -> None:
    """将可配置字段保存为类型化行；核心列不在这里重复写入。"""
    fields = (log.template_snapshot or {}).get("fields") or []
    field_map = {field.get("key"): field for field in fields if field.get("enabled", True)}
    unknown = set(values) - set(field_map) - _CORE_FIELDS
    if unknown:
        raise ValidationException(f"模板中不存在字段: {', '.join(sorted(unknown))}")

    # 不依赖 relationship 的惰性加载：新建日报在 flush 后同样能安全写入字段值。
    existing_rows = (await db.execute(
        select(DailyLogFieldValue).where(DailyLogFieldValue.daily_log_id == log.id)
    )).scalars().all()
    existing = {item.field_key: item for item in existing_rows}
    for key, raw_value in values.items():
        if key in _CORE_FIELDS:
            continue
        definition = field_map.get(key)
        if not definition:
            continue
        if _is_blank(raw_value):
            if key in existing:
                await db.delete(existing[key])
            continue
        field_type = definition.get("field_type", "textarea")
        options = definition.get("options") or []
        if field_type in {"select", "multiselect"}:
            selected = raw_value if field_type == "multiselect" else [raw_value]
            if not isinstance(selected, list) or any(str(item) not in options for item in selected):
                raise ValidationException(f"字段「{definition.get('label', key)}」的选项无效")
        item = existing.get(key)
        if not item:
            item = DailyLogFieldValue(daily_log_id=log.id, field_key=key, label=definition.get("label", key))
            db.add(item)
        item.label = definition.get("label", key)
        item.field_type = field_type
        item.unit = definition.get("unit") or None
        item.source = source
        item.is_confirmed = source != "ai"
        item.value_text = None
        item.value_number = None
        item.value_date = None
        item.value_boolean = None
        item.value_json = None
        try:
            if field_type == "number":
                item.value_number = Decimal(str(raw_value))
            elif field_type == "date":
                item.value_date = date_type.fromisoformat(str(raw_value))
            elif field_type == "boolean":
                item.value_boolean = bool(raw_value)
            elif field_type == "multiselect":
                item.value_json = [str(value) for value in raw_value]
            else:
                item.value_text = str(raw_value)
        except (ValueError, InvalidOperation):
            raise ValidationException(f"字段「{definition.get('label', key)}」的填写格式无效")
    await db.flush()


async def _validate_required_fields(log: DailyLog, db: AsyncSession) -> None:
    fields = (log.template_snapshot or {}).get("fields") or []
    values = {item.field_key: _field_value_to_python(item) for item in log.field_values}
    missing = []
    for field in fields:
        if not field.get("enabled", True) or not field.get("required", False):
            continue
        key = field.get("key")
        value = getattr(log, key, None) if key in _CORE_FIELDS else values.get(key)
        if _is_blank(value):
            missing.append(field.get("label", key))
    if missing:
        raise ValidationException(f"请完成必填字段: {', '.join(missing)}")


def _readiness_missing(log: DailyLog, image_count: int) -> list:
    """日报进入正式数据资产前缺什么（**全系统唯一定义**）。

    门禁（`get_readiness`）与复核列表的"卡点排序"共用这一份 ——
    此前"卡点"只在门禁里有定义，列表拿不到，复核人只能从头翻。
    两份实现必然漂移，所以只留一份。
    """
    missing: list = []
    if not (log.process or "").strip():
        missing.append("工序内容")
    if not (log.completion or "").strip():
        missing.append("完成情况")
    if log.personnel_count is None:
        missing.append("现场人数")
    if log.machinery_count is None:
        missing.append("机械台数")
    if log.quantity_done is None and log.completion_percent is None:
        missing.append("完成工程量或完成度")
    if log.quantity_done is not None and not (log.quantity_unit or "").strip():
        missing.append("工程量单位")
    if image_count == 0:
        missing.append("至少 1 张现场影像")
    return missing


# 统计口径字段缺失清单（用于判断"结构化统计是否可用"）
_STATS_CRITICAL_MISSING = ("现场人数", "机械台数", "完成工程量或完成度", "工程量单位")


@asynccontextmanager
async def _transition_savepoint(db):
    try:
        async with db.begin_nested():
            yield
    except OperationalError as exc:
        # SQLite并发读写升级冲突须明确返回重试提示，不能以500或半批准结束。
        code = getattr(exc.orig, "sqlite_errorcode", None)
        if db.get_bind().dialect.name == "sqlite" and code is not None and (code & 255) in (5, 6):
            raise ConflictException("其他复核操作正在提交，请刷新队列后重试；本次未生效") from exc
        raise



async def _notify_daily(db, log, action, reason=None):
    from app.services.notification_service import project_user, enqueue
    from app.core.exceptions import AppException
    import uuid
    if not log.created_by: return
    try: await project_user(db, log.project_id, log.created_by)
    except AppException: return
    await enqueue(db, project_id=log.project_id, recipient_ref=log.created_by,
        event_key=f"daily:{log.id}:{action}:{uuid.uuid4()}", deliver_in_app=True,
        payload={"kind": "daily", "daily_log_id": str(log.id), "action": action,
            "preference_category": "result" if action == "approve" else "mandatory",
            "title": "工程日报已批准" if action == "approve" else "工程日报已退回",
            "reason": reason or "查看日报与审批记录"})

class DailyLogService:
    """日报服务"""

    @staticmethod
    async def list_daily_logs(
        db: AsyncSession,
        page: int = 1,
        page_size: int = 20,
        workpoint_id: Optional[str] = None,
        status: Optional[DailyLogStatus] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        project_id: Optional[str] = None,
        sort: str = "date",
        source_kind: Optional[str] = None,
    ) -> dict:
        """日报列表（分页+筛选+排序）

        `sort="attention"` 时按**卡点优先**排序：证据不全的排前面，
        让复核人从第一条开始就是"最需要处理的"。此前只能按日期倒序翻，
        真正的卡点散落在列表各处。

        `source_kind`：按来源性质筛选（R13）。用于把演示/合成数据从真实成效口径里
        显式摘出去，而不是靠人眼在列表里认。
        """
        query = select(DailyLog)
        count_query = select(func.count()).select_from(DailyLog)

        if project_id:
            query = query.where(DailyLog.project_id == project_id)
            count_query = count_query.where(DailyLog.project_id == project_id)
        if workpoint_id:
            query = query.where(DailyLog.workpoint_id == workpoint_id)
            count_query = count_query.where(DailyLog.workpoint_id == workpoint_id)
        if status:
            query = query.where(DailyLog.status == status)
            count_query = count_query.where(DailyLog.status == status)
        if source_kind:
            normalized_source = normalize_source_kind(source_kind)
            query = query.where(DailyLog.source_kind == normalized_source)
            count_query = count_query.where(DailyLog.source_kind == normalized_source)

        if sort == "attention":
            # 关联子查询取影像数：无影像 = 过不了复核，优先级最高
            image_count_sq = (
                select(func.count(DailyLogImage.id))
                .where(DailyLogImage.daily_log_id == DailyLog.id)
                .correlate(DailyLog)
                .scalar_subquery()
            )
            query = query.order_by(
                case((image_count_sq == 0, 0), else_=1),          # 缺影像优先
                case((DailyLog.completion.is_(None), 0), else_=1),  # 缺完成情况
                case((DailyLog.personnel_count.is_(None), 0), else_=1),
                case((DailyLog.machinery_count.is_(None), 0), else_=1),
                case((DailyLog.quantity_done.is_(None), 0), else_=1),
                DailyLog.date.asc(),                               # 同类中积压久的先处理
            )
        else:
            query = query.order_by(DailyLog.date.desc(), DailyLog.created_at.desc())

        total_result = await db.execute(count_query)
        total = total_result.scalar()

        result = await db.execute(query.offset((page - 1) * page_size).limit(page_size))
        logs = result.scalars().all()

        # 一次聚合查出当前页日报的影像数（GROUP BY，替代循环 N+1）
        img_counts = {}
        if logs:
            log_ids = [log.id for log in logs]
            count_rows = await db.execute(
                select(DailyLogImage.daily_log_id, func.count())
                .where(DailyLogImage.daily_log_id.in_(log_ids))
                .group_by(DailyLogImage.daily_log_id)
            )
            img_counts = {str(rid): cnt for rid, cnt in count_rows.all()}

        # 一次查出当前页涉及的分项名，供列表直接显示「这条日报属于哪个分项」。
        # 此前列表只返回 construction_part / process 两段自由文本，草稿阶段这两项还是空的，
        # 于是工作台与列表上会看到一串「未填写内容」——用户认不出这是哪条日报。
        #
        # ⚠️ 必须用 _norm_uuid 归一化：SQLite 下 UUID 以 32 位无连字符落库，
        # ORM 取出来又带连字符，直接 str() 比较永远不相等（本项目已踩过两次的坑）。
        wp_names: dict = {}
        if logs:
            wp_ids = {_norm_uuid(log.workpoint_id) for log in logs if log.workpoint_id}
            if wp_ids:
                from app.models.workpoint import Workpoint
                wp_rows = await db.execute(
                    select(Workpoint.id, Workpoint.name).where(Workpoint.id.in_(list(wp_ids)))
                )
                wp_names = {_norm_uuid(wid): name for wid, name in wp_rows.all()}
        # 退回原因摘要（列表首层可见）：仅对本页 returned 日报做一次批量查询，避免 N+1。
        # 技术员在列表上就该看到"为什么被退回"，而不是逐条点进去才发现。
        return_reasons: dict = {}
        returned_ids = [_norm_uuid(log.id) for log in logs if log.status == DailyLogStatus.returned]
        if returned_ids:
            from app.models.operation_log import OperationLog
            rows = await db.execute(
                select(OperationLog.entity_id, OperationLog.remark, OperationLog.created_at,
                       OperationLog.operator_id)
                .where(
                    OperationLog.entity_type == "daily_log",
                    OperationLog.entity_id.in_(returned_ids),
                    OperationLog.action == "return",
                )
                .order_by(OperationLog.created_at.desc())
            )
            for eid, remark, created_at, _op in rows.all():
                key = _norm_uuid(eid)
                if key not in return_reasons:  # 只留最近一次
                    return_reasons[key] = {
                        "reason": (remark or "").replace("退回原因: ", "", 1),
                        "returned_at": created_at.isoformat() if created_at else None,
                    }

        from app.models.collection_report_rule import CollectionReportRule
        from app.services.collection_report_rules import daily_requirements, RulePayload
        rule_history = (await db.scalars(select(CollectionReportRule).where(
            CollectionReportRule.project_id.in_({log.project_id for log in logs}),
            CollectionReportRule.status == 'applied').order_by(
            CollectionReportRule.applied_at, CollectionReportRule.id))).all() if logs else []
        items = []
        for log in logs:
            item = _log_to_dict(log, img_counts.get(str(log.id), 0),
                                wp_names.get(_norm_uuid(log.workpoint_id)))
            item["last_return"] = return_reasons.get(_norm_uuid(log.id))
            # 卡点清单随列表返回：复核人不用点进去才知道缺什么
            missing = _readiness_missing(log, item.get("image_count") or 0)
            applicable = [r for r in rule_history if str(r.project_id) == str(log.project_id)
                          and log.created_at and r.applied_at and r.applied_at <= log.created_at]
            rule = applicable[-1] if applicable else None
            ref = {'id': str(rule.id) if rule else None, 'version': rule.version if rule else None,
                   'basis': 'approved_project_rules' if rule else 'existing_system_contract',
                   'payload': rule.payload if rule else RulePayload().model_dump()}
            item['rule_reference'], extra_missing = await daily_requirements(db, log, item.get('image_count') or 0, ref)
            missing.extend(extra_missing)
            item["missing"] = missing
            item["ready"] = not missing
            items.append(item)

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    @staticmethod
    async def create_daily_log(data: DailyLogCreate, user_id: str, db: AsyncSession) -> dict:
        """创建日报草稿"""
        # 查询分项获取 project_id
        from app.models.workpoint import Workpoint
        wp_result = await db.execute(select(Workpoint).where(Workpoint.id == data.workpoint_id))
        workpoint = wp_result.scalar_one_or_none()
        if not workpoint:
            raise NotFoundException("分项不存在")
        template_id, template_version, template_snapshot = await _template_snapshot(workpoint.project_id, db)

        log = DailyLog(
            project_id=workpoint.project_id,
            date=data.date,
            workpoint_id=data.workpoint_id,
            work_task_id=data.work_task_id,
            weather=data.weather,
            crew=data.crew,
            construction_part=data.construction_part,
            process=data.process,
            personnel=data.personnel,
            machinery=data.machinery,
            materials=data.materials,
            completion=data.completion,
            issues=data.issues,
            next_day_plan=data.next_day_plan,
            personnel_count=data.personnel_count,
            machinery_count=data.machinery_count,
            quantity_done=data.quantity_done,
            quantity_unit=normalize_unit(data.quantity_unit),
            completion_percent=data.completion_percent,
            template_id=template_id,
            template_version=template_version,
            template_snapshot=template_snapshot,
            status=DailyLogStatus.draft,
            created_by=user_id,
            version=1,
        )
        task = await DailyFactService.validate_task(db, log)
        auto_val = _auto_output_value(data.quantity_done, task.unit_price if task else workpoint.unit_price)
        log.daily_output_value = auto_val if auto_val is not None else data.daily_output_value
        if task is not None and task.unit_price is None:
            log.daily_output_value = None
        db.add(log)
        await db.flush()
        await _sync_field_values(log, data.field_values, db)

        # 绑定影像
        if data.image_ids:
            unassigned = await _validate_image_bindings(log, data.image_ids, db)
            # 拍照时未选分项的影像，绑定后归属到本日报的分项
            for image in unassigned:
                image.workpoint_id = log.workpoint_id
            for img_id in data.image_ids:
                assoc = DailyLogImage(daily_log_id=log.id, image_id=img_id)
                db.add(assoc)
            await db.flush()

        # 记录操作日志
        await DailyLogService._log_operation(db, str(log.id), "create", user_id, "创建日报草稿")

        logger.info("创建日报: %s (%s)", log.date, log.workpoint_id)
        return _log_to_dict(log, len(data.image_ids) if data.image_ids else 0)

    @staticmethod
    async def create_from_recognition(
        image_ids: List[str],
        workpoint_id: str,
        date: str,
        user_id: str,
        db: AsyncSession,
        work_task_id: Optional[str] = None,
    ) -> dict:
        """根据识别结果生成日报草稿"""
        # 获取聚合识别结果
        draft_data = await RecognitionService.generate_daily_log_draft(image_ids, db)

        # 从识别文本解析结构化数量（"施工组8人"→8；"挖掘机×2"→2；材料"500 m³"→工程量）
        personnel_count = _parse_personnel_count(draft_data.get("personnel"))
        machinery_count = _parse_machinery_count(draft_data.get("machinery"))
        # 材料用量/照片文字不等于当日完成工程量，留空让现场确认，不用正则冒充量测。
        qty, qty_unit = None, None

        # 查询分项获取 project_id
        from app.models.workpoint import Workpoint
        wp_result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        workpoint = wp_result.scalar_one_or_none()
        project_id = workpoint.project_id if workpoint else None
        template_id, template_version, template_snapshot = await _template_snapshot(project_id, db)

        # 日期兜底：前端可能传 "YYYY-MM-DD" 字符串或空值；Date 列必须收到 date 对象，
        # 否则 SQLite flush 时直接 TypeError → 用户看到「服务器内部错误」
        if isinstance(date, date_type):
            log_date = date
        elif isinstance(date, datetime):
            log_date = date.date()
        else:
            raw = (date or "").strip()
            if not raw:
                log_date = date_type.today()
            else:
                try:
                    log_date = date_type.fromisoformat(raw[:10])
                except ValueError:
                    raise ValidationException("日报日期格式不正确，应为 YYYY-MM-DD")

        log = DailyLog(
            project_id=project_id,
            date=log_date,
            workpoint_id=workpoint_id,
            work_task_id=work_task_id,
            ai_observation_refs=draft_data.get("observation_refs") or [],
            weather=None,  # AI 无法从单张照片推断天气，留空由技术员填写，杜绝造假
            construction_part=draft_data.get("construction_part"),
            process=draft_data.get("process"),
            personnel=draft_data.get("personnel"),
            machinery=draft_data.get("machinery"),
            materials=draft_data.get("materials"),
            completion=draft_data.get("completion"),
            issues=draft_data.get("issues"),
            next_day_plan=None,  # 次日计划需技术员按现场安排填写
            personnel_count=personnel_count,
            machinery_count=machinery_count,
            quantity_done=qty,
            quantity_unit=qty_unit,
            template_id=template_id,
            template_version=template_version,
            template_snapshot=template_snapshot,
            status=DailyLogStatus.draft,
            created_by=user_id,
            version=1,
            # 试点量化埋点：标记 AI 生成 + 写入原始草稿快照（提交时对比算修改比）
            ai_generated=True,
            ai_draft_snapshot={
                "automation_refs": draft_data.get("automation_refs", []),
                "construction_part": draft_data.get("construction_part"),
                "process": draft_data.get("process"),
                "personnel": draft_data.get("personnel"),
                "machinery": draft_data.get("machinery"),
                "materials": draft_data.get("materials"),
                "completion": draft_data.get("completion"),
                "issues": draft_data.get("issues"),
            },
        )
        # BOQ 认价：分项有单价时产值=工程量×单价（从识别文本解析出的工程量）
        task = await DailyFactService.validate_task(db, log)
        price = task.unit_price if task else (workpoint.unit_price if workpoint else None)
        if price is not None and qty is not None:
            log.daily_output_value = _auto_output_value(qty, price)
        db.add(log)
        await db.flush()

        # 绑定影像
        unassigned = await _validate_image_bindings(log, image_ids, db)
        for image in unassigned:
            image.workpoint_id = log.workpoint_id
        for img_id in image_ids:
            assoc = DailyLogImage(daily_log_id=log.id, image_id=img_id)
            db.add(assoc)
        await db.flush()

        await DailyLogService._log_operation(db, str(log.id), "create", user_id, "AI识别结果生成日报草稿")

        logger.info("AI生成日报草稿: %s, 影像数=%d", log.date, len(image_ids))
        draft = _log_to_dict(log, len(image_ids))
        # 溯源信息：逐字段引用哪些影像 + 模型的判断依据。
        # 多图合成草稿时，"这句话是哪张图看出来的"必须能回答，否则现场只能整体信任或整体怀疑。
        draft["recognition_trace"] = {
            "field_citations": draft_data.get("field_citations") or {},
            "rationales": draft_data.get("rationales") or [],
            "image_count": len(image_ids),
        }
        return draft

    @staticmethod
    async def get_daily_log(log_id: str, db: AsyncSession) -> dict:
        """日报详情"""
        result = await db.execute(
            select(DailyLog)
            .options(
                selectinload(DailyLog.images).selectinload(DailyLogImage.image),
                selectinload(DailyLog.field_values),
            )
            .where(DailyLog.id == log_id)
        )
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")

        data = _log_to_dict(log, len(log.images))
        # 详情必须带分项名：编辑工作台顶栏靠它显示「这条日报属于哪个分项」。
        # 否则技术员从工作台点「开工」进来，看到的是「（未填充分项）」——
        # 系统明明知道（创建时带了 workpoint_id），不显示等于衔接断裂。
        # ⚠️ 必须归一化 UUID：SQLite 落库无连字符 / ORM 取出带连字符，直接 str 比较永不相等。
        if log.workpoint_id:
            from app.models.workpoint import Workpoint

            wp = (await db.execute(
                select(Workpoint.name).where(Workpoint.id == _norm_uuid(log.workpoint_id))
            )).scalar_one_or_none()
            if wp:
                data["workpoint_name"] = wp
        data["images"] = [
            {
                "id": str(assoc.image.id),
                "original_filename": assoc.image.original_filename,
                "recognition_status": assoc.image.recognition_status.value if assoc.image.recognition_status else "pending",
            }
            for assoc in log.images
        ]

        # ── 证据链/正式记录所需元信息（阶段 5 日报专项 2026-09-22）──
        # 1) 最近一次退回：技术员不该去审核日志里翻"为什么被退回"
        from app.models.operation_log import OperationLog
        last_return = (await db.execute(
            select(OperationLog)
            .options(selectinload(OperationLog.operator))
            .where(
                OperationLog.entity_type == "daily_log",
                OperationLog.entity_id == _norm_uuid(log.id),
                OperationLog.action == "return",
            )
            .order_by(OperationLog.created_at.desc())
            .limit(1)
        )).scalars().first()
        if last_return:
            remark = last_return.remark or ""
            data["last_return"] = {
                "reason": remark.replace("退回原因: ", "", 1),
                "operator_name": (last_return.operator.full_name or last_return.operator.username)
                if last_return.operator else None,
                "returned_at": last_return.created_at.isoformat() if last_return.created_at else None,
            }
        else:
            data["last_return"] = None
        # 2) 审批人姓名（正式只读视图展示）
        if log.approved_by:
            from app.models.user import User
            approver = (await db.execute(
                select(User).where(User.id == _norm_uuid(log.approved_by))
            )).scalars().first()
            data["approved_by_name"] = (approver.full_name or approver.username) if approver else None
        else:
            data["approved_by_name"] = None
        # 3) 产值是否已发布 + 正式留底状态（已批准日报的"正式记录"属性）
        data["output_value_published_at"] = (
            log.output_value_published_at.isoformat() if log.output_value_published_at else None
        )
        if log.status == DailyLogStatus.submitted:
            from app.services.archive_service import ArchiveService
            sig = await ArchiveService.get_latest(db, "daily_log", str(log.id))
            data["archive_signature"] = (
                {"revision": sig.revision, "signed_at": sig.signed_at.isoformat() if sig.signed_at else None}
                if sig else None
            )
        else:
            data["archive_signature"] = None
        return data

    @staticmethod
    async def status_counts(
        db: AsyncSession, project_id: str, start_date: Optional[str] = None, end_date: Optional[str] = None
    ) -> dict:
        """各状态日报计数（Tabs 计数）——单次 GROUP BY 聚合。

        口径铁律：与列表接口同 project scope、同日期范围、同过滤条件；
        绝不用全库计数配当前项目列表（否则 Tab 数字与列表内容对不上）。
        """
        from datetime import date as _date

        conds = [DailyLog.project_id == _norm_uuid(project_id)]
        if start_date:
            conds.append(DailyLog.date >= _date.fromisoformat(start_date[:10]))
        if end_date:
            conds.append(DailyLog.date <= _date.fromisoformat(end_date[:10]))
        rows = await db.execute(
            select(DailyLog.status, func.count()).where(*conds).group_by(DailyLog.status)
        )
        counts = {"all": 0}
        for status, cnt in rows.all():
            key = status.value if hasattr(status, "value") else str(status)
            counts[key] = cnt
            counts["all"] += cnt
        for key in ("draft", "returned", "pending_review", "submitted"):
            counts.setdefault(key, 0)
        return counts

    @staticmethod
    async def update_daily_log(log_id: str, data: DailyLogUpdate, user_id: str, db: AsyncSession) -> dict:
        async with _transition_savepoint(db):
            return await DailyLogService._update_daily_log(log_id, data, user_id, db)

    @staticmethod
    async def _update_daily_log(log_id: str, data: DailyLogUpdate, user_id: str, db: AsyncSession) -> dict:
        """更新日报"""
        result = await db.execute(
            select(DailyLog).options(selectinload(DailyLog.field_values)).where(DailyLog.id == log_id)
        )
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")

        if log.status not in (DailyLogStatus.draft, DailyLogStatus.returned):
            raise ValidationException("当前状态不允许编辑")
        if any(field in data.model_fields_set and getattr(data, field) is None for field in ("date", "workpoint_id")):
            raise ValidationException("施工日期与部位不能为空")

        if "workpoint_id" in data.model_fields_set:
            from app.models.workpoint import Workpoint
            target = await db.get(Workpoint, data.workpoint_id)
            if target is None or _norm_uuid(target.project_id) != _norm_uuid(log.project_id):
                raise ForbiddenException("施工部位不属于日报项目")

        # 版本留痕：编辑前保存当前内容快照（交工资料历史可查）
        from app.models.daily_log import DailyLogVersion
        db.add(DailyLogVersion(
            daily_log_id=log.id,
            version=log.version,
            data=json.dumps(_log_content_dict(log), ensure_ascii=False),
            created_by=user_id,
        ))

        for field in ["date", "workpoint_id", "weather", "crew", "construction_part", "process",
                       "personnel", "machinery", "materials", "completion", "issues", "next_day_plan",
                       "personnel_count", "machinery_count", "quantity_done", "quantity_unit",
                       "completion_percent", "daily_output_value"]:
            value = getattr(data, field, None)
            if field in data.model_fields_set:
                # 单位写法归一到标准词表（m3 / 立方米 / M3 → m³），否则累计口径会散
                if field == "quantity_unit":
                    value = normalize_unit(value)
                setattr(log, field, value)

        if "work_task_id" in data.model_fields_set:
            log.work_task_id = data.work_task_id
        bound_ids = (await db.execute(select(DailyLogImage.image_id).where(DailyLogImage.daily_log_id == log.id))).scalars().all()
        await _validate_image_bindings(log, [str(i) for i in bound_ids], db)
        task = await DailyFactService.validate_task(db, log)
        if data.field_values is not None:
            await _sync_field_values(log, data.field_values, db)

        # BOQ 认价：分项有单价时，产值按当前工程量×单价自动重算（权威口径，防手填勾稽断裂）
        from app.models.workpoint import Workpoint
        wp = (await db.execute(select(Workpoint).where(Workpoint.id == log.workpoint_id))).scalar_one_or_none()
        if task is not None:
            log.daily_output_value = _auto_output_value(log.quantity_done, task.unit_price)
        elif wp and wp.unit_price is not None and log.quantity_done is not None:
            log.daily_output_value = _auto_output_value(log.quantity_done, wp.unit_price)

        log.version += 1
        log.revision_number = int(log.revision_number or 1) + 1
        log.confirmed_facts = None
        await db.flush()

        # 这里不需要补签：状态机只允许 draft/returned 编辑（见上方校验），
        # 已批准日报的**内容字段**无法经本接口改动，因此留底签名不受影响。
        # 唯一能动的证据是绑/解绑影像，那道闸门在 bind_images / unbind_image 里。

        await DailyLogService._log_operation(db, str(log.id), "update", user_id, "编辑日报")
        return _log_to_dict(log)

    @staticmethod
    async def delete_daily_log(log_id: str, db: AsyncSession) -> None:
        """删除日报（证据链保护：审核中/已批准日报禁止物理删除，阶段 5 日报专项）

        ⚠️ 事故教训同影像：判断用 DailyLogStatus 枚举对象，禁止裸字符串。
        """
        result = await db.execute(
            select(DailyLog).options(selectinload(DailyLog.field_values)).where(DailyLog.id == log_id)
        )
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
        if log.status == DailyLogStatus.pending_review:
            raise ForbiddenException(
                "该日报正在复核中，不能删除；请先由复核人退回后再处理"
            )
        if log.status == DailyLogStatus.submitted:
            raise ForbiddenException(
                "该日报已批准，属正式施工记录（含留底签名），禁止删除；如需纠错请走更正流程"
            )
        # returned（2026-09-22 实测裁决）：删除会级联抹掉审核轨迹（operation_logs 中
        # 的提交/退回记录、退回原因、退回人、时间），导致"曾提交并被退回"不可追溯。
        # 按证据链原则：禁止普通物理删除。日报本身可编辑并重新提交，无删除必要。
        if log.status == DailyLogStatus.returned:
            raise ForbiddenException(
                "该日报曾提交审核并被退回，删除会丢失审核轨迹；请直接修改后重新提交，"
                "如需作废请联系管理员"
            )
        await db.delete(log)
        await db.flush()

    @staticmethod
    async def submit_daily_log(log_id: str, user_id: str, db: AsyncSession) -> dict:
        """提交复核（draft → pending_review）"""
        result = await db.execute(
            select(DailyLog).options(selectinload(DailyLog.field_values)).where(DailyLog.id == log_id)
        )
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
        if log.status not in (DailyLogStatus.draft, DailyLogStatus.returned):
            raise ValidationException("当前状态不允许提交")

        await _validate_required_fields(log, db)
        readiness = await DailyLogService.get_readiness(log_id, db)
        if not readiness["ready"]:
            raise ValidationException("日报尚未形成完整证据闭环：" + "；".join(readiness["missing"]))

        await DailyFactService.validate_task(db, log)
        DailyFactService.confirm(log, user_id)
        log.status = DailyLogStatus.pending_review
        log.submitted_at = utcnow_naive()
        log.submitted_by = user_id  # 复核签名（编制→复核）
        await db.flush()

        await DailyLogService._log_operation(db, str(log.id), "submit", user_id, "提交复核")
        return _log_to_dict(log)

    @staticmethod
    async def approve_daily_log(
        log_id: str, user_id: str, db: AsyncSession, expected_version: Optional[int] = None
    ) -> dict:
        async with _transition_savepoint(db):
            return await DailyLogService._approve_daily_log(log_id, user_id, db, expected_version)

    @staticmethod
    async def _approve_daily_log(
        log_id: str, user_id: str, db: AsyncSession, expected_version: Optional[int] = None
    ) -> dict:
        """审核通过（pending_review → submitted）

        expected_version：复核台展示该条时的版本。若期间被合法修订（version 变化），
        说明复核人看到的不是当前内容，直接报冲突而不是照旧批准。
        """
        result = await db.execute(select(DailyLog).where(DailyLog.id == log_id))
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
        if log.status != DailyLogStatus.pending_review:
            raise ValidationException("当前状态不允许审核")
        if _norm_uuid(log.created_by) == _norm_uuid(user_id):
            raise ForbiddenException("编制人不能批准自己的日报，请由独立复核人批准")
        if expected_version is not None and int(log.version or 1) != int(expected_version):
            raise ConflictException(
                "该日报在你复核期间已被修改（版本已变化），请刷新后按最新内容重新复核"
            )

        from app.services.project_configuration import reference as configuration_reference
        approval_rule = await configuration_reference(db, str(log.project_id), 'approval', log.created_at)
        approved_people = (approval_rule['payload'] or {}).get('daily_approver_ids', [])
        if approved_people and str(user_id) not in approved_people:
            raise ForbiddenException('此日报创建时生效的项目规则未指定当前审批人')

        # 审批端再次执行门禁，避免历史待复核日报或绕过前端的请求进入数据资产。
        readiness = await DailyLogService.get_readiness(log_id, db)
        if not readiness["ready"]:
            raise ValidationException("日报证据不完整，不能审核通过：" + "；".join(readiness["missing"]))

        # ⚠️ 并发安全（复核台专项 2026-09-22 实测 P1）：两个复核人同时点批准时，
        # 上面的"读状态→判断"是 check-then-act，两人都会通过判断并各自写一条 approve 日志、
        # 后者还覆盖 approved_by（审计归属错误）。改为**状态条件更新**：只有仍处于
        # pending_review 的那一次能命中（rowcount=1），其余明确失败。
        from sqlalchemy import update as _sa_update

        approved_at = utcnow_naive()
        # CAS 只改「状态 + 审批时间」（不含外键列）：Core UPDATE 会绕过 StrSafeUUID 的
        # 落库形态转换（SQLite 32hex / PG uuid），直接写外键字符串会触发 FK 失败。
        # 外键列随后用 ORM 赋值补写（同一事务、同一行、由唯一赢家完成）。
        cas = await db.execute(
            _sa_update(DailyLog)
            .where(DailyLog.id == log.id, DailyLog.status == DailyLogStatus.pending_review, DailyLog.version == log.version)
            .values(status=DailyLogStatus.submitted, approved_at=approved_at)
        )
        if cas.rowcount == 0:
            raise ValidationException(
                "该日报已被其他复核人处理（可能已批准或已退回），请刷新队列后重试"
            )
        log.status = DailyLogStatus.submitted
        log.approved_by = user_id  # 批准签名（复核→批准）；ORM 负责落库形态转换
        log.approved_at = approved_at
        # 产值在此刻才进入统计（幂等）：仅当尚未发布时置位，保留首次发布时间与发布人
        if log.output_value_published_at is None:
            log.output_value_published_at = approved_at
            log.output_value_published_by = user_id
        await db.flush()

        await DailyFactService.freeze_observations(db, log)
        entry = await DailyFactService.publish(db, log, user_id)

        # 内容留底签名：批准这一刻的状态被哈希锁定，此后任何改动都能被检出。
        # 放在 flush 之后 —— 哈希要覆盖影像绑定清单，必须等关联写完。
        signature = await ArchiveService.sign(db, log, user_id, note="审核通过")

        await DailyLogService._log_operation(db, str(log.id), "approve", user_id, "审核通过" + (f"；审批配置={approval_rule['id']}；版本={approval_rule['version']}" if approval_rule['id'] else "；审批配置=既有平台规则"))
        await _notify_daily(db, log, "approve")
        result = _log_to_dict(log)
        result["signature"] = signature
        result["actual_entry_id"] = str(entry.id) if entry else None
        result["actual_state"] = "published" if entry else ("quantity_unknown" if log.quantity_done is None else "task_unbound")
        return result

    # 复制上一条日报时带出的字段：只带"每天都在的东西"，当日实绩一律不带
    COPY_FIELDS = (
        "weather", "crew", "construction_part", "process",
        "personnel", "machinery", "next_day_plan", "quantity_unit",
    )
    # 明确不复制：completion（当日完成情况）、issues（当日问题）、materials（当日用量）、
    # quantity_done / completion_percent / daily_output_value（当日实绩）——
    # 复制这些会把昨天的产值和工程量算到今天，比让现场多填两格危险得多。

    @staticmethod
    async def copy_from_previous(log_id: str, db: AsyncSession) -> dict:
        """复制同一分项上一条日报的常用字段（工程内容连续的常见场景）。

        连续施工时技术员每天重填天气/部位/工序/班组/机械/次日计划，
        这里只带出这些"每天都在"的字段，当日实绩（完成情况、工程量、产值、问题）留空待填。
        """
        log = (await db.execute(select(DailyLog).where(DailyLog.id == log_id))).scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")

        previous = (
            await db.execute(
                select(DailyLog)
                .where(
                    DailyLog.workpoint_id == log.workpoint_id,
                    DailyLog.date < log.date,
                )
                .order_by(DailyLog.date.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if not previous:
            raise ValidationException("该分项在此日期之前没有可复制的日报")

        copied = []
        for field in DailyLogService.COPY_FIELDS:
            value = getattr(previous, field, None)
            if value not in (None, ""):
                setattr(log, field, value)
                copied.append(field)
        log.version += 1
        await db.flush()
        logger.info("日报 %s 复制自 %s（%s）", log_id, previous.id, previous.date)
        return {
            "copied_fields": copied,
            "source_date": previous.date.isoformat() if previous.date else None,
            "source_id": str(previous.id),
            "log": _log_to_dict(log),
        }

    @staticmethod
    async def convert_issue_to_tracking(log_id: str, data, user_id: str, db: AsyncSession) -> dict:
        """把日报"现场问题"登记为问题台账条目。

        日报里的 issues 原本只是纯文本，问题台账要在另一个页面手工再录一遍——
        双录入的结果就是现场问题永远进不了整改闭环。这里做单向转换并回链来源日报，
        幂等：同一日报重复点只返回已存在的条目，不产生重复问题。
        """
        from app.models.issue import Issue, IssueStatus

        log = (await db.execute(select(DailyLog).where(DailyLog.id == log_id))).scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
        text = (log.issues or "").strip()
        if not text or text in ("无", "无。", "无问题", "-", "—"):
            raise ValidationException("该日报没有记录现场问题，无需登记")

        existing = (
            await db.execute(select(Issue).where(Issue.daily_log_id == log.id))
        ).scalars().first()
        if existing:
            return {
                "issue_id": str(existing.id), "created": False,
                "title": existing.title, "status": existing.status.value,
            }

        issue = Issue(
            project_id=log.project_id,
            workpoint_id=log.workpoint_id,
            daily_log_id=log.id,
            title=text[:200],
            category=getattr(data, "category", None),
            risk_level=getattr(data, "risk_level", None) or "medium",
            responsibility=getattr(data, "responsibility", None) or log.crew,
            deadline=getattr(data, "deadline", None),
            status=IssueStatus.open,
            created_by=user_id,
        )
        db.add(issue)
        await db.flush()
        logger.info("日报 %s 的现场问题已登记为台账条目 %s", log_id, issue.id)
        return {"issue_id": str(issue.id), "created": True, "title": issue.title, "status": issue.status.value}

    @staticmethod
    async def get_readiness(log_id: str, db: AsyncSession) -> dict:
        """返回日报进入正式数据资产前的闭环检查结果。"""
        log = (await db.execute(select(DailyLog).where(DailyLog.id == log_id))).scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")

        image_count = int((await db.execute(
            select(func.count()).select_from(DailyLogImage).where(DailyLogImage.daily_log_id == log.id)
        )).scalar() or 0)
        missing = _readiness_missing(log, image_count)
        from app.services.collection_report_rules import daily_requirements
        rule_reference, rule_missing = await daily_requirements(db, log, image_count)
        missing.extend(rule_missing)
        try:
            await DailyFactService.validate_task(db, log)
            await DailyFactService.validate_observations(db, log)
        except (ValidationException, ConflictException, ForbiddenException, NotFoundException) as exc:
            missing.append(exc.message)
        ledger_missing = []
        if not log.work_task_id:
            ledger_missing.append("尚未绑定施工任务")
        if log.quantity_done is None:
            ledger_missing.append("完成工程量未知；完成度不替代工程量")
        if not normalize_unit(log.quantity_unit):
            ledger_missing.append("缺少计量单位")

        return {
            "ready": not missing,
            "missing": missing,
            "image_count": image_count,
            "statistics_ready": not any(item in missing for item in _STATS_CRITICAL_MISSING),
            "ledger_ready": not missing and not ledger_missing,
            "ledger_missing": ledger_missing,
            "rule_reference": rule_reference,
        }

    @staticmethod
    async def correct_approval(
        log_id: str, reason: str, user_id: str, db: AsyncSession
    ) -> dict:
        async with _transition_savepoint(db):
            return await DailyLogService._correct_approval(log_id, reason, user_id, db)

    @staticmethod
    async def _correct_approval(
        log_id: str, reason: str, user_id: str, db: AsyncSession
    ) -> dict:
        """正式更正：撤回一次已批准的正式记录（白总裁决 2026-09-23）。

        适用：误批准、批准后发现事实错误等。**绝不删除历史**：
        - 原 approved_by / approved_at 保留（原批准人、原批准时间可追溯）；
        - approve operation_log 保留；原 ArchiveSignature(revision) 保留；
        - 本次更正写入 operation_log（含更正原因与原批准信息）；
        - 若更正同时修正了业务内容，留底签名会以**新 revision** 追加（历史不覆盖）；
          内容未变时不虚增 revision（sign 幂等，如实返回）。
        - output_value_published_at 清空 → 统计口径恢复（产值不再计入已发布聚合）。
        目标状态：submitted → returned（需重新提交复核）。
        """
        if not reason or not reason.strip():
            raise ValidationException("更正必须填写原因（将写入审计轨迹）")
        result = await db.execute(select(DailyLog).where(DailyLog.id == _norm_uuid(log_id)))
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
        if log.status != DailyLogStatus.submitted:
            raise ValidationException("只有已批准的日报才能更正（当前状态不允许）")
        if await ArchiveService.get_latest(db, "daily_log", str(log.id)):
            await DailyLogService._assert_approved_content_intact(db, log)

        # 记录更正前事实（用于审计备注，也证明未被篡改）
        prev_approved_by = str(log.approved_by) if log.approved_by else None
        prev_approved_at = log.approved_at.isoformat() if log.approved_at else None
        prev_published_at = log.output_value_published_at.isoformat() if log.output_value_published_at else None

        # 状态条件更新（CAS）：并发下只有一次能命中，避免与其它复核动作互相覆盖
        from sqlalchemy import update as _sa_update
        cas = await db.execute(
            _sa_update(DailyLog)
            .where(DailyLog.id == log.id, DailyLog.status == DailyLogStatus.submitted, DailyLog.version == log.version)
            .values(status=DailyLogStatus.returned)
        )
        if cas.rowcount == 0:
            raise ValidationException("该日报状态已被其它操作变更，请刷新后重试")

        log.status = DailyLogStatus.returned
        # 统计口径恢复：不再计入已发布产值；发布人/批准人/批准时间均保留为历史
        log.output_value_published_at = None
        log.version += 1
        log.revision_number = int(log.revision_number or 1) + 1
        log.confirmed_facts = None
        await db.flush()
        report_impacts = []
        reversals = await DailyFactService.reverse_log(db, log, reason=reason, actor_id=user_id,
                                                     report_impacts=report_impacts)

        # 留底演进：内容若已修正则追加新 revision（不覆盖 rev1）；内容未变则如实不新增
        signature = await ArchiveService.sign(db, log, user_id, note=f"正式更正：{reason[:60]}")

        await DailyLogService._log_operation(
            db, str(log.id), "correct_approval", user_id,
            f"更正原因: {reason}｜原批准人={prev_approved_by}｜原批准时间={prev_approved_at}"
            f"｜原产值发布={prev_published_at}",
        )
        data = _log_to_dict(log)
        data["correction"] = {
            "reason": reason,
            "prev_approved_by": prev_approved_by,
            "prev_approved_at": prev_approved_at,
            "prev_published_at": prev_published_at,
            "signature": signature,
            "reversal_ids": reversals,
            "report_impacts": report_impacts,
        }
        return data

    @staticmethod
    async def return_daily_log(
        log_id: str, reason: str, user_id: str, db: AsyncSession, expected_version: Optional[int] = None
    ) -> dict:
        async with _transition_savepoint(db):
            return await DailyLogService._return_daily_log(log_id, reason, user_id, db, expected_version)

    @staticmethod
    async def _return_daily_log(
        log_id: str, reason: str, user_id: str, db: AsyncSession, expected_version: Optional[int] = None
    ) -> dict:
        """退回修改（pending_review → returned）"""
        result = await db.execute(select(DailyLog).where(DailyLog.id == log_id))
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
        if log.status != DailyLogStatus.pending_review:
            raise ValidationException("当前状态不允许退回")
        if expected_version is not None and int(log.version or 1) != int(expected_version):
            raise ConflictException(
                "该日报在你复核期间已被修改（版本已变化），请刷新后按最新内容重新复核"
            )

        # ⚠️ 并发安全（同上）：退回也用状态条件更新 —— 防止 A 已批准后 B 的旧页面仍能退回
        from sqlalchemy import update as _sa_update2

        cas2 = await db.execute(
            _sa_update2(DailyLog)
            .where(DailyLog.id == log.id, DailyLog.status == DailyLogStatus.pending_review, DailyLog.version == log.version)
            .values(status=DailyLogStatus.returned)
        )
        if cas2.rowcount == 0:
            raise ValidationException(
                "该日报已被其他复核人处理（可能已批准或已退回），请刷新队列后重试"
            )
        log.status = DailyLogStatus.returned
        # 退回 = 撤回该笔产值（清空发布标记），否则被退回的日报产值仍留在统计里
        log.output_value_published_at = None
        log.output_value_published_by = None
        await db.flush()

        await DailyLogService._log_operation(db, str(log.id), "return", user_id, f"退回原因: {reason}")
        await _notify_daily(db, log, "return", reason)
        return _log_to_dict(log)

    @staticmethod
    async def _assert_approved_content_intact(db: AsyncSession, log: DailyLog) -> None:
        """已批准日报在**被修改之前**必须自证清白，否则拒绝本次修改。

        ⚠️ 这道闸门是必需的，不是多余的保险：
        若只做"改完再补一条修订签名"，那么**先绕过系统改库、再触发任意一次合法操作**
        （哪怕只是补绑一张影像）就会把被篡改的内容重新签成新版本 —— 篡改被洗白。
        所以在动任何字段之前先重算哈希比对：不一致说明有人绕过服务层改了内容，
        此时拒绝继续操作并如实报出，而不是顺手把脏内容签成"最新版"。
        """
        if log.status != DailyLogStatus.submitted:
            return
        verification = await ArchiveService.verify(db, log)
        if verification["status"] == "tampered":
            raise ValidationException(
                "该日报内容与留底签名不一致（已被检出改动），已阻止本次修改。"
                "请先核实改动来源并恢复内容后再操作。"
            )

    @staticmethod
    async def _resign_if_approved(
        db: AsyncSession, log: DailyLog, user_id: Optional[str], note: str
    ) -> None:
        """已批准日报被合法修订时，追加一条新修订签名（历史签名不覆盖）。

        设计意图：留底签名的威胁模型是「**绕过系统直接改库**」。
        凡通过服务层的合法修订（补影像、改描述），都由系统自己追加修订号，
        校验时仍为 intact，但**修订链把这次改动记录在案**（谁、何时、第几版）。
        只有未经服务层的改动才会让最新哈希对不上 → 报 tampered。

        调用前提：进入本函数前必须先过 `_assert_approved_content_intact`，
        否则等于给篡改内容盖章。
        """
        if log.status != DailyLogStatus.submitted:
            return
        await ArchiveService.sign(db, log, user_id, note=note)

    @staticmethod
    async def bind_images(
        log_id: str, image_ids: List[str], db: AsyncSession, user_id: Optional[str] = None
    ) -> None:
        """绑定影像"""
        log = (await db.execute(select(DailyLog).where(DailyLog.id == log_id))).scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
        # 审核中禁止变更影像证据（内容静默变化 → 复核人看到的多半不是他要批的东西）
        if log.status == DailyLogStatus.pending_review:
            raise ForbiddenException(
                "该日报正在复核中，影像证据不能变更；如需修改请先由复核人退回"
            )
        # 已批准 = 正式冻结（白总裁决 2026-09-22）：复核人批准时看到的证据集合必须冻结。
        # 重新签名 ≠ 允许批准后继续修改正式证据；普通 CRUD 一律不得改变批准事实。
        # 未来更正走专门「更正/修订流程」（可复用 _assert_approved_content_intact + 重新签名能力）。
        if log.status == DailyLogStatus.submitted:
            raise ForbiddenException(
                "该日报已批准，正式证据已冻结。如需更正，请走日报更正流程。"
            )
        unassigned = await _validate_image_bindings(log, image_ids, db)
        # 拍照时未选分项的影像，绑定后归属到本日报的分项
        for image in unassigned:
            image.workpoint_id = log.workpoint_id
        for img_id in image_ids:
            # 检查是否已绑定
            existing = await db.execute(
                select(DailyLogImage).where(
                    and_(DailyLogImage.daily_log_id == log_id, DailyLogImage.image_id == img_id)
                )
            )
            if not existing.scalar_one_or_none():
                assoc = DailyLogImage(daily_log_id=log_id, image_id=img_id)
                db.add(assoc)
        await db.flush()
        # 已批准日报补证据 → 追加修订签名（否则校验会误报"被篡改"）
        await DailyLogService._resign_if_approved(db, log, user_id, note=f"补绑影像 {len(image_ids)} 张")

    @staticmethod
    async def unbind_image(
        log_id: str, image_id: str, db: AsyncSession, user_id: Optional[str] = None
    ) -> None:
        """解绑影像"""
        result = await db.execute(select(DailyLog).where(DailyLog.id == log_id))
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
        # 审核中禁止解绑（同 bind_images：审核期间证据集不得静默变化）
        if log.status == DailyLogStatus.pending_review:
            raise ForbiddenException(
                "该日报正在复核中，影像证据不能变更；如需修改请先由复核人退回"
            )
        # 已批准 = 正式冻结（同 bind_images）
        if log.status == DailyLogStatus.submitted:
            raise ForbiddenException(
                "该日报已批准，正式证据已冻结。如需更正，请走日报更正流程。"
            )
        result = await db.execute(
            select(DailyLogImage).where(
                and_(DailyLogImage.daily_log_id == log_id, DailyLogImage.image_id == image_id)
            )
        )
        assoc = result.scalar_one_or_none()
        if assoc:
            await db.delete(assoc)
            await db.flush()
        await DailyLogService._resign_if_approved(db, log, user_id, note="解绑影像")

    @staticmethod
    async def get_bound_images(log_id: str, db: AsyncSession) -> List[dict]:
        """获取日报绑定的影像"""
        result = await db.execute(
            select(SiteImage)
            .join(DailyLogImage, DailyLogImage.image_id == SiteImage.id)
            .where(DailyLogImage.daily_log_id == log_id)
        )
        images = result.scalars().all()
        return [
            {
                "id": str(img.id),
                "original_filename": img.original_filename,
                "recognition_status": img.recognition_status.value if img.recognition_status else "pending",
                "capture_time": img.capture_time.isoformat() if img.capture_time else None,
            }
            for img in images
        ]

    @staticmethod
    async def list_versions(log_id: str, db: AsyncSession) -> List[dict]:
        """日报历史版本（留痕，可回看）"""
        from app.models.daily_log import DailyLogVersion
        result = await db.execute(
            select(DailyLogVersion)
            .where(DailyLogVersion.daily_log_id == log_id)
            .order_by(DailyLogVersion.version.desc())
        )
        return [
            {
                "id": str(v.id),
                "version": v.version,
                "data": json.loads(v.data) if v.data else {},
                "created_by": str(v.created_by) if v.created_by else None,
                "created_at": v.created_at.isoformat() if v.created_at else None,
            }
            for v in result.scalars().all()
        ]

    @staticmethod
    async def _log_operation(db: AsyncSession, entity_id: str, action: str, operator_id: str, remark: str) -> None:
        """记录操作日志"""
        log = OperationLog(
            entity_type="daily_log",
            entity_id=entity_id,
            action=action,
            operator_id=operator_id,
            remark=remark,
        )
        db.add(log)
        await db.flush()


def _log_to_dict(log: DailyLog, image_count: int = 0, workpoint_name: Optional[str] = None) -> dict:
    """DailyLog 转 dict

    workpoint_name 由调用方批量补齐（列表页一次 IN 查询，避免 N+1）：
    日报在任何列表里都必须能一眼看出"属于哪个分项"，否则草稿阶段
    （construction_part / process 尚空）会显示成一串认不出的记录。
    """
    return {
        "id": str(log.id),
        "project_id": str(log.project_id) if log.project_id else None,
        "date": log.date.isoformat() if log.date else None,
        "workpoint_id": str(log.workpoint_id),
        "work_task_id": str(log.work_task_id) if log.work_task_id else None,
        "ai_observation_refs": log.ai_observation_refs or [],
        "confirmed_facts": log.confirmed_facts,
        "workpoint_name": workpoint_name,
        "weather": log.weather,
        "crew": log.crew,
        "construction_part": log.construction_part,
        "process": log.process,
        "personnel": log.personnel,
        "machinery": log.machinery,
        "materials": log.materials,
        "completion": log.completion,
        "issues": log.issues,
        "next_day_plan": log.next_day_plan,
        # 结构化数据字段（产值汇集与周月报汇总用）
        "personnel_count": log.personnel_count,
        "machinery_count": log.machinery_count,
        "quantity_done": float(log.quantity_done) if log.quantity_done is not None else None,
        "quantity_unit": log.quantity_unit,
        "completion_percent": log.completion_percent,
        "daily_output_value": float(log.daily_output_value) if log.daily_output_value is not None else None,
        "template_id": str(log.template_id) if log.template_id else None,
        "template_version": log.template_version,
        "template_snapshot": log.template_snapshot,
        "field_values": {v.field_key: _field_value_to_python(v) for v in log.__dict__.get("field_values", [])},
        "status": log.status.value if log.status else "draft",
        "created_by": str(log.created_by),
        "version": log.version,
        # 来源种类（R13）：展示与筛选共用同一份定义，未知不等于伪造
        "source_kind": source_kind_meta(getattr(log, "source_kind", None))["value"],
        "source_kind_label": source_kind_meta(getattr(log, "source_kind", None))["label"],
        "counts_as_real": source_kind_meta(getattr(log, "source_kind", None))["counts_as_real"],
        "revision_number": getattr(log, "revision_number", None) or 1,
        "image_count": image_count,
        "ai_generated": bool(log.ai_generated) if hasattr(log, 'ai_generated') else False,
        "created_at": log.created_at.isoformat() if log.created_at else None,
        "updated_at": log.updated_at.isoformat() if log.updated_at else None,
        "submitted_at": log.submitted_at.isoformat() if log.submitted_at else None,
        "submitted_by": str(log.submitted_by) if log.submitted_by else None,
        "approved_by": str(log.approved_by) if log.approved_by else None,
        "approved_at": log.approved_at.isoformat() if log.approved_at else None,
    }
