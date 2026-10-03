"""Copy only a controlled template into a new target configuration study.

No configuration is applied, no model is called, no backup is made or restored.
PostgreSQL locks the source study through target creation's commit. SQLite
ignores FOR UPDATE; SQLite tests cannot establish the PostgreSQL lock guarantee.
"""
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from app.models.effect_measurement import EffectStudy
from app.schemas.effect_measurement import StudyCreate
from app.schemas.effect_reuse import CONFIGURATION_STAGES, PortableTemplate, ReuseStudyInput
from app.services.effect_measurement_service import EffectMeasurementService as Measurements, _digest, _id

QUALITY_LABELS = {
    "target_scope": "本步骤配置与实际工作属于目标项目，范围及绑定正确",
    "traceable_basis": "本步骤输入、操作记录与输出依据可追溯",
    "step_requirements": "本步骤冻结的配置检查要求已逐项核验",
    "unknown_preserved": "本步骤未知时间、费用和依据保持未知，没有补造结论",
}
STAGE_LABELS = {
    "dictionary": "字典配置", "units": "单位核对", "p6_source": "P6来源绑定", "roles": "岗位核对",
    "ai": "AI使用配置", "report_template": "报告模板", "backup": "备份记录", "restore": "恢复验证", "trial": "试运行",
}
TARGET_REQUIREMENTS = ["source_kind", "title", "participant_ids", "work_task_id", "period", "versions"]
_MISSING_TEMPLATE_MESSAGE = "来源没有有效的受控便携模板；请先建立含portable_template v1的配置研究并冻结，再进行复用。"


def _portable(study):
    # No recursive redaction and no raw protocol fallback: even a valid-looking
    # unknown field in this selected block makes the whole template unavailable.
    raw = study.protocol.get("portable_template")
    if not isinstance(raw, dict):
        return None
    try:
        return PortableTemplate.model_validate(raw)
    except ValidationError:
        return None


def _steps(template):
    choices = template.configuration.model_dump(mode="json")
    return [{"step_code": code, "label": STAGE_LABELS[code], "pair_id": "configuration:" + code,
             "planned_option": choices[code], "quality_codes": list(template.quality_codes),
             "initial_state": "unrecorded"} for code in CONFIGURATION_STAGES]


def _target_protocol(source, template, template_sha256):
    protocol = {
        "procedure": "逐步骤登记目标项目配置的实际操作、独立核对、时间和费用声明；复制模板不等于已经完成实施。",
        "portable_template": template.model_dump(mode="json"),
        "reuse_origin": {"source_protocol_sha256": source.protocol_sha256, "template_sha256": template_sha256},
        "implementation_steps": _steps(template),
        "measurement_steps": [
            STAGE_LABELS[code] + "：在目标项目选择本步骤输入和配置，登记实际主动、等待、复核、返工时间及费用；由原操作人之外的经理核对本步骤依据与输出。"
            for code in CONFIGURATION_STAGES
        ],
        # A copied plan for parallel roles is not an actual independent order
        # arrangement in the target. Its manager must declare that separately.
        "independent_order_control": False,
        "measurement_contract": {
            "input_sha256_rule": "frozen_target_step_input", "output_sha256_optional": True,
            "time_components": ["active_minutes", "wait_minutes", "review_minutes", "rework_minutes"],
            "preferred_time_basis": template.time_basis, "unknown_values": "null", "configuration_applied": False,
        },
    }
    return protocol


class EffectReuseService:
    @staticmethod
    async def _authorized_source(db, actor, source_project_id, target_project_id, source_study_id, *, write=False):
        source_project_id = _id(source_project_id, "source_project_id")
        target_project_id = _id(target_project_id, "project_id")
        if source_project_id == target_project_id:
            raise HTTPException(422, "复用须明确选择不同的来源项目与目标项目")
        actor, _ = await Measurements._gate(db, actor, source_project_id)
        actor, _ = await Measurements._gate(db, actor, target_project_id)
        if write:
            Measurements._writer(actor)
        actor, source = await Measurements._study(db, actor, source_project_id, source_study_id)
        if source.status not in {"frozen", "closed"}:
            raise HTTPException(409, "只可复用已经冻结或关闭的来源研究")
        return actor, source, target_project_id

    @classmethod
    async def preview(cls, db, actor, source_project_id, target_project_id, source_study_id):
        _, source, _ = await cls._authorized_source(db, actor, source_project_id, target_project_id, source_study_id)
        template = _portable(source)
        safe = template.model_dump(mode="json") if template is not None else None
        return {"available": template is not None, "source_version": source.version,
                "source_protocol_sha256": source.protocol_sha256,
                "template_sha256": _digest(safe) if safe is not None else None,
                "portable_template": safe,
                "quality_criteria": [QUALITY_LABELS[code] for code in template.quality_codes] if template else [],
                "implementation_steps": _steps(template) if template else [],
                "target_requirements": TARGET_REQUIREMENTS,
                "message": "仅复制受控协议与配置选项，目标实际人员、来源、任务和版本必须重新选择。" if template else _MISSING_TEMPLATE_MESSAGE,
                "configuration_applied": False, "records_copied": False}

    @classmethod
    async def create_copy(cls, db, actor, source_project_id, target_project_id, source_study_id, data):
        data = ReuseStudyInput.model_validate(data)
        actor, source, target_project_id = await cls._authorized_source(
            db, actor, source_project_id, target_project_id, source_study_id, write=True,
        )
        # Only the source study row is locked. Measurements.create_study commits
        # the new target and releases this PostgreSQL lock in the same transaction.
        locked = (await db.execute(select(EffectStudy).where(
            EffectStudy.id == source.id, EffectStudy.project_id == source.project_id,
        ).with_for_update(of=EffectStudy).execution_options(populate_existing=True))).scalar_one_or_none()
        if locked is None:
            raise HTTPException(404, "来源研究不属于指定项目")
        actor, source = await Measurements._study(db, actor, source.project_id, locked.id)
        if source.status not in {"frozen", "closed"}:
            raise HTTPException(409, "来源研究状态已变化，请重新预览")
        if source.version != data.expected_source_version or source.protocol_sha256 != data.expected_source_protocol_sha256:
            raise HTTPException(409, "来源研究版本或冻结协议摘要已变化，请重新预览")
        template = _portable(source)
        if template is None:
            raise HTTPException(422, _MISSING_TEMPLATE_MESSAGE)
        template_sha256 = _digest(template.model_dump(mode="json"))
        if template_sha256 != data.expected_template_sha256:
            raise HTTPException(409, "受控模板摘要不匹配，请重新预览")
        target = StudyCreate(
            title=data.title, purpose="configuration", source_kind=data.source_kind,
            participant_ids=[], work_task_id=None, period_start=None, period_end=None,
            git_version=None, migration_version=None, model_version=None, prompt_version=None,
            quality_criteria=[QUALITY_LABELS[code] for code in template.quality_codes],
            protocol=_target_protocol(source, template, template_sha256),
        )
        created = await Measurements.create_study(db, actor, target_project_id, target)
        return {**created, "reuse_status": "draft_requires_target_selection", "configuration_applied": False,
                "measurements_copied": 0, "reviews_copied": 0, "attachments_copied": 0}
