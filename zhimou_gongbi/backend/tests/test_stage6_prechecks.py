"""阶段 6 部署前守卫：批准态语义 + 孤儿签名不再新增（2026-09-23）。

预检结论（本轮）：
1) 全仓无 `approved_at/approved_by IS NOT NULL` 判"当前已批准"的路径——批准态一律用
   `status == submitted`；统计口径一律用 `output_value_published_at IS NOT NULL`。
   本测试把该约定固化为源码守卫。
2) 历史孤儿 ArchiveSignature = 145 条（2026-09-17/18，seed --reset 与"删除边界收紧前"的
   日报删除遗留；entity_id 无 FK 是机制）。当前路径不应再产生新孤儿——本测试用真实链路证明。

运行：pytest tests/test_stage6_prechecks.py
"""
import re
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

BACKEND = Path(__file__).resolve().parents[1]


def test_no_business_query_uses_approved_flags_as_current_state():
    """源码守卫：禁止用 approved_at/approved_by 非空判断"当前已批准"。"""
    bad = []
    pattern = re.compile(
        r"(approved_at|approved_by)\s*(\.isnot\s*\(\s*None\s*\)|is not None|!=\s*None)"
    )
    for py in (BACKEND / "app").rglob("*.py"):
        text = py.read_text(encoding="utf-8")
        for m in pattern.finditer(text):
            line_no = text[: m.start()].count("\n") + 1
            line = text.splitlines()[line_no - 1].strip()
            if line.startswith("#"):
                continue
            bad.append(f"{py.relative_to(BACKEND)}:{line_no}: {line[:100]}")
    assert not bad, (
        "批准态必须用 status==submitted 判断（approved_by/at 会因正式更正而保留为历史）：\n"
        + "\n".join(bad)
    )


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_new_paths_do_not_create_orphan_signatures(client):
    """真实链路：批准产生签名 → 尝试删除被拒（签名 parent 仍在）；draft 删除不产生孤儿。"""
    import asyncio
    from datetime import datetime

    from app.core.security import create_access_token
    from app.database import engine, Base, async_session_factory as SessionLocal
    from app.models.archive_signature import ArchiveSignature
    from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
    from app.models.image import SiteImage
    from app.models.project import Project
    from app.models.user import User, UserRole
    from app.models.user_project_link import UserProjectLink
    from app.models.workpoint import Workpoint

    ids = {}

    async def _setup():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with SessionLocal() as db:
            proj = Project(name="孤儿守卫", code=f"ORPH-{uuid.uuid4().hex[:6]}")
            tech = User(username=f"op-t-{uuid.uuid4().hex[:6]}", password_hash="x",
                        full_name="孤儿技术员", role=UserRole.technician)
            mgr = User(username=f"op-m-{uuid.uuid4().hex[:6]}", password_hash="x",
                       full_name="孤儿经理", role=UserRole.project_manager)
            db.add_all([proj, tech, mgr])
            await db.flush()
            wp = Workpoint(project_id=proj.id, name="孤儿分项", node_type="subdivision",
                           hierarchy_level=2, quantity_unit="m³", unit_price=100)
            db.add(wp)
            await db.flush()
            db.add_all([UserProjectLink(user_id=tech.id, project_id=proj.id),
                        UserProjectLink(user_id=mgr.id, project_id=proj.id)])

            async def _mk_log(d, status=DailyLogStatus.draft, with_sig=False):
                log = DailyLog(project_id=proj.id, workpoint_id=wp.id,
                               date=datetime.fromisoformat(d).date(), created_by=tech.id,
                               process="孤儿守卫工序", completion="完成", personnel_count=5,
                               machinery_count=1, quantity_done=10, quantity_unit="m³",
                               status=status)
                db.add(log)
                await db.flush()
                img = SiteImage(project_id=proj.id, workpoint_id=wp.id,
                                file_path=f"orph/{uuid.uuid4().hex}.jpg",
                                original_filename="orph.jpg", uploaded_by=tech.id,
                                capture_time=datetime.fromisoformat(f"{d}T10:00:00"))
                db.add(img)
                await db.flush()
                db.add(DailyLogImage(daily_log_id=log.id, image_id=img.id))
                if with_sig:
                    db.add(ArchiveSignature(entity_type="daily_log", entity_id=log.id,
                                            content_sha256="x" * 64, revision=1,
                                            signed_by=mgr.id))
                return str(log.id)

            ids["draft"] = await _mk_log("2026-06-01")                      # 纯草稿（无签名）
            ids["approved"] = await _mk_log("2026-06-02", DailyLogStatus.submitted, with_sig=True)
            await db.commit()
            ids.update(project=str(proj.id),
                       tech_token=create_access_token({"sub": str(tech.id), "role": "technician"}),
                       mgr_token=create_access_token({"sub": str(mgr.id), "role": "project_manager"}))
    asyncio.run(_setup())

    mgr = {"Authorization": f"Bearer {ids['mgr_token']}"}
    tech = {"Authorization": f"Bearer {ids['tech_token']}"}

    async def _orphans():
        from sqlalchemy import select
        async with SessionLocal() as db:
            rows = (await db.execute(select(ArchiveSignature))).scalars().all()
            log_ids = {str(r) for r in (await db.execute(select(DailyLog.id))).scalars().all()}
            return [r for r in rows if str(r.entity_id) not in log_ids]

    # ① 已批准日报禁止删除 → 签名 parent 必然存在（不产生孤儿）
    r = client.delete(f"/api/v1/daily-logs/{ids['approved']}", headers=mgr)
    assert r.status_code == 403, f"已批准日报必须禁止删除，实际 {r.status_code}"
    assert len(asyncio.run(_orphans())) == 0, "拒绝删除后不得出现孤儿签名"

    # ② 草稿可删（无签名 → 不产生孤儿）
    r2 = client.delete(f"/api/v1/daily-logs/{ids['draft']}", headers=tech)
    assert r2.status_code == 200, r2.text[:120]
    assert len(asyncio.run(_orphans())) == 0, "draft 删除不得产生孤儿签名（draft 无留底签名）"


