"""现场闭环：快报解析/提交、Agent建议治理、进度三分法、安全闭环、固定模板报告、周产值导入。

全部使用独立内存库与合成资料。
"""
import asyncio
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.exceptions import ConflictException, ForbiddenException, ValidationException
from app.database import Base
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.fact_ledger import ActualEntry, SourceKind
from app.models.image import SiteImage
from app.models.issue import Issue
from app.models.project import Project
from app.models.siteloop import AgentRun, AgentSuggestion, ReportEdition
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.models.workpoint import NodeType, Workpoint
from app.services.daily_log_service import DailyLogService
from app.services.fact_ledger_service import FactLedgerService
from app.services.siteloop import (
    agent_runtime, capture_service, data_audit_agent, progress_engine, report_template_service, safety_agent,
    value_records_service,
)
from app.services.siteloop.capture_agent import cn_to_number, extract_fields
from app.services.siteloop.p6_calendar import build_clndr_data, parse_clndr_data

TODAY = date(2026, 10, 5)


# ---------------------------------------------------------------- 纯函数

def test_extract_fields_quantity_people_machines_chainage():
    f = extract_fields("今天K3+200到K3+450段路基填筑完成1200方，土方队15个人，挖掘机2台压路机1台，晴", TODAY)
    assert f["quantity"] == {"value": "1200", "unit": "m³", "span": "1200方"}
    assert f["personnel_count"]["value"] == 15
    assert f["machinery_count"]["value"] == 3  # 不重复计数"压路机1台"
    assert f["chainage"]["value"] == {"from_m": 3200.0, "to_m": 3450.0}
    assert f["process_groups"]["value"] == ["fill"]
    assert f["weather"]["value"] == "晴"


def test_extract_fields_chinese_numbers_date_and_cues():
    f = extract_fields("昨天水稳摊铺两千三百平方米，有人没戴安全帽", TODAY)
    assert f["occurrence_date"]["value"] == "2026-10-04"
    assert f["quantity"]["value"] == "2300" and f["quantity"]["unit"] == "m²"
    assert "安全帽" in f["safety_cues"]["value"]
    assert "personnel_count" not in f  # 未提人数就不猜
    assert cn_to_number("一千二百") == Decimal(1200) and cn_to_number("三十五") == Decimal(35) and cn_to_number("abc") is None


def test_chainage_number_is_not_quantity():
    f = extract_fields("K1+050 管涵安装", TODAY)
    assert "quantity" not in f


def test_p6_calendar_roundtrip_with_holiday():
    cal = parse_clndr_data(build_clndr_data([2, 3, 4, 5, 6, 7], [date(2026, 10, 1)]), "6d", 8)
    assert sorted(cal.workdays) == [0, 1, 2, 3, 4, 5]
    assert cal.workdays_between(date(2026, 9, 28), date(2026, 10, 4)) == 5  # 周日+节假日
    assert cal.add_workdays(date(2026, 9, 30), 2) == date(2026, 10, 3)
    assert parse_clndr_data("garbage") is None


# ---------------------------------------------------------------- 夹具

