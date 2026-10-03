"""T09 P6 基线、映射与日期口径的行为测试。

依据 `docs/competition-upgrade/domain-contracts.md` 第 3.3/6 节与 01 第 7 节。
用**合成 XER 文本**（不是真实项目数据）验证口径，真实关键路径效果属 T17。

覆盖：
1. 计划日期不被实际日期覆盖（`act_start_date` 不得回填成 `planned_start`）；
2. `phys_complete_pct` 属实际侧，不得当作计划完成度；
3. 基线/目标/实际日期分别返回；
4. 同部位多作业：未确认分配比例时**不给实际量**，确认后才按比例分摊；
5. `as_of` 截断：截止日之后发生的日报不得混入；
6. 缺日历/浮时字段时 `is_critical=None` 且带说明，不凭空判断关键路径。
"""
import asyncio
import uuid
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import async_session_factory
from app.main import app
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.p6 import P6Import, P6Task
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.services import p6_service as svc
from app.services.fact_ledger_service import FactLedgerService
from app.services.task_configuration_service import TaskConfigurationService
from app.models.fact_ledger import SourceKind

AS_OF = date(2026, 6, 30)


@pytest.mark.parametrize("include_missing_unit", [False, True])
def test_mixed_units_are_separate_and_value_does_not_depend_on_quantity(include_missing_unit):
    async def run():
        project_id, wp_id, other_wp, admin_id = await _seed_project()
        async with async_session_factory() as db:
            specs = [(100, "m3", 100), (25, "立方米", 25), (20, "t", 20), (None, None, 50)]
            if include_missing_unit:
                specs.append((7, None, 7))
            for index, (qty, unit, value) in enumerate(specs):
                db.add(DailyLog(
                    project_id=project_id, workpoint_id=wp_id, created_by=admin_id,
                    status=DailyLogStatus.submitted, date=AS_OF - timedelta(days=10-index),
                    quantity_done=qty, quantity_unit=unit, daily_output_value=value,
                    output_value_published_at=datetime(2026, 6, 30),
                ))
            await db.flush()
            actuals = await svc._gather_actuals(db, project_id, [wp_id, other_wp], as_of=AS_OF)
            assert actuals[wp_id]["qty_by_unit"] == {"m³": 125.0, "t": 20.0}
            assert actuals[wp_id]["qty"] is None, "混单位不得相加成一个实绩数量"
            assert actuals[wp_id]["value"] == (202 if include_missing_unit else 195)
            assert actuals[other_wp]["qty"] is None, "无记录不能造零量"
            wp = (await db.execute(select(Workpoint).where(Workpoint.id == wp_id))).scalar_one()
            for unit, expected in [("m3", 125), ("吨", 20)]:
                task = P6Task(id=uuid.uuid4(), project_id=project_id, import_id=uuid.uuid4(),
                              task_code="UNITS", task_name="Unit-scoped plan", workpoint_id=wp_id,
                              planned_quantity=200, quantity_unit=unit)
                item = svc._build_variance_item(task, {wp_id: wp}, actuals, AS_OF, [])
                assert item["actual_quantity"] == (None if include_missing_unit else expected)
                assert item["actual_value"] == (202 if include_missing_unit else 195)
                if include_missing_unit:
                    assert "缺单位" in item["note"]
                else:
                    assert "其他单位分别保留" in item["note"]
    asyncio.run(run())


@pytest.fixture(scope="module", autouse=True)
def _prepare_tables():
    """同一个 TestClient 上下文会建表并灌种子账号；本文件直接用 ORM 造数，所以需要它的副作用。"""
    from tests.test_workpoint_tree import login
    with TestClient(app) as client:
        login(client, "admin", "admin123")
        yield


def _xer(tasks, *, with_calendar=False, with_float=True, project_rows=None) -> bytes:
    """构造最小可用 XER 文本。字段名与 P6 常见导出一致。"""
    lines = ["%T\tPROJECT", "%F\tproj_id\tproj_name\tlast_recalc_date"]
    for row in (project_rows or [("1", "T09 合成计划", "2026-06-30 08:00")]):
        lines.append("%R\t" + "\t".join(row))
    lines.append("%E\tPROJECT")
    lines.append("%T\tPROJWBS")
    lines.append("%F\twbs_id\tparent_wbs_id\twbs_name")
    lines.append("%R\tW1\t\tT09 工程")
    lines.append("%E\tPROJWBS")
    if with_calendar:
        lines.append("%T\tCALENDAR")
        lines.append("%F\tclndr_id\tclndr_name")
        lines.append("%R\tC1\t标准 5 天工作制")
        lines.append("%E\tCALENDAR")
    fields = [
        "task_id", "wbs_id", "task_code", "task_name",
        "target_start_date", "target_end_date", "act_start_date", "act_end_date",
        "base_start_date", "base_end_date",
        "target_drtn_hr_cnt", "target_work_qty", "qty_unit", "phys_complete_pct", "clndr_id",
    ]
    if with_float:
        fields += ["total_float_hr_cnt", "free_float_hr_cnt", "remain_drtn_hr_cnt", "critical"]
    lines.append("%T\tTASK")
    lines.append("%F\t" + "\t".join(fields))
    for task in tasks:
        row = [str(task.get(f, "")) for f in fields]
        lines.append("%R\t" + "\t".join(row))
    lines.append("%E\tTASK")
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")


