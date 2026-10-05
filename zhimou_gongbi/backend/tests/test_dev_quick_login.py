"""开发期角色快捷登录：默认关闭即 404；开启后只对 sim_ 且只属于 -SIM 项目的账号签发会话。"""
import asyncio

import httpx
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models  # noqa: F401 -- 注册完整合成 schema
from app.api import auth
from app.config import settings
from app.core.exceptions import AppException, app_exception_handler
from app.core.security import verify_access_token
from app.database import Base
from app.dependencies import get_db
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink


def _run(monkeypatch, enabled, scenario):
    monkeypatch.setattr(settings, "DEV_QUICK_LOGIN", enabled)

    async def main():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as db:
                sim = Project(name="【仿真】合成", code="SYN-LOT1-SIM")
                real = Project(name="真实项目", code="SYN-REAL")
                users = {
                    "sim_leader": User(username="sim_leader", password_hash="x", full_name="仿真·领导", role=UserRole.manager, workbench_role="leader"),
                    "sim_outsider": User(username="sim_outsider", password_hash="x", full_name="仿真·无项目", role=UserRole.technician),
                    "sim_mixed": User(username="sim_mixed", password_hash="x", full_name="仿真·混入真实项目", role=UserRole.technician),
                    "sim_off": User(username="sim_off", password_hash="x", full_name="仿真·已停用", role=UserRole.technician, is_active=False),
                    "sim_root": User(username="sim_root", password_hash="x", full_name="仿真·管理员", role=UserRole.admin),
                    "real_pm": User(username="real_pm", password_hash="x", full_name="真实工程", role=UserRole.project_manager),
                }
                db.add_all([sim, real, *users.values()])
                await db.flush()
                db.add_all([UserProjectLink(user_id=users["sim_leader"].id, project_id=sim.id),
                            UserProjectLink(user_id=users["sim_mixed"].id, project_id=sim.id),
                            UserProjectLink(user_id=users["sim_mixed"].id, project_id=real.id),
                            UserProjectLink(user_id=users["real_pm"].id, project_id=sim.id)])
                await db.commit()

            app = FastAPI()
            app.add_exception_handler(AppException, app_exception_handler)
            app.include_router(auth.router, prefix="/auth")

            async def isolated_db():
                async with factory() as db:
                    yield db

            app.dependency_overrides[get_db] = isolated_db
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://synthetic.invalid") as client:
                await scenario(client)
        finally:
            await engine.dispose()

    asyncio.run(main())


def test_disabled_by_default_returns_404(monkeypatch):
    assert settings.model_fields["DEV_QUICK_LOGIN"].default is False

    async def scenario(client):
        assert (await client.get("/auth/dev-accounts")).status_code == 404
        assert (await client.post("/auth/dev-login", json={"username": "sim_leader"})).status_code == 404

    _run(monkeypatch, False, scenario)


def test_enabled_lists_and_logs_in_only_simulation_accounts(monkeypatch):
    async def scenario(client):
        r = await client.get("/auth/dev-accounts")
        assert r.status_code == 200
        accounts = {a["username"]: a for a in r.json()["data"]}
        assert set(accounts) == {"sim_leader", "sim_outsider"}
        assert accounts["sim_leader"]["projects"] == ["SYN-LOT1"] and accounts["sim_leader"]["workbench_label"] == "领导"

        r = await client.post("/auth/dev-login", json={"username": "sim_leader"})
        assert r.status_code == 200
        data = r.json()["data"]
        assert data["user"]["username"] == "sim_leader"
        assert verify_access_token(data["access_token"])["username"] == "sim_leader"

        for name in ("real_pm", "sim_mixed", "sim_off", "sim_root", "sim_nobody", "admin"):
            r = await client.post("/auth/dev-login", json={"username": name})
            assert r.status_code == 403, name
            assert "access_token" not in r.text

    _run(monkeypatch, True, scenario)