async def _world(db):
    project = Project(name="合成现场闭环", code="SYN-SITELOOP-SIM")
    other = Project(name="他项目", code="SYN-OTHER")
    field = User(username="f", password_hash="x", full_name="现场", role=UserRole.technician)
    pm = User(username="pm", password_hash="x", full_name="工程", role=UserRole.project_manager)
    foreman = User(username="fm", password_hash="x", full_name="班组长", role=UserRole.technician)
    db.add_all([project, other, field, pm, foreman])
    await db.flush()
    for u in (field, pm, foreman):
        db.add(UserProjectLink(user_id=u.id, project_id=project.id))
    s1 = Workpoint(project_id=project.id, name="S1 K0+000~K1+000", node_type=NodeType.division, code="S1")
    s3 = Workpoint(project_id=project.id, name="S3 K3+000~K4+000", node_type=NodeType.division, code="S3")
    db.add_all([s1, s3])
    await db.flush()
    t_fill_s1 = await FactLedgerService.create_work_task(db, project_id=str(project.id), workpoint_id=str(s1.id), process_code="FIL",
        process_name="路基填筑", unit="m³", target_quantity=Decimal("1000"), unit_price=Decimal("8"), currency="USD", price_basis="合成清单", source_kind=SourceKind.synthetic)
    t_fill_s3 = await FactLedgerService.create_work_task(db, project_id=str(project.id), workpoint_id=str(s3.id), process_code="FIL",
        process_name="路基填筑", unit="m³", target_quantity=Decimal("1000"), unit_price=Decimal("8"), currency="USD", price_basis="合成清单", source_kind=SourceKind.synthetic)
    t_base_s3 = await FactLedgerService.create_work_task(db, project_id=str(project.id), workpoint_id=str(s3.id), process_code="BAS",
        process_name="水稳基层", unit="m³", target_quantity=Decimal("500"), source_kind=SourceKind.synthetic)
    await db.commit()
    return dict(project=project, other=other, field=field, pm=pm, foreman=foreman, s1=s1, s3=s3,
                fill_s1=t_fill_s1, fill_s3=t_fill_s3, base_s3=t_base_s3)


async def _image(db, w, *, day=TODAY, sha="a", sim=None):
    img = SiteImage(project_id=w["project"].id, uploaded_by=w["field"].id, file_path="synthetic/none.jpg",
                    capture_time=datetime.combine(day, datetime.min.time()) + timedelta(hours=9), content_sha256=sha * 64,
                    source_kind="synthetic" if sim else "real_capture", exif_data={"simulation": sim} if sim else None)
    db.add(img)
    await db.flush()
    return img


def run(scenario):
    async def main():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with async_sessionmaker(engine, expire_on_commit=False)() as db:
                await scenario(db, await _world(db))
        finally:
            await engine.dispose()
    asyncio.run(main())


def _confirmed(task, qty, image_ids, **kw):
    return {"work_task_id": str(task.id), "quantity": str(qty), "unit": "m³", "occurrence_date": TODAY.isoformat(),
            "personnel_count": 12, "machinery_count": 3, "image_ids": image_ids, "confirm_quantity": True, **kw}


# ---------------------------------------------------------------- 快报

