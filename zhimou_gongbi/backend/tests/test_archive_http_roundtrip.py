"""真实路由、逐请求提交/新会话：上传不得改变冻结日报的影像签名。

全部项目/身份/任务和 PNG 均为本测试即时生成的合成资料。无应用 lifespan、
种子、业务库、原上传资料或外部请求；只有本测试临时目录接收合成文件。
"""
import asyncio
import copy
import io
import json
from datetime import date

import httpx
import pytest
from fastapi import Depends, FastAPI, Header
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.models  # noqa: F401 -- 注册完整合成 schema
from app.api import daily_logs, fact_ledger, images, data_assets, export, reports, p6, warnings, issues
from app.config import settings
from app.core.exceptions import AppException, app_exception_handler
from app.database import Base
from app.dependencies import get_current_user, get_db
from app.models.daily_log import DailyLog
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.models.workpoint import Workpoint
from app.services.archive_service import ArchiveService, build_payload

DAY = date(2026, 10, 1)


def _difference(before, after, prefix=""):
    """只用于诊断载荷差异，不修改签名算法或 ORM。"""
    if isinstance(before, dict) and isinstance(after, dict):
        result = {}
        for key in sorted(before.keys() | after.keys()):
            result.update(_difference(before.get(key), after.get(key), f"{prefix}.{key}".lstrip(".")))
        return result
    return {} if before == after else {prefix: {"approval": before, "persisted": after}}


async def _run_http(monkeypatch, tmp_path, scenario, *, authenticated=False):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as db:
            project = Project(name="合成 HTTP 留底", code="SYN-ARCHIVE-HTTP")
            users = {
                "tech": User(username="synthetic-tech", password_hash="unused", full_name="合成编制", role=UserRole.technician),
                "pm": User(username="synthetic-pm", password_hash="unused", full_name="合成复核", role=UserRole.project_manager),
                "manager": User(username="synthetic-manager", password_hash="unused", full_name="合成管理", role=UserRole.manager),
            }
            password = None
            if authenticated:
                import secrets
                from app.core.security import hash_password
                password = secrets.token_urlsafe(24)
                for user in users.values():
                    user.password_hash = hash_password(password)
            db.add_all([project, *users.values()])
            await db.flush()
            wp = Workpoint(project_id=project.id, name="合成上传部位", code="SYN-HTTP-WP", node_type="subdivision")
            db.add(wp)
            db.add_all(UserProjectLink(user_id=user.id, project_id=project.id) for user in users.values())
            await db.commit()
            project_id, workpoint_id = str(project.id), str(wp.id)
            user_ids = {role: str(user.id) for role, user in users.items()}

        app = FastAPI()
        from app.api.auth import router as auth_router
        app.include_router(auth_router, prefix='/auth')
        app.add_exception_handler(AppException, app_exception_handler)
        app.include_router(daily_logs.router, prefix="/daily-logs")
        app.include_router(fact_ledger.router, prefix="/ledger")
        app.include_router(images.router, prefix="/images")
        app.include_router(data_assets.router, prefix="/data-assets")
        app.include_router(export.router, prefix="/export")
        app.include_router(reports.router, prefix="/reports")
        app.include_router(p6.router, prefix="/p6")
        app.include_router(warnings.router, prefix="/warnings")
        app.include_router(issues.router, prefix="/issues")
        from app.api.collection_report_rules import router as collection_rules_router
        app.include_router(collection_rules_router, prefix="/collection-report-rules")
        from app.api.ai_automation import router as automation_router
        from app.api.recognition import router as recognition_router
        from app.api.project_configuration import router as configuration_router
        app.include_router(configuration_router, prefix="/project-configuration")
        app.include_router(automation_router, prefix="/ai-automation")
        app.include_router(recognition_router, prefix="/recognition")
        from app.api.scene_records import router as scene_router
        app.include_router(scene_router, prefix="/scene-records")
        session_sequence = []

        async def isolated_db():
            # 必须逐请求新建：同一 session 的 identity map 会掩盖提交后漂移。
            async with factory() as db:
                db.info["synthetic_request_number"] = len(session_sequence) + 1
                session_sequence.append(db.info["synthetic_request_number"])
                try:
                    yield db
                    await db.commit()
                except Exception:
                    await db.rollback()
                    raise

        async def synthetic_user(x_synthetic_role: str = Header(...), db: AsyncSession = Depends(get_db)):
            return await db.get(User, user_ids[x_synthetic_role])

        app.dependency_overrides[get_db] = isolated_db
        if not authenticated:
            app.dependency_overrides[get_current_user] = synthetic_user
        monkeypatch.setattr(images.image_service.storage, "upload_dir", str(tmp_path))
        monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
        original_compute = ArchiveService.compute_signature
        observed = []

        async def capture_payload(db, log):
            result = await original_compute(db, log)
            image_ids = await ArchiveService._image_ids(db, str(log.id))
            observed.append({"request": db.info["synthetic_request_number"], "log_id": str(log.id),
                "payload": copy.deepcopy(build_payload(log, image_ids)), "sha256": result["sha256"]})
            return result

        monkeypatch.setattr(ArchiveService, "compute_signature", staticmethod(capture_payload))
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://synthetic.invalid") as client:
            tokens = {}
            if authenticated:
                assert (await client.get('/auth/me')).status_code == 401
                assert (await client.get('/auth/me', headers={'Authorization': 'Bearer invalid-synthetic'})).status_code == 401
                assert (await client.post('/auth/login', json={'username': users['tech'].username, 'password': 'incorrect-synthetic'})).status_code == 401
                for role, user in users.items():
                    login = await client.post('/auth/login', json={'username': user.username, 'password': password})
                    assert login.status_code == 200, 'Isolated credential login failed'
                    tokens[role] = login.json()['data']['access_token']
                    identity = await client.get('/auth/me', headers={'Authorization': 'Bearer ' + tokens[role]})
                    assert identity.status_code == 200
                    assert identity.json()['data']['id'] == user_ids[role]

            async def request(role, method, path, *, expected=200, raw=False, **kwargs):
                headers = {'Authorization': 'Bearer ' + tokens[role]} if authenticated else {"X-Synthetic-Role": role}
                response = await client.request(method, path, headers=headers, **kwargs)
                assert response.status_code == expected, f"{role} {method} {path}: {response.status_code} {response.text}"
                return response if raw else response.json()["data"]

            task = await request("manager", "POST", "/ledger/tasks", json={
                "project_id": project_id, "workpoint_id": workpoint_id, "process_code": "SYN-FILL",
                "process_name": "合成填筑", "unit": "m3", "target_quantity": 100,
                "unit_price": 2.5, "currency": "NGN", "price_basis": "合成清单 v1",
            })
            photo_number = 0

            async def photo(role="tech"):
                nonlocal photo_number
                photo_number += 1
                content = io.BytesIO()
                Image.new("RGB", (16, 16), (photo_number * 30, 40, 50)).save(content, format="PNG")
                data = await request(role, "POST", "/images/upload", data={
                    "project_id": project_id, "workpoint_id": workpoint_id, "capture_method": "phone",
                    "capture_time": DAY.isoformat() + "T10:00:00Z", "remark": "SYNTHETIC ONLY",
                    "idempotency_key": f"synthetic-http-photo-{photo_number}",
                }, files={"files": (f"synthetic-{photo_number}.png", content.getvalue(), "image/png")})
                assert len(data) == 1
                return data[0]

            async def create_log(*, process="合成填筑", image_ids=None):
                return await request("tech", "POST", "/daily-logs", json={
                    "date": DAY.isoformat(), "workpoint_id": workpoint_id, "work_task_id": task["id"],
                    "process": process, "completion": "合成完成 10 方", "personnel_count": 2,
                    "machinery_count": 1, "quantity_done": 10, "quantity_unit": "m3",
                    "image_ids": image_ids or [],
                })

            async def submit(log):
                readiness = await request("tech", "GET", f"/daily-logs/{log['id']}/readiness")
                assert readiness["ready"] is True, readiness
                return await request("tech", "POST", f"/daily-logs/{log['id']}/submit")

            async def approve(log):
                await submit(log)
                approved = await request("pm", "POST", f"/daily-logs/{log['id']}/approve",
                    json={"expected_version": log["version"]})
                assert approved["actual_entry_id"] and approved["signature"]["sha256"]
                return approved

            await scenario(request, photo, create_log, submit, approve, observed, factory)
            assert len(session_sequence) > 3
    finally:
        await engine.dispose()


