"""日报状态机可修改性矩阵——真实行为探针（阶段 5 日报专项，2026-09-22）。

先探针（打印真实状态码），再据实固化断言。跑在 SQLite 隔离库，不触碰演示库。
运行：pytest tests/test_daily_log_state_matrix.py -s
"""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app

BASE = "/api/v1"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def env(client):
    import asyncio
    from app.core.security import create_access_token
    from app.database import engine, Base, async_session_factory as SessionLocal
    from app.models.project import Project
    from app.models.user import User, UserRole
    from app.models.user_project_link import UserProjectLink
    from app.models.workpoint import Workpoint

    ids = {}

    async def _setup():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with SessionLocal() as db:
            proj = Project(name="状态机测试", code=f"SM-{uuid.uuid4().hex[:6]}")
            tech = User(username=f"sm-tech-{uuid.uuid4().hex[:6]}", password_hash="x",
                        full_name="状态机技术员", role=UserRole.technician)
            mgr = User(username=f"sm-mgr-{uuid.uuid4().hex[:6]}", password_hash="x",
                       full_name="状态机经理", role=UserRole.project_manager)
            db.add_all([proj, tech, mgr])
            await db.flush()
            wp = Workpoint(project_id=proj.id, name="状态机分项", node_type="subdivision",
                           hierarchy_level=2, quantity_unit="m³", unit_price=100)
            db.add(wp)
            await db.flush()
            db.add_all([UserProjectLink(user_id=tech.id, project_id=proj.id),
                        UserProjectLink(user_id=mgr.id, project_id=proj.id)])
            await db.commit()
            ids.update(project=str(proj.id), workpoint=str(wp.id),
                       tech_token=create_access_token({"sub": str(tech.id), "role": "technician"}),
                       mgr_token=create_access_token({"sub": str(mgr.id), "role": "project_manager"}),
                       tech_id=str(tech.id))
    asyncio.run(_setup())
    return ids


def _mk_image(client, env, workpoint_id, date_str):
    """造一张真实图片 + SiteImage（capture_time=指定日期），返回 image_id。"""
    import asyncio
    import tempfile
    import uuid as _uuid
    from pathlib import Path as _P
    from app.database import async_session_factory as SessionLocal
    from app.models.image import SiteImage
    from datetime import datetime

    tmp = _P(tempfile.gettempdir()) / f"sm-{_uuid.uuid4().hex[:8]}.jpg"
    tmp.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")

    async def _add():
        async with SessionLocal() as db:
            img = SiteImage(project_id=_uuid.UUID(env["project"]),
                            workpoint_id=_uuid.UUID(workpoint_id),
                            file_path=str(tmp), original_filename=tmp.name,
                            uploaded_by=_uuid.UUID(env["tech_id"]),
                            capture_time=datetime.fromisoformat(f"{date_str}T10:00:00"))
            db.add(img)
            await db.commit()
            return str(img.id)
    return asyncio.run(_add())
    asyncio.run(_setup())
    return ids


def _mk_log(client, env, date_suffix="01", with_image=True):
    """建一条 draft 日报（真实 API）；with_image 时造当天影像并绑定。"""
    client.headers.update({"Authorization": f"Bearer {env['tech_token']}"})
    date_str = f"2026-08-{date_suffix}"
    r = client.post(f"{BASE}/daily-logs", json={
        "project_id": env["project"], "workpoint_id": env["workpoint"],
        "date": date_str, "process": "矩阵测试工序",
        "completion": "完成情况", "quantity_done": 10, "quantity_unit": "m³",
        "personnel_count": 5, "machinery_count": 1, "weather": "晴",
    })
    assert r.status_code in (200, 201), r.text[:200]
    log_id = r.json()["data"]["id"]
    if with_image:
        img_id = _mk_image(client, env, env["workpoint"], date_str)
        rb = client.post(f"{BASE}/daily-logs/{log_id}/images",
                         json={"image_ids": [img_id]})
        assert rb.status_code == 200, f"绑影像失败: {rb.text[:200]}"
    return log_id