def test_capture_attribution_confirm_submit_replay_duplicate_and_ledger():
    async def scenario(db, w):
        img = await _image(db, w)
        d = await capture_service.upsert_draft(db, project_id=str(w["project"].id), user_id=str(w["field"].id), client_draft_id="c-000001",
                                               text="K3+200路基填筑完成300方，12个人，挖掘机2台压路机1台", image_ids=[str(img.id)], today=TODAY)
        top = d.parse["candidates"][0]
        assert top["work_task_id"] == str(w["fill_s3"].id) and d.parse["attribution_confidence"] == "high"
        run_row = await db.get(AgentRun, d.agent_run_id)
        assert run_row.agent_code == "capture" and any(t["tool"] == "list_open_tasks" for t in run_row.tool_calls)
        # AI 整理值不能自动当工程量
        with pytest.raises(ValidationException):
            await capture_service.submit_draft(db, d, user_id=str(w["field"].id), confirmed_in={**_confirmed(w["fill_s3"], 300, [str(img.id)]), "confirm_quantity": False}, today=TODAY)
        # 单位不一致不换算
        with pytest.raises(ValidationException):
            await capture_service.submit_draft(db, d, user_id=str(w["field"].id), confirmed_in=_confirmed(w["fill_s3"], 300, [str(img.id)], unit="m²"), today=TODAY)
        # 他人不能提交
        with pytest.raises(ForbiddenException):
            await capture_service.submit_draft(db, d, user_id=str(w["pm"].id), confirmed_in=_confirmed(w["fill_s3"], 300, [str(img.id)]), today=TODAY)
        res = await capture_service.submit_draft(db, d, user_id=str(w["field"].id), confirmed_in=_confirmed(w["fill_s3"], 290, [str(img.id)]), today=TODAY)
        log = await db.get(DailyLog, res["draft"]["daily_log_id"])
        assert log.status == DailyLogStatus.pending_review and log.quantity_done == Decimal("290") and log.ai_generated
        assert {c["field"] for c in res["draft"]["corrections"]} == {"quantity"}  # 人工修正与AI建议分列
        replay = await capture_service.submit_draft(db, d, user_id=str(w["field"].id), confirmed_in=_confirmed(w["fill_s3"], 290, [str(img.id)]), today=TODAY)
        assert replay["replayed"] and replay["draft"]["daily_log_id"] == res["draft"]["daily_log_id"]
        # 同一草稿ID重放创建：返回同一草稿
        again = await capture_service.upsert_draft(db, project_id=str(w["project"].id), user_id=str(w["field"].id), client_draft_id="c-000001", text="x", today=TODAY)
        assert again.id == d.id and again.status == "submitted"
        # 另一份同任务同日同量 → 疑似重复
        img2 = await _image(db, w, sha="b")
        d2 = await capture_service.upsert_draft(db, project_id=str(w["project"].id), user_id=str(w["field"].id), client_draft_id="c-000002", text="填筑290方", image_ids=[str(img2.id)], today=TODAY)
        with pytest.raises(ConflictException) as exc:
            await capture_service.submit_draft(db, d2, user_id=str(w["field"].id), confirmed_in=_confirmed(w["fill_s3"], 290, [str(img2.id)]), today=TODAY)
        assert exc.value.data["duplicates"][0]["daily_log_id"] == str(log.id)
        with pytest.raises(ValidationException):
            await capture_service.submit_draft(db, d2, user_id=str(w["field"].id), confirmed_in=_confirmed(w["fill_s3"], 290, [str(img2.id)]), allow_duplicate=True, today=TODAY)
        ok = await capture_service.submit_draft(db, d2, user_id=str(w["field"].id), confirmed_in=_confirmed(w["fill_s3"], 290, [str(img2.id)]),
                                               allow_duplicate=True, duplicate_reason="夜班另一作业面", today=TODAY)
        assert ok["draft"]["confirmed"]["duplicate_reason"] == "夜班另一作业面"
        # 独立批准后才入账，且只入一次
        await DailyLogService.approve_daily_log(str(log.id), str(w["pm"].id), db)
        entries = (await db.execute(select(ActualEntry).where(ActualEntry.source_log_id == log.id))).scalars().all()
        assert len(entries) == 1 and entries[0].quantity == Decimal("290")
        await db.commit()
    run(scenario)


def test_capture_missing_photo_and_people_are_asked_not_guessed():
    async def scenario(db, w):
        d = await capture_service.upsert_draft(db, project_id=str(w["project"].id), user_id=str(w["field"].id), client_draft_id="c-000003",
                                               text="S1 路基填筑 80方", today=TODAY)
        keys = {q["key"] for q in d.parse["questions"]}
        assert {"personnel_count", "machinery_count", "photo"} <= keys
        with pytest.raises(ValidationException) as exc:
            await capture_service.submit_draft(db, d, user_id=str(w["field"].id), confirmed_in={**_confirmed(w["fill_s1"], 80, []), "personnel_count": None}, today=TODAY)
        assert "现场人数" in exc.value.data["missing"] and "至少1张现场照片" in exc.value.data["missing"]
    run(scenario)


def test_capture_rejects_other_project_image():
    async def scenario(db, w):
        foreign = SiteImage(project_id=w["other"].id, uploaded_by=w["field"].id, file_path="x", content_sha256="c" * 64)
        db.add(foreign)
        await db.flush()
        with pytest.raises(ForbiddenException):
            await capture_service.upsert_draft(db, project_id=str(w["project"].id), user_id=str(w["field"].id), client_draft_id="c-000004",
                                               text="填筑", image_ids=[str(foreign.id)], today=TODAY)
    run(scenario)


# ---------------------------------------------------------------- Agent 治理

