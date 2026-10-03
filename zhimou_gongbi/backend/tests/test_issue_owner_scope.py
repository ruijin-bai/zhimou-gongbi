"""真实路由简表按整改权限过滤；候选与派发都不接受只读资料员。"""
import uuid
from types import SimpleNamespace
import pytest
from fastapi import FastAPI
import httpx
from app.api.issues import router
from app.core.exceptions import AppException, ValidationException, app_exception_handler
from app.dependencies import get_db, get_current_user
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from tests.test_issue_warning_closure import _run, _create


def test_owner_candidates_scope_and_service_guard():
    async def case(db, ids):
        doc = User(username="readonly-owner-" + uuid.uuid4().hex, password_hash="synthetic",
            full_name="合成资料员", role=UserRole.documenter)
        db.add(doc); await db.flush()
        db.add(UserProjectLink(user_id=doc.id, project_id=ids["project"])); await db.flush()
        app = FastAPI()
        app.include_router(router, prefix="/issues")
        app.add_exception_handler(AppException, app_exception_handler)
        async def session(): yield db
        async def actor(): return await db.get(User, ids["tech"])
        app.dependency_overrides[get_db] = session
        app.dependency_overrides[get_current_user] = actor
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://synthetic") as client:
            response = await client.get("/issues/owners", params={"project_id": ids["project"]})
            assert response.status_code == 200, response.text
            candidates = {row["id"] for row in response.json()["data"]}
            assert ids["tech"] in candidates and ids["reviewer"] in candidates
            assert str(doc.id) not in candidates and ids["outsider"] not in candidates
            denied = await client.get("/issues/owners", params={"project_id": ids["other"]})
            assert denied.status_code == 403
        with pytest.raises(ValidationException, match="整改权限"):
            await _create(db, ids, owner_id=str(doc.id))
    _run(case)
