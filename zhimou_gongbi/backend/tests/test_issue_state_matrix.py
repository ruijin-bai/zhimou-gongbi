"""现场问题状态机矩阵 + 并发实测（阶段 5 现场问题专项 2026-09-22）。

探针先行：打印真实状态码与状态，再据实固化断言。
覆盖：可修改性矩阵（5 状态 × 改字段/整改/复核/删除）、并发通过 vs 退回。
运行：pytest tests/test_issue_state_matrix.py -s
"""
import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    c = TestClient(app)
    try:
        yield c
    finally:
        c.close()


@pytest.fixture
def issue_env(client):
    from app.core.security import create_access_token
    from app.database import engine, Base, async_session_factory as SessionLocal
    from app.models.project import Project
    from app.models.user import User, UserRole
    from app.models.user_project_link import UserProjectLink
    from app.models.workpoint import Workpoint
    from app.models.image import SiteImage

    ids = {}

    async def _setup():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with SessionLocal() as db:
            proj = Project(name="问题专项测试", code=f"IS-{uuid.uuid4().hex[:6]}")
            tech = User(username=f"is-t-{uuid.uuid4().hex[:6]}", password_hash="x",
                        full_name="问题技术员", role=UserRole.technician)
            m1 = User(username=f"is-m1-{uuid.uuid4().hex[:6]}", password_hash="x",
                      full_name="问题经理甲", role=UserRole.project_manager)
            m2 = User(username=f"is-m2-{uuid.uuid4().hex[:6]}", password_hash="x",
                      full_name="问题经理乙", role=UserRole.project_manager)
            db.add_all([proj, tech, m1, m2])
            await db.flush()
            wp = Workpoint(project_id=proj.id, name="问题分项", node_type="subdivision",
                           hierarchy_level=2, quantity_unit="m³")
            db.add(wp)
            await db.flush()
            db.add_all([UserProjectLink(user_id=tech.id, project_id=proj.id),
                        UserProjectLink(user_id=m1.id, project_id=proj.id),
                        UserProjectLink(user_id=m2.id, project_id=proj.id)])
            # 只造真实同项目的合成 ORM 影像，不能用随机不存在的 UUID 当证据。
            images = [SiteImage(project_id=proj.id, workpoint_id=wp.id, uploaded_by=actor.id,
                file_path=f"synthetic://issue-matrix/{uuid.uuid4()}/{index}.png", source_kind="synthetic")
                for index, actor in enumerate((tech, tech, m1))]
            db.add_all(images)
            await db.flush()
            await db.commit()
            ids.update(project=str(proj.id), workpoint=str(wp.id),
                       tech_id=str(tech.id), images=[str(image.id) for image in images],
                       t=create_access_token({"sub": str(tech.id), "role": "technician"}),
                       m1=create_access_token({"sub": str(m1.id), "role": "project_manager"}),
                       m2=create_access_token({"sub": str(m2.id), "role": "project_manager"}))
    asyncio.run(_setup())
    return ids


def _mk_issue(client, env, title="探针问题"):
    r = client.post("/api/v1/issues", headers={"Authorization": f"Bearer {env['t']}"}, json={
        "project_id": env["project"], "workpoint_id": env["workpoint"],
        "title": title, "category": "质量", "risk_level": "high",
        "responsibility": "土方一队", "deadline": "2026-09-30",
        "discovery_image_id": env["images"][0],
    })
    assert r.status_code in (200, 201), r.text[:200]
    return r.json()["data"]["id"]


def _patch(client, env, iid, payload, who="t"):
    payload = dict(payload)
    current = _st(client, env, iid)[1]
    payload.setdefault("expected_version", current["version"])
    if payload.get("status") == "dispatched":
        payload.setdefault("owner_id", env["tech_id"])
    # 只替换原合法请求已有的影像字段，缺证据负例仍然缺证据。
    if "rectification_image_id" in payload and payload["rectification_image_id"]:
        payload["rectification_image_id"] = env["images"][1]
    if "review_image_id" in payload and payload["review_image_id"]:
        payload["review_image_id"] = env["images"][2]
    if payload.get("status") == "rectifying" and current.get("status") == "resolved":
        payload.setdefault("reason", "合成独立复查退回整改")
    return client.patch(f"/api/v1/issues/{iid}",
                        headers={"Authorization": f"Bearer {env[who]}"}, json=payload)


