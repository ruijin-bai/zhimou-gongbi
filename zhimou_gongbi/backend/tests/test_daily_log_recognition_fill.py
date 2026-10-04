"""Existing draft + recognized image regression; isolated synthetic records only."""
import asyncio
import json
import uuid
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.database import async_session_factory, engine, Base
from app.core.security import create_access_token
from app.models import Project, User, UserRole, Workpoint, SiteImage
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.ai_observation import ObservationStatus
from app.models.recognition_job import RecognitionJob
from app.models.user_project_link import UserProjectLink
from app.services.ai_observation_service import AIObservationService


@pytest.fixture
def context():
    # 不启动 lifespan：SQLite 开发态启动会灌演示数据；这里只建空表和本用例夹具。
    client = TestClient(app)
    async def setup():
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with async_session_factory() as db:
            suffix = uuid.uuid4().hex
            project = Project(name="Synthetic recognition fill", code=suffix)
            foreign = Project(name="Synthetic unrelated project", code=uuid.uuid4().hex)
            actor = User(username=suffix, password_hash="synthetic-only", full_name="Synthetic technician", role=UserRole.technician)
            outsider = User(username=uuid.uuid4().hex, password_hash="synthetic-only", full_name="Synthetic technician", role=UserRole.technician)
            db.add_all([project, foreign, actor, outsider]); await db.flush()
            db.add_all([UserProjectLink(user_id=actor.id, project_id=project.id),
                        UserProjectLink(user_id=outsider.id, project_id=foreign.id)])
            wp = Workpoint(project_id=project.id, name="Synthetic geotextile", node_type="subdivision")
            db.add(wp); await db.flush()
            log = DailyLog(project_id=project.id, workpoint_id=wp.id, date=date(2026, 10, 4),
                created_by=actor.id, process="Human retained process", completion="", status=DailyLogStatus.draft,
                version=1, personnel_count=None, quantity_done=None,
                ai_generated=False, ai_draft_snapshot={"process": "original immutable snapshot"})
            image = SiteImage(project_id=project.id, workpoint_id=wp.id, uploaded_by=actor.id,
                file_path="synthetic.png", original_filename="synthetic.png", capture_time=datetime(2026, 10, 4, 12),
                content_sha256="a" * 64, recognition_status="recognized", source_kind="synthetic")
            db.add_all([log, image]); await db.flush()
            db.add(DailyLogImage(daily_log_id=log.id, image_id=image.id))
            job = RecognitionJob(project_id=project.id, image_id=image.id, created_by=actor.id, status="succeeded")
            db.add(job); await db.flush()
            observation = await AIObservationService.record_attempt(db, project_id=str(project.id), job_id=str(job.id),
                input_images=[{"id": str(image.id), "sha256": image.content_sha256}],
                fields={"construction_part": "AI part", "process": "AI geotextile installation", "completion_status": "In progress",
                    "personnel": "About 15-20 workers", "machinery": "1 pickup", "materials": "Geotextile", "issues": "none",
                    "quantity_done": "999", "quantity_unit": "m2"},
                field_citations={"process": [str(image.id)]})
            await AIObservationService.confirm_fields(db, observation_id=str(observation.id), actor_id=str(actor.id),
                decisions=[{"field_key": "construction_part", "confirmed_value": "Human confirmed slope"},
                           {"field_key": "machinery", "unknown": True}])
            await db.commit()
            token = lambda user: {"Authorization": "Bearer " + create_access_token({"sub": str(user.id), "role": "technician"})}
            return {"log": str(log.id), "image": str(image.id), "observation": str(observation.id),
                    "project": str(project.id), "foreign": str(foreign.id), "headers": token(actor), "outsider": token(outsider)}
    ids = asyncio.run(setup())
    yield client, ids

def fill(client, ids, version=1, headers=None):
    return client.post(f"/api/v1/daily-logs/{ids['log']}/fill-from-recognition",
        headers=headers or ids["headers"], json={"expected_version": version})


