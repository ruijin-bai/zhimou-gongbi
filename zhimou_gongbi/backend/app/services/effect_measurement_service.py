"""E01/E02 领域服务：不可变记录、独立审核、全队列观察性对照。

计时与费用原声明、附件人工核对分别保存。即使声明 real_capture，也只代表
用户声明来源；数学对照不能自动升级为已证明的真实成效。
"""
import csv
import hashlib
import io
import json
import uuid
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import inspect, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import attributes
from pydantic import ValidationError

from app.core.permissions import assert_project_access
from app.core.time_utils import utcnow_naive
from app.models.effect_measurement import EffectMeasurement, EffectReview, EffectStudy
from app.models.fact_ledger import WorkTask
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.schemas.effect_measurement import (MeasurementInput, MeasurementReview,
    MeasurementRevision, StudyCreate, StudyUpdate, TIME_FIELDS)

SOURCE_KINDS = ("real_capture", "demo", "synthetic", "legacy_unknown")
MANAGERS = {UserRole.project_manager, UserRole.manager, UserRole.admin}
WRITERS = {UserRole.technician, UserRole.project_manager, UserRole.manager, UserRole.admin}


def _json_value(value):
    if isinstance(value, Decimal):
        return format(value.normalize(), "f") if value else "0"
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, datetime):
        # Persisted DateTime columns contain naive UTC, never local wall time.
        aware = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
        return aware.isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _json_value(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(v) for v in value]
    return value


