"""莱基疏港路 LOT1 / LOT2 仿真演示数据生成器（只用于独立开发/演示库）。

所有生成对象均明确标识为仿真：项目编码以 -SIM 结尾、名称带【仿真】、日报/实绩/照片 source_kind=synthetic，
照片带"仿真演示 SIMULATED"水印。工程量、单价、币种、工期均为仿真参数，不代表真实合同或现场。

数据流经真实业务服务：P6 由程序生成 XER 后走既有导入解析；日报走 创建→提交→独立批准→账本发布；
安全问题走 Agent 建议→人工确认→派发→整改→复查。

约束模式：--weekly-csv LOT1=path.csv（真实周产值台账）时，按周把仿真日产量缩放到台账周产值；
未提供时使用内部产量模型，并可用 --emit-synthetic-ledger 生成"仿真台账"（source_kind=synthetic）演示导入与对账。

用法（backend 目录）：
  python -m tools.siteloop_sim.lekki_sim --confirm-isolated-db [--as-of 2026-10-03] [--weekly-csv LOT1=a.csv]
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import math
import os
import random
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional, Tuple

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from sqlalchemy import select  # noqa: E402

SIM_PASSWORD_ENV = "SIM_DEMO_PASSWORD"
CURRENCY = "USD"  # 仿真参数（真实合同币种未提供）
PROJECT_START = date(2026, 5, 4)
HOLIDAYS = [date(2026, 5, 27), date(2026, 5, 28), date(2026, 6, 12), date(2026, 10, 1)]  # 仿真节假日（参照尼日利亚公共假日）

# 工序：编码、名称、单位、单价、计划日效、每日人数、机械台数、照片组
PROCESSES = {
    "CLR": ("清表", "m²", Decimal("1.20"), 4200, 12, 3, "clearing"),
    "EXC": ("挖方", "m³", Decimal("4.50"), 1250, 14, 5, "excavation"),
    "FIL": ("路基填筑", "m³", Decimal("7.80"), 1150, 22, 8, "fill"),
    "SUB": ("级配碎石底基层", "m³", Decimal("28.00"), 420, 16, 5, "subbase"),
    "BAS": ("水稳基层", "m³", Decimal("55.00"), 360, 18, 6, "base"),
    "ASP": ("沥青面层", "m²", Decimal("14.00"), 2300, 20, 6, "asphalt"),
    "DRN": ("排水沟", "m", Decimal("65.00"), 85, 10, 2, "drainage"),
    "PIL": ("钻孔灌注桩", "根", Decimal("9500.00"), 2.2, 26, 4, "pile"),
    "CAP": ("承台混凝土", "m³", Decimal("210.00"), 42, 24, 3, "concrete"),
    "PIE": ("墩身混凝土", "m³", Decimal("260.00"), 30, 22, 3, "concrete"),
    "BEM": ("预制梁安装", "片", Decimal("18500.00"), 3, 18, 3, "beam"),
    "DEK": ("桥面铺装", "m²", Decimal("38.00"), 320, 16, 3, "deck"),
}
ROAD_QTY = {"CLR": 60000, "EXC": 18000, "FIL": 42000, "SUB": 6000, "BAS": 4800, "ASP": 22000, "DRN": 2000}


@dataclass
class Act:
    code: str
    name: str
    wbs: str
    proc: str
    section: str
    qty: float
    preds: List[Tuple[str, str, int]] = field(default_factory=list)  # (code, FS/SS, lag_wd)
    milestone: bool = False
    dur: int = 0
    es: int = 0
    ef: int = 0
    ls: int = 0
    lf: int = 0
    perf: float = 1.0
    perf_from: Optional[date] = None
    perf_after: float = 1.0
    crew_after: float = 1.0
    # 仿真状态
    started: Optional[date] = None
    finished: Optional[date] = None
    done: float = 0.0


def lot_plan(lot: str) -> Tuple[List[Act], Dict[str, Tuple[float, float]]]:
    acts: List[Act] = []
    sections: Dict[str, Tuple[float, float]] = {}
    if lot == "LOT1":
        secs = [("S1", 0, 1400), ("S2", 1400, 2800), ("S3", 2800, 4200), ("S4", 4200, 5600)]
    else:
        secs = [("S5", 5600, 7200), ("S6", 7900, 9400)]
    prev = None
    for idx, (s, a, b) in enumerate(secs):
        k = lambda m: f"K{int(m // 1000)}+{int(m % 1000):03d}"  # noqa: E731
        label = f"{s} {k(a)}~{k(b)}"
        sections[s] = (a, b)
        scale = (b - a) / 1000
        chain = ["CLR", "EXC", "FIL", "SUB", "BAS", "ASP"]
        for j, p in enumerate(chain):
            preds = []
            if j > 0:
                preds.append((f"{lot}-{s}-{chain[j - 1]}", "FS", 0 if p != "SUB" else 2))
            if prev and p in ("CLR", "FIL"):
                preds.append((f"{lot}-{prev}-{p}", "SS", 12 if p == "FIL" else 8))
            acts.append(Act(f"{lot}-{s}-{p}", f"{label} {PROCESSES[p][0]}", f"{lot}/路基路面/{label}/{PROCESSES[p][0]}",
                            p, label, ROAD_QTY[p] * scale, preds))
        acts.append(Act(f"{lot}-{s}-DRN", f"{label} 排水沟", f"{lot}/排水工程/{label}/排水沟", "DRN", label,
                        ROAD_QTY["DRN"] * scale, [(f"{lot}-{s}-FIL", "SS", 10)]))
        prev = s
    if lot == "LOT2":
        b = "B1 主线桥 K7+200~K7+900"
        sections["B1"] = (7200, 7900)
        bridge = [("PIL", 240), ("CAP", 2600), ("PIE", 2000), ("BEM", 260), ("DEK", 7000)]
        for j, (p, q) in enumerate(bridge):
            preds = [(f"LOT2-B1-{bridge[j - 1][0]}", "SS" if p in ("CAP", "PIE") else "FS", 10 if p == "CAP" else (8 if p == "PIE" else 0))] if j else []
            if p == "BEM":
                preds.append(("LOT2-B1-PIL", "FS", 0))
            acts.append(Act(f"LOT2-B1-{p}", f"{b} {PROCESSES[p][0]}", f"LOT2/桥梁工程/{b}/{PROCESSES[p][0]}", p, b, q, preds))
        acts.append(Act("LOT2-MS-BRIDGE", "里程碑：主线桥贯通", "LOT2/里程碑", "MS", "", 0, [("LOT2-B1-DEK", "FS", 0)], milestone=True))
        acts.append(Act("LOT2-MS-FIN", "里程碑：LOT2 主线通车", "LOT2/里程碑", "MS", "",
                        0, [("LOT2-MS-BRIDGE", "FS", 0), ("LOT2-S6-ASP", "FS", 0), ("LOT2-S5-ASP", "FS", 0)], milestone=True))
    else:
        acts.append(Act("LOT1-MS-FIN", "里程碑：LOT1 主线通车", "LOT1/里程碑", "MS", "", 0,
                        [(f"LOT1-{s}-ASP", "FS", 0) for s, _, _ in secs] + [(f"LOT1-{s}-DRN", "FS", 0) for s, _, _ in secs],
                        milestone=True))
    for a in acts:
        if not a.milestone:
            a.dur = max(3, math.ceil(a.qty / PROCESSES[a.proc][3]))
    return acts, sections


def schedule(acts: List[Act]) -> int:
    """CPM 正推/逆推（工作日序号）；返回项目总工期工作日。"""
    by = {a.code: a for a in acts}
    order, seen = [], set()

    def visit(a):
        if a.code in seen:
            return
        for c, _, _ in a.preds:
            visit(by[c])
        seen.add(a.code)
        order.append(a)
    for a in acts:
        visit(a)
    for a in order:
        es = 0
        for c, t, lag in a.preds:
            p = by[c]
            es = max(es, (p.ef + 1 + lag) if t == "FS" else (p.es + lag))
        a.es = es
        a.ef = es + max(a.dur, 1) - 1 if not a.milestone else es
    finish = max(a.ef for a in acts)
    succs = defaultdict(list)
    for a in acts:
        for c, t, lag in a.preds:
            succs[c].append((a, t, lag))
    for a in reversed(order):
        lf = finish
        for s, t, lag in succs[a.code]:
            if t == "FS":
                lf = min(lf, s.ls - 1 - lag)
            else:
                lf = min(lf, s.ls - lag + max(a.dur, 1) - 1)
        a.lf = lf
        a.ls = lf - (max(a.dur, 1) - 1 if not a.milestone else 0)
    return finish


def workdays(cal, start: date, n: int) -> List[date]:
    out, d = [], start
    while len(out) < n:
        if cal.is_workday(d):
            out.append(d)
        d += timedelta(days=1)
    return out


def build_xer(lot: str, acts: List[Act], days: List[date], data_date: date, clndr_data: str) -> bytes:
    def dt(i, end=False):
        return f"{days[i].isoformat()} {'17:00' if end else '08:00'}"
    lines = ["ERMHDR\t20.12\t2026-10-03\tProject\tadmin\tSIM\tdbxDatabaseNoName\tProject Management\tUSD"]
    lines += ["%T\tPROJECT", "%F\tproj_id\tproj_short_name\tproj_name\tlast_recalc_date\tbase_name",
              f"%R\t1\t{lot}-SIM\t【仿真】莱基疏港路 {lot}\t{data_date.isoformat()} 08:00\t{lot} 仿真基线 BL01"]
    lines += ["%T\tCALENDAR", "%F\tclndr_id\tclndr_name\tday_hr_cnt\tweek_hr_cnt\tclndr_data",
              f"%R\t10\t6天工作周（仿真）\t8\t48\t{clndr_data}"]
    wbs_ids, wbs_rows = {}, []
    for a in acts:
        parts = a.wbs.split("/")
        parent = "0"
        for depth in range(1, len(parts)):
            key = "/".join(parts[:depth])
            if key not in wbs_ids:
                wbs_ids[key] = str(100 + len(wbs_ids))
                wbs_rows.append(f"%R\t{wbs_ids[key]}\t1\t{parent}\t{parts[depth - 1]}\t{parts[depth - 1]}")
            parent = wbs_ids[key]
    lines += ["%T\tPROJWBS", "%F\twbs_id\tproj_id\tparent_wbs_id\twbs_short_name\twbs_name"] + wbs_rows
    lines += ["%T\tTASK", "%F\ttask_id\tproj_id\twbs_id\tclndr_id\ttask_code\ttask_name\ttask_type\ttarget_start_date\ttarget_end_date"
              "\tbase_start_date\tbase_end_date\tearly_start_date\tearly_end_date\tlate_start_date\tlate_end_date"
              "\ttarget_drtn_hr_cnt\tremain_drtn_hr_cnt\ttotal_float_hr_cnt\tfree_float_hr_cnt"]
    ids = {}
    for i, a in enumerate(acts):
        ids[a.code] = str(5000 + i)
        wbs = wbs_ids["/".join(a.wbs.split("/")[:-1])]
        tf = (a.ls - a.es) * 8
        dur_h = (0 if a.milestone else a.dur * 8)
        ttype = "TT_FinMile" if a.milestone else "TT_Task"
        lines.append("\t".join(["%R", ids[a.code], "1", wbs, "10", a.code, a.name, ttype, dt(a.es), dt(a.ef, True),
                                dt(a.es), dt(a.ef, True), dt(a.es), dt(a.ef, True), dt(a.ls), dt(a.lf, True),
                                str(dur_h), str(dur_h), str(tf), "0"]))
    lines += ["%T\tTASKPRED", "%F\ttask_pred_id\ttask_id\tpred_task_id\tproj_id\tpred_proj_id\tpred_type\tlag_hr_cnt"]
    n = 0
    for a in acts:
        for c, t, lag in a.preds:
            n += 1
            lines.append("\t".join(["%R", str(9000 + n), ids[a.code], ids[c], "1", "1", "PR_FS" if t == "FS" else "PR_SS", str(lag * 8)]))
    lines.append("%E")
    return ("\n".join(lines) + "\n").encode("utf-8")


def read_weekly_csv(path: str) -> Dict[date, Decimal]:
    out = {}
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            ws = date.fromisoformat((row.get("week_start") or row.get("周开始")).strip()[:10])
            out[ws] = Decimal(str(row.get("output_value") or row.get("产值")).replace(",", ""))
    return out


async def main(args):
    from app.config import settings
    if "race" not in settings.DATABASE_URL and not args.force_any_db:
        raise SystemExit("拒绝运行：DATABASE_URL 不是本赛马独立库（需包含 race），如确认独立请加 --force-any-db")
    from app.core.security import hash_password
    from app.database import async_session_factory
    from app.models.daily_log import DailyLog
    from app.models.fact_ledger import SourceKind
    from app.models.project import Project
    from app.models.user import User, UserRole
    from app.models.user_project_link import UserProjectLink
    from app.models.workpoint import NodeType, Workpoint
    from app.schemas.daily_log import DailyLogCreate
    from app.schemas.issue import IssueCreate, IssueTransitionRequest
    from app.services import p6_service
    from app.services.daily_log_service import DailyLogService
    from app.services.fact_ledger_service import FactLedgerService
    from app.services.issue_service import IssueService
    from app.services.siteloop import safety_agent, sim_images
    from app.services.siteloop.agent_runtime import get_suggestion
    from app.services.siteloop.p6_calendar import build_clndr_data, parse_clndr_data
    from app.services.task_configuration_service import TaskConfigurationService
    from app.services.siteloop import value_records_service

    rnd = random.Random(args.seed)
    as_of = date.fromisoformat(args.as_of)
    password = os.environ.get(SIM_PASSWORD_ENV, "Demo#2026")
    clndr = build_clndr_data([2, 3, 4, 5, 6, 7], HOLIDAYS)
    cal = parse_clndr_data(clndr, "6天工作周（仿真）", 8)
    constraints = {}
    for item in args.weekly_csv or []:
        lot, path = item.split("=", 1)
        constraints[lot] = read_weekly_csv(path)

    async with async_session_factory() as db:
        exists = (await db.execute(select(Project).where(Project.code.in_(["LEKKI-LOT1-SIM", "LEKKI-LOT2-SIM"])))).scalars().all()
        if exists:
            raise SystemExit("仿真项目已存在；请使用全新的独立库重新生成（不在原库上删除/覆盖）")
        users = {}
        specs = [("sim_leader", "仿真·项目总经理", UserRole.manager, "leader", ["LOT1", "LOT2"]),
                 ("sim_pm1", "仿真·LOT1工程经理", UserRole.project_manager, "engineering", ["LOT1"]),
                 ("sim_pm2", "仿真·LOT2工程经理", UserRole.project_manager, "engineering", ["LOT2"]),
                 ("sim_commercial", "仿真·商务经理", UserRole.project_manager, "commercial", ["LOT1", "LOT2"]),
                 ("sim_safety", "仿真·安全总监", UserRole.project_manager, "safety", ["LOT1", "LOT2"]),
                 ("sim_field1", "仿真·LOT1现场工程师", UserRole.technician, "field", ["LOT1"]),
                 ("sim_field2", "仿真·LOT2现场工程师", UserRole.technician, "field", ["LOT2"]),
                 ("sim_foreman", "仿真·整改班组长", UserRole.technician, "field", ["LOT1", "LOT2"]),
                 ("sim_outsider", "仿真·他项目人员", UserRole.technician, "field", [])]
        existing_users = {u.username: u for u in (await db.execute(select(User).where(User.username.in_([s[0] for s in specs])))).scalars().all()}
        for username, name, role, view, _ in specs:
            u = existing_users.get(username) or User(username=username, full_name=name, role=role, password_hash=hash_password(password))
            u.workbench_role = view
            db.add(u)
            users[username] = u
        await db.flush()
        summary = {}
        for lot in ("LOT1", "LOT2"):
            proj = Project(name=f"【仿真】莱基疏港路 {lot}", code=f"LEKKI-{lot}-SIM", country="尼日利亚（仿真场景）",
                           location="Lagos Lekki（仿真）", manager="仿真数据", start_date=PROJECT_START,
                           description="仿真演示项目：工程量、单价、工期、日报、照片、问题均为程序生成，标识为synthetic，不代表真实现场。")
            db.add(proj)
            await db.flush()
            for username, _, _, _, lots in specs:
                if lot in lots:
                    db.add(UserProjectLink(user_id=users[username].id, project_id=proj.id))
            await db.flush()
            pm = users["sim_pm1" if lot == "LOT1" else "sim_pm2"]
            field_user = users["sim_field1" if lot == "LOT1" else "sim_field2"]
            acts, sections = lot_plan(lot)
            finish = schedule(acts)
            days = workdays(cal, PROJECT_START, finish + 40)
            # BOQ 树（清单退到后台：现场不选它，只作量价依据）
            unit_node = Workpoint(project_id=proj.id, name=f"{lot} 主体工程", code=f"{lot}", node_type=NodeType.unit, hierarchy_level=0)
            db.add(unit_node)
            await db.flush()
            sec_nodes = {}
            for a in acts:
                if a.milestone or a.section in sec_nodes:
                    continue
                n = Workpoint(project_id=proj.id, parent_id=unit_node.id, name=a.section, location=a.section,
                              code=f"{lot}-{a.section.split()[0]}", node_type=NodeType.division, hierarchy_level=1)
                db.add(n)
                sec_nodes[a.section] = n
            await db.flush()
            boq_items = {}
            for i, a in enumerate(x for x in acts if not x.milestone):
                pname, unit, price = PROCESSES[a.proc][0], PROCESSES[a.proc][1], PROCESSES[a.proc][2]
                item = Workpoint(project_id=proj.id, parent_id=sec_nodes[a.section].id, name=f"{a.section} {pname}",
                                 location=a.section, code=f"BOQ-{lot}-{i + 1:03d}", node_type=NodeType.subdivision, hierarchy_level=2,
                                 quantity_value=Decimal(str(round(a.qty, 3))), quantity_unit=unit, unit_price=price,
                                 output_value=(Decimal(str(round(a.qty, 3))) * price).quantize(Decimal("0.01")),
                                 description="仿真清单项")
                db.add(item)
                boq_items[a.code] = item
            await db.flush()
            # 施工任务（部位×工序），量价依据来自清单；留1个任务缺价演示商务Agent
            tasks = {}
            for a in acts:
                if a.milestone:
                    continue
                item = boq_items[a.code]
                priced = not (lot == "LOT1" and a.code == "LOT1-S4-DRN")
                t = await FactLedgerService.create_work_task(
                    db, project_id=str(proj.id), workpoint_id=str(sec_nodes[a.section].id), process_code=a.proc,
                    process_name=PROCESSES[a.proc][0], unit=PROCESSES[a.proc][1], target_quantity=Decimal(str(round(a.qty, 3))),
                    unit_price=item.unit_price if priced else None, currency=CURRENCY if priced else None,
                    price_basis=f"{item.code} 仿真清单单价" if priced else None, owner_id=str(pm.id),
                    created_by=str(pm.id), source_kind=SourceKind.synthetic)
                tasks[a.code] = t
            await db.flush()
            # P6：生成 XER → 既有导入解析
            data_date = as_of
            xer = build_xer(lot, acts, days, data_date, clndr)
            os.makedirs(args.out_dir, exist_ok=True)
            xer_path = os.path.join(args.out_dir, f"LEKKI-{lot}-SIM.xer")
            with open(xer_path, "wb") as f:
                f.write(xer)
            summary_imp = await p6_service.import_xer(db, str(proj.id), xer, os.path.basename(xer_path), str(pm.id))
            from app.models.p6 import P6Task
            p6 = {t.task_code: t for t in (await db.execute(select(P6Task).where(P6Task.import_id == summary_imp["id"]))).scalars().all()}
            for a in acts:
                if a.milestone:
                    continue
                await TaskConfigurationService.map_plan(db, work_task_id=str(tasks[a.code].id), p6_task_id=str(p6[a.code].id),
                                                        allocation_ratio="1", actor_id=str(pm.id), note="仿真：一对一映射")
            await db.commit()

            # ---------------- 仿真执行 ----------------
            scenario = {
                "LOT1-S3-FIL": dict(perf=1.0, perf_from=date(2026, 8, 31), perf_after=0.5, crew_after=0.6),
                "LOT1-S2-SUB": dict(perf=0.85),
                "LOT2-B1-PIL": dict(perf=0.72),
                "LOT2-S5-FIL": dict(perf=1.15),
            }
            for a in acts:
                for k, v in scenario.get(a.code, {}).items():
                    setattr(a, k, v)
                if a.code not in scenario and not a.milestone:
                    a.perf = max(0.75, min(1.2, rnd.gauss(1.0, 0.07)))
            by = {a.code: a for a in acts}
            rain = {d for d in (PROJECT_START + timedelta(days=i) for i in range((as_of - PROJECT_START).days + 1))
                    if rnd.random() < (0.16 if d.month in (6, 7, 9) else 0.08)}
            produced = []  # (date, act, qty, personnel, machinery, weather)
            d = PROJECT_START
            while d <= as_of:
                if cal.is_workday(d):
                    for a in acts:
                        if a.milestone or a.finished:
                            continue
                        if a.started is None:
                            ok = True
                            for c, t, lag in a.preds:
                                p = by[c]
                                if t == "FS" and not (p.finished and cal.workdays_between(p.finished, d) > lag):
                                    ok = False
                                if t == "SS" and not (p.started and cal.workdays_between(p.started, d) > lag):
                                    ok = False
                            planned_start = days[a.es]
                            if not ok or d < planned_start:
                                continue
                            a.started = d
                        rate = PROCESSES[a.proc][3]
                        perf = a.perf_after if (a.perf_from and d >= a.perf_from) else a.perf
                        weather = "晴"
                        if d in rain:
                            weather = rnd.choice(["中雨", "小雨", "大雨"])
                            if a.proc in ("CLR", "EXC", "FIL", "SUB", "BAS", "ASP"):
                                perf *= 0.35 if weather == "大雨" else 0.6
                        elif rnd.random() < 0.3:
                            weather = "多云"
                        q = rate * perf * rnd.uniform(0.85, 1.15)
                        remain = a.qty - a.done
                        q = min(q, remain)
                        if PROCESSES[a.proc][1] in ("根", "片"):
                            q = float(int(q + rnd.random()))
                            if q <= 0:
                                continue
                        else:
                            q = round(q, 0 if q > 50 else 1)
                        if q <= 0:
                            continue
                        crew_f = a.crew_after if (a.perf_from and d >= a.perf_from) else 1.0
                        personnel = max(3, int(PROCESSES[a.proc][4] * crew_f * rnd.uniform(0.9, 1.1)))
                        machinery = max(1, int(round(PROCESSES[a.proc][5] * crew_f * rnd.uniform(0.85, 1.15))))
                        produced.append([d, a, q, personnel, machinery, weather])
                        a.done += q
                        if a.qty - a.done < 0.5:
                            a.finished = d
                d += timedelta(days=1)
            # 约束模式：按真实周产值缩放
            note_constraint = None
            if lot in constraints:
                week_ev = defaultdict(Decimal)
                for row in produced:
                    week_ev[row[0] - timedelta(days=row[0].weekday())] += Decimal(str(row[2])) * PROCESSES[row[1].proc][2]
                for row in produced:
                    ws = row[0] - timedelta(days=row[0].weekday())
                    if ws in constraints[lot] and week_ev[ws] > 0:
                        factor = constraints[lot][ws] / week_ev[ws]
                        row[2] = round(row[2] * float(factor), 1)
                note_constraint = f"已按 {len(constraints[lot])} 周真实台账缩放日产量"

            # 写入：照片 → 日报 → 提交 → 批准（最后两天保留待审）
            created = approved = 0
            pending_from = as_of - timedelta(days=1)
            returned_done = False
            for i, (d, a, q, personnel, machinery, weather) in enumerate(produced):
                t = tasks[a.code]
                img = await sim_images.store_sim_image(
                    db, project_id=proj.id, uploaded_by=field_user.id, upload_dir=settings.UPLOAD_DIR,
                    title=f"{a.section} {PROCESSES[a.proc][0]}", subtitle=f"{d.isoformat()} 完成 {q:g}{PROCESSES[a.proc][1]}（仿真）",
                    process_group=PROCESSES[a.proc][6], capture_time=datetime.combine(d, time(9, 30)) + timedelta(minutes=rnd.randint(0, 400)),
                    workpoint_id=sec_nodes[a.section].id, seed=hash((lot, i)) & 0xFFFFFFFF,
                    equipment=[{"name": "示意机械", "count_in_this_photo": 1}])
                mach_text = f"{PROCESSES[a.proc][0]}配套机械{machinery}台"
                res = await DailyLogService.create_daily_log(DailyLogCreate(
                    date=d, workpoint_id=str(sec_nodes[a.section].id), work_task_id=str(t.id), weather=weather,
                    crew=f"{PROCESSES[a.proc][0]}班组", construction_part=a.section, process=PROCESSES[a.proc][0],
                    personnel=f"{personnel}人", machinery=mach_text, completion=f"{PROCESSES[a.proc][0]}完成{q:g}{PROCESSES[a.proc][1]}（仿真）",
                    issues=("雨天停工待晴" if weather == "大雨" else None), personnel_count=personnel, machinery_count=machinery,
                    quantity_done=Decimal(str(q)), quantity_unit=PROCESSES[a.proc][1], image_ids=[str(img.id)]),
                    str(field_user.id), db)
                log = await db.get(DailyLog, res["id"])
                log.source_kind = "synthetic"
                await db.flush()
                await DailyLogService.submit_daily_log(res["id"], str(field_user.id), db)
                created += 1
                if d >= pending_from:
                    if not returned_done and lot == "LOT1":
                        await DailyLogService.return_daily_log(res["id"], "仿真：照片未能体现完成部位，请补拍", str(pm.id), db)
                        returned_done = True
                    continue
                await DailyLogService.approve_daily_log(res["id"], str(pm.id), db)
                approved += 1
                if created % 100 == 0:
                    await db.commit()
                    print(f"  {lot}: {created} 份日报…", flush=True)
            await db.commit()

            # 安全：历史隐患照片 → 安全巡检员（仿真标注）→ 确认 → 派发 → 整改 → 复查
            safety = users["sim_safety"]
            foreman = users["sim_foreman"]
            hz_days = [as_of - timedelta(days=n) for n in (40, 26, 15, 9, 4)]
            issue_states = ["closed", "closed", "awaiting_review", "rectifying_overdue", "dispatched"]
            for n, (hd, state) in enumerate(zip(hz_days, issue_states)):
                hz = dict(sim_images.HAZARD_LIBRARY[(n + (0 if lot == "LOT1" else 2)) % len(sim_images.HAZARD_LIBRARY)])
                sec = list(sec_nodes.values())[n % len(sec_nodes)]
                img = await sim_images.store_sim_image(db, project_id=proj.id, uploaded_by=field_user.id, upload_dir=settings.UPLOAD_DIR,
                                                       title=f"{sec.name} 巡查", subtitle=f"{hd.isoformat()} 现场巡查（仿真）", process_group="excavation",
                                                       capture_time=datetime.combine(hd, time(10, 15)), workpoint_id=sec.id,
                                                       hazards=[hz], equipment=[{"name": "挖掘机", "count_in_this_photo": 1}], seed=n * 31 + len(lot))
                result = await safety_agent.analyze_image(db, project_id=str(proj.id), image_id=str(img.id), actor_id=str(safety.id), trigger="simulation")
                sug = await get_suggestion(db, result["suggestions"][0]["id"], lock=True)
                deadline = hd + timedelta(days=3 if state != "rectifying_overdue" else 2)
                confirmed = await safety_agent.confirm_hazard(db, suggestion=sug, actor=safety, overrides={
                    "owner_id": str(foreman.id), "deadline": deadline.isoformat(), "workpoint_id": str(sec.id)})
                issue = confirmed["issue"]
                if state == "dispatched":
                    continue
                issue = await IssueService.transition_issue(issue["id"], IssueTransitionRequest(action="start", expected_version=issue["version"]), db, user_id=str(foreman.id))
                if state == "rectifying_overdue":
                    continue
                rect = await sim_images.store_sim_image(db, project_id=proj.id, uploaded_by=foreman.id, upload_dir=settings.UPLOAD_DIR,
                                                        title=f"{sec.name} 整改后", subtitle=f"{(hd + timedelta(days=1)).isoformat()} 已整改（仿真）",
                                                        process_group="excavation", capture_time=datetime.combine(hd + timedelta(days=1), time(15)),
                                                        workpoint_id=sec.id, seed=n * 37 + 5)
                issue = await IssueService.transition_issue(issue["id"], IssueTransitionRequest(
                    action="submit_review", expected_version=issue["version"], rectification_note="已按要求整改（仿真）",
                    rectification_image_id=str(rect.id)), db, user_id=str(foreman.id))
                if state == "awaiting_review":
                    continue
                rev = await sim_images.store_sim_image(db, project_id=proj.id, uploaded_by=safety.id, upload_dir=settings.UPLOAD_DIR,
                                                       title=f"{sec.name} 复查", subtitle=f"{(hd + timedelta(days=2)).isoformat()} 复查合格（仿真）",
                                                       process_group="excavation", capture_time=datetime.combine(hd + timedelta(days=2), time(11)),
                                                       workpoint_id=sec.id, seed=n * 41 + 7)
                await IssueService.transition_issue(issue["id"], IssueTransitionRequest(
                    action="close", expected_version=issue["version"], review_note="复查合格（仿真）", review_image_id=str(rev.id)),
                    db, user_id=str(safety.id))
            # 演示用：今天待分析的隐患照片（场景②）
            sec = list(sec_nodes.values())[0]
            await sim_images.store_sim_image(db, project_id=proj.id, uploaded_by=field_user.id, upload_dir=settings.UPLOAD_DIR,
                                             title=f"{sec.name} 今日巡查", subtitle=f"{date.today().isoformat()} 待分析（仿真）",
                                             process_group="excavation", capture_time=datetime.combine(date.today(), time(8, 40)),
                                             workpoint_id=sec.id, hazards=[sim_images.HAZARD_LIBRARY[2]],
                                             equipment=[{"name": "挖掘机", "count_in_this_photo": 1}], seed=999 + len(lot),
                                             remark="演示场景②：待安全巡检员分析（仿真照片）")
            # 质量：一条日报提及质量问题（LOT2 桩基）
            if lot == "LOT2":
                from app.models.daily_log import DailyLogStatus
                last = (await db.execute(select(DailyLog).where(DailyLog.project_id == proj.id, DailyLog.work_task_id == tasks["LOT2-B1-PIL"].id,
                                                                DailyLog.status == DailyLogStatus.pending_review))).scalars().first()
                if last is not None:
                    last.issues = "12#桩孔底沉渣厚度检测疑似超标，待复测（仿真）"
            await db.commit()

            # 仿真周产值台账（演示导入与对账；标识 synthetic，不作真实口径）
            if args.emit_synthetic_ledger:
                week = defaultdict(Decimal)
                for d, a, q, *_ in produced:
                    if d < pending_from:
                        week[d - timedelta(days=d.weekday())] += Decimal(str(q)) * PROCESSES[a.proc][2]
                path = os.path.join(args.out_dir, f"LEKKI-{lot}-SIM-weekly-ledger.csv")
                with open(path, "w", encoding="utf-8", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(["week_start", "week_end", "output_value", "currency", "planned_value", "note"])
                    for ws in sorted(week):
                        noise = Decimal(str(round(rnd.uniform(0.9, 1.12), 3)))
                        w.writerow([ws.isoformat(), (ws + timedelta(days=6)).isoformat(), str((week[ws] * noise).quantize(Decimal("0.01"))), CURRENCY, "", "仿真台账"])
                with open(path, "rb") as f:
                    await value_records_service.import_records(db, project_id=str(proj.id), content=f.read(), filename=os.path.basename(path),
                                                               source_kind="synthetic", actor_id=str(users["sim_commercial"].id))
                await db.commit()
            # 初始一轮 Agent（触发方式标 simulation，结果是建议，不改业务事实）
            from app.services.siteloop import commercial_agent, data_audit_agent, progress_agent, quality_agent
            await progress_agent.run(db, project_id=str(proj.id), actor_id=str(pm.id), trigger="simulation")
            await data_audit_agent.audit_logs(db, project_id=str(proj.id), actor_id=str(pm.id), trigger="simulation")
            await commercial_agent.run(db, project_id=str(proj.id), actor_id=str(users["sim_commercial"].id), trigger="simulation")
            await quality_agent.run(db, project_id=str(proj.id), actor_id=str(users["sim_safety"].id), trigger="simulation")
            await db.commit()
            summary[lot] = {"project_id": str(proj.id), "activities": len(acts), "work_tasks": len(tasks), "daily_logs": created,
                            "approved": approved, "finish_workday_index": finish, "planned_finish": days[finish].isoformat(),
                            "xer": xer_path, "constraint": note_constraint}
            print(f"{lot}: {summary[lot]}", flush=True)
        print("\n仿真账号（密码取环境变量 SIM_DEMO_PASSWORD，未设置时为 Demo#2026）：" + "、".join(s[0] for s in specs))
        return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--confirm-isolated-db", action="store_true", required=True)
    ap.add_argument("--force-any-db", action="store_true")
    ap.add_argument("--as-of", default="2026-10-03")
    ap.add_argument("--seed", type=int, default=20261003)
    ap.add_argument("--weekly-csv", action="append", help="LOT1=path.csv（真实周产值台账，作为仿真约束）")
    ap.add_argument("--emit-synthetic-ledger", action="store_true", help="生成并导入仿真周产值台账（标识synthetic）")
    ap.add_argument("--out-dir", default=str(BACKEND / ".." / ".." / ".." / "zhimou-dev" / "sim-out"))
    asyncio.run(main(ap.parse_args()))
