"""AI 草稿边界守卫（阶段 5 日报专项 2026-09-22，白总 §一）。

原则：**AI 先给答案，人工拥有最终控制权。**

当前设计（代码级核查结论）：
- 全后端**只有** `DailyLogService.create_from_recognition`（新建日报）写 `ai_draft_snapshot`/`ai_generated`；
- **不存在"对已存在日报重新运行 AI"的接口** → 结构上不可能静默覆盖人工内容；
- `ai_draft_snapshot` 是首次生成时的 AI 原始值快照，用于「AI 字段修改率」统计，不随人工编辑变化；
- AI 失败（无 Key → AIServiceUnavailable）只影响新建尝试，不触碰已存在日报。

本文件把上述边界固化为永久回归：
1) 源码守卫：ai_draft_snapshot 只允许在新建路径写入；
2) 真实链路：人工编辑 / 退回返修 / 重新提交 均不得改变 ai_draft_snapshot。
运行：pytest tests/test_ai_draft_boundary.py
"""
import re
from pathlib import Path

import pytest


BACKEND = Path(__file__).resolve().parents[1]


def test_snapshot_only_written_on_create_path():
    """源码守卫：写 ai_draft_snapshot= 的位置必须只有创建草稿一处。"""
    hits = []
    for py in (BACKEND / "app").rglob("*.py"):
        text = py.read_text(encoding="utf-8")
        for m in re.finditer(r"ai_draft_snapshot\s*=", text):
            line_no = text[:m.start()].count("\n") + 1
            line = text.splitlines()[line_no - 1].strip()
            # 允许：注释、模型列定义（Column(...)）、只读读取
            if line.startswith("#") or "Column(" in line:
                continue
            hits.append(f"{py.relative_to(BACKEND)}:{line_no}: {line[:90]}")
    # 两个新建路径：识别建草稿（create_from_recognition）与现场快报建日报（capture_service.submit_draft，
    # 同一事务内创建后立即写入、提交复核前）。编辑/退回/返修路径一律不得写。
    assert len(hits) == 2, (
        "ai_draft_snapshot 只允许在新建草稿路径写入（create_from_recognition / 现场快报创建）。"
        f"发现 {len(hits)} 处：\n" + "\n".join(hits)
    )
    assert sorted(h.split(":")[0].replace("\\", "/").split("/")[-1] for h in hits) == ["capture_service.py", "daily_log_service.py"], hits


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c


def test_human_edits_and_return_flow_never_touch_snapshot(client):
    """真实链路：人工编辑 → 提交 → 退回 → 返修 → 重新提交，ai_draft_snapshot 全程不变。"""
    import asyncio
    import uuid
    from datetime import datetime

    from app.core.security import create_access_token
    from app.database import engine, Base, async_session_factory as SessionLocal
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
            proj = Project(name="AI边界测试", code=f"AIB-{uuid.uuid4().hex[:6]}")
            tech = User(username=f"aib-t-{uuid.uuid4().hex[:6]}", password_hash="x",
                        full_name="AI边界技术员", role=UserRole.technician)
            mgr = User(username=f"aib-m-{uuid.uuid4().hex[:6]}", password_hash="x",
                       full_name="AI边界经理", role=UserRole.project_manager)
            db.add_all([proj, tech, mgr])
            await db.flush()
            wp = Workpoint(project_id=proj.id, name="AI边界分项", node_type="subdivision",
                           hierarchy_level=2, quantity_unit="m³", unit_price=100)
            db.add(wp)
            await db.flush()
            db.add_all([UserProjectLink(user_id=tech.id, project_id=proj.id),
                        UserProjectLink(user_id=mgr.id, project_id=proj.id)])
            # 模拟 AI 草稿日报：ai_generated=True + snapshot（等价 create_from_recognition 产物）
            log = DailyLog(project_id=proj.id, workpoint_id=wp.id,
                           date=datetime.fromisoformat("2026-08-05").date(),
                           created_by=tech.id, process="AI:识别工序", completion="AI:完成情况",
                           personnel="AI:5人", machinery="AI:1台", materials="AI:无",
                           personnel_count=5, machinery_count=1,
                           quantity_done=10, quantity_unit="m³", daily_output_value=1000,
                           status=DailyLogStatus.draft, version=1, ai_generated=True,
                           ai_draft_snapshot={
                               "construction_part": "AI:部位", "process": "AI:识别工序",
                               "personnel": "AI:5人", "machinery": "AI:1台",
                               "materials": "AI:无", "completion": "AI:完成情况", "issues": "AI:无",
                           })
            db.add(log)
            await db.flush()
            img = SiteImage(project_id=proj.id, workpoint_id=wp.id,
                            file_path=f"aib/{uuid.uuid4().hex}.jpg", original_filename="aib.jpg",
                            uploaded_by=tech.id,
                            capture_time=datetime.fromisoformat("2026-08-05T10:00:00"))
            db.add(img)
            await db.flush()
            db.add(DailyLogImage(daily_log_id=log.id, image_id=img.id))
            await db.commit()
            ids.update(project=str(proj.id), log=str(log.id), image=str(img.id),
                       tech_token=create_access_token({"sub": str(tech.id), "role": "technician"}),
                       mgr_token=create_access_token({"sub": str(mgr.id), "role": "project_manager"}))

    asyncio.run(_setup())
    tech = {"Authorization": f"Bearer {ids['tech_token']}"}
    mgr = {"Authorization": f"Bearer {ids['mgr_token']}"}
    BASE = "/api/v1"

    async def _snapshot_state():
        async with SessionLocal() as db:
            from sqlalchemy import select
            log = (await db.execute(
                select(DailyLog).where(DailyLog.id == uuid.UUID(ids["log"])))).scalars().one()
            return dict(log.ai_draft_snapshot or {}), bool(log.ai_generated)
    snap0, gen0 = asyncio.run(_snapshot_state())
    assert snap0 and gen0, "初始应带 AI 快照"

    # ① 人工编辑（脱离 AI 值）
    r = client.patch(f"{BASE}/daily-logs/{ids['log']}", headers=tech,
                     json={"process": "人工改写工序", "completion": "人工确认的完成情况"})
    assert r.status_code == 200, r.text[:150]
    snap1, gen1 = asyncio.run(_snapshot_state())
    assert snap1 == snap0, "人工编辑不得改变 ai_draft_snapshot（快照必须保持 AI 原始值）"
    assert gen1 is True, "ai_generated 标记不得被编辑清掉"

    # ② 提交 → 退回
    r = client.post(f"{BASE}/daily-logs/{ids['log']}/submit", headers=tech)
    assert r.status_code == 200, r.text[:150]
    r = client.post(f"{BASE}/daily-logs/{ids['log']}/return", headers=mgr, json={"reason": "边界测试退回"})
    assert r.status_code == 200, r.text[:150]

    # ③ 返修（人工按退回意见改写）→ 重新提交
    r = client.patch(f"{BASE}/daily-logs/{ids['log']}", headers=tech,
                     json={"process": "整改后工序", "quantity_done": 12})
    assert r.status_code == 200, r.text[:150]
    r = client.post(f"{BASE}/daily-logs/{ids['log']}/submit", headers=tech)
    assert r.status_code == 200, r.text[:150]

    snap2, gen2 = asyncio.run(_snapshot_state())
    assert snap2 == snap0, "退回返修 + 重新提交全程不得改变 ai_draft_snapshot"
    assert gen2 is True
