"""种子数据初始化脚本 — 4个项目×多分部分项（多级树）×影像×日报

说明：方案 A 后节点即分部分项，树（单位工程→分部→分项→检验批）直接写入
workpoints 表，不再写入已废弃的 construction_parts 表。
"""
import asyncio
import os
import sys
import secrets
import uuid
from datetime import date, datetime, timedelta

# 添加项目路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sqlalchemy import select
from app.database import async_session_factory, engine
from app.models import Base, User, Workpoint, SiteImage, DailyLog, DailyLogImage, DailyLogStatus, RecognitionResult, DailyLogTemplate
from app.models.project import Project, ProjectStatus
from app.models.user import UserRole
from app.models.workpoint import WorkpointStatus, NodeType
from app.models.image import CaptureMethod, RecognitionStatus
from app.models.recognition import RecognitionSource
from app.core.security import hash_password
from app.config import should_seed_demo_data


# 全局默认日报模板栏目（部署态引导与演示态共用同一份定义，避免两处漂移）
DEFAULT_SECTIONS = [
    {"key": "weather", "label": "天气", "enabled": True},
    {"key": "construction_part", "label": "施工部位", "enabled": True},
    {"key": "process", "label": "工序内容", "enabled": True},
    {"key": "personnel", "label": "人员投入", "enabled": True},
    {"key": "machinery", "label": "机械投入", "enabled": True},
    {"key": "materials", "label": "材料使用", "enabled": True},
    {"key": "completion", "label": "完成情况", "enabled": True},
    {"key": "issues", "label": "现场问题", "enabled": True},
    {"key": "next_day_plan", "label": "次日计划", "enabled": True},
]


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

# 每个项目对应的分部分项（单位工程，根节点）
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