async def _seed_project():
    async with async_session_factory() as db:
        admin = (await db.execute(select(User).where(User.role == UserRole.admin))).scalars().first()
        project = Project(
            name=f"T09-{uuid.uuid4().hex[:6]}", code=f"T09-{uuid.uuid4().hex[:6]}",
            status="active", is_active=True,
        )
        db.add(project)
        await db.flush()
        wp_a = Workpoint(project_id=project.id, name="T09 分项A", code=f"WPA-{uuid.uuid4().hex[:4]}",
                         node_type="subdivision", status="active")
        wp_b = Workpoint(project_id=project.id, name="T09 分项B", code=f"WPB-{uuid.uuid4().hex[:4]}",
                         node_type="subdivision", status="active")
        db.add_all([wp_a, wp_b])
        await db.commit()
        return str(project.id), str(wp_a.id), str(wp_b.id), str(admin.id)


def test_import_does_not_overwrite_planned_dates_with_actuals():
    """计划日期只能取 target/base；写死绝不能回退到 act_*。"""
    async def run():
        project_id, _wp_a, _wp_b, admin_id = await _seed_project()
        # 只给 act_start_date，不给 target/base：planned_start 必须保持 None
        raw = _xer([{
            "task_id": "T1", "wbs_id": "W1", "task_code": "A1", "task_name": "只有实际开始",
            "act_start_date": "2026-05-01", "target_work_qty": "100", "qty_unit": "m3",
        }])
        async with async_session_factory() as db:
            await svc.import_xer(db, project_id, raw, "synthetic.xer", admin_id)
            await db.commit()
            task = (await db.execute(
                select(P6Task).where(P6Task.project_id == project_id)
            )).scalars().one()
            assert task.planned_start is None, "planned_start 不得被 act_start_date 回填"
            assert task.actual_start == date(2026, 5, 1)
    asyncio.run(run())


def test_planned_percent_is_not_p6_reported_actual_percent():
    """phys_complete_pct 是实际侧口径，计划完成度必须按基线/目标日期推算。"""
    async def run():
        project_id, wp_a, _wp_b, admin_id = await _seed_project()
        raw = _xer([{
            "task_id": "T1", "wbs_id": "W1", "task_code": "A1", "task_name": "基线推算",
            "base_start_date": "2026-06-01", "base_end_date": "2026-07-31",
            "target_start_date": "2026-06-01", "target_end_date": "2026-07-31",
            "target_work_qty": "1000", "qty_unit": "m3", "phys_complete_pct": "88",
        }], with_calendar=True)
        async with async_session_factory() as db:
            imp_result = await svc.import_xer(db, project_id, raw, "synthetic.xer", admin_id)
            await db.commit()
            # 手工把作业对齐到分项 A（自动对齐不一定命中合成名称）
            task = (await db.execute(
                select(P6Task).where(P6Task.import_id == imp_result["id"])
            )).scalars().one()
            task.workpoint_id = wp_a
            task.align_method = "manual"
            await db.commit()

            variance = await svc.compute_variance(db, project_id, import_id=imp_result["id"], as_of=AS_OF)
            item = variance["items"][0]
            # 2026-06-30 处于 06-01→07-31 之间：约 29/60 ≈ 48.3%
            assert item["planned_percent"] is not None
            assert 45 <= item["planned_percent"] <= 52, item["planned_percent"]
            assert item["planned_percent"] != 88, "不得把 P6 实物完成度当计划完成度"
            assert item["p6_reported_actual_percent"] == 88
            assert item["baseline_start"] == "2026-06-01"
            assert item["target_finish"] == "2026-07-31"
            assert "基线" in (item["note"] or "")
    asyncio.run(run())


