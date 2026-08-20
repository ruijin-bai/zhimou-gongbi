"""DailyLogService — 日报 CRUD + 状态流转 + 影像绑定"""
import json
import logging
import re
from datetime import date as date_type, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, List, Optional

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundException, ValidationException
from app.models.daily_log import DailyLog, DailyLogFieldValue, DailyLogImage, DailyLogStatus
from app.models.image import SiteImage
from app.models.operation_log import OperationLog
from app.schemas.daily_log import DailyLogCreate, DailyLogUpdate
from app.services.recognition_service import RecognitionService
from app.services.template_service import TemplateService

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
    """从材料/完成文本解析「数值 单位」，返回 (quantity, unit) 或 (None, None)"""
    if not text:
        return None, None
    m = _QTY_RE.search(text)
    if m:
        return float(m.group(1)), m.group(2)
    return None, None


def _auto_output_value(quantity_done, unit_price):
    """BOQ 认价：产值 = 工程量 × 单价（有单价时作为权威口径，覆盖手填产值）"""
    if quantity_done is not None and unit_price:
        return round(float(quantity_done) * float(unit_price), 2)
    return None


def _log_content_dict(log) -> dict:
    """日报内容快照（版本留痕用）"""
    return {
        "date": log.date.isoformat() if log.date else None,
        "workpoint_id": str(log.workpoint_id) if log.workpoint_id else None,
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


async def _validate_image_bindings(log: DailyLog, image_ids: List[str], db: AsyncSession) -> None:
    """日报证据必须属于同一项目、同一分项和同一施工日期。"""
    if not image_ids:
        return
    unique_ids = list(dict.fromkeys(str(image_id) for image_id in image_ids))
    images = (await db.execute(select(SiteImage).where(SiteImage.id.in_(unique_ids)))).scalars().all()
    found = {str(image.id) for image in images}
    missing = [image_id for image_id in unique_ids if image_id not in found]
    if missing:
        raise ValidationException(f"影像不存在或已被删除：{', '.join(missing)}")

    for image in images:
        if str(image.project_id) != str(log.project_id):
            raise ValidationException("日报只能绑定本项目影像")
        if image.workpoint_id and str(image.workpoint_id) != str(log.workpoint_id):
            raise ValidationException("日报只能绑定当前分部分项影像")
        evidence_time = image.capture_time or image.created_at
        if evidence_time and log.date and evidence_time.date() != log.date:
            raise ValidationException("日报只能绑定施工日期当天的影像")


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
    ) -> dict:
        """日报列表（分页+筛选）"""
        query = select(DailyLog).order_by(DailyLog.date.desc())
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
        items = [_log_to_dict(log, img_counts.get(str(log.id), 0)) for log in logs]

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    @staticmethod
    async def create_daily_log(data: DailyLogCreate, user_id: str, db: AsyncSession) -> dict:
        """创建日报草稿"""
        # 查询分部分项获取 project_id
        from app.models.workpoint import Workpoint
        wp_result = await db.execute(select(Workpoint).where(Workpoint.id == data.workpoint_id))
        workpoint = wp_result.scalar_one_or_none()
        if not workpoint:
            raise NotFoundException("分部分项不存在")
        template_id, template_version, template_snapshot = await _template_snapshot(workpoint.project_id, db)

        log = DailyLog(
            project_id=workpoint.project_id,
            date=data.date,
            workpoint_id=data.workpoint_id,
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
            quantity_unit=data.quantity_unit,
            completion_percent=data.completion_percent,
            template_id=template_id,
            template_version=template_version,
            template_snapshot=template_snapshot,
            status=DailyLogStatus.draft,
            created_by=user_id,
            version=1,
        )
        # BOQ 认价：分部分项有单价时产值=工程量×单价自动算（权威口径）；无单价则用技术员手填
        auto_val = _auto_output_value(data.quantity_done, workpoint.unit_price)
        log.daily_output_value = auto_val if auto_val is not None else data.daily_output_value
        db.add(log)
        await db.flush()
        await _sync_field_values(log, data.field_values, db)

        # 绑定影像
        if data.image_ids:
            await _validate_image_bindings(log, data.image_ids, db)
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
    ) -> dict:
        """根据识别结果生成日报草稿"""
        # 获取聚合识别结果
        draft_data = await RecognitionService.generate_daily_log_draft(image_ids, db)

        # 从识别文本解析结构化数量（"施工组8人"→8；"挖掘机×2"→2；材料"500 m³"→工程量）
        personnel_count = _parse_personnel_count(draft_data.get("personnel"))
        machinery_count = _parse_machinery_count(draft_data.get("machinery"))
        qty, qty_unit = _parse_quantity(draft_data.get("materials") or draft_data.get("completion") or draft_data.get("process"))

        # 查询分部分项获取 project_id
        from app.models.workpoint import Workpoint
        wp_result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        workpoint = wp_result.scalar_one_or_none()
        project_id = workpoint.project_id if workpoint else None
        template_id, template_version, template_snapshot = await _template_snapshot(project_id, db)

        log = DailyLog(
            project_id=project_id,
            date=date,
            workpoint_id=workpoint_id,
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
                "construction_part": draft_data.get("construction_part"),
                "process": draft_data.get("process"),
                "personnel": draft_data.get("personnel"),
                "machinery": draft_data.get("machinery"),
                "materials": draft_data.get("materials"),
                "completion": draft_data.get("completion"),
                "issues": draft_data.get("issues"),
            },
        )
        # BOQ 认价：分部分项有单价时产值=工程量×单价（从识别文本解析出的工程量）
        if workpoint and workpoint.unit_price and qty is not None:
            log.daily_output_value = _auto_output_value(qty, workpoint.unit_price)
        db.add(log)
        await db.flush()

        # 绑定影像
        await _validate_image_bindings(log, image_ids, db)
        for img_id in image_ids:
            assoc = DailyLogImage(daily_log_id=log.id, image_id=img_id)
            db.add(assoc)
        await db.flush()

        await DailyLogService._log_operation(db, str(log.id), "create", user_id, "AI识别结果生成日报草稿")

        logger.info("AI生成日报草稿: %s, 影像数=%d", log.date, len(image_ids))
        return _log_to_dict(log, len(image_ids))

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
        data["images"] = [
            {
                "id": str(assoc.image.id),
                "original_filename": assoc.image.original_filename,
                "recognition_status": assoc.image.recognition_status.value if assoc.image.recognition_status else "pending",
            }
            for assoc in log.images
        ]
        return data

    @staticmethod
    async def update_daily_log(log_id: str, data: DailyLogUpdate, user_id: str, db: AsyncSession) -> dict:
        """更新日报"""
        result = await db.execute(
            select(DailyLog).options(selectinload(DailyLog.field_values)).where(DailyLog.id == log_id)
        )
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")

        if log.status not in (DailyLogStatus.draft, DailyLogStatus.returned):
            raise ValidationException("当前状态不允许编辑")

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
            if value is not None:
                setattr(log, field, value)

        if data.field_values is not None:
            await _sync_field_values(log, data.field_values, db)

        # BOQ 认价：分部分项有单价时，产值按当前工程量×单价自动重算（权威口径，防手填勾稽断裂）
        from app.models.workpoint import Workpoint
        wp = (await db.execute(select(Workpoint).where(Workpoint.id == log.workpoint_id))).scalar_one_or_none()
        if wp and wp.unit_price and log.quantity_done is not None:
            log.daily_output_value = _auto_output_value(log.quantity_done, wp.unit_price)

        log.version += 1
        await db.flush()

        await DailyLogService._log_operation(db, str(log.id), "update", user_id, "编辑日报")
        return _log_to_dict(log)

    @staticmethod
    async def delete_daily_log(log_id: str, db: AsyncSession) -> None:
        """删除日报"""
        result = await db.execute(
            select(DailyLog).options(selectinload(DailyLog.field_values)).where(DailyLog.id == log_id)
        )
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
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

        log.status = DailyLogStatus.pending_review
        log.submitted_at = datetime.now(timezone.utc)
        log.submitted_by = user_id  # 复核签名（编制→复核）
        await db.flush()

        await DailyLogService._log_operation(db, str(log.id), "submit", user_id, "提交复核")
        return _log_to_dict(log)

    @staticmethod
    async def approve_daily_log(log_id: str, user_id: str, db: AsyncSession) -> dict:
        """审核通过（pending_review → submitted）"""
        result = await db.execute(select(DailyLog).where(DailyLog.id == log_id))
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
        if log.status != DailyLogStatus.pending_review:
            raise ValidationException("当前状态不允许审核")

        # 审批端再次执行门禁，避免历史待复核日报或绕过前端的请求进入数据资产。
        readiness = await DailyLogService.get_readiness(log_id, db)
        if not readiness["ready"]:
            raise ValidationException("日报证据不完整，不能审核通过：" + "；".join(readiness["missing"]))

        log.status = DailyLogStatus.submitted
        log.approved_by = user_id  # 批准签名（复核→批准）
        log.approved_at = datetime.now(timezone.utc)
        await db.flush()

        await DailyLogService._log_operation(db, str(log.id), "approve", user_id, "审核通过")
        return _log_to_dict(log)

    @staticmethod
    async def get_readiness(log_id: str, db: AsyncSession) -> dict:
        """返回日报进入正式数据资产前的闭环检查结果。"""
        log = (await db.execute(select(DailyLog).where(DailyLog.id == log_id))).scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")

        missing: list[str] = []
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

        image_count = int((await db.execute(
            select(func.count()).select_from(DailyLogImage).where(DailyLogImage.daily_log_id == log.id)
        )).scalar() or 0)
        if image_count == 0:
            missing.append("至少 1 张现场影像")

        return {
            "ready": not missing,
            "missing": missing,
            "image_count": image_count,
            "statistics_ready": not any(item in missing for item in [
                "现场人数", "机械台数", "完成工程量或完成度", "工程量单位",
            ]),
        }

    @staticmethod
    async def return_daily_log(log_id: str, reason: str, user_id: str, db: AsyncSession) -> dict:
        """退回修改（pending_review → returned）"""
        result = await db.execute(select(DailyLog).where(DailyLog.id == log_id))
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
        if log.status != DailyLogStatus.pending_review:
            raise ValidationException("当前状态不允许退回")

        log.status = DailyLogStatus.returned
        await db.flush()

        await DailyLogService._log_operation(db, str(log.id), "return", user_id, f"退回原因: {reason}")
        return _log_to_dict(log)

    @staticmethod
    async def bind_images(log_id: str, image_ids: List[str], db: AsyncSession) -> None:
        """绑定影像"""
        log = (await db.execute(select(DailyLog).where(DailyLog.id == log_id))).scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")
        await _validate_image_bindings(log, image_ids, db)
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

    @staticmethod
    async def unbind_image(log_id: str, image_id: str, db: AsyncSession) -> None:
        """解绑影像"""
        result = await db.execute(
            select(DailyLogImage).where(
                and_(DailyLogImage.daily_log_id == log_id, DailyLogImage.image_id == image_id)
            )
        )
        assoc = result.scalar_one_or_none()
        if assoc:
            await db.delete(assoc)
            await db.flush()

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


def _log_to_dict(log: DailyLog, image_count: int = 0) -> dict:
    """DailyLog 转 dict"""
    return {
        "id": str(log.id),
        "project_id": str(log.project_id) if log.project_id else None,
        "date": log.date.isoformat() if log.date else None,
        "workpoint_id": str(log.workpoint_id),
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
        "image_count": image_count,
        "ai_generated": bool(log.ai_generated) if hasattr(log, 'ai_generated') else False,
        "created_at": log.created_at.isoformat() if log.created_at else None,
        "updated_at": log.updated_at.isoformat() if log.updated_at else None,
        "submitted_at": log.submitted_at.isoformat() if log.submitted_at else None,
        "submitted_by": str(log.submitted_by) if log.submitted_by else None,
        "approved_by": str(log.approved_by) if log.approved_by else None,
        "approved_at": log.approved_at.isoformat() if log.approved_at else None,
    }