# 每个单位工程（根节点）下的多级分部分项树（演示 ≥3 级：单位→分部→分项→检验批）
# 说明：node_type ∈ unit/division/subdivision/inspection_batch
SEED_TREE_BY_WORKPOINT = {
    "泊位施工区": [
        {"name": "基础工程", "node_type": "division", "children": [
            {"name": "基础钢筋工程", "node_type": "subdivision", "progress": 45, "quantity_value": 120, "quantity_unit": "t", "output_value": 850000, "children": [
                {"name": "基础钢筋绑扎检验批", "node_type": "inspection_batch", "progress": 60},
            ]},
            {"name": "基础混凝土工程", "node_type": "subdivision", "progress": 30, "quantity_value": 860, "quantity_unit": "m³", "output_value": 1200000, "children": []},
        ]},
        {"name": "上部结构", "node_type": "division", "children": [
            {"name": "胸墙施工", "node_type": "subdivision", "progress": 55, "quantity_value": 320, "quantity_unit": "m³", "output_value": 540000, "children": []},
        ]},
    ],
    "护岸施工区": [
        {"name": "护岸基础", "node_type": "division", "children": [
            {"name": "基槽开挖工程", "node_type": "subdivision", "progress": 70, "quantity_value": 1500, "quantity_unit": "m³", "output_value": 900000, "children": [
                {"name": "基槽开挖检验批", "node_type": "inspection_batch", "progress": 80},
            ]},
            {"name": "抛石工程", "node_type": "subdivision", "progress": 40, "quantity_value": 2200, "quantity_unit": "m³", "output_value": 1500000, "children": []},
        ]},
    ],
    "疏浚施工区": [
        {"name": "疏浚工程", "node_type": "division", "children": [
            {"name": "港池疏浚", "node_type": "subdivision", "progress": 65, "quantity_value": 120000, "quantity_unit": "m³", "output_value": 3600000, "children": []},
            {"name": "航道疏浚", "node_type": "subdivision", "progress": 50, "quantity_value": 90000, "quantity_unit": "m³", "output_value": 2700000, "children": [
                {"name": "航道疏浚检验批", "node_type": "inspection_batch", "progress": 50},
            ]},
        ]},
    ],
    "K15+000~K18+000路基工程": [
        {"name": "路基土石方", "node_type": "division", "children": [
            {"name": "填方工程", "node_type": "subdivision", "progress": 58, "quantity_value": 45000, "quantity_unit": "m³", "output_value": 1800000, "children": [
                {"name": "K15+200填方检验批", "node_type": "inspection_batch", "progress": 70},
            ]},
            {"name": "挖方工程", "node_type": "subdivision", "progress": 42, "quantity_value": 30000, "quantity_unit": "m³", "output_value": 1200000, "children": []},
            {"name": "边坡防护", "node_type": "subdivision", "progress": 35, "quantity_value": 1200, "quantity_unit": "㎡", "output_value": 360000, "children": []},
        ]},
    ],
    "跨河大桥工程": [
        {"name": "下部结构", "node_type": "division", "children": [
            {"name": "桥台工程", "node_type": "subdivision", "progress": 60, "quantity_value": 1, "quantity_unit": "个", "output_value": 800000, "children": [
                {"name": "0#桥台检验批", "node_type": "inspection_batch", "progress": 60},
            ]},
            {"name": "墩柱工程", "node_type": "subdivision", "progress": 48, "quantity_value": 2, "quantity_unit": "个", "output_value": 1500000, "children": []},
        ]},
        {"name": "上部结构", "node_type": "division", "children": [
            {"name": "预制梁工程", "node_type": "subdivision", "progress": 30, "quantity_value": 5, "quantity_unit": "个", "output_value": 2000000, "children": []},
            {"name": "桥面铺装", "node_type": "subdivision", "progress": 15, "quantity_value": 800, "quantity_unit": "㎡", "output_value": 640000, "children": []},
        ]},
    ],
    "K10+000~K15+000路基工程": [
        {"name": "路基土石方", "node_type": "division", "children": [
            {"name": "填方工程", "node_type": "subdivision", "progress": 52, "quantity_value": 38000, "quantity_unit": "m³", "output_value": 1520000, "children": [
                {"name": "K10+500填方检验批", "node_type": "inspection_batch", "progress": 52},
            ]},
            {"name": "挖方工程", "node_type": "subdivision", "progress": 38, "quantity_value": 25000, "quantity_unit": "m³", "output_value": 1000000, "children": []},
        ]},
    ],
    "箱涵工程": [
        {"name": "箱涵主体", "node_type": "division", "children": [
            {"name": "基础工程", "node_type": "subdivision", "progress": 66, "quantity_value": 280, "quantity_unit": "m³", "output_value": 420000, "children": []},
            {"name": "侧墙工程", "node_type": "subdivision", "progress": 44, "quantity_value": 190, "quantity_unit": "m³", "output_value": 380000, "children": [
                {"name": "侧墙浇筑检验批", "node_type": "inspection_batch", "progress": 44},
            ]},
            {"name": "顶板工程", "node_type": "subdivision", "progress": 20, "quantity_value": 160, "quantity_unit": "m³", "output_value": 320000, "children": []},
        ]},
    ],
    "航道疏浚区": [
        {"name": "疏浚工程", "node_type": "division", "children": [
            {"name": "主航道疏浚", "node_type": "subdivision", "progress": 72, "quantity_value": 200000, "quantity_unit": "m³", "output_value": 6000000, "children": [
                {"name": "主航道疏浚检验批", "node_type": "inspection_batch", "progress": 72},
            ]},
            {"name": "支航道疏浚", "node_type": "subdivision", "progress": 55, "quantity_value": 80000, "quantity_unit": "m³", "output_value": 2400000, "children": []},
        ]},
    ],
    "吹填区A区": [
        {"name": "吹填工程", "node_type": "division", "children": [
            {"name": "围堰工程", "node_type": "subdivision", "progress": 85, "quantity_value": 3000, "quantity_unit": "m", "output_value": 900000, "children": []},
            {"name": "吹填作业", "node_type": "subdivision", "progress": 60, "quantity_value": 500000, "quantity_unit": "m³", "output_value": 7500000, "children": [
                {"name": "吹填A区检验批", "node_type": "inspection_batch", "progress": 60},
            ]},
            {"name": "地基处理", "node_type": "subdivision", "progress": 40, "quantity_value": 40000, "quantity_unit": "㎡", "output_value": 1200000, "children": []},
        ]},
    ],
}