def test_as_of_excludes_logs_after_cutoff():
    """截止日之后发生的日报不得混入（原实现完全不截断）。"""
    async def run():
        project_id, wp_a, _wp_b, admin_id = await _seed_project()
        raw = _xer([{
            "task_id": "T1", "wbs_id": "W1", "task_code": "A1", "task_name": "截止口径",
            "target_start_date": "2026-06-01", "target_end_date": "2026-08-31",
            "target_work_qty": "1000", "qty_unit": "m3",
        }])
        async with async_session_factory() as db:
            imp = await svc.import_xer(db, project_id, raw, "synthetic.xer", admin_id)
            task = (await db.execute(select(P6Task).where(P6Task.import_id == imp["id"]))).scalars().one()
            task.workpoint_id = wp_a
            stable = await FactLedgerService.create_work_task(db, project_id=project_id, workpoint_id=wp_a,
                process_code="CUTOFF", unit="m3", target_quantity=1000)
            await TaskConfigurationService.map_plan(db, work_task_id=str(stable.id), p6_task_id=str(task.id),
                allocation_ratio=1, actor_id=admin_id)
            for offset, qty in ((0, 100), (60, 900)):  # 第二条发生在 as_of 之后
                db.add(DailyLog(
                    project_id=project_id, workpoint_id=wp_a,
                    date=AS_OF + timedelta(days=offset), created_by=admin_id,
                    status=DailyLogStatus.submitted, process="P", completion="C",
                    personnel_count=1, machinery_count=1, quantity_done=qty, quantity_unit="m3",
                    daily_output_value=0, output_value_published_at=datetime(2026, 7, 1),
                ))
                await FactLedgerService.release_actual_entry(db, work_task_id=str(stable.id), quantity=qty,
                    occurrence_date=AS_OF+timedelta(days=offset), released_by=admin_id, source_kind=SourceKind.synthetic)
            await db.commit()

            strict = await svc.compute_variance(db, project_id, import_id=imp["id"], as_of=AS_OF)
            assert strict["items"][0]["actual_quantity"] == 100, "as_of 之后的日报必须被排除"

            loose = await svc.compute_variance(
                db, project_id, import_id=imp["id"], as_of=AS_OF, cutoff_mode="include_late",
            )
            assert loose["items"][0]["actual_quantity"] == 1000, "include_late 应纳入补录"
            assert any("include_late" in n for n in loose["notes"])
    asyncio.run(run())


def test_shared_workpoint_does_not_duplicate_actual_quantity():
    """同部位两作业：未确认分配比例时不给数；确认后按比例分摊，项目合计不虚增。"""
    async def run():
        project_id, wp_a, _wp_b, admin_id = await _seed_project()
        raw = _xer([
            {
                "task_id": "T1", "wbs_id": "W1", "task_code": "A1", "task_name": "作业一",
                "target_start_date": "2026-06-01", "target_end_date": "2026-08-31",
                "target_work_qty": "600", "qty_unit": "m3",
            },
            {
                "task_id": "T2", "wbs_id": "W1", "task_code": "A2", "task_name": "作业二",
                "target_start_date": "2026-06-01", "target_end_date": "2026-08-31",
                "target_work_qty": "400", "qty_unit": "m3",
            },
        ])
        async with async_session_factory() as db:
            imp = await svc.import_xer(db, project_id, raw, "synthetic.xer", admin_id)
            tasks = (await db.execute(
                select(P6Task).where(P6Task.import_id == imp["id"]).order_by(P6Task.task_code)
            )).scalars().all()
            for task in tasks:
                task.workpoint_id = wp_a
            db.add(DailyLog(
                project_id=project_id, workpoint_id=wp_a, date=AS_OF,
                created_by=admin_id, status=DailyLogStatus.submitted, process="P",
                completion="C", personnel_count=1, machinery_count=1,
                quantity_done=500, quantity_unit="m3", daily_output_value=0,
                output_value_published_at=datetime(2026, 6, 30),
            ))
            await db.commit()

            # 未确认比例：两条作业都不给实际量，且带说明
            unconfirmed = await svc.compute_variance(db, project_id, import_id=imp["id"], as_of=AS_OF)
            assert all(item["actual_quantity"] is None for item in unconfirmed["items"])
            assert all("人工确认分配比例" in (item["note"] or "") for item in unconfirmed["items"])
            assert unconfirmed["summary"]["actual_quantity_total"] is None

            # 确认比例 0.6 / 0.4 后：按比例分摊，合计仍等于 500（不虚增）
            tasks[0].allocation_ratio = 0.6
            tasks[0].mapping_status = "confirmed"
            tasks[1].allocation_ratio = 0.4
            tasks[1].mapping_status = "confirmed"
            # 工点映射不是正式计量关联；保留旧字段，同时明确配置稳定施工任务。
            stable = await FactLedgerService.create_work_task(db, project_id=project_id, workpoint_id=wp_a,
                process_code="ALLOC", unit="m3", target_quantity=1000)
            await FactLedgerService.release_actual_entry(db, work_task_id=str(stable.id), quantity=500,
                occurrence_date=AS_OF, released_by=admin_id, source_kind=SourceKind.synthetic)
            for activity, ratio in zip(tasks, (0.6, 0.4)):
                await TaskConfigurationService.map_plan(db, work_task_id=str(stable.id), p6_task_id=str(activity.id),
                    allocation_ratio=ratio, actor_id=admin_id)
            await db.commit()

            confirmed = await svc.compute_variance(db, project_id, import_id=imp["id"], as_of=AS_OF)
            quantities = {item["task_code"]: item["actual_quantity"] for item in confirmed["items"]}
            assert quantities["A1"] == 300.0
            assert quantities["A2"] == 200.0
            assert sum(quantities.values()) == 500.0, "分摊后合计不得大于实际总量"
            tasks[1].quantity_unit = "m³"
            await db.commit()
            aliases = await svc.compute_variance(db, project_id, import_id=imp["id"], as_of=AS_OF)
            assert aliases["summary"]["planned_quantity_total"] == 1000.0
            assert aliases["summary"]["actual_quantity_total"] == 500.0, "单位同义写法不能误判为混单位"
            tasks[1].quantity_unit = None
            await db.commit()
            unknown_unit = await svc.compute_variance(db, project_id, import_id=imp["id"], as_of=AS_OF)
            # P6资源单位缺失不覆盖人工确认任务的实物单位；数量权威来自施工任务。
            assert unknown_unit["summary"]["planned_quantity_total"] == 1000
            assert unknown_unit["summary"]["actual_quantity_total"] == 500
            assert all(i["quantity_basis"] == "confirmed_work_tasks" for i in unknown_unit["items"])
    asyncio.run(run())