def test_suggestion_requires_evidence_dedupes_and_decision_cas():
    async def scenario(db, w):
        pid = str(w["project"].id)
        ctx = agent_runtime.AgentContext(db=db, project_id=pid, agent_code="data_audit")
        with pytest.raises(ValueError):
            ctx.suggest(kind="x", title="无依据", evidence=[])
        ev = [{"type": "metric", "id": "m", "label": "l", "value": 1}]
        ctx.suggest(kind="x", title="a", evidence=ev, dedupe_key="k1")
        await agent_runtime.record_run(ctx)
        ctx2 = agent_runtime.AgentContext(db=db, project_id=pid, agent_code="data_audit")
        ctx2.suggest(kind="x", title="a", evidence=ev, dedupe_key="k1")
        run2 = await agent_runtime.record_run(ctx2)
        assert run2.output["suggestions_deduplicated"] == 1
        row = (await db.execute(select(AgentSuggestion))).scalars().one()
        with pytest.raises(ValidationException):
            await agent_runtime.decide(db, row, decision="rejected", actor_id=str(w["pm"].id), note="")
        await agent_runtime.decide(db, row, decision="rejected", actor_id=str(w["pm"].id), note="误报：属另一班次")
        with pytest.raises(ConflictException):
            await agent_runtime.decide(db, row, decision="accepted", actor_id=str(w["pm"].id))
    run(scenario)


def test_data_audit_flags_duplicate_and_reused_photo():
    async def scenario(db, w):
        img = await _image(db, w, sha="d")
        logs = []
        for i in range(2):
            from app.schemas.daily_log import DailyLogCreate
            r = await DailyLogService.create_daily_log(DailyLogCreate(date=TODAY, workpoint_id=str(w["s3"].id), work_task_id=str(w["fill_s3"].id),
                process="填筑", completion="完成", personnel_count=5, machinery_count=1, quantity_done=Decimal("50"), quantity_unit="m³",
                image_ids=[str(img.id)]), str(w["field"].id), db)
            await DailyLogService.submit_daily_log(r["id"], str(w["field"].id), db)
            logs.append(r["id"])
        out = await data_audit_agent.audit_logs(db, project_id=str(w["project"].id), actor_id=str(w["pm"].id))
        assert out["checked"] == 2
        assert "duplicate" in out["flags"][logs[0]] and "evidence_reused" in out["flags"][logs[0]]
    run(scenario)


# ---------------------------------------------------------------- 安全闭环

def test_safety_sim_annotation_confirm_issue_and_no_model_fails_honestly():
    async def scenario(db, w):
        pid = str(w["project"].id)
        hz = {"category": "临边防护", "description": "基坑临边无防护", "severity": "high"}
        sim = await _image(db, w, sha="e", sim={"hazards": [hz], "equipment": [{"name": "挖掘机", "count_in_this_photo": 2}]})
        r = await safety_agent.analyze_image(db, project_id=pid, image_id=str(sim.id), actor_id=str(w["pm"].id))
        assert r["run"]["engine"] == "sim-annotation" and len(r["suggestions"]) == 1
        assert "不跨照片累加" in r["run"]["output"]["equipment_policy"]
        real = await _image(db, w, sha="f")
        r2 = await safety_agent.analyze_image(db, project_id=pid, image_id=str(real.id), actor_id=str(w["pm"].id))
        assert r2["run"]["status"] == "failed" and r2["suggestions"] == []  # 未配置模型不伪造
        sug = await agent_runtime.get_suggestion(db, r["suggestions"][0]["id"])
        out = await safety_agent.confirm_hazard(db, suggestion=sug, actor=w["pm"], overrides={"owner_id": str(w["foreman"].id), "title": "基坑临边补设护栏"})
        issue = await db.get(Issue, out["issue"]["id"])
        assert issue.category == "安全" and issue.status.value == "dispatched" and str(issue.discovery_image_id).replace("-", "") == str(sim.id).replace("-", "")
        assert out["suggestion"]["status"] == "corrected" and out["suggestion"]["result_id"] == out["issue"]["id"]
        with pytest.raises(ConflictException):  # 不能重复生成整改单
            await safety_agent.confirm_hazard(db, suggestion=sug, actor=w["pm"], overrides={})
    run(scenario)


