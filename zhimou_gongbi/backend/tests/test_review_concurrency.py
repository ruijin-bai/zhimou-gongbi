"""复核台并发与审核链正确性（阶段 5 复核台专项 2026-09-22）。

实测目标（白总 §十四/§十五/§十六）：
1) 并发双批准同一 pending_review 日报 → 不得双签/双产值/双日志/改审批人；
2) approve 链：status/approved_by/approved_at/output_value_published_at/ArchiveSignature/operation_log；
3) 重复 approve（顺序）→ 第二次必须被拒；
4) return 链：status/reason/reviewer/time/operation_log 可追溯，且与日报详情接口一致。

运行：pytest tests/test_review_concurrency.py
"""
import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def review_env(client):
    import asyncio as _a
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
            proj = Project(name="复核并发测试", code=f"RC-{uuid.uuid4().hex[:6]}")
            tech = User(username=f"rc-t-{uuid.uuid4().hex[:6]}", password_hash="x",
                        full_name="复核技术员", role=UserRole.technician)
            m1 = User(username=f"rc-m1-{uuid.uuid4().hex[:6]}", password_hash="x",
                      full_name="复核经理甲", role=UserRole.project_manager)
            m2 = User(username=f"rc-m2-{uuid.uuid4().hex[:6]}", password_hash="x",
                      full_name="复核经理乙", role=UserRole.project_manager)
            db.add_all([proj, tech, m1, m2])
            await db.flush()
            wp = Workpoint(project_id=proj.id, name="复核并发分项", node_type="subdivision",
                           hierarchy_level=2, quantity_unit="m³", unit_price=100)
            db.add(wp)
            await db.flush()
            db.add_all([UserProjectLink(user_id=tech.id, project_id=proj.id),
                        UserProjectLink(user_id=m1.id, project_id=proj.id),
                        UserProjectLink(user_id=m2.id, project_id=proj.id)])
            await db.commit()
            ids.update(project=str(proj.id), workpoint=str(wp.id), tech=str(tech.id),
                       m1=str(m1.id), m2=str(m2.id),
                       tech_token=create_access_token({"sub": str(tech.id), "role": "technician"}),
                       m1_token=create_access_token({"sub": str(m1.id), "role": "project_manager"}),
                       m2_token=create_access_token({"sub": str(m2.id), "role": "project_manager"}))
    _a.run(_setup())
    return ids


def _mk_pending(client, env, day="07"):
    """建一条待复核日报（带当天影像，满足提交门禁）。"""
    import asyncio as _a
    from datetime import datetime

    from app.database import async_session_factory as SessionLocal
    from app.models.image import SiteImage

    date_str = f"2026-07-{day}"
    async def _img():
        import tempfile
        from pathlib import Path as P
        tmp = P(tempfile.gettempdir()) / f"rc-{uuid.uuid4().hex[:8]}.jpg"
        tmp.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 40)
        async with SessionLocal() as db:
            img = SiteImage(project_id=uuid.UUID(env["project"]),
                            workpoint_id=uuid.UUID(env["workpoint"]),
                            file_path=str(tmp), original_filename=tmp.name,
                            uploaded_by=uuid.UUID(env["tech"]),
                            capture_time=datetime.fromisoformat(f"{date_str}T10:00:00"))
            db.add(img)
            await db.commit()
            return str(img.id)

    tech = {"Authorization": f"Bearer {env['tech_token']}"}
    r = client.post("/api/v1/daily-logs", headers=tech, json={
        "project_id": env["project"], "workpoint_id": env["workpoint"], "date": date_str,
        "process": "复核测试工序", "completion": "完成", "personnel_count": 5,
        "machinery_count": 1, "quantity_done": 10, "quantity_unit": "m³", "weather": "晴",
    })
    assert r.status_code in (200, 201), r.text[:150]
    log_id = r.json()["data"]["id"]
    img_id = _a.run(_img())
    rb = client.post(f"/api/v1/daily-logs/{log_id}/images", headers=tech, json={"image_ids": [img_id]})
    assert rb.status_code == 200, rb.text[:150]
    rs = client.post(f"/api/v1/daily-logs/{log_id}/submit", headers=tech)
    assert rs.status_code == 200, rs.text[:150]
    return log_id


