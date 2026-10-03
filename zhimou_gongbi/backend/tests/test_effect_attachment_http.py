"""费用附件实际HTTP路由、合成登录/内存项目和私有临时文件。"""
import asyncio
import json

import httpx
import pytest
from fastapi import Depends, FastAPI, Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.effect_attachments import router
from app.core.exceptions import AppException, app_exception_handler
from app.dependencies import get_current_user, get_db
from app.models.user import User
from tests.test_effect_attachment_service import _configure, _pdf, _png
from tests.test_effect_measurement_service import _add, _run, _study


async def _http(env, scenario):
    app = FastAPI(); app.add_exception_handler(AppException, app_exception_handler)
    app.include_router(router, prefix="/effects")
    user_ids = {name: user.id for name, user in env.users.items()}
    async def db_session():
        async with env.factory() as db: yield db
    async def login(x_synthetic_role: str | None = Header(default=None), db: AsyncSession = Depends(get_db)):
        if x_synthetic_role not in user_ids: raise HTTPException(401, "synthetic login required")
        return await db.get(User, user_ids[x_synthetic_role])
    app.dependency_overrides[get_db] = db_session
    app.dependency_overrides[get_current_user] = login
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://synthetic.invalid") as client:
        await scenario(client)


def _headers(role="tech"):
    return {"X-Synthetic-Role": role}


def test_http_upload_pdf_list_review_private_download_and_project_scope(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    async def setup(env):
        study = await _study(env); measurement = await _add(env, study, actual_cost="12.345678", currency="NGN")
        path = f"/effects/studies/{study['id']}/measurements/{measurement['id']}/attachments"
        async def scenario(client):
            raw = _pdf(2)
            response = await client.post(path, params={"project_id": str(env.p)}, headers=_headers(),
                data={"expected_version": str(study["version"]), "expected_measurement_sha256": measurement["measurement_sha256"]},
                files={"file": ("untrusted.png", raw, "image/png")})
            assert response.status_code == 200, response.text
            attachment = response.json()["data"]
            assert attachment["mime_type"] == "application/pdf" and attachment["page_count"] == 2
            download_path = f"/effects/attachments/{attachment['id']}/file"
            download = await client.get(download_path, params={"project_id": str(env.p)}, headers=_headers("documenter"))
            assert download.status_code == 200 and download.content == raw
            assert download.headers["cache-control"] == "private, no-store" and download.headers["pragma"] == "no-cache"
            assert download.headers["content-disposition"].startswith("attachment; filename=")
            assert download.headers["x-content-type-options"] == "nosniff"
            assert "untrusted.png" not in download.headers["content-disposition"]
            for role, project, expected in [(None, env.p, 401), ("outsider", env.p, 403), ("admin", env.q, 404)]:
                denied = await client.get(download_path, params={"project_id": str(project)}, headers=_headers(role) if role else {})
                assert denied.status_code == expected
                assert str(tmp_path) not in denied.text
            assert (await client.get(download_path, headers=_headers())).status_code == 422
            review = await client.post(f"/effects/attachments/{attachment['id']}/reviews", params={"project_id": str(env.p)},
                headers=_headers("manager"), json={"expected_version": attachment["study_version"],
                    "expected_measurement_sha256": measurement["measurement_sha256"], "expected_byte_sha256": attachment["byte_sha256"],
                    "result": "consistent", "observed_amount": "12.345678", "observed_currency": "NGN",
                    "page_numbers": [2], "verification_basis": "合成第2页人工核对"})
            assert review.status_code == 200, review.text
            assert review.json()["data"]["reviewed_by"] == str(user_ids["manager"])
            listed = await client.get(path, params={"project_id": str(env.p)}, headers=_headers("documenter"))
            assert listed.status_code == 200 and listed.json()["data"][0]["cost_evidence_status"] == "human_checked_consistent"
            assert str(tmp_path) not in listed.text and "storage_key" not in listed.text
        user_ids = {name: user.id for name, user in env.users.items()}
        await _http(env, scenario)
    asyncio.run(_run(setup))


@pytest.mark.parametrize("mutation", ["doc_upload", "anonymous", "uploader", "path", "reviewer", "bad_sha", "missing_project"])
def test_http_rejects_write_permissions_identity_and_path_forgery(monkeypatch, tmp_path, mutation):
    _configure(monkeypatch, tmp_path)
    async def setup(env):
        study = await _study(env); measurement = await _add(env, study)
        path = f"/effects/studies/{study['id']}/measurements/{measurement['id']}/attachments"
        async def scenario(client):
            data = {"expected_version": str(study["version"]), "expected_measurement_sha256": measurement["measurement_sha256"]}
            if mutation == "uploader": data["uploaded_by"] = str(env.users["manager"].id)
            if mutation == "path": data["storage_key"] = "../../private.png"
            if mutation == "bad_sha": data["expected_measurement_sha256"] = "not-a-hash"
            response = await client.post(path, params={} if mutation == "missing_project" else {"project_id": str(env.p)},
                headers={} if mutation == "anonymous" else _headers("documenter" if mutation == "doc_upload" else "tech"),
                data=data, files={"file": ("synthetic.png", _png(), "image/png")})
            expected = 403 if mutation == "doc_upload" else 401 if mutation == "anonymous" else 200 if mutation == "reviewer" else 422
            assert response.status_code == expected, response.text
            if mutation == "reviewer":
                attachment = response.json()["data"]
                result = await client.post(f"/effects/attachments/{attachment['id']}/reviews", params={"project_id": str(env.p)},
                    headers=_headers("manager"), json={"expected_version": attachment["study_version"],
                        "expected_measurement_sha256": measurement["measurement_sha256"], "expected_byte_sha256": attachment["byte_sha256"],
                        "result": "insufficient", "verification_basis": "合成", "reviewed_by": str(env.users["other_manager"].id)})
                assert result.status_code == 422
            else:
                listed = await client.get(path, params={"project_id": str(env.p)}, headers=_headers("documenter"))
                assert listed.status_code == 200 and listed.json()["data"] == []
        await _http(env, scenario)
    asyncio.run(_run(setup))