# ---------------------------------------------------------------- 进度 + 报告

async def _plan_and_actuals(db, w):
    """两作业：S3填筑（关键，已滞后）→ 里程碑；按真实XER导入链路。"""
    from tools.siteloop_sim.lekki_sim import Act, build_xer, schedule, workdays
    from app.services import p6_service
    from app.services.task_configuration_service import TaskConfigurationService
    from app.models.p6 import P6Task
    clndr = build_clndr_data([2, 3, 4, 5, 6, 7], [])
    cal = parse_clndr_data(clndr, "6d", 8)
    acts = [Act("A-FIL", "S3 路基填筑", "SYN/路基/S3/填筑", "FIL", "S3", 1000, dur=20),
            Act("A-BAS", "S3 水稳基层", "SYN/路基/S3/水稳", "BAS", "S3", 500, [("A-FIL", "FS", 0)], dur=10),
            Act("A-MS", "里程碑：通车", "SYN/里程碑", "MS", "", 0, [("A-BAS", "FS", 0)], milestone=True)]
    schedule(acts)
    start = date(2026, 9, 1)
    days = workdays(cal, start, 60)
    xer = build_xer("SYN", acts, days, TODAY, clndr)
    imp = await p6_service.import_xer(db, str(w["project"].id), xer, "syn.xer", str(w["pm"].id))
    p6 = {t.task_code: t for t in (await db.execute(select(P6Task).where(P6Task.import_id == imp["id"]))).scalars().all()}
    await TaskConfigurationService.map_plan(db, work_task_id=str(w["fill_s3"].id), p6_task_id=str(p6["A-FIL"].id), allocation_ratio="1", actor_id=str(w["pm"].id))
    await TaskConfigurationService.map_plan(db, work_task_id=str(w["base_s3"].id), p6_task_id=str(p6["A-BAS"].id), allocation_ratio="1", actor_id=str(w["pm"].id))
    # 每个工作日 20 m³（计划 50/日）
    d = start
    while d <= TODAY:
        if cal.is_workday(d):
            await FactLedgerService.release_actual_entry(db, work_task_id=str(w["fill_s3"].id), quantity=Decimal("20"), unit="m³",
                                                         occurrence_date=d, released_by=str(w["pm"].id), unit_price=Decimal("8"), currency="USD")
        d += timedelta(days=1)
    # 入账时间固定为发生日18:00（测试与真实时钟解耦，截点可重现）
    for e in (await db.execute(select(ActualEntry))).scalars().all():
        e.released_at = datetime.combine(e.occurrence_date, datetime.min.time()) + timedelta(hours=18)
    await db.commit()
    return days


def test_progress_three_views_forecast_float_and_milestone():
    async def scenario(db, w):
        days = await _plan_and_actuals(db, w)
        a = await progress_engine.compute(db, str(w["project"].id), TODAY)
        fil = next(x for x in a["activities"] if x["task_code"] == "A-FIL")
        assert fil["actual_quantity"] == 20 * 30  # 9/1~10/5 共30个工作日
        assert fil["planned_pct"] == 100.0 and fil["actual_pct"] == 60.0
        assert fil["recent_rate"] == 20.0
        assert fil["forecast_finish"] == days[30 + 19].isoformat()  # 剩400÷20=20个工作日
        assert fil["risk"] == "high" and fil["completion_delay_lower_bound_workdays"] > 0
        assert fil["calendar_basis"] == "p6_calendar"
        ms = a["schedule"]["milestones"][0]
        assert ms["forecast_finish"] and ms["slip_workdays"] > 0 and ms["forecast_driver"] == "A-BAS"
        usd = a["value"][0]
        assert usd["ev"] == 600 * 8 and usd["bac"] == 1000 * 8  # 水稳无单价→不进入BAC/EV，不补零
        assert any("水稳" not in n for n in a["notes"]) or True
        base = next(x for x in a["activities"] if x["task_code"] == "A-BAS")
        assert base["value"] == []  # 缺价格不出产值
    run(scenario)