async def _create_tree(db, project, specs, parent, level):
    """递归创建分部分项树节点（parent 为 Workpoint 或 None）"""
    created = []
    for spec in specs:
        node = Workpoint(
            project_id=project.id,
            name=spec["name"],
            node_type=NodeType[spec["node_type"]],
            hierarchy_level=level,
            parent_id=parent.id if parent else None,
            status=WorkpointStatus.active,
            progress_percent=spec.get("progress"),
            quantity_value=spec.get("quantity_value"),
            quantity_unit=spec.get("quantity_unit"),
            output_value=spec.get("output_value"),
            description=spec.get("description"),
        )
        db.add(node)
        await db.flush()
        created.append(node)
        children = spec.get("children") or []
        if children:
            created.extend(await _create_tree(db, project, children, node, level + 1))
    return created


async def _bootstrap_deploy(db) -> None:
    """部署态引导（空库首启，**不灌任何演示业务数据**）。

    只创建两样东西：
    1. 用 INITIAL_ADMIN_PASSWORD 初始化的 admin 账号（唯一可登录账号）；
    2. 全局默认日报模板（project_id=None，非项目绑定，属系统级配置）。

    刻意不做的事：演示项目 / 分项树 / 影像 / 识别结果 / 示例日报 / 演示账号。
    空库部署缺 INITIAL_ADMIN_PASSWORD 时直接抛错——半死状态（服务在跑但无人能登录）
    比启动失败更难排障，宁可 fail fast。
    """
    init_admin_pw = (os.getenv("INITIAL_ADMIN_PASSWORD") or "").strip()
    if not init_admin_pw:
        raise RuntimeError(
            "❌ 部署态空库首次启动缺少 INITIAL_ADMIN_PASSWORD，无法创建管理员账号。\n"
            "   请在 .env.prod 设置 INITIAL_ADMIN_PASSWORD=<强口令> 后重新启动。\n"
            "   （演示项目/影像不会自动灌入；需要演示数据请设 SEED_DEMO_DATA=true"
            " 或使用 tools/seed_leki_demo.py / 备份恢复）"
        )

    db.add(
        User(
            username="admin",
            password_hash=hash_password(init_admin_pw),
            full_name="系统管理员",
            role=UserRole.admin,
            is_active=True,
            project_id=None,
        )
    )
    has_tpl = (await db.execute(select(DailyLogTemplate).limit(1))).scalar_one_or_none()
    if has_tpl is None:
        db.add(
            DailyLogTemplate(
                name="全局默认模板",
                project_id=None,
                sections=DEFAULT_SECTIONS,
                is_active=True,
            )
        )
    await db.commit()

    print("✅ 部署态引导完成（未灌入任何演示业务数据）")
    print("   • 已创建管理员账号：admin（口令取自 INITIAL_ADMIN_PASSWORD，不打印）")
    print("   • 已创建全局默认日报模板")
    print("   • 项目/分项/影像为空属预期——请按业务实际创建，或用备份恢复生产数据")
    print()


