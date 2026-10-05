"""U02: project-time contract and actual API dependency denial, isolated DB only."""
import uuid
import asyncio
from datetime import datetime, date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.dependencies import get_current_user
from app.models.user import UserRole
from app.core.permissions import ROLE_PERMISSIONS
from app.core.permission_codes import Permissions
from app.core.time_utils import project_date, project_day_bounds
from app.schemas.project import ProjectCreate, ProjectUpdate
from app.services.project_service import ProjectService
from app.core.exceptions import ValidationException
from app.models import Base, Project, Workpoint, DailyLog, User
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker


def test_project_timezone_and_legacy_client_defaults():
    old = ProjectCreate(name="Synthetic old client", code="legacy-test")
    assert old.timezone is None and old.data_environment == "legacy_unknown"
    new = ProjectCreate(name="Synthetic", code="test", timezone="Africa/Lagos", data_environment="production")
    assert new.timezone == "Africa/Lagos"
    assert "data_environment" not in ProjectUpdate(name="rename").model_fields_set
    with pytest.raises(ValidationError):
        ProjectCreate(name="bad", code="bad", timezone="Africa/NotAZone")


def test_project_day_and_dst_boundaries():
    assert project_date(datetime(2026, 10, 4, 23, 10), "Africa/Lagos") == date(2026, 10, 5)
    start, end = project_day_bounds(date(2026, 10, 5), "Africa/Lagos")
    assert start == datetime(2026, 10, 4, 23) and end == datetime(2026, 10, 5, 23)
    spring = project_day_bounds(date(2026, 3, 8), "America/New_York")
    assert (spring[1] - spring[0]).total_seconds() == 23 * 3600


def test_existing_record_timezone_cannot_change_and_old_updates_preserve_environment():
    asyncio.run(_existing_record_timezone_check())


async def _existing_record_timezone_check():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        project = Project(name="Synthetic", code="time", timezone="Africa/Lagos", data_environment="production")
        user = User(username="test-time", password_hash="unusable", full_name="Synthetic", role=UserRole.technician)
        db.add_all([project, user]); await db.flush()
        wp = Workpoint(project_id=project.id, name="Synthetic")
        db.add(wp); await db.flush()
        db.add(DailyLog(project_id=project.id, workpoint_id=wp.id, date=date(2026, 10, 1), created_by=user.id))
        await db.flush()
        updated = await ProjectService.update_project(str(project.id), ProjectUpdate(name="renamed"), db)
        assert updated["data_environment"] == "production" and updated["timezone"] == "Africa/Lagos"
        with pytest.raises(ValidationException):
            await ProjectService.update_project(str(project.id), ProjectUpdate(timezone="UTC"), db)
    await engine.dispose()


def test_viewer_matrix_contains_only_explicit_read_permissions():
    assert set(ROLE_PERMISSIONS[UserRole.viewer]) == {
        Permissions.DASHBOARD_VIEW, Permissions.PROJECTS_VIEW, Permissions.WORKPOINTS_VIEW,
        Permissions.DAILY_LOGS_VIEW, Permissions.REPORTS_VIEW, Permissions.ISSUES_VIEW,
        Permissions.COCKPIT_VIEW, Permissions.P6_VIEW,
    }
    assert Permissions.REPORTS_GENERATE in ROLE_PERMISSIONS[UserRole.manager]
    assert Permissions.REPORTS_GENERATE not in ROLE_PERMISSIONS[UserRole.documenter]


def test_viewer_cannot_enumerate_other_project_or_unassigned_scope():
    viewer = SimpleNamespace(id=uuid.uuid4(), role=UserRole.viewer, is_active=True, _cached_project_ids=[])
    app.dependency_overrides[get_current_user] = lambda: viewer
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/projects/" + str(uuid.uuid4())).status_code == 403
            assert client.get("/api/v1/reports/weekly").status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.parametrize("method,path,payload", [
    ("post", "/projects", {"name": "bad", "code": "bad"}),
    ("post", "/daily-logs", {"workpoint_id": str(uuid.uuid4()), "date": "2026-10-01"}),
    ("post", "/reports/weekly/generate", {"project_id": str(uuid.uuid4()), "week_start": "2026-09-28"}),
    ("post", "/issues", {"project_id": str(uuid.uuid4()), "title": "bad"}),
])
def test_viewer_write_api_denied_before_any_business_write(method, path, payload):
    viewer = SimpleNamespace(id=uuid.uuid4(), role=UserRole.viewer, is_active=True)
    app.dependency_overrides[get_current_user] = lambda: viewer
    try:
        with TestClient(app, raise_server_exceptions=True) as client:
            response = getattr(client, method)("/api/v1" + path, json=payload)
            assert response.status_code == 403, response.text
    finally:
        app.dependency_overrides.pop(get_current_user, None)
