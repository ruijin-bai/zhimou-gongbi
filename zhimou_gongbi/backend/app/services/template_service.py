"""TemplateService — 日报模板管理（CRUD + 按项目匹配生效模板）"""
import logging
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException, NotFoundException, ValidationException
from app.models.daily_log_template import DailyLogTemplate
from app.schemas.daily_log_template import (
    DailyLogTemplateCreate,
    DailyLogTemplateUpdate,
)

logger = logging.getLogger(__name__)

# 默认栏目（与前端 constants.ts 的 DAILY_LOG_SECTIONS 对齐，作为全局默认模板）
DEFAULT_SECTIONS = [
    {"key": "weather", "label": "天气", "field_type": "text", "analysis_enabled": False},
    {"key": "construction_part", "label": "施工部位", "field_type": "text", "analysis_enabled": True, "aggregation": "count"},
    {"key": "process", "label": "工序内容", "field_type": "textarea", "analysis_enabled": True, "aggregation": "count"},
    {"key": "personnel", "label": "人员投入", "field_type": "textarea"},
    {"key": "machinery", "label": "机械投入", "field_type": "textarea"},
    {"key": "materials", "label": "材料使用", "field_type": "textarea"},
    {"key": "completion", "label": "完成情况", "field_type": "textarea"},
    {"key": "issues", "label": "现场问题", "field_type": "textarea", "analysis_enabled": True, "aggregation": "count"},
    {"key": "next_day_plan", "label": "次日计划", "field_type": "textarea"},
]

_FIELD_DEFAULTS = {
    "enabled": True,
    "field_type": "textarea",
    "required": False,
    "unit": None,
    "options": [],
    "aggregation": "none",
    "analysis_enabled": False,
    "ai_assist": True,
}
_FIELD_TYPES = {"text", "textarea", "number", "date", "select", "multiselect", "boolean"}
_AGGREGATIONS = {"none", "sum", "avg", "latest", "count"}


def normalize_fields(fields: Optional[list]) -> list:
    """兼容历史简版栏目，并将其规范为完整字段定义。"""
    normalized = []
    for raw in fields or DEFAULT_SECTIONS:
        item = {**_FIELD_DEFAULTS, **raw}
        item["options"] = list(item.get("options") or [])
        if item["field_type"] not in _FIELD_TYPES:
            raise ValidationException(f"字段 {item.get('label', item.get('key', ''))} 的类型无效")
        if item["aggregation"] not in _AGGREGATIONS:
            raise ValidationException(f"字段 {item.get('label', item.get('key', ''))} 的汇总口径无效")
        if item["field_type"] in {"select", "multiselect"} and not item["options"]:
            raise ValidationException(f"字段 {item.get('label', item.get('key', ''))} 请配置选项")
        normalized.append(item)
    keys = [item.get("key") for item in normalized]
    if len(set(keys)) != len(keys):
        raise ValidationException("同一模板内字段编码不能重复")
    return normalized