def _state(log_id):
    import asyncio as _a
    from sqlalchemy import select, func

    from app.database import async_session_factory as SessionLocal
    from app.models.archive_signature import ArchiveSignature
    from app.models.daily_log import DailyLog
    from app.models.operation_log import OperationLog

    async def _q():
        async with SessionLocal() as db:
            log = (await db.execute(select(DailyLog).where(
                DailyLog.id == uuid.UUID(log_id)))).scalars().one()
            sigs = (await db.execute(select(ArchiveSignature).where(
                ArchiveSignature.entity_type == "daily_log",
                ArchiveSignature.entity_id == log.id))).scalars().all()
            ops = (await db.execute(select(OperationLog).where(
                OperationLog.entity_type == "daily_log",
                OperationLog.entity_id == log.id))).scalars().all()
            return {
                "status": log.status.value,
                "approved_by": str(log.approved_by) if log.approved_by else None,
                "approved_at": log.approved_at,
                "published_at": log.output_value_published_at,
                "sig_count": len(sigs),
                "sig_revs": sorted(s.revision for s in sigs),
                "op_actions": sorted(o.action for o in ops),
            }
    return _a.run(_q())


def test_approve_chain_and_duplicate_rejected(client, review_env):
    """顺序重复 approve：第一次成功并把全部正式要素置位；第二次必须被拒。"""
    log_id = _mk_pending(client, review_env, "07")
    m1 = {"Authorization": f"Bearer {review_env['m1_token']}"}

    r1 = client.post(f"/api/v1/daily-logs/{log_id}/approve", headers=m1)
    assert r1.status_code == 200, r1.text[:150]
    st = _state(log_id)
    assert st["status"] == "submitted"
    assert st["approved_by"] == review_env["m1"]
    assert st["approved_at"] is not None
    assert st["published_at"] is not None, "批准必须置位 output_value_published_at"
    assert st["sig_count"] == 1, f"批准应产生 1 条留底签名，实际 {st['sig_count']}"
    assert "approve" in st["op_actions"]

    r2 = client.post(f"/api/v1/daily-logs/{log_id}/approve", headers=m1)
    assert r2.status_code in (400, 422), f"重复批准必须被拒，实际 {r2.status_code}"
    st2 = _state(log_id)
    assert st2["sig_count"] == 1, "重复批准不得产生第二条签名"
    assert st2["approved_by"] == st["approved_by"], "重复批准不得改审批人"
    assert st2["op_actions"].count("approve") == 1, "重复批准不得写第二条 approve 日志"


def test_concurrent_double_approve_single_winner(client, review_env):
    """并发双批准（甲/乙同时 approve 同一日报）：必须只有一个赢家。"""
    import threading

    log_id = _mk_pending(client, review_env, "08")
    results = {}

    def _approve(name, token):
        try:
            r = client.post(f"/api/v1/daily-logs/{log_id}/approve",
                            headers={"Authorization": f"Bearer {token}"})
            results[name] = r.status_code
        except Exception as exc:  # 网络/线程异常也记录
            results[name] = f"EXC:{type(exc).__name__}"

    t1 = threading.Thread(target=_approve, args=("m1", review_env["m1_token"]))
    t2 = threading.Thread(target=_approve, args=("m2", review_env["m2_token"]))
    t1.start(); t2.start(); t1.join(); t2.join()

    st = _state(log_id)
    winners = [k for k, v in results.items() if v == 200]
    print(f"\n[并发双批准] 状态码={results} 最终状态={st['status']} 签名数={st['sig_count']} "
          f"approve日志数={st['op_actions'].count('approve')}")
    assert len(winners) == 1, f"并发双批准必须一个成功、另一个明确冲突：{results}"
    assert sorted(results.values()) in ([200, 409], [200, 422]), f"不得吞掉线程异常：{results}"
    assert st["sig_count"] == 1, f"并发下留底签名必须唯一，实际 {st['sig_count']} 条"
    assert st["op_actions"].count("approve") == 1, (
        f"并发下 approve 日志只能 1 条，实际 {st['op_actions'].count('approve')} 条"
    )