def _st(client, env, iid):
    """从 list 接口读取该问题的当前状态（后端未提供 GET /issues/{id} 详情端点）。"""
    r = client.get("/api/v1/issues", headers={"Authorization": f"Bearer {env['t']}"},
                   params={"project_id": env["project"], "page_size": 100})
    data = r.json().get("data")
    items = data if isinstance(data, list) else ((data or {}).get("items") or [])
    for it in items:
        if str(it.get("id")) == str(iid):
            return it.get("status"), it
    return None, {}


def test_probe_matrix(client, issue_env):
    """探针：五状态逐项尝试（打印真实结果）。"""
    env = issue_env
    # ① open：改标题/责任人/期限
    i1 = _mk_issue(client, env, "矩阵-open")
    print("\n[open] 改标题", _patch(client, env, i1, {"title": "改标题"}).status_code)
    print("[open] 改责任人", _patch(client, env, i1, {"responsibility": "桥涵队"}).status_code)
    print("[open] 改期限", _patch(client, env, i1, {"deadline": "2026-10-05"}).status_code)

    # ② resolved 状态：整改说明+影像 才能进
    i2 = _mk_issue(client, env, "矩阵-resolved")
    r_d = _patch(client, env, i2, {"status": "dispatched"}, who="m1")
    print("[链] open→dispatched →", r_d.status_code, r_d.json().get("message", "")[:50])
    r_r = _patch(client, env, i2, {"status": "rectifying"}, who="t")
    print("[链] dispatched→rectifying →", r_r.status_code, r_r.json().get("message", "")[:50])
    print("[链] 当前状态 =", _st(client, env, i2)[0])
    r = _patch(client, env, i2, {"status": "resolved"})
    print("[resolved] 无说明无影像提交复查 →", r.status_code, r.json().get("message", "")[:60])
    r2 = _patch(client, env, i2, {"status": "resolved", "rectification_note": "已整改",
                                  "rectification_image_id": str(uuid.uuid4())})
    print("[resolved] 有说明有影像 →", r2.status_code)
    st, det = _st(client, env, i2)
    print("[resolved] 当前状态 =", st)

    # ③ 待复核（resolved）静默改动测试：责任人/期限/整改说明/整改影像
    for f, v in [("responsibility", "偷偷换人"), ("deadline", "2026-12-31"),
                 ("rectification_note", "偷改整改说明"), ("rectification_image_id", None)]:
        if v is None:
            continue
        r = _patch(client, env, i2, {f: v})
        print(f"[待复核] 改 {f} →", r.status_code, r.json().get("message", "")[:40] if r.status_code != 200 else "")
    st2, det2 = _st(client, env, i2)
    print(f"[待复核] 改动后 责任人={det2.get('responsibility')} 期限={det2.get('deadline')}")

    # ④ closed：冻结 + 删除
    _patch(client, env, i2, {"status": "closed", "review_note": "复查通过",
                             "review_image_id": str(uuid.uuid4())}, who="m1")
    st3, det3 = _st(client, env, i2)
    print("[closed] 状态 =", st3)
    print("[closed] 改标题 →", _patch(client, env, i2, {"title": "改已关闭"}).status_code)
    print("[closed] 改责任人 →", _patch(client, env, i2, {"responsibility": "改"}).status_code)
    r = client.delete(f"/api/v1/issues/{i2}", headers={"Authorization": f"Bearer {env['m1']}"})
    print("[closed] 删除 →", r.status_code)

    # ⑤ 各状态删除
    d1 = _mk_issue(client, env, "删除-open")
    print("[open] 删除 →", client.delete(f"/api/v1/issues/{d1}",
          headers={"Authorization": f"Bearer {env['m1']}"}).status_code)
    d2 = _mk_issue(client, env, "删除-dispatched")
    _patch(client, env, d2, {"status": "dispatched"}, who="m1")
    r_del_disp = client.delete(f"/api/v1/issues/{d2}",
                               headers={"Authorization": f"Bearer {env['m1']}"})
    print("[dispatched] 删除 →", r_del_disp.status_code)

    # ── 断言固化（现场问题专项 2026-09-22 修复后规则）──
    # 1) 待复核（resolved）冻结审核上下文
    for fld, label in [("responsibility", "责任人"), ("deadline", "期限"),
                       ("rectification_note", "整改说明")]:
        rr = _patch(client, env, i2, {fld: "试图改动"}, who="t")
        # i2 此时已 closed（上面已关闭）→ 422；用一条新 resolved 用例更准
    i3 = _mk_issue(client, env, "冻结校验-resolved")
    _patch(client, env, i3, {"status": "dispatched"}, who="m1")
    _patch(client, env, i3, {"status": "rectifying"}, who="t")
    _patch(client, env, i3, {"status": "resolved", "rectification_note": "整改完成",
                             "rectification_image_id": str(uuid.uuid4())}, who="t")
    assert _st(client, env, i3)[0] == "resolved"
    for fld, label in [("responsibility", "责任人"), ("deadline", "整改期限"),
                       ("rectification_note", "整改说明"), ("title", "问题描述")]:
        rr = _patch(client, env, i3, {fld: "静默改动"}, who="t")
        assert rr.status_code == 422, f"待复核问题的{label}必须冻结，实际 {rr.status_code}"
    # 但复核动作本身必须可用
    r_close = _patch(client, env, i3, {"status": "closed", "review_note": "复查通过",
                                       "review_image_id": str(uuid.uuid4())}, who="m1")
    assert r_close.status_code == 200, f"待复核问题必须可被复核关闭: {r_close.text[:120]}"

    # 2) 删除边界：仅 open 允许
    assert r_del_disp.status_code == 422, (
        f"已派单问题禁止物理删除（责任闭环/证据轨迹），实际 {r_del_disp.status_code}")

    # 3) 审计轨迹：状态流转必须留痕
    import asyncio as _a
    from sqlalchemy import select as _sel
    from app.database import async_session_factory as _S
    from app.models.operation_log import OperationLog as _OL

    async def _audit(iid):
        async with _S() as db:
            rows = (await db.execute(_sel(_OL).where(
                _OL.entity_type == "issue", _OL.entity_id == uuid.UUID(iid)))).scalars().all()
            return [r.action for r in rows]
    actions = _a.run(_audit(i3))
    assert any(a.startswith("status:") for a in actions), f"状态流转必须写审计轨迹，实际 {actions}"
    print(f"[审计轨迹] i3 流转记录 = {actions}")
    print("[断言矩阵] resolved 冻结 ✓ / dispatched 禁删 ✓ / 审计留痕 ✓")