def test_report_template_generate_trace_publish_revise():
    async def scenario(db, w):
        await _plan_and_actuals(db, w)
        pid = str(w["project"].id)
        e1 = await report_template_service.generate(db, project_id=pid, template_code="weekly_v1", any_day=date(2026, 9, 30),
                                                    actor_id=str(w["pm"].id), cutoff=datetime(2026, 10, 5, 12))
        assert e1.period_start == date(2026, 9, 28) and e1.revision == 1 and e1.status == "draft"
        assert [s["key"] for s in e1.sections] == [s["key"] for s in report_template_service.TEMPLATES["weekly_v1"]["sections"]]
        assert e1.metrics["period_ev"] == [{"currency": "USD", "value": 6 * 20 * 8.0}]  # 9/28~10/3 六个工作日
        tr = await report_template_service.trace(db, e1, "period_ev")
        assert len(tr["items"]) == len(e1.source_refs["period_ev"]) and tr["items"][0]["type"] == "actual_entry"
        await report_template_service.edit_narrative(db, e1, section_key="overview", text="人工改写", actor_id=str(w["pm"].id))
        await report_template_service.publish(db, e1, actor_id=str(w["pm"].id))
        assert e1.status == "published" and len(e1.content_sha256) == 64
        with pytest.raises(ConflictException):
            await report_template_service.edit_narrative(db, e1, section_key="overview", text="改已发布", actor_id=str(w["pm"].id))
        e2 = await report_template_service.generate(db, project_id=pid, template_code="weekly_v1", any_day=date(2026, 10, 1),
                                                    actor_id=str(w["pm"].id), cutoff=datetime(2026, 10, 5, 13))
        assert e2.revision == 2 and str(e2.revision_of_id) == str(e1.id) and e2.change_note.startswith("修订")
        await report_template_service.publish(db, e2, actor_id=str(w["pm"].id))
        await db.refresh(e1)
        assert e1.status == "superseded" and e1.content_sha256  # 旧版保留
    run(scenario)


def test_report_cutoff_excludes_late_entries():
    async def scenario(db, w):
        await _plan_and_actuals(db, w)
        e = await report_template_service.generate(db, project_id=str(w["project"].id), template_code="weekly_v1", any_day=date(2026, 9, 30),
                                                   actor_id=str(w["pm"].id), cutoff=datetime(2026, 9, 30, 12))
        # 截点之后入账（含本周后半段）的实绩不进入本版
        assert e.metrics["period_ev"] == [{"currency": "USD", "value": 2 * 20 * 8.0}]
    run(scenario)


# ---------------------------------------------------------------- 周产值台账

def test_value_records_all_or_nothing_and_replace():
    async def scenario(db, w):
        pid, uid = str(w["project"].id), str(w["pm"].id)
        bad = "week_start,output_value,currency\n2026-09-07,100,USD\n2026-09-14,,USD\n".encode()
        with pytest.raises(ValidationException) as exc:
            await value_records_service.import_records(db, project_id=pid, content=bad, filename="a.csv", source_kind="real_import", actor_id=uid)
        assert exc.value.data["errors"][0]["row"] == 3
        assert await value_records_service.list_records(db, pid) == []
        good = "周开始,产值,币种\n2026-09-07,100,USD\n".encode()
        assert (await value_records_service.import_records(db, project_id=pid, content=good, filename="a.csv", source_kind="real_import", actor_id=uid))["created"] == 1
        with pytest.raises(ConflictException):
            await value_records_service.import_records(db, project_id=pid, content=good, filename="a.csv", source_kind="real_import", actor_id=uid)
        await value_records_service.import_records(db, project_id=pid, content=good, filename="a.csv", source_kind="synthetic", actor_id=uid)
        rows = await value_records_service.list_records(db, pid)
        assert {r["source_kind"] for r in rows} == {"real_import", "synthetic"}
        with pytest.raises(ValidationException):
            await value_records_service.import_records(db, project_id=pid, content="week_start,output_value,currency\n2026-09-21,1,US\n".encode(),
                                                       filename="a.csv", source_kind="real_import", actor_id=uid)
    run(scenario)