class TemplateService:
    @staticmethod
    async def list_templates(db: AsyncSession, include_inactive: bool = False) -> List[dict]:
        query = select(DailyLogTemplate).order_by(DailyLogTemplate.created_at.desc())
        if not include_inactive:
            query = query.where(DailyLogTemplate.is_active.is_(True))
        result = await db.execute(query)
        return [_template_to_dict(t) for t in result.scalars().all()]

    @staticmethod
    async def get_template(template_id: str, db: AsyncSession) -> dict:
        result = await db.execute(select(DailyLogTemplate).where(DailyLogTemplate.id == template_id))
        tpl = result.scalar_one_or_none()
        if not tpl:
            raise NotFoundException("日报模板不存在")
        return _template_to_dict(tpl)

    @staticmethod
    async def create_template(data: DailyLogTemplateCreate, db: AsyncSession) -> dict:
        if not data.sections:
            raise ValidationException("模板至少需要一个栏目")
        tpl = DailyLogTemplate(
            name=data.name,
            project_id=data.project_id,
            sections=normalize_fields([s.model_dump() for s in data.sections]),
            is_active=data.is_active,
        )
        db.add(tpl)
        await db.flush()
        return _template_to_dict(tpl)

    @staticmethod
    async def update_template(template_id: str, data: DailyLogTemplateUpdate, db: AsyncSession) -> dict:
        from app.models.project_configuration import ProjectConfiguration
        approved = await db.get(ProjectConfiguration, template_id)
        if approved and approved.kind == 'template' and approved.status == 'applied':
            raise ConflictException('已批准模板不可原地修改，请创建配置修订并独立审批')
        result = await db.execute(select(DailyLogTemplate).where(DailyLogTemplate.id == template_id))
        tpl = result.scalar_one_or_none()
        if not tpl:
            raise NotFoundException("日报模板不存在")
        if data.name is not None:
            tpl.name = data.name
        if data.project_id is not None:
            tpl.project_id = data.project_id
        if data.sections is not None:
            if not data.sections:
                raise ValidationException("模板至少需要一个栏目")
            tpl.sections = normalize_fields([s.model_dump() for s in data.sections])
            tpl.version += 1
        if data.is_active is not None:
            tpl.is_active = data.is_active
        await db.flush()
        return _template_to_dict(tpl)

    @staticmethod
    async def delete_template(template_id: str, db: AsyncSession) -> None:
        from app.models.project_configuration import ProjectConfiguration
        approved = await db.get(ProjectConfiguration, template_id)
        if approved and approved.kind == 'template' and approved.status == 'applied':
            raise ConflictException('已批准模板须保留追溯，不能删除')
        result = await db.execute(select(DailyLogTemplate).where(DailyLogTemplate.id == template_id))
        tpl = result.scalar_one_or_none()
        if not tpl:
            raise NotFoundException("日报模板不存在")
        await db.delete(tpl)
        await db.flush()

    @staticmethod
    async def get_active_for_project(project_id: Optional[str], db: AsyncSession) -> dict:
        """获取项目应使用的栏目配置：
        优先项目专属模板，其次全局默认模板，都没有则回退内置默认栏目。
        """
        if project_id:
            from app.services.project_configuration import active
            configuration = await active(db, project_id, 'template')
            if configuration:
                template = await db.get(DailyLogTemplate, configuration.id)
                if template is None:
                    raise ConflictException('已批准模板实体缺失，请管理员核查')
                return _template_to_dict(template)
            result = await db.execute(
                select(DailyLogTemplate)
                .where(DailyLogTemplate.project_id == project_id, DailyLogTemplate.is_active.is_(True))
                .order_by(DailyLogTemplate.created_at.desc())
                .limit(1)
            )
            tpl = result.scalar_one_or_none()
            if tpl:
                return _template_to_dict(tpl)

        result = await db.execute(
            select(DailyLogTemplate)
            .where(DailyLogTemplate.project_id.is_(None), DailyLogTemplate.is_active.is_(True))
            .order_by(DailyLogTemplate.created_at.desc())
            .limit(1)
        )
        tpl = result.scalar_one_or_none()
        if tpl:
            return _template_to_dict(tpl)

        # 无任何模板 → 返回内置默认栏目（前端可直接使用）
        return {"id": None, "name": "默认模板", "project_id": None, "sections": normalize_fields(DEFAULT_SECTIONS), "is_active": True, "version": 1}


def _template_to_dict(tpl: DailyLogTemplate) -> dict:
    return {
        "id": str(tpl.id),
        "name": tpl.name,
        "project_id": str(tpl.project_id) if tpl.project_id else None,
        "sections": normalize_fields(tpl.sections or DEFAULT_SECTIONS),
        "is_active": bool(tpl.is_active),
        "version": tpl.version or 1,
        "created_at": tpl.created_at.isoformat() if tpl.created_at else None,
        "updated_at": tpl.updated_at.isoformat() if tpl.updated_at else None,
    }