def test_probe_concurrent_review(client, issue_env):
    """探针：同一条 resolved 问题，A 通过关闭 vs B 退回整改 并发。"""
    import threading
    env = issue_env
    i = _mk_issue(client, env, "并发-复核")
    _patch(client, env, i, {"status": "dispatched"}, who="m1")
    _patch(client, env, i, {"status": "rectifying"}, who="t")
    _patch(client, env, i, {"status": "resolved", "rectification_note": "已整改",
                            "rectification_image_id": str(uuid.uuid4())})

    res = {}
    review_version = _st(client, env, i)[1]["version"]

    def _close():
        r = _patch(client, env, i, {"status": "closed", "review_note": "通过",
                                    "review_image_id": str(uuid.uuid4()),
                                    "expected_version": review_version}, who="m1")
        res["close"] = r.status_code

    def _reject():
        r = _patch(client, env, i, {"status": "rectifying", "reason": "合成独立复查退回",
                                   "expected_version": review_version}, who="m2")
        res["reject"] = r.status_code

    t1 = threading.Thread(target=_close); t2 = threading.Thread(target=_reject)
    t1.start(); t2.start(); t1.join(); t2.join()
    st, det = _st(client, env, i)
    wins = [k for k, v in res.items() if v == 200]
    print(f"\n[并发复核] close={res.get('close')} reject={res.get('reject')} 最终状态={st} 赢家={wins}")

    # ── 断言（2026-09-22 CAS 修复后）──
    assert len(wins) <= 1, f"并发复核不得双成功（状态与日志会不一致）：{res}"
    assert set(res) == {"close", "reject"}, f"两个并发请求必须都有明确响应：{res}"
    assert sorted(res.values()) == [200, 409], f"合法并发操作应一项成功、一项冲突：{res}"
    assert st in ("closed", "rectifying"), f"最终状态必须与唯一赢家一致，实际 {st}"

    # 且审计日志不得出现两条互相冲突的终态流转
    import asyncio as _a
    from sqlalchemy import select as _sel
    from app.database import async_session_factory as _S
    from app.models.operation_log import OperationLog as _OL

    async def _conflicts():
        async with _S() as db:
            rows = (await db.execute(_sel(_OL).where(
                _OL.entity_type == "issue", _OL.entity_id == uuid.UUID(i)))).scalars().all()
            return [r.action for r in rows if r.action.startswith("status:resolved->")]
    resolved_moves = _a.run(_conflicts())
    assert len(resolved_moves) <= 1, f"待复核流出必须唯一（冲突日志=状态不一致）：{resolved_moves}"
    print(f"[并发复核] resolved 流出日志 = {resolved_moves}（唯一 ✓）")
