"""种子数据初始化脚本 — 4个项目×多工点×施工部位×影像×日报"""
import asyncio
import os
import sys
import uuid
from datetime import date, datetime, timedelta

# 添加项目路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sqlalchemy import select
from app.database import async_session_factory, engine
from app.models import Base, User, Workpoint, ConstructionPart, SiteImage, DailyLog, DailyLogImage, DailyLogStatus, RecognitionResult
from app.models.project import Project, ProjectStatus
from app.models.user import UserRole
from app.models.workpoint import WorkpointStatus
from app.models.image import CaptureMethod, RecognitionStatus
from app.models.recognition import RecognitionSource
from app.core.security import hash_password


# 种子数据定义
SEED_USERS = [
    {"username": "admin", "password": "admin123", "full_name": "系统管理员", "role": UserRole.admin},
    {"username": "technician", "password": "tech123", "full_name": "张技术", "role": UserRole.technician},
    {"username": "manager", "password": "mgr123", "full_name": "李经理", "role": UserRole.project_manager},
    {"username": "leader", "password": "leader123", "full_name": "王领导", "role": UserRole.manager},
    {"username": "docs", "password": "docs123", "full_name": "陈资料", "role": UserRole.documenter},
]

SEED_PROJECTS = [
    {"name": "尼日利亚河流州哈克特港伊贝托码头扩建项目", "code": "IBETO-2024", "country": "尼日利亚", "location": "河流州哈克特港", "manager": "王继军", "status": ProjectStatus.active, "description": "码头扩建工程，含泊位建设、疏浚吹填、护岸施工等"},
    {"name": "尼日利亚拉各斯第七轴线公路(莱基疏港路)项目LOT2", "code": "LEKKI-LOT2", "country": "尼日利亚", "location": "拉各斯州莱基", "manager": "李经理", "status": ProjectStatus.active, "description": "莱基疏港路LOT2标段，含路基、桥梁、路面工程"},
    {"name": "尼日利亚拉各斯第七轴线公路(莱基疏港路)项目LOT1", "code": "LEKKI-LOT1", "country": "尼日利亚", "location": "拉各斯州莱基", "manager": "王领导", "status": ProjectStatus.active, "description": "莱基疏港路LOT1标段，含路基、桥梁、路面工程"},
    {"name": "尼日利亚阿夸伊博姆州SPFL疏浚吹填项目", "code": "SPFL-2024", "country": "尼日利亚", "location": "阿夸伊博姆州", "manager": "李经理", "status": ProjectStatus.active, "description": "SPFL疏浚吹填工程，含航道疏浚、吹填造陆等"},
]

# 每个项目对应的工点
SEED_WORKPOINTS_BY_PROJECT = {
    "IBETO-2024": [
        {"name": "泊位施工区", "location": "伊贝托码头泊位段", "manager": "王继军", "status": WorkpointStatus.active, "description": "码头泊位主体结构施工"},
        {"name": "护岸施工区", "location": "伊贝托码头护岸段", "manager": "王继军", "status": WorkpointStatus.active, "description": "护岸挡墙及护面施工"},
        {"name": "疏浚施工区", "location": "伊贝托码头港池", "manager": "王继军", "status": WorkpointStatus.active, "description": "港池航道疏浚施工"},
    ],
    "LEKKI-LOT2": [
        {"name": "K15+000~K18+000路基工程", "location": "莱基疏港路K15+000~K18+000", "manager": "李经理", "status": WorkpointStatus.active, "description": "路基填筑及边坡防护"},
        {"name": "跨河大桥工程", "location": "K16+200", "manager": "李经理", "status": WorkpointStatus.active, "description": "3跨预应力混凝土连续梁桥"},
    ],
    "LEKKI-LOT1": [
        {"name": "K10+000~K15+000路基工程", "location": "莱基疏港路K10+000~K15+000", "manager": "王领导", "status": WorkpointStatus.active, "description": "路基填筑及排水工程"},
        {"name": "箱涵工程", "location": "K12+500", "manager": "王领导", "status": WorkpointStatus.active, "description": "钢筋混凝土箱涵施工"},
    ],
    "SPFL-2024": [
        {"name": "航道疏浚区", "location": "SPFL航道段", "manager": "李经理", "status": WorkpointStatus.active, "description": "航道疏浚施工"},
        {"name": "吹填区A区", "location": "SPFL吹填区A", "manager": "李经理", "status": WorkpointStatus.active, "description": "吹填造陆施工"},
    ],
}