def _digest(value):
    raw = json.dumps(_json_value(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _id(value, name="id"):
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(422, f"{name} must be an explicit UUID") from exc


def _protocol_snapshot(study):
    return _json_value({name: getattr(study, name) for name in (
        "id", "project_id", "work_task_id", "created_by", "title", "purpose", "source_kind",
        "period_start", "period_end", "participant_ids", "git_version", "migration_version",
        "model_version", "prompt_version", "quality_criteria", "quality_sha256", "protocol")})


def _measurement_snapshot(row):
    return _json_value({name: getattr(row, name) for name in (
        "id", "study_id", "project_id", "logical_id", "revision", "study_version", "supersedes_id", "operator_id",
        "source_kind", "protocol_sha256", "quality_sha256", "pair_id", "input_sha256", "method",
        "attempt_status", *TIME_FIELDS, "time_basis", "wall_started_at", "wall_ended_at",
        "actual_cost", "currency", "bill_reference", "fallback_for_id", "output_sha256", "note", "created_at")})


def _review_snapshot(row):
    return _json_value({name: getattr(row, name) for name in (
        "id", "study_id", "project_id", "measurement_id", "measurement_revision", "study_version", "measurement_sha256",
        "quality_sha256", "reviewed_by", "quality_result", "criteria_results", "evidence_reference", "note", "created_at")})


def _verify_measurement(row, study):
    snap = _measurement_snapshot(row)
    if (snap != row.snapshot or _digest(snap) != row.measurement_sha256
            or str(row.study_id) != str(study.id) or str(row.project_id) != str(study.project_id)
            or row.protocol_sha256 != study.protocol_sha256 or row.quality_sha256 != study.quality_sha256
            or row.source_kind != study.source_kind or row.study_version > study.version):
        raise HTTPException(409, "measurement integrity or frozen scope has changed")


def _verify_review(row, measurement, study):
    snap = _review_snapshot(row)
    if (snap != row.snapshot or _digest(snap) != row.review_sha256
            or str(row.project_id) != str(study.project_id) or str(row.study_id) != str(study.id)
            or str(row.measurement_id) != str(measurement.id) or row.measurement_revision != measurement.revision
            or row.measurement_sha256 != measurement.measurement_sha256 or row.quality_sha256 != study.quality_sha256
            or row.reviewed_by == measurement.operator_id or row.study_version > study.version
            or row.study_version <= measurement.study_version):
        raise HTTPException(409, "review integrity or exact measurement binding has changed")


def _study_view(study):
    return {**_protocol_snapshot(study), "protocol_sha256": study.protocol_sha256,
            "status": study.status, "version": study.version,
            "frozen_by": _json_value(study.frozen_by), "frozen_at": _json_value(study.frozen_at),
            "created_at": _json_value(study.created_at), "updated_at": _json_value(study.updated_at),
            "source_evidence_status": "declared_unverified"}


def _labor(row):
    fields = ("active_minutes", "review_minutes", "rework_minutes")
    if any(getattr(row, field) is None or field not in row.time_basis for field in fields):
        return None
    return sum((getattr(row, field) for field in fields), Decimal(0))


class EffectMeasurementService:
    """All public entrypoints require a project and a freshly persisted login actor.

    Writes commit atomically and return the new study CAS version. Request bodies
    never accept operator/reviewer/source authority fields.
    """

    @staticmethod
    async def _gate(db, actor: User, project_id):
        project_id = _id(project_id, "project_id")
        state = inspect(actor, raiseerr=False)
        actor_id = state.identity[0] if state is not None and state.identity else actor.id
        current = await db.get(User, _id(actor_id, "actor_id"), populate_existing=True)
        if current is None or not current.is_active:
            raise HTTPException(403, "active authenticated actor required")
        # Membership/role cached on a long-lived actor must not authorize later writes.
        if hasattr(current, "_cached_project_ids"):
            delattr(current, "_cached_project_ids")
        await assert_project_access(current, project_id, db)
        project = await db.get(Project, project_id, populate_existing=True)
        if project is None or not project.is_active:
            raise HTTPException(404, "active project not found")
        return current, project_id

    @staticmethod
    def _manager(actor):
        if actor.role not in MANAGERS:
            raise HTTPException(403, "project manager or administrator required")

    @staticmethod
    def _writer(actor):
        if actor.role not in WRITERS:
            raise HTTPException(403, "this role may only inspect or export effect records")

    @classmethod
    async def _study(cls, db, actor, project_id, study_id):
        current, project_id = await cls._gate(db, actor, project_id)
        study = await db.get(EffectStudy, _id(study_id, "study_id"), populate_existing=True)
        if study is None or study.project_id != project_id:
            raise HTTPException(404, "study not found in requested project")
        try:
            StudyCreate.model_validate({name: getattr(study, name) for name in StudyCreate.model_fields})
        except ValidationError as exc:
            raise HTTPException(409, "study protocol no longer satisfies its frozen input contract") from exc
        if study.quality_sha256 != _digest(study.quality_criteria) or study.protocol_sha256 != _digest(_protocol_snapshot(study)):
            raise HTTPException(409, "frozen study integrity has changed")
        return current, study

    @staticmethod
    async def _references(db, actor, project_id, data):
        if data.work_task_id:
            task = await db.get(WorkTask, data.work_task_id, populate_existing=True)
            if task is None or task.project_id != project_id:
                raise HTTPException(422, "work task must belong to the requested project")
        for participant_id in data.participant_ids:
            participant = await db.get(User, participant_id, populate_existing=True)
            if participant is None or not participant.is_active:
                raise HTTPException(422, "participant is not an active project user")
            if hasattr(participant, "_cached_project_ids"):
                delattr(participant, "_cached_project_ids")
            await assert_project_access(participant, project_id, db)
            membership = (await db.execute(select(UserProjectLink.user_id).where(
                UserProjectLink.user_id == participant.id,
                UserProjectLink.project_id == project_id,
            ))).scalar_one_or_none()
            if membership is None:
                raise HTTPException(422, "participant must be an actual member of the requested project")

    @staticmethod
    async def _cas(db, study, expected_version):
        if not isinstance(expected_version, int) or isinstance(expected_version, bool) or expected_version < 1:
            raise HTTPException(422, "positive expected_version is required")
        now = utcnow_naive()
        result = await db.execute(update(EffectStudy).where(
            EffectStudy.id == study.id, EffectStudy.project_id == study.project_id,
            EffectStudy.version == expected_version,
        ).values(version=expected_version + 1, updated_at=now).execution_options(synchronize_session=False))
        if result.rowcount != 1:
            await db.rollback()
            raise HTTPException(409, "study version conflict; reload before retrying")
        attributes.set_committed_value(study, "version", expected_version + 1)
        attributes.set_committed_value(study, "updated_at", now)

    @staticmethod
    async def _commit(db, study):
        try:
            await db.commit()
            await db.refresh(study)
        except IntegrityError as exc:
            await db.rollback()
            raise HTTPException(409, "concurrent or invalid effect record; reload before retrying") from exc
        except Exception:
            await db.rollback()
            raise

    @classmethod
    async def create_study(cls, db, actor: User, project_id, data: StudyCreate | dict):
        data = StudyCreate.model_validate(data)
        actor, project_id = await cls._gate(db, actor, project_id)
        cls._writer(actor)
        await cls._references(db, actor, project_id, data)
        now = utcnow_naive()
        fields = data.model_dump()
        fields["participant_ids"] = [str(item) for item in data.participant_ids]
        study = EffectStudy(id=uuid.uuid4(), project_id=project_id, created_by=actor.id,
            status="draft", version=1, created_at=now, updated_at=now, **fields)
        study.quality_sha256 = _digest(study.quality_criteria)
        study.protocol_sha256 = _digest(_protocol_snapshot(study))
        db.add(study)
        await cls._commit(db, study)
        return _study_view(study)

    @classmethod
    async def update_study(cls, db, actor: User, project_id, study_id, data: StudyUpdate | dict):
        data = StudyUpdate.model_validate(data)
        actor, study = await cls._study(db, actor, project_id, study_id)
        cls._writer(actor)
        if actor.id != study.created_by and actor.role not in MANAGERS:
            raise HTTPException(403, "only creator or project manager may edit a study")
        if study.status != "draft":
            raise HTTPException(409, "frozen study cannot be edited")
        merged = {name: getattr(study, name) for name in StudyCreate.model_fields}
        merged.update(data.model_dump(exclude_unset=True, exclude={"expected_version"}))
        checked = StudyCreate.model_validate(merged)
        await cls._references(db, actor, study.project_id, checked)
        await cls._cas(db, study, data.expected_version)
        for name, value in checked.model_dump().items():
            setattr(study, name, [str(item) for item in value] if name == "participant_ids" else value)
        study.quality_sha256 = _digest(study.quality_criteria)
        study.protocol_sha256 = _digest(_protocol_snapshot(study))
        await cls._commit(db, study)
        return _study_view(study)

    @classmethod
    async def freeze_study(cls, db, actor: User, project_id, study_id, *, expected_version):
        actor, study = await cls._study(db, actor, project_id, study_id)
        cls._manager(actor)
        if study.status != "draft":
            raise HTTPException(409, "only a draft study can be frozen")
        if not study.participant_ids:
            raise HTTPException(422, "declare actual participants before freezing")
        checked = StudyCreate.model_validate({name: getattr(study, name) for name in StudyCreate.model_fields})
        await cls._references(db, actor, study.project_id, checked)
        await cls._cas(db, study, expected_version)
        study.status, study.frozen_by, study.frozen_at = "frozen", actor.id, utcnow_naive()
        await cls._commit(db, study)
        return _study_view(study)

    @classmethod
    async def close_study(cls, db, actor: User, project_id, study_id, *, expected_version):
        actor, study = await cls._study(db, actor, project_id, study_id)
        cls._manager(actor)
        if study.status != "frozen":
            raise HTTPException(409, "only a frozen study can be closed")
        await cls._cas(db, study, expected_version)
        study.status = "closed"
        await cls._commit(db, study)
        return _study_view(study)

    @classmethod
    async def get_study(cls, db, actor: User, project_id, study_id):
        _, study = await cls._study(db, actor, project_id, study_id)
        return _study_view(study)

    @classmethod
    async def list_studies(cls, db, actor: User, project_id):
        actor, project_id = await cls._gate(db, actor, project_id)
        studies = (await db.execute(select(EffectStudy).where(EffectStudy.project_id == project_id)
            .order_by(EffectStudy.created_at, EffectStudy.id))).scalars().all()
        # Integrity checking uses the same path as an individual read.
        return [await cls.get_study(db, actor, project_id, item.id) for item in studies]

    @staticmethod
    async def _measurement(db, study, measurement_id, *, current=True):
        row = await db.get(EffectMeasurement, _id(measurement_id, "measurement_id"), populate_existing=True)
        if row is None or row.project_id != study.project_id or row.study_id != study.id:
            raise HTTPException(404, "measurement not found in requested study/project")
        _verify_measurement(row, study)
        if current:
            latest = await db.scalar(select(EffectMeasurement.id).where(
                EffectMeasurement.study_id == study.id, EffectMeasurement.logical_id == row.logical_id,
            ).order_by(EffectMeasurement.revision.desc()).limit(1))
            if latest != row.id:
                raise HTTPException(409, "measurement has a newer revision; reload before reviewing")
        return row

    @classmethod
    async def _record(cls, db, actor, study, data, previous=None):
        cls._writer(actor)
        if study.status != "frozen":
            raise HTTPException(409, "measurements require an open frozen study")
        if str(actor.id) not in study.participant_ids:
            raise HTTPException(403, "operator is not a declared study participant")
        if data.wall_started_at:
            start_date = data.wall_started_at.astimezone(timezone.utc).date()
            end_date = data.wall_ended_at.astimezone(timezone.utc).date()
            if (study.period_start and start_date < study.period_start
                    or study.period_end and end_date > study.period_end):
                raise HTTPException(422, "declared wall timestamps fall outside the frozen study period")
        if previous is not None and actor.id != previous.operator_id:
            raise HTTPException(403, "only the original operator can revise a measurement")
        if data.fallback_for_id:
            failed = await cls._measurement(db, study, data.fallback_for_id)
            if (failed.method != "system" or failed.attempt_status not in {"failed", "refused", "not_run"}
                    or failed.pair_id != data.pair_id or failed.input_sha256 != data.input_sha256):
                raise HTTPException(422, "fallback must reference a current unsuccessful system attempt with identical input/pair")
        # Revisions cannot repurpose a logical attempt into a different comparison/source/operator.
        if previous is not None and any(getattr(previous, field) != getattr(data, field)
                for field in ("pair_id", "input_sha256", "method", "fallback_for_id")):
            raise HTTPException(422, "revision must retain its logical attempt/input identity")
        now = utcnow_naive()
        fields = data.model_dump(exclude={"expected_version", "expected_measurement_sha256"})
        fields["time_basis"] = _json_value(fields["time_basis"])
        for name in ("wall_started_at", "wall_ended_at"):
            if fields[name] is not None:
                fields[name] = fields[name].astimezone(timezone.utc).replace(tzinfo=None)
        row = EffectMeasurement(id=uuid.uuid4(), study_id=study.id, project_id=study.project_id,
            logical_id=previous.logical_id if previous else uuid.uuid4(), revision=previous.revision + 1 if previous else 1,
            study_version=data.expected_version + 1, supersedes_id=previous.id if previous else None, operator_id=actor.id,
            source_kind=study.source_kind, protocol_sha256=study.protocol_sha256,
            quality_sha256=study.quality_sha256, created_at=now, **fields)
        row.snapshot = _measurement_snapshot(row)
        row.measurement_sha256 = _digest(row.snapshot)
        await cls._cas(db, study, data.expected_version)
        db.add(row)
        await cls._commit(db, study)
        await db.refresh(row)
        _verify_measurement(row, study)
        return {**row.snapshot, "measurement_sha256": row.measurement_sha256,
                "study_version": study.version, "cost_evidence_status": "declared_unverified"}

    @classmethod
    async def add_measurement(cls, db, actor: User, project_id, study_id, data: MeasurementInput | dict):
        data = MeasurementInput.model_validate(data)
        actor, study = await cls._study(db, actor, project_id, study_id)
        return await cls._record(db, actor, study, data)

    @classmethod
    async def revise_measurement(cls, db, actor: User, project_id, study_id, measurement_id,
                                 data: MeasurementRevision | dict):
        data = MeasurementRevision.model_validate(data)
        actor, study = await cls._study(db, actor, project_id, study_id)
        previous = await cls._measurement(db, study, measurement_id)
        if previous.measurement_sha256 != data.expected_measurement_sha256:
            raise HTTPException(409, "exact measurement hash conflict")
        return await cls._record(db, actor, study, data, previous)

    @classmethod
    async def review_measurement(cls, db, actor: User, project_id, study_id, measurement_id,
                                 data: MeasurementReview | dict):
        data = MeasurementReview.model_validate(data)
        actor, study = await cls._study(db, actor, project_id, study_id)
        cls._manager(actor)
        if study.status != "frozen":
            raise HTTPException(409, "reviews require an open frozen study")
        measurement = await cls._measurement(db, study, measurement_id)
        if measurement.operator_id == actor.id:
            raise HTTPException(403, "independent reviewer cannot review their own attempt")
        if measurement.measurement_sha256 != data.expected_measurement_sha256:
            raise HTTPException(409, "exact measurement hash conflict")
        if set(data.criteria_results) - set(study.quality_criteria):
            raise HTTPException(422, "quality review contains a criterion outside the frozen standard")
        if data.quality_result == "accepted" and (set(data.criteria_results) != set(study.quality_criteria)
                or any(value is not True for value in data.criteria_results.values())):
            raise HTTPException(422, "accepted review must explicitly pass every frozen quality criterion")
        now = utcnow_naive()
        row = EffectReview(id=uuid.uuid4(), study_id=study.id, project_id=study.project_id,
            measurement_id=measurement.id, measurement_revision=measurement.revision, study_version=data.expected_version + 1,
            measurement_sha256=measurement.measurement_sha256, quality_sha256=study.quality_sha256,
            reviewed_by=actor.id, created_at=now,
            **data.model_dump(exclude={"expected_version", "expected_measurement_sha256"}))
        row.snapshot = _review_snapshot(row)
        row.review_sha256 = _digest(row.snapshot)
        await cls._cas(db, study, data.expected_version)
        db.add(row)
        await cls._commit(db, study)
        await db.refresh(row)
        _verify_review(row, measurement, study)
        return {**row.snapshot, "review_sha256": row.review_sha256, "study_version": study.version,
                "evidence_status": "declared_unverified"}

    @classmethod
    async def _queue(cls, db, actor, project_id, study_id):
        actor, study = await cls._study(db, actor, project_id, study_id)
        read_version = study.version
        records = (await db.execute(select(EffectMeasurement).where(
            EffectMeasurement.study_id == study.id, EffectMeasurement.project_id == study.project_id,
        ).order_by(EffectMeasurement.study_version, EffectMeasurement.id).execution_options(populate_existing=True))).scalars().all()
        reviews = (await db.execute(select(EffectReview).where(
            EffectReview.study_id == study.id, EffectReview.project_id == study.project_id,
        ).order_by(EffectReview.study_version, EffectReview.id).execution_options(populate_existing=True))).scalars().all()
        if await db.scalar(select(EffectStudy.version).where(EffectStudy.id == study.id)) != read_version:
            raise HTTPException(409, "study changed during queue read; retry")
        by_id = {item.id: item for item in records}
        latest, reviews_by_id, chains = {}, defaultdict(list), defaultdict(list)
        for record in records:
            _verify_measurement(record, study)
            chains[record.logical_id].append(record)
            if record.logical_id not in latest or latest[record.logical_id].revision < record.revision:
                latest[record.logical_id] = record
        for chain in chains.values():
            chain.sort(key=lambda item: item.revision)
            for index, item in enumerate(chain):
                previous = chain[index - 1] if index else None
                if (item.revision != index + 1 or item.supersedes_id != (previous.id if previous else None)
                        or previous is not None and any(getattr(item, field) != getattr(previous, field)
                            for field in ("operator_id", "pair_id", "input_sha256", "method", "fallback_for_id"))):
                    raise HTTPException(409, "measurement revision chain has changed")
        for review in reviews:
            measurement = by_id.get(review.measurement_id)
            if measurement is None:
                raise HTTPException(409, "review has an invalid scoped measurement")
            _verify_review(review, measurement, study)
            reviews_by_id[review.measurement_id].append(review)
        return study, records, latest, reviews_by_id

    @classmethod
    async def list_measurements(cls, db, actor: User, project_id, study_id):
        study, records, latest, reviews = await cls._queue(db, actor, project_id, study_id)
        return [cls._record_view(item, latest, reviews) for item in records]

    @staticmethod
    def _record_view(row, latest, reviews):
        quality = reviews[row.id][-1] if reviews[row.id] else None
        reasons = []
        if latest[row.logical_id].id != row.id:
            reasons.append("superseded_revision")
        if row.attempt_status != "completed":
            reasons.append(f"attempt_{row.attempt_status}")
        if not quality or quality.quality_result != "accepted":
            reasons.append("independent_accepted_quality_unknown")
        if _labor(row) is None or row.wait_minutes is None or "wait_minutes" not in row.time_basis:
            reasons.append("measurement_basis_or_component_unknown")
        reasons.extend(("source_declared_unverified", "actual_cost_not_certified"))
        return {**row.snapshot, "measurement_sha256": row.measurement_sha256,
                "current_revision": latest[row.logical_id].id == row.id,
                "human_labor_minutes": _json_value(_labor(row)),
                "wall_elapsed_minutes": _json_value(Decimal(str((row.wall_ended_at - row.wall_started_at).total_seconds())) / Decimal(60))
                    if row.wall_started_at and row.wall_ended_at else None,
                "quality_review": {**quality.snapshot, "review_sha256": quality.review_sha256} if quality else None,
                "all_reviews": [{**item.snapshot, "review_sha256": item.review_sha256} for item in reviews[row.id]],
                "strict_effectiveness_included": False, "inclusion_exclusion_reasons": reasons,
                "cost_evidence_status": "declared_unverified", "verified_actual_cost": None}

    @classmethod
    async def summary(cls, db, actor: User, project_id, study_id):
        study, records, latest, reviews = await cls._queue(db, actor, project_id, study_id)
        current = list(latest.values())
        groups = {kind: {"current_attempt_count": 0, "all_revision_count": 0,
                          "statuses": {status: 0 for status in ("completed", "refused", "failed", "not_run")}}
                  for kind in SOURCE_KINDS}
        for row in records:
            groups[row.source_kind]["all_revision_count"] += 1
        for row in current:
            groups[row.source_kind]["current_attempt_count"] += 1
            groups[row.source_kind]["statuses"][row.attempt_status] += 1
        pairs = defaultdict(list)
        for row in current:
            pairs[row.pair_id].append(row)
        comparisons = []
        for pair_id, rows in sorted(pairs.items()):
            manual = [item for item in rows if item.method == "manual" and not item.fallback_for_id]
            system = [item for item in rows if item.method == "system"]
            reasons = []
            m, s = (manual[0] if len(manual) == 1 else None), (system[0] if len(system) == 1 else None)
            if m is None or s is None:
                reasons.append("exactly_one_manual_and_system_attempt_required")
            if len({item.input_sha256 for item in rows}) != 1:
                reasons.append("frozen_input_mismatch")
            if m and s:
                if m.operator_id == s.operator_id:
                    reasons.append("same_operator_learning_effect_observational")
                if m.attempt_status != "completed" or s.attempt_status != "completed":
                    reasons.append("unsuccessful_attempt_kept_in_denominator")
                if any(not reviews[item.id] or reviews[item.id][-1].quality_result != "accepted" for item in (m, s)):
                    reasons.append("independent_same_quality_review_unknown")
                if any(getattr(item, field) is None or field not in item.time_basis for item in (m, s) for field in TIME_FIELDS):
                    reasons.append("measurement_basis_or_component_unknown")
            manual_labor, system_labor = (_labor(m) if m else None), (_labor(s) if s else None)
            fallbacks = [item for item in rows if item.fallback_for_id]
            by_current_id = {item.id: item for item in rows}
            workflow_labor = system_labor
            for fallback in fallbacks:
                target = by_current_id.get(fallback.fallback_for_id)
                if target is None:
                    reasons.append("fallback_target_superseded_or_missing")
                    workflow_labor = None
                elif workflow_labor is not None:
                    fallback_labor = _labor(fallback)
                    workflow_labor = workflow_labor + fallback_labor if fallback_labor is not None else None
            if not study.protocol.get("independent_order_control"):
                reasons.append("frozen_order_or_learning_control_unknown")
            fatal = [item for item in reasons if item != "same_operator_learning_effect_observational"]
            valid_pair = not fatal and m is not None and s is not None
            difference = manual_labor - workflow_labor if valid_pair and manual_labor is not None and workflow_labor is not None else None
            percent = None
            if valid_pair and m.operator_id != s.operator_id and difference is not None:
                if manual_labor == 0:
                    reasons.append("zero_manual_baseline_percentage_unknown")
                else:
                    percent = difference / manual_labor * Decimal(100)
            comparisons.append({"pair_id": pair_id, "source_kind": study.source_kind,
                "measurement_ids": [str(item.id) for item in rows],
                "comparison_level": "paired_recorded_unverified" if valid_pair and m.operator_id != s.operator_id
                    else "observational" if valid_pair else "insufficient",
                "manual_labor_minutes": _json_value(manual_labor), "system_attempt_labor_minutes": _json_value(system_labor),
                "system_workflow_labor_minutes_including_fallback": _json_value(workflow_labor),
                "observed_difference_minutes": _json_value(difference), "recorded_difference_percent": _json_value(percent),
                "strict_savings_percent": None, "exclusion_reasons": list(dict.fromkeys(reasons + ["source_and_cost_evidence_declared_unverified"]))})
        amounts = defaultdict(lambda: Decimal(0))
        references = defaultdict(list)
        unknown_currency = 0
        for row in current:
            if row.actual_cost is not None:
                if row.currency:
                    amounts[row.currency] += row.actual_cost
                    if row.bill_reference:
                        references[(row.currency, row.bill_reference)].append(str(row.id))
                else:
                    unknown_currency += 1
        duplicate_references = [{"currency": key[0], "bill_reference": key[1], "measurement_ids": ids}
                                for key, ids in sorted(references.items()) if len(ids) > 1]
        # A shared invoice may have been entered as its entire value twice. Preserve
        # both declarations, but do not invent how to allocate it to attempts.
        for item in duplicate_references:
            amounts[item["currency"]] = None
        return {"study": _study_view(study), "queue_count": len(current), "all_revision_count": len(records),
                "source_groups": groups, "pairs": comparisons,
                "declared_amounts_by_currency": _json_value(dict(sorted(amounts.items()))),
                "cost_records_with_unknown_currency": unknown_currency,
                "duplicate_cost_references": duplicate_references,
                "verified_actual_cost": None, "strict_savings_percent": None,
                "evidence_status": "declared_unverified",
                "limitations": ["声明真实来源不等于已核验真实项目成效；费用原声明与凭证人工核对分别记录。",
                    "主动、复核、返工相加为人工工作记录；被动等待和UTC墙钟间隔分开。",
                    "同一操作人配对仅作观察，学习效应未被独立消除。",
                    "包含失败、拒答、未执行及修订历史；不同币种不相加、不换汇。"]}

    @classmethod
    async def export_json(cls, db, actor: User, project_id, study_id):
        # Both reads are gated; a study CAS change between them requires a retry.
        summary = await cls.summary(db, actor, project_id, study_id)
        queue = await cls.list_measurements(db, actor, project_id, study_id)
        # Import at call time: attachments reuse this service's permission/CAS
        # contract; complete exports preserve their separate checks and bytes status.
        from app.services.effect_attachment_service import EffectAttachmentService
        for row in queue:
            row["cost_attachments"] = await EffectAttachmentService.list_attachments(
                db, actor, project_id, study_id, row["id"],
            )
        current = await cls.get_study(db, actor, project_id, study_id)
        if current["version"] != summary["study"]["version"]:
            raise HTTPException(409, "study changed during export; retry with the current version")
        return {"schema_version": 1, "exported_at": _json_value(utcnow_naive()),
                "summary": summary, "measurements": queue,
                "source_groups": {kind: [row for row in queue if row["source_kind"] == kind] for kind in SOURCE_KINDS},
                "strict_effectiveness_claim": False}

    @classmethod
    async def export_csv(cls, db, actor: User, project_id, study_id):
        exported = await cls.export_json(db, actor, project_id, study_id)
        fields = ["study_id", "study_version", "export_study_version", "protocol_sha256", "quality_sha256", "source_kind",
                  "id", "logical_id", "revision", "supersedes_id", "current_revision", "operator_id", "pair_id",
                  "input_sha256", "method", "attempt_status", *TIME_FIELDS, "time_basis", "wall_started_at",
                  "wall_ended_at", "wall_elapsed_minutes", "human_labor_minutes", "actual_cost", "currency",
                  "bill_reference", "cost_evidence_status", "verified_actual_cost", "fallback_for_id",
                  "measurement_sha256", "all_reviews", "cost_attachments", "inclusion_exclusion_reasons", "strict_effectiveness_included"]
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for measurement in exported["measurements"]:
            row = {key: measurement.get(key) for key in fields}
            row["export_study_version"] = exported["summary"]["study"]["version"]
            for key, value in row.items():
                if isinstance(value, (dict, list)):
                    row[key] = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                elif isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
                    row[key] = "'" + value  # Spreadsheet formula injection, including user pair/bill refs.
            writer.writerow(row)
        return stream.getvalue()
