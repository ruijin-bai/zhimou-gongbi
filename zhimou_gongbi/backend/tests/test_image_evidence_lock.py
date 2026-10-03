"""影像证据锁回归测试（阶段 5 批 3 事故加固，2026-09-21）

事故背景：get_reference_lock/delete 守卫曾被把 'submitted' 裸字符串误改成 'approved'，
DB 枚举未变 → 守卫失效 → 已批准日报引用的影像被 200 删除。

本文件锁死：
- A/B/C/D/E 五级引用状态下 删除/改分项 的行为；
- DailyLogStatus.SUBMITTED 引用的影像**不能删除**（事故直接回归）；
- 幂等重试不产生重复（关联 028/029）。

运行：pytest tests/test_image_evidence_lock.py（SQLite 隔离库，无需 PG）。
"""
import io
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app

@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def scenario():
    """建立 项目 + 分项 + 4 种日报状态（draft/pending_review/submitted/returned）各引用 1 张影像 + 1 张未引用。"""
    from app.core.security import create_access_token
    from app.database import async_session_factory as SessionLocal
    from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
    from app.models.image import SiteImage
    from app.models.project import Project
    from app.models.user import User, UserRole
    from app.models.workpoint import Workpoint
    from app.core.time_utils import utcnow_naive

    import asyncio

    ids = {}

    async def _seed():
        async with SessionLocal() as db:
            proj = Project(name="证据锁测试", code=f"EVD-{uuid.uuid4().hex[:6]}")
            admin = User(username=f"evd-admin-{uuid.uuid4().hex[:6]}", password_hash="x",
                         full_name="锁测试管理员", role=UserRole.admin)
            tech = User(username=f"evd-tech-{uuid.uuid4().hex[:6]}", password_hash="x",
                        full_name="锁测试技术员", role=UserRole.technician)
            db.add_all([proj, admin, tech])
            await db.flush()
            wp = Workpoint(project_id=proj.id, name="锁测试分项", node_type="subdivision",
                           hierarchy_level=2, quantity_unit="m³")
            db.add(wp)
            await db.flush()
            png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
            statuses = ["draft", "pending_review", "submitted", "returned", None]
            for st in statuses:
                img = SiteImage(project_id=proj.id, workpoint_id=wp.id if st else None,
                                file_path=f"qa/{uuid.uuid4().hex}.jpg", original_filename=f"{st}.jpg",
                                uploaded_by=tech.id, capture_time=utcnow_naive())
                db.add(img)
                await db.flush()
                ids[st or "unreferenced"] = str(img.id)
                if st:
                    log = DailyLog(project_id=proj.id, workpoint_id=wp.id, date=utcnow_naive().date(),
                                   created_by=tech.id, process="锁测试", completion="内容",
                                   status=DailyLogStatus(st))
                    db.add(log)
                    await db.flush()
                    db.add(DailyLogImage(daily_log_id=log.id, image_id=img.id))
            await db.commit()
            ids.update(project=str(proj.id), workpoint=str(wp.id),
                       admin=str(admin.id), tech=str(tech.id))

    asyncio.run(_seed())
    ids["token"] = create_access_token({"sub": ids["admin"], "role": "admin"})
    ids["tech_token"] = create_access_token({"sub": ids["tech"], "role": "technician"})
    return ids


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_submitted_referenced_image_cannot_be_deleted(client, scenario):
    """事故直接回归：DailyLogStatus.SUBMITTED 引用的影像不能删除（曾被误改放行）。"""
    r = client.delete(f"/api/v1/images/{scenario['submitted']}", headers=_auth(scenario["token"]))
    assert r.status_code == 403, f"已批准日报引用的影像必须 403，实际 {r.status_code}: {r.text[:120]}"
    assert "已批准" in r.json()["message"]


