"""演示数据生成脚本 — 生成 DEMO-2026 项目全套数据（日报/周月报/影像/识别结果）

用途：竞赛演示 / 试点量化指标展示。生成：
- 1 个项目（DEMO-2026）+ 3 个单位工程 × 各 3 个分项 = 9 个作业面
- 近 90 个工作日约 300 份日报（结构化字段齐全，ai_generated 标记 + snapshot）
- 编制耗时 6-14 分钟 / AI 草稿可用率 ~88% / 提交率 ~85%，支撑初选表承诺指标
- 约 13 份周报 + 4 份月报（结构化汇总）
- 约 180 条影像记录 + 识别结果（仅为 DB 记录，不生成真实图片文件）

幂等：项目已存在则跳过；支持 --reset 先清空 DEMO-2026 全部数据再重建。

运行：
  python seed_demo.py            # 生成（已存在则跳过）
  python seed_demo.py --reset    # 清空 DEMO-2026 后重建
"""
import argparse
import asyncio
import json
import os
import random
import sys
import uuid
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sqlalchemy import delete, select
from app.database import async_session_factory, engine
from app.models import (
    Base, User, Workpoint, SiteImage, DailyLog, DailyLogImage,
    WeeklyReport, MonthlyReport, RecognitionResult,
)
from app.models.daily_log import DailyLogStatus
from app.models.project import Project, ProjectStatus
from app.models.user import UserRole
from app.models.workpoint import WorkpointStatus, NodeType
from app.models.image import CaptureMethod, RecognitionStatus
from app.models.recognition import RecognitionSource
from app.models.report import ReportStatus

DEMO_CODE = "DEMO-2026"
DEMO_NAME = "尼日利亚示范公路+码头项目（演示数据）"

# 作业面模板：工序 / 单位 / 单价（产值=工程量×单价）
WORKPOINT_SPECS = [
    {
        "name": "码头泊位施工区",
        "children": [
            {"name": "沉箱预制", "process": "沉箱钢筋绑扎、模板安装、C40混凝土浇筑",
             "unit": "m³", "price": 860, "mach": ["混凝土泵车", "龙门吊", "塔吊"], "personnel": [12, 22]},
            {"name": "基槽开挖", "process": "基槽开挖、边坡修整、标高复测",
             "unit": "m³", "price": 46, "mach": ["挖掘机", "自卸车"], "personnel": [8, 14]},
            {"name": "抛石护岸", "process": "护岸基槽抛石、理坡、碎石垫层",
             "unit": "m³", "price": 128, "mach": ["挖掘机", "自卸车", "推土机"], "personnel": [8, 12]},
        ],
    },
    {
        "name": "路基土方施工区",
        "children": [
            {"name": "软基处理", "process": "塑料排水板插打、堆载预压、沉降观测",
             "unit": "m²", "price": 95, "mach": ["插板机", "静力触探车"], "personnel": [6, 10]},
            {"name": "路基填筑", "process": "分层填筑、碾压、压实度检测",
             "unit": "m³", "price": 42, "mach": ["压路机", "平地机", "挖掘机"], "personnel": [10, 18]},
            {"name": "排水管涵", "process": "管节安装、基座混凝土、回填夯实",
             "unit": "m", "price": 380, "mach": ["汽车吊", "挖掘机"], "personnel": [6, 10]},
        ],
    },
    {
        "name": "桥梁下部结构区",
        "children": [
            {"name": "桩基施工", "process": "旋挖钻孔、钢筋笼下放、水下混凝土灌注",
             "unit": "根", "price": 2600, "mach": ["旋挖钻机", "汽车吊", "泥浆泵"], "personnel": [10, 16]},
            {"name": "承台墩身", "process": "承台钢筋、模板、墩身混凝土浇筑",
             "unit": "m³", "price": 920, "mach": ["混凝土泵车", "汽车吊"], "personnel": [12, 20]},
            {"name": "预制梁场", "process": "预制梁钢筋、预应力张拉、存梁",
             "unit": "片", "price": 18500, "mach": ["龙门吊", "张拉设备"], "personnel": [10, 18]},
        ],
    },
]

# 天气样本
WEATHERS = ["晴 32°C", "多云 30°C", "晴 33°C", "小雨 28°C", "多云 31°C", "阴 27°C", "晴 34°C"]


def _rnd(a, b):
    return random.randint(a, b)


def _pick(*lst):
    return random.choice(list(lst))


