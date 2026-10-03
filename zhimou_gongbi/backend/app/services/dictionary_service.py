"""项目词表维护。

读取只返回已维护的词表；缺类别返回空，不从历史正文推导或持久化默认值。
词表替换只影响当前项目的候选词条，不改写日报、影像、签名或既有报告。
"""
import json
import logging
from typing import Dict, List, Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import ConflictException, NotFoundException, ValidationException
from app.core.time_utils import utcnow_naive
from app.models.dictionary import ProjectDictionary
from app.models.project import Project

logger = logging.getLogger(__name__)
CATEGORY_LABELS = {"crew": "分包队伍", "unit": "工程量单位", "process": "工序名称"}
VALID_CATEGORIES = set(CATEGORY_LABELS)


class DictionaryService:
    @staticmethod
    async def _load(db: AsyncSession, project_id: str) -> Dict[str, ProjectDictionary]:
        rows = (
            await db.execute(select(ProjectDictionary.__table__).where(ProjectDictionary.project_id == project_id))
        ).all()
        return {row.category: row for row in rows}

    @staticmethod
    def _parse(raw: Optional[str]) -> List[str]:
        if not raw:
            return []
        try:
            data = json.loads(raw)
            return [str(item).strip() for item in data if str(item).strip()] if isinstance(data, list) else []
        except (TypeError, ValueError):
            logger.warning("字典内容解析失败，按空处理")
            return []

    @staticmethod
    async def _require_project(db: AsyncSession, project_id: str, *, lock=False) -> None:
        query = select(Project.id).where(Project.id == project_id)
        if lock: query = query.with_for_update()
        project = (await db.execute(query)).scalar_one_or_none()
        if project is None:
            raise NotFoundException("项目不存在")

    @staticmethod
    async def get_dictionaries(
        db: AsyncSession, project_id: str, category: Optional[str] = None,
    ) -> dict:
        """只读查询；不补种类别、不推导历史词条、不触发会话待保存内容的刷新。"""
        if category is not None and category not in VALID_CATEGORIES:
            raise ValidationException(f"不支持的词表类别：{category}")
        with db.no_autoflush:
            await DictionaryService._require_project(db, project_id)
            rows = await DictionaryService._load(db, project_id)
            wanted = [category] if category is not None else list(CATEGORY_LABELS)
            return {
                "project_id": project_id,
                **{key: DictionaryService._parse(rows[key].values) if key in rows else [] for key in wanted},
            }

    @staticmethod
    def _verified_values(raw):
        try:
            parsed = json.loads(raw)
            if not isinstance(parsed, list) or any(not isinstance(v, str) for v in parsed):
                raise ValueError
            return DictionaryService._parse(raw)
        except (TypeError, ValueError):
            raise ValidationException("词表原记录无法可靠解析，禁止按空表覆盖；请人工核对")

    @staticmethod
    async def get_config_view(db: AsyncSession, project_id: str) -> dict:
        """治理读取明确每类版本；缺类别revision=0，不创建默认词条。"""
        with db.no_autoflush:
            await DictionaryService._require_project(db, project_id)
            rows = await DictionaryService._load(db, project_id)
            return {"project_id": str(project_id), "categories": {
                key: {"values": DictionaryService._verified_values(rows[key].values) if key in rows else [],
                      "revision": rows[key].revision if key in rows else 0,
                      "updated_at": rows[key].updated_at.isoformat() if key in rows else None}
                for key in CATEGORY_LABELS}, "scope": "project_dictionary_only"}

    @staticmethod
    async def update_dictionary(
        db: AsyncSession, project_id: str, category: str, values: List[str], user_id: str,
        *, expected_revision: int,
    ) -> dict:
        """项目锁与版本CAS；过期整表不得覆盖新词条，不修改任何历史正文。"""
        if category not in VALID_CATEGORIES:
            raise ValidationException(f"不支持的词表类别：{category}")
        if not isinstance(expected_revision, int) or isinstance(expected_revision, bool) or expected_revision < 0:
            raise ValidationException("必须提供非负整数expected_revision")
        if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
            raise ValidationException("词表必须是文字词条列表")
        cleaned = list(dict.fromkeys(v.strip() for v in values if v.strip()))
        with db.no_autoflush:
            await DictionaryService._require_project(db, project_id, lock=True)
            row = (await db.execute(select(ProjectDictionary.__table__).where(
                ProjectDictionary.project_id == project_id, ProjectDictionary.category == category)
                .with_for_update())).first()
        revision = row.revision if row else 0
        current = DictionaryService._verified_values(row.values) if row else []
        if expected_revision != revision:
            raise ConflictException("词表已被更新，请刷新版本后重新核对；本次输入未写入",
                data={"category": category, "revision": revision, "values": current})
        if current == cleaned:
            return {"category": category, "values": cleaned, "revision": revision}
        try:
            async with db.begin_nested():
                if row:
                    changed = await db.execute(update(ProjectDictionary).where(ProjectDictionary.id == row.id,
                        ProjectDictionary.revision == expected_revision).values(
                            values=json.dumps(cleaned, ensure_ascii=False), revision=revision + 1,
                            updated_by=user_id, updated_at=utcnow_naive())
                        .execution_options(synchronize_session="fetch"))
                    if changed.rowcount != 1:
                        raise ConflictException("词表版本发生冲突，请刷新核对")
                else:
                    db.add(ProjectDictionary(project_id=project_id, category=category,
                        values=json.dumps(cleaned, ensure_ascii=False), revision=1, updated_by=user_id))
                await db.flush()
        except IntegrityError as exc:
            raise ConflictException("词表版本发生冲突，请刷新后核对；本次输入未写入") from exc
        return {"category": category, "values": cleaned, "revision": revision + 1}

    @staticmethod
    async def merge_value(
        db: AsyncSession, project_id: str, category: str, source: str, target: str, user_id: str,
        *, expected_revision: int,
    ) -> dict:
        """兼容旧路径的词表替换，同样必须携带版本；禁止修改历史日报。"""
        if category not in VALID_CATEGORIES:
            raise ValidationException(f"不支持的词表类别：{category}")
        source, target = source.strip(), target.strip()
        if not source or not target or source == target:
            raise ValidationException("原值与目标词条必须非空且不同")
        with db.no_autoflush:
            await DictionaryService._require_project(db, project_id, lock=True)
            rows = await DictionaryService._load(db, project_id)
        row = rows.get(category)
        current = DictionaryService._verified_values(row.values) if row else []
        values = list(dict.fromkeys([v for v in current if v != source] + [target]))
        changed = values != current
        result = await DictionaryService.update_dictionary(db, project_id, category, values, user_id,
            expected_revision=expected_revision)
        return {
            "project_id": str(project_id), "category": category, "source": source, "target": target,
            "values": values, "revision": result["revision"], "scope": "project_dictionary_only", "dictionary_updated": changed,
            "updated_rows": 0, "daily_logs_updated": 0, "images_updated": 0,
            "signatures_updated": 0, "reports_updated": 0, "unit_conversion_performed": False,
        }