def test_return_then_approve_blocked_and_traceable(client, review_env):
    """退回链：状态/原因/审核人可追溯，且退回后不能再 approve。"""
    log_id = _mk_pending(client, review_env, "09")
    m1 = {"Authorization": f"Bearer {review_env['m1_token']}"}

    rr = client.post(f"/api/v1/daily-logs/{log_id}/return", headers=m1,
                     json={"reason": "并发测试退回原因-可追溯性"})
    assert rr.status_code == 200, rr.text[:150]
    st = _state(log_id)
    assert st["status"] == "returned"
    assert "return" in st["op_actions"]

    # 日报详情接口（technician 视角）必须能看到同一条退回意见
    tech = {"Authorization": f"Bearer {review_env['tech_token']}"}
    d = client.get(f"/api/v1/daily-logs/{log_id}", headers=tech)
    assert d.status_code == 200
    body = d.json()["data"]
    assert body["last_return"] is not None, "日报详情必须返回退回信息"
    assert body["last_return"]["reason"] == "并发测试退回原因-可追溯性"
    assert body["last_return"]["operator_name"] == "复核经理甲"
    assert body["last_return"]["returned_at"], "退回时间必须可追溯"

    ra = client.post(f"/api/v1/daily-logs/{log_id}/approve", headers=m1)
    assert ra.status_code in (400, 422), "已退回日报不得直接批准（需重新提交）"


def test_concurrent_approve_vs_return_single_winner(client, review_env):
    """并发 approve vs return（白总 2026-09-23 Stage5 总回归要求）：
    A 批准 / B 退回 同时打同一条待复核日报 → 必须只有一方成功，
    且最终状态与唯一赢家一致，不出现"批准后退回"或两条冲突审核日志。
    """
    import threading

    log_id = _mk_pending(client, review_env, "10")
    res = {}

    def _approve():
        r = client.post(f"/api/v1/daily-logs/{log_id}/approve",
                        headers={"Authorization": f"Bearer {review_env['m1_token']}"})
        res["approve"] = r.status_code

    def _return():
        r = client.post(f"/api/v1/daily-logs/{log_id}/return",
                        headers={"Authorization": f"Bearer {review_env['m2_token']}"},
                        json={"reason": "并发退回"})
        res["return"] = r.status_code

    t1 = threading.Thread(target=_approve)
    t2 = threading.Thread(target=_return)
    t1.start(); t2.start(); t1.join(); t2.join()

    st = _state(log_id)
    wins = [k for k, v in res.items() if v == 200]
    print(f"\n[并发 approve vs return] {res} 最终状态={st['status']} 签名={st['sig_count']} 日志={st['op_actions']}")
    assert len(wins) == 1, f"approve 与 return 必须恰有一个成功：{res}"
    assert sorted(res.values()) in ([200, 409], [200, 422]), f"不得吞掉线程异常：{res}"
    # 状态与赢家一致
    if "approve" in wins:
        assert st["status"] == "submitted" and st["sig_count"] == 1 and st["published_at"] is not None
    elif "return" in wins:
        assert st["status"] == "returned" and st["sig_count"] == 0 and st["published_at"] is None
    # 审核日志不得同时出现 approve 与 return
    assert not ("approve" in st["op_actions"] and "return" in st["op_actions"]), (
        f"批准与退回日志不得并存（状态与日志会不一致）：{st['op_actions']}"
    )