# 每个工点的施工部位
SEED_PARTS_BY_WORKPOINT = {
    "泊位施工区": [("沉箱预制", 0), ("沉箱安装", 0), ("胸墙施工", 0), ("码头面层", 0)],
    "护岸施工区": [("护岸基槽开挖", 0), ("护岸抛石", 0), ("护面块体安装", 0)],
    "疏浚施工区": [("港池疏浚", 0), ("航道疏浚", 0)],
    "K15+000~K18+000路基工程": [("K15+200填方段", 0), ("K15+500挖方段", 0), ("K16+000边坡防护", 0), ("排水沟施工", 0)],
    "跨河大桥工程": [("0#桥台", 0), ("1#墩柱", 0), ("2#墩柱", 0), ("预制梁场", 0), ("桥面铺装", 0)],
    "K10+000~K15+000路基工程": [("K10+500填方段", 0), ("K11+200挖方段", 0), ("K12+000边坡防护", 0)],
    "箱涵工程": [("基础开挖", 0), ("底板浇筑", 0), ("侧墙施工", 0), ("顶板浇筑", 0)],
    "航道疏浚区": [("主航道疏浚", 0), ("支航道疏浚", 0)],
    "吹填区A区": [("围堰施工", 0), ("吹填作业", 0), ("地基处理", 0)],
}