def _probe(client, env, log_id, label):
    """对四种状态逐一探测各操作的真实状态码（探针：只打印）。"""
    tech = {"Authorization": f"Bearer {env['tech_token']}"}
    mgr = {"Authorization": f"Bearer {env['mgr_token']}"}
    results = {}

    r = client.patch(f"{BASE}/daily-logs/{log_id}", headers=tech, json={"process": "矩阵测试工序"})
    results["PATCH正文(同值)"] = r.status_code

    r = client.patch(f"{BASE}/daily-logs/{log_id}", headers=tech, json={"quantity_done": 11})
    results["PATCH工程量"] = r.status_code

    r = client.post(f"{BASE}/daily-logs/{log_id}/submit", headers=tech)
    results["submit"] = r.status_code
    if r.status_code != 200:
        print(f"  [submit拒绝原因] {r.json().get('message', '')[:120]}")

    r = client.post(f"{BASE}/daily-logs/{log_id}/approve", headers=mgr)
    results["approve"] = r.status_code

    r = client.post(f"{BASE}/daily-logs/{log_id}/return", headers=mgr, json={"reason": "矩阵探针"})
    results["return"] = r.status_code

    print(f"\n[{label}] " + " | ".join(f"{k}={v}" for k, v in results.items()))
    return results


