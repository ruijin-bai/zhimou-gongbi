"""Independent HTTP closure through the actual registered /api/v1 router.

All users, images (metadata only) and ledger entries are explicit synthetic
fixtures. No app lifespan, network service, original database or files run.
"""
import httpx
from decimal import Decimal
from fastapi import FastAPI

from app.api.router import api_router
from app.core.exceptions import AppException, app_exception_handler
from app.dependencies import get_current_user, get_db
from app.models.user import User
from tests.test_measure_decisions import _run, _payload, _review_data, _observed, DAY, CUTOFF


def _app(db, ids):
    app = FastAPI()
    app.include_router(api_router, prefix="/api/v1")
    app.add_exception_handler(AppException, app_exception_handler)
    identity = {"id": ids["admin"]}
    async def user():
        return await db.get(User, identity["id"])
    async def session():
        yield db
    app.dependency_overrides[get_current_user] = user
    app.dependency_overrides[get_db] = session
    return app, identity


def test_registered_decision_dispatch_implementation_and_independent_review():
    async def case(db, ids):
        app, identity = _app(db, ids)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://synthetic") as client:
            prefix = "/api/v1/measure-decisions"
            params = dict(project_id=ids["project"], import_id=ids["plan"], p6_task_id=ids["activity"],
                as_of=DAY.isoformat(), fact_cutoff=CUTOFF.isoformat())
            context = await client.get(prefix + "/context", params=params)
            assert context.status_code == 200 and context.headers["cache-control"] == "private, no-store"
            assert Decimal(context.json()["data"]["task_options"][0]["remaining_quantity"]) == Decimal("80")
            data = (await _payload(db, ids)).model_dump(mode="json", by_alias=True)
            saved = await client.post(prefix, json=data)
            assert saved.status_code == 200, saved.text
            decision = saved.json()["data"]
            assert (await client.post(prefix, json=data)).json()["data"]["id"] == decision["id"]
            assert len((await client.get(prefix, params=params)).json()["data"]) == 1
            issue_path = f"/api/v1/issues/{decision['issue_id']}/transition"
            identity["id"] = ids["admin"]
            result = await client.post(issue_path, json={"action": "dispatch", "expected_version": 1})
            assert result.status_code == 200, result.text
            identity["id"] = ids["tech"]
            result = await client.post(issue_path, json={"action": "start", "expected_version": 2})
            assert result.status_code == 200, result.text
            result = await client.post(issue_path, json={"action": "submit_review", "expected_version": 3,
                "rectification_note": "合成实施后提请独立复查", "rectification_image_id": ids["images"][1]})
            assert result.status_code == 200, result.text
            decision["issue"] = result.json()["data"]
            await _observed(db, ids)
            await db.commit()
            identity["id"] = ids["reviewer"]
            review = _review_data(ids, decision, production_shifts="7.5", preparation_shifts="0.5",
                measurement_basis="合成岗位工时单据，非实际项目", assessment="observed_improvement").model_dump(mode="json")
            result = await client.post(f"{prefix}/{decision['id']}/reviews", json=review)
            assert result.status_code == 200, result.text
            closed = result.json()["data"]
            assert closed["issue"]["status"] == "closed" and closed["issue"]["version"] == 5
            observation = closed["reviews"][0]
            assert observation["production_shifts"] == "7.5" and observation["preparation_shifts"] == "0.5"
            assert observation["cost_amount"] is None
            assert observation["snapshot"]["comparison"]["production_shifts_delta"] == "-0.5"
            assert observation["snapshot"]["comparison"]["cost_delta"] is None
            retry = await client.post(f"{prefix}/{decision['id']}/reviews", json=review)
            assert retry.status_code == 200 and len(retry.json()["data"]["reviews"]) == 1
            reread = await client.get(f"{prefix}/by-issue/{decision['issue_id']}")
            assert reread.json()["data"]["comparison_snapshot"] == decision["comparison_snapshot"]
    _run(case)


def test_registered_router_rejects_current_cross_project_and_read_only_actors():
    async def case(db, ids):
        app, identity = _app(db, ids)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://synthetic") as client:
            prefix = "/api/v1/measure-decisions"
            data = (await _payload(db, ids)).model_dump(mode="json", by_alias=True)
            result = await client.post(prefix, json=data)
            assert result.status_code == 200, result.text
            decision = result.json()["data"]
            identity["id"] = ids["tech"]
            assert (await client.get(f"{prefix}/{decision['id']}")).status_code == 200
            assert (await client.post(prefix, json=data)).status_code == 403
            identity["id"] = ids["outsider"]
            assert (await client.get(prefix, params={"project_id": ids["project"]})).status_code == 403
            assert (await client.get(f"{prefix}/by-issue/{decision['issue_id']}")).status_code == 403
            del app.dependency_overrides[get_current_user]
            assert (await client.get(f"{prefix}/{decision['id']}")).status_code == 401
    _run(case)


def test_registered_context_requires_explicit_timezone_and_post_rejects_client_calculation():
    async def case(db, ids):
        app, _ = _app(db, ids)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://synthetic") as client:
            prefix = "/api/v1/measure-decisions"
            params = dict(project_id=ids["project"], import_id=ids["plan"], p6_task_id=ids["activity"],
                as_of=DAY.isoformat(), fact_cutoff=CUTOFF.isoformat())
            for cutoff in ("2026-10-01T12:00:00", "1790000000"):
                assert (await client.get(prefix + "/context", params=params | {"fact_cutoff": cutoff})).status_code == 422
            data = (await _payload(db, ids)).model_dump(mode="json", by_alias=True)
            assert (await client.post(prefix, json=data | {"comparison_result": {"savings": 999}})).status_code == 422
    _run(case)