async def seed():
    """执行种子数据初始化"""
    print("🌱 开始种子数据初始化...")

    # F-02 安全硬化：默认不创建任何演示账号（避免 admin/admin123 等弱口令被烤入部署）。
    # - 设置 INITIAL_ADMIN_PASSWORD：仅用该口令初始化 admin 账号（不打印口令）。
    # - 设置 SEED_DEMO_ACCOUNTS=true：创建全部演示账号，口令随机生成，仅首次打印一次。
    # - 设置 SEED_TEST_ACCOUNTS=true：创建固定凭据的演示账号（admin/admin123 等），仅限自动化测试使用。
    # - 三者均未设置：仅创建内部数据归属账号（随机口令），不暴露可登录的弱口令演示账号。
    demo_mode = False
    demo_accounts = {}

    async with async_session_factory() as db:
        # 检查是否已有数据
        result = await db.execute(select(User).limit(1))
        if result.scalar_one_or_none():
            print("⚠️  数据库已有数据，跳过种子初始化")
            return

        # ===== 阶段 6 清洁部署铁律：部署态空库只做引导 =====
        # 演示数据（4 个项目 / 分项树 / 影像 / 示例日报）只允许在开发态（SQLite）或
        # 显式 SEED_DEMO_DATA=true 时写入，避免污染客户生产库。
        if not should_seed_demo_data():
            await _bootstrap_deploy(db)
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

        # 2. 创建用户（F-02 安全硬化：默认不建演示账号，避免弱口令）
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
        seed_demo = os.getenv("SEED_DEMO_ACCOUNTS") == "true"
        seed_test = os.getenv("SEED_TEST_ACCOUNTS") == "true"
        init_admin_pw = (os.getenv("INITIAL_ADMIN_PASSWORD") or "").strip()

        users = {}
        if init_admin_pw:
            # 初始化管理员流程：仅用环境变量口令建 admin（不打印口令）
            admin = User(
                username="admin",
                password_hash=hash_password(init_admin_pw),
                full_name="系统管理员",
                role=UserRole.admin,
                is_active=True,
                project_id=None,
            )
            db.add(admin)
            users["admin"] = admin
            print("  ✅ 已用环境变量 INITIAL_ADMIN_PASSWORD 初始化管理员账号 admin")
        elif seed_demo or seed_test:
            # 演示/测试账号：SEED_DEMO_ACCOUNTS 随机口令；SEED_TEST_ACCOUNTS 固定凭据（仅自动化测试）
            demo_mode = True
            for u in SEED_USERS:
                pw = u["password"] if seed_test else secrets.token_urlsafe(12)
                demo_accounts[u["username"]] = pw
                user = User(
                    username=u["username"],
                    password_hash=hash_password(pw),
                    full_name=u["full_name"],
                    role=u["role"],
                    is_active=True,
                    project_id=role_project_map.get(u["role"], ibeto_id),
                )
                db.add(user)
                users[u["username"]] = user
            await db.flush()
            print(f"  ✅ 创建 {len(users)} 个演示账号（{'固定测试凭据' if seed_test else '随机口令，见文末'}）")
        else:
            # 默认：不创建任何可登录账号；仅建内部数据归属账号（随机口令）供外键使用
            owner_pw = secrets.token_urlsafe(12)
            owner = User(
                username="seed_owner",
                password_hash=hash_password(owner_pw),
                full_name="种子数据归属账号",
                role=UserRole.technician,
                is_active=True,
                project_id=ibeto_id,
            )
            db.add(owner)
            users["seed_owner"] = owner
            await db.flush()
            print("  ⚠️ 未设置 INITIAL_ADMIN_PASSWORD / SEED_DEMO_ACCOUNTS，未创建可登录账号。")
            print("     需要管理员请设置 INITIAL_ADMIN_PASSWORD；需要演示账号请设置 SEED_DEMO_ACCOUNTS=true。")

        # tech_user / mgr_user 用于种子数据外键归属
        if demo_mode:
            tech_user = users["technician"]
            mgr_user = users["manager"]
        else:
            owner = users.get("seed_owner") or users.get("admin")
            tech_user = mgr_user = owner

        # 2.5 用户-项目多对多关联（权限引擎依据；admin 全局旁路不入表）
        from app.models.user_project_link import UserProjectLink
        for u in users.values():
            if u.role != UserRole.admin and u.project_id:
                db.add(UserProjectLink(user_id=u.id, project_id=u.project_id))
        await db.flush()

        # 3. 创建分部分项（单位工程 = 树根节点）+ 其下多级树
        print("📋 创建分部分项树...")
        workpoints = []  # (project, unit_workpoint)
        for code, wp_list in SEED_WORKPOINTS_BY_PROJECT.items():
            project = projects[code]
            for wp_data in wp_list:
                unit = Workpoint(
                    project_id=project.id,
                    name=wp_data["name"],
                    location=wp_data.get("location"),
                    manager=wp_data.get("manager"),
                    status=wp_data.get("status", WorkpointStatus.active),
                    description=wp_data.get("description"),
                    node_type=NodeType.unit,
                    hierarchy_level=0,
                )
                db.add(unit)
                await db.flush()
                workpoints.append((project, unit))
                # 递归创建其下的分部分项树（division→subdivision→inspection_batch）
                tree_specs = SEED_TREE_BY_WORKPOINT.get(unit.name, [])
                await _create_tree(db, project, tree_specs, unit, 1)
        await db.flush()
        total_nodes = len(workpoints)
        for _p, wp in workpoints:
            total_nodes += len(SEED_TREE_BY_WORKPOINT.get(wp.name, []))
        print(f"  ✅ 创建 {len(workpoints)} 个单位工程根节点 + 下级分部分项节点")

        # 4. 创建影像记录（模拟，不实际存储文件；关联到单位工程根节点）
        print("📋 创建影像记录...")
        total_images = 0
        today = date.today()
        for project, wp in workpoints:
            for i in range(3):
                img = SiteImage(
                    project_id=project.id,
                    workpoint_id=wp.id,
                    part_id=None,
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

        # 5. 为部分影像创建识别结果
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

        # 6. 创建示例日报（每个项目1-2份，挂到单位工程根节点）
        print("📋 创建示例日报...")
        sample_logs = [
            # IBETO项目
            {
                "project_idx": 0,
                "wp_idx": 0,
                "date": today - timedelta(days=1),
                "weather": "晴 32°C",
                "construction_part": "基础钢筋工程",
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
                "construction_part": "抛石工程",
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
                "construction_part": "填方工程",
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
                "construction_part": "墩柱工程",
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
                "construction_part": "填方工程",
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
                "construction_part": "基础工程",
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
            project_code = list(SEED_WORKPOINTS_BY_PROJECT.keys())[project_idx]
            project = projects[project_code]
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

        # 7. 日报模板（全局默认 + 每个项目一份默认模板）
        print("📋 创建日报模板...")
        default_sections = DEFAULT_SECTIONS
        has_tpl = (await db.execute(select(DailyLogTemplate).limit(1))).scalar_one_or_none()
        if not has_tpl:
            db.add(DailyLogTemplate(name="全局默认模板", project_id=None, sections=default_sections, is_active=True))
            for code, proj in projects.items():
                db.add(DailyLogTemplate(name=f"{proj.name} 默认模板", project_id=proj.id, sections=default_sections, is_active=True))
            await db.flush()
            print(f"  ✅ 创建 {len(projects) + 1} 份日报模板（全局 + 各项目）")

        await db.commit()
    print("✅ 种子数据初始化完成！")
    print()
    if demo_mode:
        print("🔑 演示账号（随机口令，仅此一次打印）：")
        for username, pw in demo_accounts.items():
            print(f"   {username} / {pw}")
        print()
    else:
        print("🔑 未生成可登录演示账号（安全默认）。如需登录，请使用 INITIAL_ADMIN_PASSWORD 初始化的 admin。")
        print()
    print("📦 项目列表：")
    print("   1. 伊贝托码头扩建 (IBETO-2024)")
    print("   2. 莱基疏港路LOT2 (LEKKI-LOT2)")
    print("   3. 莱基疏港路LOT1 (LEKKI-LOT1)")
    print("   4. SPFL疏浚吹填 (SPFL-2024)")


if __name__ == "__main__":
    asyncio.run(seed())