def test_approval_is_intact_in_new_http_session_and_can_be_corrected(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        first = await photo()
        log = await create_log(image_ids=[first["id"]])
        approved = await approve(log)
        verified = await request("pm", "GET", f"/daily-logs/{log['id']}/verification")
        diff = _difference(observed[0]["payload"], observed[-1]["payload"])
        assert verified["status"] == "intact", json.dumps(diff, ensure_ascii=False)
        assert not diff and observed[0]["request"] != observed[-1]["request"]
        assert verified["recorded_sha256"] == approved["signature"]["sha256"]
        corrected = await request("pm", "POST", f"/daily-logs/{log['id']}/correct-approval",
            json={"reason": "合成正常撤回"})
        assert corrected["status"] == "returned"
        assert corrected["approved_by"] and corrected["approved_at"]
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_later_same_day_upload_keeps_approved_images_and_signature(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        first = await photo()
        log = await create_log(image_ids=[first["id"]])
        approved = await approve(log)
        baseline = await request("pm", "GET", f"/daily-logs/{log['id']}/verification")
        assert baseline["status"] == "intact"
        later = await photo()  # 与整改图路径相同：同日、同部位，单独的新请求。
        detail = await request("pm", "GET", f"/daily-logs/{log['id']}")
        verified = await request("pm", "GET", f"/daily-logs/{log['id']}/verification")
        diff = _difference(observed[0]["payload"], observed[-1]["payload"])
        assert verified["status"] == "intact", json.dumps(diff, ensure_ascii=False)
        assert not diff
        assert later["bound_daily_log_id"] is None
        assert {image["id"] for image in detail["images"]} == {first["id"]}
        assert detail["version"] == approved["version"]
        assert detail["confirmed_facts"] == approved["confirmed_facts"]
        assert verified["recorded_sha256"] == baseline["recorded_sha256"]
        assert len(verified["history"]) == 1  # 不允许用重签盖住自动追加。
        corrected = await request("pm", "POST", f"/daily-logs/{log['id']}/correct-approval",
            json={"reason": "合成整改照片上传后正常撤回"})
        assert corrected["status"] == "returned"
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_later_upload_does_not_append_pending_review_evidence(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        first = await photo()
        log = await create_log(image_ids=[first["id"]])
        submitted = await submit(log)
        later = await photo()
        detail = await request("pm", "GET", f"/daily-logs/{log['id']}")
        assert later["bound_daily_log_id"] is None
        assert {image["id"] for image in detail["images"]} == {first["id"]}
        assert detail["status"] == "pending_review" and detail["version"] == submitted["version"]
        assert detail["confirmed_facts"] == submitted["confirmed_facts"]
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


@pytest.mark.parametrize("returned", [False, True], ids=["unique-draft", "unique-returned"])
def test_unique_mutable_daily_log_can_receive_uploaded_image(monkeypatch, tmp_path, returned):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        first = await photo()
        log = await create_log(image_ids=[first["id"]])
        if returned:
            await submit(log)
            await request("pm", "POST", f"/daily-logs/{log['id']}/return",
                json={"reason": "合成退回补充", "expected_version": log["version"]})
        later = await photo()
        detail = await request("tech", "GET", f"/daily-logs/{log['id']}")
        assert later["bound_daily_log_id"] == log["id"]
        assert {image["id"] for image in detail["images"]} == {first["id"], later["id"]}
        assert detail["status"] == ("returned" if returned else "draft")
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_multiple_mutable_process_logs_do_not_guess_image_assignment_or_500(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        a = await create_log(process="合成压实")
        b = await create_log(process="合成填筑")
        image = await photo()
        assert image["bound_daily_log_id"] is None
        for log in (a, b):
            detail = await request("tech", "GET", f"/daily-logs/{log['id']}")
            assert detail["images"] == []
        saved = await request("tech", "GET", f"/images/{image['id']}")
        assert saved["id"] == image["id"]  # 没有猜日报不妨碍影像正常归档。
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_unique_draft_beside_approved_daily_log_receives_image_without_changing_approved_log(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        first = await photo()
        locked = await create_log(process="合成冻结工序", image_ids=[first["id"]])
        await approve(locked)
        before = await request("pm", "GET", f"/daily-logs/{locked['id']}")
        draft = await create_log(process="合成仍在填报的工序")
        later = await photo()
        assert later["bound_daily_log_id"] == draft["id"]
        editable = await request("tech", "GET", f"/daily-logs/{draft['id']}")
        after = await request("pm", "GET", f"/daily-logs/{locked['id']}")
        assert {image["id"] for image in editable["images"]} == {later["id"]}
        assert {image["id"] for image in after["images"]} == {first["id"]}
        assert after["status"] == "submitted"
        assert after["version"] == before["version"] and after["confirmed_facts"] == before["confirmed_facts"]
        verified = await request("pm", "GET", f"/daily-logs/{locked['id']}/verification")
        assert verified["status"] == "intact" and len(verified["history"]) == 1
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_real_content_tampering_still_blocks_correction_and_never_resigns(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        first = await photo()
        log = await create_log(image_ids=[first["id"]])
        approved = await approve(log)
        before = await request("pm", "GET", f"/daily-logs/{log['id']}")
        assert before["output_value_published_at"] is not None
        # 仅本用例的独立内存库：模拟绕过服务层改内容，不触碰任何业务数据。
        async with factory() as synthetic_db:
            entity = await synthetic_db.get(DailyLog, log["id"])
            entity.completion = "合成绕过服务的内容篡改"
            await synthetic_db.commit()
        verified = await request("pm", "GET", f"/daily-logs/{log['id']}/verification")
        assert verified["status"] == "tampered"
        assert verified["recorded_sha256"] == approved["signature"]["sha256"]
        assert verified["current_sha256"] != verified["recorded_sha256"]
        await request("pm", "POST", f"/daily-logs/{log['id']}/correct-approval", expected=422,
            json={"reason": "合成篡改不可获得重签"})
        detail = await request("pm", "GET", f"/daily-logs/{log['id']}")
        assert detail["status"] == "submitted" and detail["version"] == approved["version"]
        assert detail["output_value_published_at"] == before["output_value_published_at"]
        after = await request("pm", "GET", f"/daily-logs/{log['id']}/verification")
        assert after["status"] == "tampered" and len(after["history"]) == 1
        assert after["recorded_sha256"] == verified["recorded_sha256"]
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))
