"""真实ASGI权限/固定版本/GET只读契约，无lifespan或业务初始化。"""
import asyncio
from uuid import uuid4

import httpx
from fastapi import FastAPI

from app.api import p6
from app.core.exceptions import AppException, app_exception_handler
from app.dependencies import get_current_user, get_db
from tests.test_p6_risk_explanations import risk_world


def test_http_permissions_fixed_version_and_no_writes():
    async def scenario(w):
        application = FastAPI()
        application.include_router(p6.router, prefix="/api/v1/p6")
        application.add_exception_handler(AppException, app_exception_handler)
        identity = {"user": w["reviewer"]}
        async def user(): return identity["user"]
        async def db(): yield w["db"]
        application.dependency_overrides[get_current_user] = user
        application.dependency_overrides[get_db] = db
        url = f"/api/v1/p6/imports/{w['plan'].id}/risk"
        params = {"project_id": str(w["project"].id), "p6_task_id": str(w["a"].id),
                  "as_of": "2026-10-01", "fact_cutoff": "2026-10-01"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="http://synthetic") as client:
            w["statements"].clear()
            response = await client.get(url, params=params)
            assert response.status_code == 200, response.text
            data = response.json()["data"]
            assert response.json()["code"] == 200 and data["import_id"] == str(w["plan"].id)
            assert data["rule_version"] == "p6-risk-v1" and data["fact_cutoff"].endswith("Z")
            assert data["actual"]["net_quantity"] is None and data["authority"]["percent_gap"] is None
            assert data["evidence_refs"]["work_task_ids"] == [str(w["stable"].id)]
            precise = await client.get(url, params={**params, "fact_cutoff": "2026-10-01T10:12:13.123456+02:00"})
            assert precise.status_code == 200 and precise.json()["data"]["fact_cutoff"] == "2026-10-01T08:12:13.123456Z"
            assert not [s for s in w["statements"] if s.lstrip().upper().startswith(("INSERT ", "UPDATE ", "DELETE "))]
            assert (await client.get(url, params={**params, "p6_task_id": str(w["later"].id)})).status_code == 404
            assert (await client.get(url, params={**params, "p6_task_id": str(uuid4())})).status_code == 404
            assert (await client.get(url, params={**params, "project_id": str(w["other"].id)})).status_code == 403
            assert (await client.get(url, params={**params, "as_of": "wrong"})).status_code == 422
            assert (await client.get(url, params={**params, "fact_cutoff": "wrong"})).status_code == 422
            assert (await client.get(url, params={**params, "limit": "501"})).status_code == 422
            assert (await client.get(url, params={"project_id": str(w["project"].id)})).status_code == 422
            identity["user"] = w["owner"]
            assert (await client.get(url, params=params)).status_code == 403
            identity["user"] = w["admin"]
            missing_url = f"/api/v1/p6/imports/{uuid4()}/risk"
            assert (await client.get(missing_url, params=params)).status_code == 404
            assert (await client.get(url, params={**params, "project_id": str(w["other"].id)})).status_code == 404
    asyncio.run(risk_world(scenario))