def test_probe_state_machine(client, env):
    """探针：分四条独立日报，分别停在 draft/returned/pending_review/submitted 测各操作。"""
    import asyncio
    from sqlalchemy import select, func
    from sqlalchemy import select as _select
    from app.database import async_session_factory as SessionLocal
    from app.models.daily_log import DailyLog
    from app.models.daily_log import DailyLog as _DL

    tech = {"Authorization": f"Bearer {env['tech_token']}"}
    mgr = {"Authorization": f"Bearer {env['mgr_token']}"}

    async def _status(lid):
        async with SessionLocal() as db:
            log = (await db.execute(select(DailyLog).where(DailyLog.id == uuid.UUID(lid)))).scalars().one()
            return log.status.value, log.output_value_published_at is not None

    # ── draft 态 ──
    l_draft = _mk_log(client, env, "11")
    r = client.patch(f"{BASE}/daily-logs/{l_draft}", headers=tech, json={"quantity_done": 12})
    st, _ = asyncio.run(_status(l_draft))
    print(f"\n[draft] PATCH={r.status_code} 状态={st}")

    # ── pending_review 态 ──
    l_pend = _mk_log(client, env, "12")
    r = client.post(f"{BASE}/daily-logs/{l_pend}/submit", headers=tech)
    st, _ = asyncio.run(_status(l_pend))
    print(f"[submit] {r.status_code} 状态={st}")
    r1 = client.patch(f"{BASE}/daily-logs/{l_pend}", headers=tech, json={"quantity_done": 99})
    r2 = client.patch(f"{BASE}/daily-logs/{l_pend}", headers=tech, json={"process": "改正文"})
    st, _ = asyncio.run(_status(l_pend))
    r3 = client.post(f"{BASE}/daily-logs/{l_pend}/images",
                     json={"image_ids": [_mk_image(client, env, env["workpoint"], "2026-08-12")]})
    print(f"[debug] pending bind → {r3.status_code} {r3.text[:160]}")
    assert r3.status_code == 403, f"待复核日报禁止变更影像证据，实际 {r3.status_code}"
    r4 = client.post(f"{BASE}/daily-logs/{l_pend}/submit", headers=tech)
    r5 = client.post(f"{BASE}/daily-logs/{l_pend}/approve", headers=mgr)
    st2, pub = asyncio.run(_status(l_pend))
    print(f"[pending_review] PATCH量={r1.status_code} PATCH正文={r2.status_code} 绑影像={r3.status_code} 重复submit={r4.status_code} approve={r5.status_code} → 状态={st2} 产值置位={pub}")

    # ── submitted/approved 态（含证据冻结快照）──
    from app.models.archive_signature import ArchiveSignature
    from app.models.daily_log import DailyLogImage as _DLI
    from app.models.image import SiteImage as _SI
    from app.models.operation_log import OperationLog as _OL
    from sqlalchemy import func as _func

    async def _evidence_snapshot(lid):
        async with SessionLocal() as db:
            log = (await db.execute(_select(_DL).where(_DL.id == uuid.UUID(lid)))).scalars().one()
            sig = (await db.execute(_select(ArchiveSignature).where(
                ArchiveSignature.entity_type == "daily_log",
                ArchiveSignature.entity_id == log.id
            ).order_by(ArchiveSignature.revision.desc()).limit(1))).scalars().first()
            imgs = (await db.execute(_select(_DLI.image_id).where(_DLI.daily_log_id == log.id))).scalars().all()
            agg = (await db.execute(_select(_func.coalesce(_func.sum(_DL.daily_output_value), 0)).where(
                _DL.project_id == uuid.UUID(env["project"]),
                _DL.output_value_published_at.isnot(None)
            ))).scalar()
            return {
                "sig_rev": sig.revision if sig else None,
                "sig_hash": sig.content_sha256 if sig else None,
                "images": sorted(str(i) for i in imgs),
                "published_sum": float(agg),
                "published_at": log.output_value_published_at,
            }
    ev_before = asyncio.run(_evidence_snapshot(l_pend))

    r1 = client.patch(f"{BASE}/daily-logs/{l_pend}", headers=tech, json={"quantity_done": 1})
    r2 = client.patch(f"{BASE}/daily-logs/{l_pend}", headers=tech, json={"process": "批准后改正文"})
    r3 = client.post(f"{BASE}/daily-logs/{l_pend}/images",
                     json={"image_ids": [_mk_image(client, env, env["workpoint"], "2026-08-12")]})
    # （approved 态绑影像属留痕更正路径，断言见下方 200）
    r4 = client.post(f"{BASE}/daily-logs/{l_pend}/submit", headers=tech)
    r5 = client.post(f"{BASE}/daily-logs/{l_pend}/approve", headers=mgr)
    r6 = client.post(f"{BASE}/daily-logs/{l_pend}/return", headers=mgr, json={"reason": "批准后退回"})
    st, pub = asyncio.run(_status(l_pend))
    assert r1.status_code == 422, f"已批准日报正文/工程量必须冻结，实际 {r1.status_code}"
    assert r2.status_code == 422, f"已批准日报正文必须冻结，实际 {r2.status_code}"
    assert r6.status_code == 422, "已批准日报不能再退回（纠错走专门机制）"
    assert r3.status_code == 403, f"已批准日报禁止绑定影像（正式证据冻结），实际 {r3.status_code}"
    assert st == "submitted" and pub, "批准状态与产值置位必须保持"
    print(f"[矩阵断言] approved: PATCH 422 / delete 403 / return 422 / bind 403 ✓ 状态={st} 产值置位={pub}")

    # 解绑影像也应 403（已批准冻结）
    first_img = ev_before["images"][0] if ev_before["images"] else None
    if first_img:
        ru = client.delete(f"{BASE}/daily-logs/{l_pend}/images/{first_img}", headers=tech)
        assert ru.status_code == 403, f"已批准日报禁止解绑影像，实际 {ru.status_code}"
    # 再试一次删除（403 已测）后，核对证据冻结：签名/产值/影像集合全部不变
    ev_after = asyncio.run(_evidence_snapshot(l_pend))
    assert ev_after["sig_rev"] == ev_before["sig_rev"], "拒绝操作不得改变 ArchiveSignature revision"
    assert ev_after["sig_hash"] == ev_before["sig_hash"], "拒绝操作不得改变 content_sha256"
    assert ev_after["images"] == ev_before["images"], "拒绝操作不得改变影像集合"
    assert ev_after["published_at"] == ev_before["published_at"], "拒绝操作不得改变产值置位"
    assert ev_after["published_sum"] == ev_before["published_sum"], "拒绝操作不得改变已发布产值聚合"
    print("[证据冻结] 拒绝操作后 签名/哈希/影像集合/产值 全部不变 ✓")

    # ── returned 态 ──
    l_ret = _mk_log(client, env, "13")
    client.post(f"{BASE}/daily-logs/{l_ret}/submit", headers=tech)
    rr = client.post(f"{BASE}/daily-logs/{l_ret}/return", headers=mgr, json={"reason": "退回测试原因"})
    st, _ = asyncio.run(_status(l_ret))
    r1 = client.patch(f"{BASE}/daily-logs/{l_ret}", headers=tech, json={"quantity_done": 20})
    r2 = client.post(f"{BASE}/daily-logs/{l_ret}/submit", headers=tech)
    st2, _ = asyncio.run(_status(l_ret))
    print(f"[return] {rr.status_code} → 状态={st} | returned态PATCH={r1.status_code} 重提交={r2.status_code} → 状态={st2}")

    # ── DELETE 探针（三条独立日报，分别 draft/pending/submitted 态）──
    async def _exists(lid):
        async with SessionLocal() as db:
            return (await db.execute(_select(_DL).where(_DL.id == uuid.UUID(lid)))).scalars().first() is not None

    # ⓪ returned 删除边界：审核历史（operation_logs）必须独立保留，影像本体不得被销毁
    l_ret2 = _mk_log(client, env, "24")
    img_of_ret = _mk_image(client, env, env["workpoint"], "2026-08-24")
    client.post(f"{BASE}/daily-logs/{l_ret2}/images", json={"image_ids": [img_of_ret]})
    client.post(f"{BASE}/daily-logs/{l_ret2}/submit", headers=tech)
    client.post(f"{BASE}/daily-logs/{l_ret2}/return", headers=mgr, json={"reason": "退回原因-审计留存验证"})

    async def _review_history(lid):
        async with SessionLocal() as db:
            logs = (await db.execute(_select(_OL).where(
                _OL.entity_type == "daily_log", _OL.entity_id == uuid.UUID(lid)
            ))).scalars().all()
            return [(l.action, l.remark, str(l.operator_id)) for l in logs]
    hist_before = asyncio.run(_review_history(l_ret2))
    assert any(h[0] == "return" for h in hist_before), "退回动作必须留审计记录"

    # 2026-09-22 实测：returned 删除会使审核轨迹失去归属（operation_logs.entity_id 被置 NULL
    # 或记录被清理），"曾提交并被退回"不可追溯 → 裁决：禁止普通物理删除
    rd = client.delete(f"{BASE}/daily-logs/{l_ret2}", headers=tech)
    assert rd.status_code == 403, f"returned 删除必须被拒绝（审核轨迹保护），实际 {rd.status_code}: {rd.text[:120]}"
    assert asyncio.run(_exists(l_ret2)), "returned 日报必须保留（其审核轨迹依赖该单据）"
    hist_after = asyncio.run(_review_history(l_ret2))
    assert hist_after == hist_before, "拒绝删除后审核轨迹必须原样保留"
    print(f"\n[returned删除] 403 拒绝 ✓ 日报保留 ✓ 审核轨迹 {len(hist_after)} 条完整（含退回原因/操作人/时间）✓")

    # ① draft 可删；且删除日报不得销毁现场影像本体（白总 §五）
    d1 = _mk_log(client, env, "21")
    img_of_draft = _mk_image(client, env, env["workpoint"], "2026-08-21")
    client.post(f"{BASE}/daily-logs/{d1}/images", json={"image_ids": [img_of_draft]})
    rd = client.delete(f"{BASE}/daily-logs/{d1}", headers=tech)
    assert rd.status_code == 200, f"draft 应可删: {rd.status_code}"
    assert not asyncio.run(_exists(d1)), "draft 删除后不应存在"

    async def _img_alive(iid):
        async with SessionLocal() as db:
            return (await db.execute(_select(_SI).where(_SI.id == uuid.UUID(iid)))).scalars().first() is not None
    assert asyncio.run(_img_alive(img_of_draft)), "删除日报不得销毁 SiteImage 影像本体"
    async def _assoc_clean(iid):
        async with SessionLocal() as db:
            return len((await db.execute(_select(_DLI).where(_DLI.image_id == uuid.UUID(iid)))).scalars().all())
    assert asyncio.run(_assoc_clean(img_of_draft)) == 0, "日报删除后关联行须干净解除"
    print("[draft删除] 200 ✓ 日报移除 ✓ 影像本体保留 ✓ 关联解除 ✓")

    # ② pending_review 禁止删除（2026-09-22 修复）
    d2 = _mk_log(client, env, "22")
    client.post(f"{BASE}/daily-logs/{d2}/submit", headers=tech)
    rd = client.delete(f"{BASE}/daily-logs/{d2}", headers=tech)
    assert rd.status_code == 403, f"待复核日报必须禁止删除，实际 {rd.status_code}: {rd.text[:120]}"
    assert asyncio.run(_exists(d2)), "待复核日报必须保留"

    # ③ submitted/approved 禁止删除（正式记录，2026-09-22 修复）
    d3 = _mk_log(client, env, "23")
    client.post(f"{BASE}/daily-logs/{d3}/submit", headers=tech)
    client.post(f"{BASE}/daily-logs/{d3}/approve", headers=mgr)
    rd = client.delete(f"{BASE}/daily-logs/{d3}", headers=tech)
    assert rd.status_code == 403, f"已批准日报必须禁止删除，实际 {rd.status_code}: {rd.text[:120]}"
    assert asyncio.run(_exists(d3)), "已批准日报必须保留"
    print("\n[矩阵断言] 删除规则: draft 200 / pending_review 403 / approved 403 ✓")

    # probe 旧行保留（无害）
    log_id = _mk_log(client, env, "01")
    _probe(client, env, log_id, "draft起步")

    # 此时状态取决于探针链：submit→approve 成功则 submitted，否则 returned
    from sqlalchemy import select
    from app.database import async_session_factory as SessionLocal
    from app.models.daily_log import DailyLog

    import asyncio

    async def _status():
        async with SessionLocal() as db:
            log = (await db.execute(select(DailyLog).where(DailyLog.id == uuid.UUID(log_id)))).scalars().one()
            return log.status.value, log.output_value_published_at is not None
    status, published = asyncio.run(_status())
    print(f"\n[链条结束状态] {status}, output_value_published_at={published}")