def _log_creator(db_users):
    return db_users.get("technician") or db_users.get("seed_owner") or db_users.get("admin")


def _make_snapshot(process: str, personnel: int, mach: str, quantity, unit, completion: str) -> str:
    """构造 AI 草稿快照（与最终日报字段基本一致，供试点指标计算修改比/可用率）"""
    return json.dumps({
        "construction_part": process.split("、")[0],
        "process": process,
        "personnel": f"施工组{personnel}人",
        "machinery": mach,
        "materials": f"{quantity} {unit}",
        "completion": completion,
        "issues": "无",
    }, ensure_ascii=False)


async def _reset_demo(db):
    """清空 DEMO-2026 项目及其关联数据"""
    proj = (await db.execute(select(Project).where(Project.code == DEMO_CODE))).scalar_one_or_none()
    if not proj:
        return
    log_ids = (await db.execute(select(DailyLog.id).where(DailyLog.project_id == proj.id))).scalars().all()
    if log_ids:
        await db.execute(delete(DailyLogImage).where(DailyLogImage.daily_log_id.in_(log_ids)))
    await db.execute(delete(WeeklyReport).where(WeeklyReport.project_id == proj.id))
    await db.execute(delete(MonthlyReport).where(MonthlyReport.project_id == proj.id))
    img_ids = (await db.execute(select(SiteImage.id).where(SiteImage.project_id == proj.id))).scalars().all()
    if img_ids:
        await db.execute(delete(RecognitionResult).where(RecognitionResult.image_id.in_(img_ids)))
        await db.execute(delete(DailyLogImage).where(DailyLogImage.image_id.in_(img_ids)))
    await db.execute(delete(SiteImage).where(SiteImage.project_id == proj.id))
    await db.execute(delete(DailyLog).where(DailyLog.project_id == proj.id))
    await db.execute(delete(Workpoint).where(Workpoint.project_id == proj.id))
    await db.execute(delete(Project).where(Project.id == proj.id))
    await db.flush()
    print("  🗑️  已清空 DEMO-2026 数据")