# ============================================================================
# 阶段 6 清洁部署演练发现 P1：部署态空库首启会灌入 4 个演示项目 + 27 张演示影像
# 原因：seed() 无条件创建 SEED_PROJECTS（只硬化了账号，没硬化业务数据）。
# 修复：SEED_DEMO_DATA 开关 + 部署态走 _bootstrap_deploy（仅 admin + 全局模板）。
# 以下三条守卫锁死该边界，防止回归。
# ============================================================================


def test_should_seed_demo_data_gate(monkeypatch):
    """判定函数语义：部署态默认不灌演示数据，除非显式 SEED_DEMO_DATA=true。"""
    from app import config

    monkeypatch.setattr(config, "_IS_DEPLOYED", True)
    monkeypatch.setattr(config.settings, "SEED_DEMO_DATA", False)
    assert config.should_seed_demo_data() is False, "部署态默认必须禁止演示数据"

    monkeypatch.setattr(config.settings, "SEED_DEMO_DATA", True)
    assert config.should_seed_demo_data() is True, "显式开启后应允许（演示环境）"

    monkeypatch.setattr(config, "_IS_DEPLOYED", False)
    monkeypatch.setattr(config.settings, "SEED_DEMO_DATA", False)
    assert config.should_seed_demo_data() is True, "开发态（SQLite）保持原行为"


def test_seed_calls_gate_before_creating_projects():
    """源码守卫：seed() 必须在创建演示项目**之前**过 should_seed_demo_data()。"""
    text = (BACKEND / "seed.py").read_text(encoding="utf-8")
    gate = text.find("should_seed_demo_data()")
    first_project = text.find("for p_data in SEED_PROJECTS")
    assert gate != -1, "seed.py 必须引用 should_seed_demo_data 开关"
    assert first_project != -1, "未找到演示项目创建段（SEED_PROJECTS）"
    assert gate < first_project, "开关必须在创建演示项目之前生效，否则演示数据已落库"

    compose = (BACKEND.parent / "docker-compose.prod.yml").read_text(encoding="utf-8")
    assert "SEED_DEMO_DATA" in compose, "生产编排必须显式声明 SEED_DEMO_DATA（默认 false）"


def test_bootstrap_deploy_creates_admin_only(tmp_path, monkeypatch):
    """行为验证：部署态引导只产出 admin + 全局模板，零项目/零影像。"""
    import asyncio
    import seed as seed_mod
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    import app.models  # noqa: F401  确保全部模型注册到 Base.metadata
    from app.models import Base
    from app.models.daily_log_template import DailyLogTemplate
    from app.models.image import SiteImage
    from app.models.project import Project
    from app.models.user import User

    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", "Boot@2026!Strong")

    db_file = tmp_path / "bootstrap_only.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")

    async def _run():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with SessionLocal() as s:
                await seed_mod._bootstrap_deploy(s)
            async with SessionLocal() as s:
                users = (await s.execute(select(User))).scalars().all()
                projects = (await s.execute(select(Project))).scalars().all()
                images = (await s.execute(select(SiteImage))).scalars().all()
                tpls = (await s.execute(select(DailyLogTemplate))).scalars().all()
                return users, projects, images, tpls
        finally:
            await engine.dispose()

    users, projects, images, tpls = asyncio.run(_run())

    assert [u.username for u in users] == ["admin"], f"引导态只允许 admin，实际 {[u.username for u in users]}"
    assert users[0].role.value == "admin" and users[0].project_id is None
    assert projects == [], f"部署态空库不得写入演示项目，实际 {[p.code for p in projects]}"
    assert images == [], f"部署态空库不得写入演示影像，实际 {len(images)} 张"
    assert len(tpls) == 1 and tpls[0].project_id is None, "只允许创建全局默认模板（非项目绑定）"

    from app.core.security import verify_password

    assert verify_password("Boot@2026!Strong", users[0].password_hash), "admin 口令必须取自 INITIAL_ADMIN_PASSWORD"


def test_bootstrap_deploy_fails_fast_without_admin_password(tmp_path, monkeypatch):
    """缺 INITIAL_ADMIN_PASSWORD 时宁可启动失败，也不留下"无人能登录"的半死部署。"""
    import asyncio
    import seed as seed_mod
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    import app.models  # noqa: F401
    from app.models import Base

    monkeypatch.delenv("INITIAL_ADMIN_PASSWORD", raising=False)

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'nopw.db'}")

    async def _run():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with SessionLocal() as s:
                await seed_mod._bootstrap_deploy(s)
        finally:
            await engine.dispose()

    with pytest.raises(RuntimeError, match="INITIAL_ADMIN_PASSWORD"):
        asyncio.run(_run())