def detail(client, ids):
    return client.get(f"/api/v1/daily-logs/{ids['log']}", headers=ids["headers"]).json()["data"]


def test_fill_preserves_manual_content_numbers_snapshot_and_fixes_provenance(context):
    client, ids = context
    response = fill(client, ids)
    assert response.status_code == 200, response.text
    fields = response.json()["data"]["filled_fields"]
    assert "completion" in fields and "process" not in fields and "machinery" not in fields
    current = detail(client, ids)
    assert current["process"] == "Human retained process"
    assert current["construction_part"] == "Human confirmed slope"
    assert current["completion"] == "In progress"
    assert current["personnel_count"] is None and current["quantity_done"] is None
    assert current["machinery_count"] is None and current["daily_output_value"] is None
    assert current["ai_draft_snapshot"] == {"process": "original immutable snapshot"}
    assert current["status"] == "draft" and len(current["images"]) == 1
    assert current["version"] == 2
    refs = current["ai_observation_refs"]
    assert len(refs) == 1 and refs[0]["id"] == ids["observation"]
    assert refs[0]["field_citations"]["process"] == [ids["image"]]
    assert refs[0]["confirmations"]
    again = fill(client, ids, 2)
    assert again.status_code == 200 and again.json()["data"]["filled_fields"] == []
    assert detail(client, ids)["version"] == 2


@pytest.mark.parametrize("change", ["old-version", "submitted", "pending_review", "foreign-project", "other-workpoint", "other-date", "failed", "rejected", "unbound", "changed-hash"])
def test_invalid_inputs_leave_entire_draft_unchanged(context, change):
    client, ids = context
    async def alter():
        async with async_session_factory() as db:
            log = await db.get(DailyLog, ids["log"])
            image = await db.get(SiteImage, ids["image"])
            from app.models.ai_observation import AIObservation
            observation = await db.get(AIObservation, ids["observation"])
            if change in ("submitted", "pending_review"): log.status = DailyLogStatus(change)
            if change == "foreign-project": image.project_id = ids["foreign"]
            if change == "other-workpoint":
                wp = Workpoint(project_id=ids["project"], name="Synthetic other item", node_type="subdivision")
                db.add(wp); await db.flush(); image.workpoint_id = wp.id
            if change == "other-date": image.capture_time = datetime(2026, 10, 3, 12)
            if change in ("failed", "rejected"): observation.status = ObservationStatus(change)
            if change == "changed-hash": image.content_sha256 = "b" * 64
            if change == "unbound":
                association = (await db.execute(select(DailyLogImage).where(DailyLogImage.daily_log_id == log.id))).scalar_one()
                await db.delete(association)
            await db.commit()
    asyncio.run(alter())
    before = detail(client, ids)
    response = fill(client, ids, version=99 if change == "old-version" else 1)
    assert response.status_code in (400, 409, 422), response.text
    after = detail(client, ids)
    for field in ("process", "completion", "construction_part", "version", "ai_observation_refs", "ai_draft_snapshot", "status"):
        assert after[field] == before[field], (change, field)


def test_foreign_user_cannot_fill(context):
    client, ids = context
    assert fill(client, ids, headers=ids["outsider"]).status_code == 403
    assert detail(client, ids)["version"] == 1


def test_image_query_has_assigned_picture_and_unassigned_filter_excludes_it(context):
    client, ids = context
    current = detail(client, ids)
    params = {"project_id": ids["project"], "start_date": "2026-10-04", "end_date": "2026-10-04"}
    assigned = client.get("/api/v1/images", headers=ids["headers"], params={**params, "workpoint_id": current["workpoint_id"]})
    assert assigned.status_code == 200, assigned.text
    assert ids["image"] in [image["id"] for image in assigned.json()["data"]["items"]]
    unassigned = client.get("/api/v1/images", headers=ids["headers"], params={**params, "unassigned": True})
    assert unassigned.status_code == 200 and unassigned.json()["data"]["total"] == 0