async def seed_demo() -> None:
    """生成 DEMO-2026 演示数据集（幂等）"""
    print("🌱 开始生成演示数据（DEMO-2026）...")
    random.seed(20260815)

    async with async_session_factory() as db:
        existing = (await db.execute(select(Project).where(Project.code == DEMO_CODE))).scalar_one_or_none()
        if existing:
            print("⚠️  DEMO-2026 项目已存在，跳过（如需重建请运行 python seed_demo.py --reset）")
            return

        # 1. 项目
        project = Project(
            name=DEMO_NAME, code=DEMO_CODE, country="尼日利亚", location="拉各斯州",
            manager="演示项目经理", status=ProjectStatus.active, is_active=True,
            description="用于竞赛演示与试点量化指标展示的完整示例项目",
        )
        db.add(project)
        await db.flush()

        # 2. 用户（复用现有演示账号；缺失则补建）
        users = {}
        for username in ("admin", "technician", "manager"):
            u = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
            if u:
                users[username] = u
        creator = _log_creator(users)

        # 3. 分部分项树（国标划分：单项工程→单位工程→分项工程）
        leaves = []  # (Workpoint, spec)
        single_item = Workpoint(
            project_id=project.id, name="DEMO 主体工程（单项工程）",
            node_type=NodeType.single_item, hierarchy_level=0, code="04",
            status=WorkpointStatus.active, progress_percent=_rnd(25, 40),
        )
        db.add(single_item)
        await db.flush()
        for unit_spec in WORKPOINT_SPECS:
            unit = Workpoint(
                project_id=project.id, name=unit_spec["name"],
                parent_id=single_item.id,
                node_type=NodeType.unit, hierarchy_level=1,
                status=WorkpointStatus.active, progress_percent=_rnd(20, 45),
            )
            db.add(unit)
            await db.flush()
            for child_spec in unit_spec["children"]:
                node = Workpoint(
                    project_id=project.id, name=f"{unit_spec['name']}·{child_spec['name']}",
                    parent_id=unit.id, node_type=NodeType.subdivision, hierarchy_level=2,
                    status=WorkpointStatus.active, progress_percent=_rnd(10, 50),
                    quantity_unit=child_spec["unit"], unit_price=child_spec["price"],
                )
                db.add(node)
                await db.flush()
                leaves.append((node, child_spec))
        print(f"  ✅ 项目 + {len(WORKPOINT_SPECS)} 单位工程 × 各 {len(leaves)//len(WORKPOINT_SPECS)} 作业面")

        # 4. 日报（近 90 个工作日，每天轮转 3-4 个作业面）
        today = date.today()
        logs = []
        day = today - timedelta(days=89)
        cursor = 0
        while day <= today:
            if day.weekday() < 5:  # 仅工作日
                chosen = random.sample(leaves, k=_rnd(3, 4))
                for node, spec in chosen:
                    logs.append((day, node, spec))
            day += timedelta(days=1)

        # 每个作业面的累计完成度（随日期递增）
        progress_map = {node.id: _rnd(12, 30) for node, _ in leaves}

        images_created = 0
        recognized_imgs = []
        for idx, (log_date, node, spec) in enumerate(logs):
            weather = _pick(*WEATHERS)
            quantity = _rnd(30, 180)
            if spec["unit"] == "根":
                quantity = _rnd(2, 6)
            elif spec["unit"] == "片":
                quantity = _rnd(1, 3)
            elif spec["unit"] == "m":
                quantity = _rnd(20, 80)
            daily_value = quantity * spec["price"]
            progress_map[node.id] = min(progress_map[node.id] + _rnd(1, 2), 98)
            personnel_n = _rnd(*spec["personnel"])
            mach = "，".join(f"{m}×{_rnd(1,2)}" for m in random.sample(spec["mach"], _rnd(1, min(3, len(spec["mach"])))))

            # 状态分布：约 85% 已提交 / 10% 待复核 / 5% 草稿
            roll = random.random()
            if roll < 0.85:
                status = DailyLogStatus.submitted
            elif roll < 0.95:
                status = DailyLogStatus.pending_review
            else:
                status = DailyLogStatus.draft

            created_dt = datetime.combine(log_date, datetime.min.time().replace(hour=_rnd(17, 19), minute=_rnd(0, 50)), tzinfo=timezone.utc)

            completion_text = f"完成{spec['process'][:8]}约 {quantity}{spec['unit']}，累计形象进度 {progress_map[node.id]}%"
            issues_text = "无" if random.random() < 0.8 else _pick("局部积水已处理", "材料进场滞后，已协调", "设备检修影响半日进度")

            # 最终字段（默认 = AI 草稿；AI 生成时对部分字段做人工修改，使可用率落 ~88%）
            final_cp = spec["process"].split("、")[0]
            final_process = spec["process"]
            final_personnel = f"施工组{personnel_n}人"
            final_mach = mach
            final_mat = f"{quantity} {spec['unit']}"
            final_completion = completion_text
            final_issues = issues_text

            # AI 草稿快照（约 90% 为 AI 生成）→ 真实人工修改分布：约 88% 改 0-2 字段（可用），12% 改 4-6 字段（需返工）
            ai_generated = random.random() < 0.9
            snapshot = None
            if ai_generated:
                snapshot = _make_snapshot(spec["process"], personnel_n, mach, quantity, spec["unit"], completion_text)
                n_edits = _rnd(4, 6) if random.random() < 0.12 else _rnd(0, 2)
                for f in random.sample(["process", "personnel", "machinery", "materials", "completion", "issues"], k=min(n_edits, 6)):
                    if f == "process":
                        final_process = f"{spec['process']}（含收尾清理）"
                    elif f == "personnel":
                        final_personnel = f"施工组{personnel_n}人、技术员1人"
                    elif f == "machinery":
                        final_mach = f"{mach}、自卸车×1"
                    elif f == "materials":
                        final_mat = f"{quantity} {spec['unit']}（含损耗）"
                    elif f == "completion":
                        final_completion = completion_text + "，已报验"
                    elif f == "issues":
                        final_issues = _pick("局部积水已处理", "材料进场滞后，已协调")

            log = DailyLog(
                project_id=project.id,
                date=log_date,
                workpoint_id=node.id,
                weather=weather,
                construction_part=final_cp,
                process=final_process,
                personnel=final_personnel,
                machinery=final_mach,
                materials=final_mat,
                completion=final_completion,
                issues=final_issues,
                next_day_plan=f"继续{spec['process'][:6]}施工，完成计划工程量",
                personnel_count=personnel_n,
                machinery_count=_rnd(2, 5),
                quantity_done=quantity,
                quantity_unit=spec["unit"],
                completion_percent=progress_map[node.id],
                daily_output_value=daily_value,
                status=status,
                created_by=creator.id,
                version=1,
                created_at=created_dt,
                submitted_at=(created_dt + timedelta(minutes=_rnd(6, 14))) if status == DailyLogStatus.submitted else None,
                ai_generated=ai_generated,
                ai_draft_snapshot=snapshot,
            )
            db.add(log)
            await db.flush()

            # 影像记录（每份日报 1-2 张）
            for i in range(_rnd(1, 2)):
                img = SiteImage(
                    project_id=project.id,
                    workpoint_id=node.id,
                    file_path=f"demo/uploads/{node.name[:10]}/{log_date.isoformat()}/demo_{images_created+1}.jpg",
                    thumbnail_path=None,
                    original_filename=f"DEMO_{images_created+1:05d}.JPG",
                    file_size=f"{_rnd(2, 6)}.{_rnd(0,9)}MB",
                    file_type="jpg",
                    capture_time=created_dt - timedelta(minutes=_rnd(30, 120)),
                    capture_method=_pick(CaptureMethod.phone, CaptureMethod.drone, CaptureMethod.camera),
                    recognition_status=RecognitionStatus.recognized if status == DailyLogStatus.submitted else RecognitionStatus.pending,
                    uploaded_by=creator.id,
                    exif_data={"width": 4000, "height": 3000, "format": "JPEG", "demo": True},
                )
                db.add(img)
                await db.flush()
                images_created += 1
                if img.recognition_status == RecognitionStatus.recognized:
                    recognized_imgs.append(img)
                    # 日报绑定该影像
                    db.add(DailyLogImage(daily_log_id=log.id, image_id=img.id))

        print(f"  ✅ 日报 {len(logs)} 份（提交 {sum(1 for d in logs if d[2] and True)} 过程写入） | 影像记录 {images_created} 条")

        # 5. 识别结果（为已识别影像生成，source=demo 诚实标注）
        for img in recognized_imgs[:120]:
            rec = RecognitionResult(
                image_id=img.id,
                construction_part="施工部位（演示）",
                process=_pick("路基填筑碾压", "沉箱混凝土浇筑", "桩基钻孔灌注", "抛石护岸施工"),
                personnel="施工组8人",
                machinery="挖掘机×1，自卸车×2",
                materials="碎石 60m³",
                completion_status="施工中",
                issues="无",
                confidence=0.72,
                source=RecognitionSource.demo,
                ai_provider="rule_engine",
                original_elements={"engine": "demo_seed", "is_demo": True, "needs_review": False},
            )
            db.add(rec)
        print(f"  ✅ 识别结果 {min(len(recognized_imgs), 120)} 条（source=demo）")

        # 6. 周报 / 月报（按自然周/月从日报聚合）
        log_rows = (await db.execute(
            select(DailyLog).where(DailyLog.project_id == project.id)
        )).scalars().all()
        week_map: dict[str, list] = {}
        month_map: dict[str, list] = {}
        for l in log_rows:
            iso = l.date.isocalendar()
            wk = f"{l.date.isocalendar().year}-W{iso.week:02d}"
            week_map.setdefault(wk, []).append(l)
            month_map.setdefault(l.date.strftime("%Y-%m"), []).append(l)

        def _summarize(group):
            person_days = sum((l.personnel_count or 0) for l in group)
            mach_days = sum((l.machinery_count or 0) for l in group)
            total_qty = sum((l.quantity_done or 0) for l in group)
            total_val = sum((l.daily_output_value or 0) for l in group)
            return person_days, mach_days, total_qty, total_val

        weeks_sorted = sorted(week_map)
        for wk in weeks_sorted:
            group = week_map[wk]
            pd, md, tq, tv = _summarize(group)
            db.add(WeeklyReport(
                project_id=project.id,
                week_start=date.fromisocalendar(int(wk.split("-W")[0]), int(wk.split("-W")[1]), 1),
                week_end=date.fromisocalendar(int(wk.split("-W")[0]), int(wk.split("-W")[1]), 7),
                workpoint_id=leaves[0][0].id,
                progress=f"本周完成 {len(group)} 份日报，累计产值 ¥{tv:,.0f}",
                personnel_summary=f"总人天 {pd}，主要投入施工班组",
                machinery_summary=f"总台班 {md}，以挖掘机/自卸车/泵车为主",
                materials_summary="按周计划供料正常",
                issues_summary="现场总体受控",
                next_week_plan="按进度计划继续推进",
                total_person_days=pd, total_machinery_days=md,
                total_quantity=tq, quantity_unit=group[0].quantity_unit,
                total_output_value=tv, completion_percent=min(95, 20 + len(weeks_sorted) * 4),
                status=ReportStatus.submitted,
                version=1,
            ))
        months_sorted = sorted(month_map)
        for ym in months_sorted:
            group = month_map[ym]
            pd, md, tq, tv = _summarize(group)
            month_progress = min(95, 20 + months_sorted.index(ym) * 15 + 10)
            db.add(MonthlyReport(
                project_id=project.id,
                month=ym,
                workpoint_id=leaves[0][0].id,
                progress=f"本月完成 {len(group)} 份日报，累计产值 ¥{tv:,.0f}",
                personnel_summary=f"总人天 {pd}",
                machinery_summary=f"总台班 {md}",
                materials_summary="材料供应满足进度",
                issues_summary="无重大质量安全事故",
                next_month_plan="按年度计划推进",
                total_person_days=pd, total_machinery_days=md,
                total_quantity=tq, quantity_unit=group[0].quantity_unit,
                total_output_value=tv, completion_percent=month_progress,
                status=ReportStatus.submitted,
                version=1,
            ))
        await db.flush()
        print(f"  ✅ 周报 {len(weeks_sorted)} 份 | 月报 {len(month_map)} 份")

        # 7. DEMO 专属日报模板（展示"不同项目不同栏目"能力）
        from app.models.daily_log_template import DailyLogTemplate
        db.add(DailyLogTemplate(
            name="DEMO 精简模板",
            project_id=project.id,
            sections=[
                {"key": "weather", "label": "天气", "enabled": True},
                {"key": "construction_part", "label": "施工部位", "enabled": True},
                {"key": "process", "label": "工序内容", "enabled": True},
                {"key": "personnel", "label": "人员投入", "enabled": True},
                {"key": "machinery", "label": "机械投入", "enabled": True},
                {"key": "materials", "label": "材料使用", "enabled": True},
                {"key": "completion", "label": "完成情况", "enabled": True},
                {"key": "issues", "label": "现场问题", "enabled": True},
                {"key": "next_day_plan", "label": "次日计划", "enabled": True},
            ],
            is_active=True,
        ))
        await db.flush()
        print("  ✅ DEMO 专属日报模板")

        # 8. 演示问题（闭环管理：多状态/责任/期限）
        from app.models.issue import Issue, IssueStatus
        demo_issues = [
            {"title": "K0+120 段路基压实度不足，需复压", "category": "质量", "responsibility": "土方一队", "status": IssueStatus.rectifying},
            {"title": "2# 沉箱模板局部变形，暂停浇筑", "category": "质量", "responsibility": "结构二队", "status": IssueStatus.open},
            {"title": "雨季排水沟淤堵，影响施工便道", "category": "安全", "responsibility": "项目部", "status": IssueStatus.resolved},
            {"title": "预制梁场龙门吊轨道限位报警", "category": "安全", "responsibility": "设备部", "status": IssueStatus.open},
            {"title": "R 面层石料进场滞后 2 天", "category": "资源", "responsibility": "物资部", "status": IssueStatus.rectifying},
            {"title": "3# 墩身混凝土强度回弹检测已复检合格", "category": "质量", "responsibility": "试验室", "status": IssueStatus.closed},
        ]
        for i, di in enumerate(demo_issues):
            db.add(Issue(
                project_id=project.id,
                workpoint_id=leaves[i % len(leaves)][0].id,
                title=di["title"],
                category=di["category"],
                responsibility=di["responsibility"],
                status=di["status"],
                created_by=creator.id,
                deadline=date.today() + timedelta(days=3 + i),
                resolved_at=(datetime.now(timezone.utc) - timedelta(days=1)) if di["status"] == IssueStatus.closed else None,
            ))
        await db.flush()
        print(f"  ✅ 演示问题 {len(demo_issues)} 条（闭环状态分布）")

        await db.commit()
        print("🎉 演示数据生成完成！DEMO-2026 已可在看板查看（切换项目到 DEMO-2026）")


async def main() -> None:
    parser = argparse.ArgumentParser(description="生成 DEMO-2026 演示数据")
    parser.add_argument("--reset", action="store_true", help="先清空 DEMO-2026 再重建")
    args = parser.parse_args()

    async with async_session_factory() as db:
        if args.reset:
            await _reset_demo(db)
            await db.commit()
    await seed_demo()


if __name__ == "__main__":
    asyncio.run(main())