def test_missing_float_and_calendar_are_reported_as_unknown():
    """缺日历/浮时字段：is_critical 为 None 且带说明，不凭空判断关键路径。"""
    async def run():
        project_id, wp_a, _wp_b, admin_id = await _seed_project()
        raw = _xer([{
            "task_id": "T1", "wbs_id": "W1", "task_code": "A1", "task_name": "无浮时数据",
            "target_start_date": "2026-06-01", "target_end_date": "2026-07-31",
            "target_work_qty": "100", "qty_unit": "m3",
        }], with_calendar=False, with_float=False)
        async with async_session_factory() as db:
            imp = await svc.import_xer(db, project_id, raw, "synthetic.xer", admin_id)
            task = (await db.execute(select(P6Task).where(P6Task.import_id == imp["id"]))).scalars().one()
            task.workpoint_id = wp_a
            await db.commit()
            record = (await db.execute(select(P6Import).where(P6Import.id == imp["id"]))).scalars().one()
            assert record.has_calendar_data is False
            assert record.has_float_data is False

            variance = await svc.compute_variance(db, project_id, import_id=imp["id"], as_of=AS_OF)
            item = variance["items"][0]
            assert item["is_critical"] is None, "缺字段必须是未知，不得默认 False"
            assert item["total_float_hours"] is None
            assert "不判断关键路径影响" in (item["note"] or "")
    asyncio.run(run())


def test_import_records_data_date_and_capabilities():
    async def run():
        project_id, _wp_a, _wp_b, admin_id = await _seed_project()
        raw = _xer([{
            "task_id": "T1", "wbs_id": "W1", "task_code": "A1", "task_name": "能力标记",
            "target_start_date": "2026-06-01", "target_end_date": "2026-07-31",
            "target_work_qty": "10", "qty_unit": "m3", "total_float_hr_cnt": "0",
            "critical": "1", "clndr_id": "C1",
        }], with_calendar=True, with_float=True)
        async with async_session_factory() as db:
            imp = await svc.import_xer(db, project_id, raw, "synthetic.xer", admin_id)
            await db.commit()
            record = (await db.execute(select(P6Import).where(P6Import.id == imp["id"]))).scalars().one()
            assert record.data_date == date(2026, 6, 30), "数据日期取自 PROJECT.last_recalc_date"
            assert record.has_calendar_data is True
            assert record.has_float_data is True
            task = (await db.execute(select(P6Task).where(P6Task.import_id == imp["id"]))).scalars().one()
            assert task.is_critical is True
            # 作业带 clndr_id 时必须关联到 CALENDAR 表的日历名（不是我猜的名字）
            assert task.calendar_id == "C1"
            assert task.calendar_name == "标准 5 天工作制"
    asyncio.run(run())


def test_invalid_cutoff_mode_is_rejected():
    async def run():
        project_id, _wp_a, _wp_b, _admin_id = await _seed_project()
        async with async_session_factory() as db:
            with pytest.raises(svc.ValidationException):
                await svc.compute_variance(db, project_id, cutoff_mode="whatever")
    asyncio.run(run())