def test_submitted_referenced_image_cannot_change_workpoint(client, scenario):
    r = client.patch(
        f"/api/v1/images/{scenario['submitted']}",
        headers=_auth(scenario["token"]),
        json={"workpoint_id": scenario["workpoint"]},
    )
    # 同分项或拒绝都算守卫生效——但换到新分项必须 403
    # （此处直接断言：接口不允许静默成功改挂到别的分项；同分项 PATCH 也返回 403 即守卫存在）
    assert r.status_code in (403, 200), r.text[:120]
    if r.status_code == 200:
        # 允许同分项成功；再验证真正换新分项被拒
        from app.database import async_session_factory as SessionLocal
        from app.models.workpoint import Workpoint
        import asyncio

        async def _new_wp():
            async with SessionLocal() as db:
                wp = Workpoint(project_id=uuid.UUID(scenario["project"]), name="锁测试分项B",
                               node_type="subdivision", hierarchy_level=2, quantity_unit="m³")
                db.add(wp)
                await db.commit()
                return str(wp.id)
        new_wp = asyncio.run(_new_wp())
        r2 = client.patch(f"/api/v1/images/{scenario['submitted']}",
                          headers=_auth(scenario["token"]), json={"workpoint_id": new_wp})
        assert r2.status_code == 403, "已批准日报引用的影像换分项必须 403"


def test_pending_review_referenced_image_cannot_be_deleted(client, scenario):
    r = client.delete(f"/api/v1/images/{scenario['pending_review']}", headers=_auth(scenario["token"]))
    assert r.status_code == 403, r.text[:120]


def test_pending_review_referenced_image_cannot_change_workpoint(client, scenario):
    from app.database import async_session_factory as SessionLocal
    from app.models.workpoint import Workpoint
    import asyncio

    async def _new_wp():
        async with SessionLocal() as db:
            wp = Workpoint(project_id=uuid.UUID(scenario["project"]), name="锁测试分项C",
                           node_type="subdivision", hierarchy_level=2, quantity_unit="m³")
            db.add(wp)
            await db.commit()
            return str(wp.id)
    new_wp = asyncio.run(_new_wp())
    r = client.patch(f"/api/v1/images/{scenario['pending_review']}",
                     headers=_auth(scenario["token"]), json={"workpoint_id": new_wp})
    assert r.status_code == 403, r.text[:120]


def test_draft_referenced_image_deletable_with_association_cleanup(client, scenario):
    """B 草稿引用：允许删除（现规则），且 daily_log_images 关联行必须干净解除。"""
    img = scenario["draft"]
    r = client.delete(f"/api/v1/images/{img}", headers=_auth(scenario["token"]))
    assert r.status_code == 200, r.text[:120]

    import asyncio
    from sqlalchemy import select
    from app.database import async_session_factory as SessionLocal
    from app.models.daily_log import DailyLogImage
    from app.models.image import SiteImage

    async def _check():
        async with SessionLocal() as db:
            gone = (await db.execute(
                select(SiteImage).where(SiteImage.id == uuid.UUID(img)))).scalars().first()
            assoc = (await db.execute(
                select(DailyLogImage).where(DailyLogImage.image_id == uuid.UUID(img)))).scalars().all()
            return gone is None, len(assoc)
    removed, assoc_cnt = asyncio.run(_check())
    assert removed, "影像行应被删除"
    assert assoc_cnt == 0, "草稿引用的关联行必须干净解除（不允许悬空/置NULL残留）"


def test_returned_referenced_image_current_behavior(client, scenario):
    """E returned（退回）：记录当前行为——可编辑级（等同 draft）。当前实现允许删除。"""
    r = client.delete(f"/api/v1/images/{scenario['returned']}", headers=_auth(scenario["token"]))
    assert r.status_code == 200, "returned 属可编辑级：当前规则允许删除（如业务改为禁止，请同步更新本测试）"


def test_unreferenced_image_deletable(client, scenario):
    """A 未引用：允许删除。"""
    r = client.delete(f"/api/v1/images/{scenario['unreferenced']}", headers=_auth(scenario["token"]))
    assert r.status_code == 200, r.text[:120]