async def seed():
    """执行种子数据初始化"""
    print("🌱 开始种子数据初始化...")

    async with async_session_factory() as db:
        # 检查是否已有数据
        result = await db.execute(select(User).limit(1))
        if result.scalar_one_or_none():
            print("⚠️  数据库已有数据，跳过种子初始化")
            return

        # 1. 先创建项目（供用户归属引用，避免引用未定义变量）
        print("📋 创建项目...")
        projects = {}
        for p_data in SEED_PROJECTS:
            project = Project(**p_data)
            db.add(project)
            projects[p_data["code"]] = project
        await db.flush()
        print(f"  ✅ 创建 {len(projects)} 个项目")

        # 2. 创建用户（admin 不绑项目=全局可见；其余角色默认归属 IBETO-2024）
        print("📋 创建用户...")
        ibeto_id = projects["IBETO-2024"].id
        # 角色 → 归属项目（admin 为 None 表示全局可见）
        role_project_map = {
            UserRole.admin: None,
            UserRole.technician: ibeto_id,
            UserRole.project_manager: ibeto_id,
            UserRole.manager: ibeto_id,
            UserRole.documenter: ibeto_id,
        }
        users = {}
        for u in SEED_USERS:
            user = User(
                username=u["username"],
                password_hash=hash_password(u["password"]),
                full_name=u["full_name"],
                role=u["role"],
                is_active=True,
                project_id=role_project_map.get(u["role"], ibeto_id),
            )
            db.add(user)
            users[u["username"]] = user
        await db.flush()
        print(f"  ✅ 创建 {len(users)} 个用户")

        tech_user = users["technician"]
        mgr_user = users["manager"]

        # 3. 创建工点（关联到项目）
        print("📋 创建工点...")
        workpoints = []
        for code, wp_list in SEED_WORKPOINTS_BY_PROJECT.items():
            project = projects[code]
            for wp_data in wp_list:
                wp = Workpoint(
                    project_id=project.id,
                    **wp_data,
                )
                db.add(wp)
                workpoints.append((project, wp))
        await db.flush()
        print(f"  ✅ 创建 {len(workpoints)} 个工点")

        # 4. 创建施工部位
        print("📋 创建施工部位...")
        total_parts = 0
        for project, wp in workpoints:
            parts_list = SEED_PARTS_BY_WORKPOINT.get(wp.name, [])
            for part_name, level in parts_list:
                part = ConstructionPart(
                    workpoint_id=wp.id,
                    name=part_name,
                    level=level,
                )
                db.add(part)
                total_parts += 1
        await db.flush()
        print(f"  ✅ 创建 {total_parts} 个施工部位")

        # 5. 创建影像记录（模拟，不实际存储文件）
        print("📋 创建影像记录...")
        total_images = 0
        today = date.today()
        for project, wp in workpoints:
            parts_result = await db.execute(
                select(ConstructionPart).where(ConstructionPart.workpoint_id == wp.id)
            )
            parts = parts_result.scalars().all()
            for part in parts[:3]:  # 每个工点前3个部位各3张影像
                for i in range(3):
                    img = SiteImage(
                        project_id=project.id,
                        workpoint_id=wp.id,
                        part_id=part.id,
                        file_path=f"uploads/{wp.name[:10]}/{today.isoformat()}/img_{total_images+1}.jpg",
                        thumbnail_path=f"uploads/{wp.name[:10]}/{today.isoformat()}/thumb_img_{total_images+1}.jpg",
                        original_filename=f"DJI_{total_images+1:04d}.JPG",
                        file_size=f"{2.5 + i * 0.3:.1f}MB",
                        file_type="jpg",
                        capture_time=datetime.now() - timedelta(hours=i),
                        capture_method=CaptureMethod.drone if "疏浚" in wp.name or "吹填" in wp.name else CaptureMethod.phone,
                        recognition_status=RecognitionStatus.pending if total_images % 3 != 0 else RecognitionStatus.recognized,
                        uploaded_by=tech_user.id,
                        exif_data={"width": 4000, "height": 3000, "format": "JPEG"},
                    )
                    db.add(img)
                    total_images += 1
        await db.flush()
        print(f"  ✅ 创建 {total_images} 张影像记录")

        # 6. 为部分影像创建识别结果
        print("📋 创建识别结果...")
        img_result = await db.execute(
            select(SiteImage).where(SiteImage.recognition_status == RecognitionStatus.recognized).limit(5)
        )
        recognized_images = img_result.scalars().all()
        for img in recognized_images:
            rec = RecognitionResult(
                image_id=img.id,
                construction_part="施工部位",
                process="常规施工",
                personnel="施工组8人",
                machinery="挖掘机×1",
                materials="碎石土 200m³",
                completion_status="施工中",
                issues="无",
                confidence=0.92,
                source=RecognitionSource.rule_engine,
                ai_provider="rule_engine",
                original_elements={"engine": "rule_based_v1"},
            )
            db.add(rec)
        await db.flush()
        print(f"  ✅ 创建 {len(recognized_images)} 条识别结果")

        # 7. 创建示例日报（每个项目1-2份）
        print("📋 创建示例日报...")
        sample_logs = [
            # IBETO项目
            {
                "project_idx": 0,
                "wp_idx": 0,
                "date": today - timedelta(days=1),
                "weather": "晴 32°C",
                "construction_part": "沉箱预制",
                "process": "沉箱预制施工，第3批次沉箱浇筑",
                "personnel": "预制组10人，测量组2人",
                "machinery": "混凝土泵车×1，龙门吊×1",
                "materials": "混凝土 C40 80m³，钢筋 HRB400 12t",
                "completion": "第3批次沉箱浇筑完成，养护中",
                "issues": "无",
                "next_day_plan": "拆除模板，安排第4批次沉箱钢筋绑扎",
                "status": DailyLogStatus.submitted,
            },
            {
                "project_idx": 0,
                "wp_idx": 1,
                "date": today,
                "weather": "多云 30°C",
                "construction_part": "护岸抛石",
                "process": "护岸基槽抛石施工",
                "personnel": "抛石组8人，测量组2人",
                "machinery": "挖掘机×2，自卸车×4",
                "materials": "块石 500m³",
                "completion": "完成K0+100~K0+200段抛石",
                "issues": "局部水深较大，已调整抛石方案",
                "next_day_plan": "继续K0+200~K0+300段抛石施工",
                "status": DailyLogStatus.pending_review,
            },
            # LEKKI-LOT2
            {
                "project_idx": 1,
                "wp_idx": 0,
                "date": today - timedelta(days=1),
                "weather": "晴 31°C",
                "construction_part": "K15+200填方段",
                "process": "路基填筑碾压，第3层填筑施工",
                "personnel": "填筑组8人，测量组2人，安全员1人",
                "machinery": "压路机×2，挖掘机×1，推土机×1",
                "materials": "碎石土 800m³",
                "completion": "填筑至第3层，压实度检测合格",
                "issues": "无",
                "next_day_plan": "继续第4层填筑，安排压实度检测",
                "status": DailyLogStatus.submitted,
            },
            {
                "project_idx": 1,
                "wp_idx": 1,
                "date": today,
                "weather": "多云 29°C",
                "construction_part": "1#墩柱",
                "process": "墩柱混凝土浇筑",
                "personnel": "钢筋组6人，混凝土组4人",
                "machinery": "混凝土泵车×1，吊车×1",
                "materials": "混凝土 C30 60m³，钢筋 HRB400 8t",
                "completion": "1#墩柱浇筑完成，养护中",
                "issues": "无",
                "next_day_plan": "拆除模板，安排2#墩柱钢筋绑扎",
                "status": DailyLogStatus.draft,
            },
            # LEKKI-LOT1
            {
                "project_idx": 2,
                "wp_idx": 0,
                "date": today - timedelta(days=1),
                "weather": "晴 31°C",
                "construction_part": "K10+500填方段",
                "process": "路基填筑施工",
                "personnel": "填筑组8人",
                "machinery": "压路机×1，挖掘机×1",
                "materials": "碎石土 500m³",
                "completion": "完成第2层填筑",
                "issues": "无",
                "next_day_plan": "继续第3层填筑",
                "status": DailyLogStatus.submitted,
            },
            {
                "project_idx": 2,
                "wp_idx": 1,
                "date": today,
                "weather": "多云 30°C",
                "construction_part": "底板浇筑",
                "process": "箱涵底板混凝土浇筑",
                "personnel": "钢筋组4人，混凝土组4人",
                "machinery": "混凝土泵车×1",
                "materials": "混凝土 C30 40m³",
                "completion": "底板浇筑完成",
                "issues": "无",
                "next_day_plan": "安排侧墙钢筋绑扎",
                "status": DailyLogStatus.pending_review,
            },
            # SPFL
            {
                "project_idx": 3,
                "wp_idx": 0,
                "date": today - timedelta(days=1),
                "weather": "雨 28°C",
                "construction_part": "主航道疏浚",
                "process": "航道疏浚施工",
                "personnel": "疏浚组6人，测量组2人",
                "machinery": "绞吸式挖泥船×1，拖轮×2",
                "materials": "无",
                "completion": "完成K0+000~K0+500段疏浚",
                "issues": "天气影响，疏浚效率降低",
                "next_day_plan": "继续K0+500~K1+000段疏浚",
                "status": DailyLogStatus.submitted,
            },
            {
                "project_idx": 3,
                "wp_idx": 1,
                "date": today,
                "weather": "多云 29°C",
                "construction_part": "吹填作业",
                "process": "吹填区A区吹填施工",
                "personnel": "吹填组5人",
                "machinery": "绞吸式挖泥船×1",
                "materials": "无",
                "completion": "吹填至设计标高的80%",
                "issues": "无",
                "next_day_plan": "继续吹填至设计标高",
                "status": DailyLogStatus.draft,
            },
        ]

        for log_data in sample_logs:
            project_idx = log_data.pop("project_idx")
            wp_idx = log_data.pop("wp_idx")
            # 找到对应项目的工点
            project_code = list(SEED_WORKPOINTS_BY_PROJECT.keys())[project_idx]
            project = projects[project_code]
            # 找到该项目第wp_idx个工点
            wp_list = [wp for p, wp in workpoints if p == project]
            wp = wp_list[wp_idx] if wp_idx < len(wp_list) else workpoints[0][1]

            log = DailyLog(
                project_id=project.id,
                workpoint_id=wp.id,
                created_by=tech_user.id,
                version=1,
                **log_data,
            )
            db.add(log)
        await db.flush()
        print(f"  ✅ 创建 {len(sample_logs)} 条示例日报")

        await db.commit()

    print("✅ 种子数据初始化完成！")
    print()
    print("🔑 默认账号：")
    print("   管理员: admin / admin123")
    print("   技术员: technician / tech123")
    print("   项目经理: manager / mgr123")
    print("   管理层: leader / leader123")
    print("   资料员: docs / docs123")
    print()
    print("📦 项目列表：")
    print("   1. 伊贝托码头扩建 (IBETO-2024)")
    print("   2. 莱基疏港路LOT2 (LEKKI-LOT2)")
    print("   3. 莱基疏港路LOT1 (LEKKI-LOT1)")
    print("   4. SPFL疏浚吹填 (SPFL-2024)")


if __name__ == "__main__":
    asyncio.run(seed())
