"""为真实项目灌入 4 周「真实感」演示数据（默认莱基疏港路项目 LEKKI-LOT1-LOT2）。

为什么必须做：演示库里 192 份完整日报全在已停用的 DEMO 项目，三个真实项目工地
几乎没有日报 —— 用真实项目演示报表/产值/看板，看到的全是 0。

产出：
- 8 个真实 BOQ 分项（覆盖 m³/m²/m/根/片 多种单位）的合同量、单价、合同产值
- 每个分项 4 周周计划（计划量/计划产值/责任人）
- 4 周日报（每周 6 天，且刻意留缺报日，用于演示缺报预警），含结构化字段（人数/机械/数量/完成度/产值）
- 每个分项每天 1~2 张真实影像文件（从库里已有真实文件复制），并建立 site_images 记录
- 日报内 1 条现场问题 + 影像，用于演示问题台账（含逾期）

幂等：把创建的所有 id 记在 tools/.seeded_leki.json；重复执行默认跳过，
--reset 先删除上一次灌入的数据再重建。

用法：
    python tools/seed_leki_demo.py            # 首次灌入（已存在则跳过）
    python tools/seed_leki_demo.py --reset    # 删掉上次灌入的数据后重建
"""
import argparse
import json
import os
import shutil
import sqlite3
import sys
import uuid
from datetime import date, datetime, timedelta

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BACKEND_DIR, "zhimou.db")
MANIFEST_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".seeded_leki.json")
UPLOAD_DIR = os.path.join(BACKEND_DIR, "uploads")
DEMO_IMAGE_DIR = os.path.join(UPLOAD_DIR, "leki_demo")

PROJECT_CODE = "LEKKI-LOT1-LOT2"
# ⚠️ 周次不写死：写死会让演示数据随时间腐坏 —— 过几周再跑，"今天/本周"的指标全空，
# 而演示恰恰最需要这些指标有内容。改为以**运行当天**为基准推导最近 4 周（含本周）。
WEEK_COUNT = 4

# 今天只让前 N 个分项已有日报，模拟"技术员正在填今天的日报"这个最真实的状态：
#   全部填满 → 工作台「待填」为 0，看不到"今天要做什么"；
#   一条不填 → 看不到"已经填完一部分"的进度感。
TODAY_FILLED_WORKPOINTS = 3

# 今天的草稿里，前 N 个分项表现成「AI 识别生成的草稿」。
# 这是本产品最核心的价值点：如果演示日报全是人工填的，演示时完全看不到 AI 的作用。
# 快照刻意与现稿留 3 处差异（人员写法/完成情况/问题描述），
# 现场实际就是这样 —— AI 认个大概，技术员来做修正。
AI_DRAFT_WORKPOINTS = 2


def recent_weeks(count: int = WEEK_COUNT) -> list:
    """最近 count 周的周一（含本周），时间升序。"""
    today = date.today()
    this_monday = today - timedelta(days=today.weekday())
    return [(this_monday - timedelta(weeks=count - 1 - i)).isoformat() for i in range(count)]

# 8 个 BOQ 分项：名称关键词 → 单位 / 单价 / 合同量 / 中文工序 / 责任班组 / 每日产能
WORKPOINT_SPECS = [
    {
        "match": "Clear the  400 mm depth of topsoil",
        "unit": "m²", "unit_price": 12.5, "contract_qty": 42000,
        "process": "清除路基范围内 400mm 厚表土",
        "crew": "土方一队", "daily_qty": (1200, 2200), "photo": "topsoil",
    },
    {
        "match": "Backfill and compact with suitable materials in la",
        "unit": "m³", "unit_price": 38.0, "contract_qty": 26000,
        "process": "路基填筑（分层填筑碾压）",
        "crew": "土方一队", "daily_qty": (300, 620), "photo": "fill",
    },
    {
        "match": "Backfill the culvert abutment with crushed stones",
        "unit": "m³", "unit_price": 62.0, "contract_qty": 3600,
        "process": "涵台碎石回填",
        "crew": "结构一队", "daily_qty": (60, 130), "photo": "culvert",
    },
    {
        "match": "Subbase",
        "unit": "m²", "unit_price": 45.0, "contract_qty": 38000,
        "process": "级配碎石底基层摊铺压实",
        "crew": "路面一队", "daily_qty": (500, 1100), "photo": "subbase",
    },
    {
        "match": "Apply two coats of bituminous paint to concrete su",
        "unit": "m²", "unit_price": 26.0, "contract_qty": 12000,
        "process": "混凝土面涂刷两道沥青漆",
        "crew": "结构二队", "daily_qty": (200, 460), "photo": "paint",
    },
    {
        "match": "Demolish existing reinforced concrete structures w",
        "unit": "m³", "unit_price": 210.0, "contract_qty": 900,
        "process": "拆除既有钢筋混凝土结构",
        "crew": "土方二队", "daily_qty": (18, 42), "photo": "demolish",
    },
    {
        "match": "Construction of a precast yard and casting platfor",
        "unit": "m²", "unit_price": 180.0, "contract_qty": 5400,
        "process": "预制场及浇筑平台施工",
        "crew": "结构二队", "daily_qty": (80, 210), "photo": "precast",
    },
    {
        "match": "Bridge at CH8+760",
        "unit": "片", "unit_price": 18500.0, "contract_qty": 36,
        "process": "预制箱梁钢筋绑扎与浇筑",
        "crew": "桥梁队", "daily_qty": (1, 3), "photo": "beam",
    },
]

ISSUE_TEMPLATES = [
    ("K0+120 段路基压实度抽检不合格，需复压", "质量", "high", 5),
    ("涵洞基坑积水未及时抽排，影响回填", "进度", "medium", 3),
    ("底基层局部离析，需重新拌合处理", "质量", "medium", 4),
    ("拆除作业未设围挡，存在安全风险", "安全", "high", 2),
    ("预制梁场张拉设备检定证书过期", "安全", "medium", 6),
    ("沥青材料到场滞后，影响后续工序", "资源", "medium", 3),
]

# 每工点目标达成系数：>1 达标 / 0.8~1 预警 / <0.8 滞后，让演示报表有三种状态灯
ACHIEVE_FACTORS = [1.05, 0.93, 0.78, 1.12, 0.86, 0.72, 1.18, 0.96]

# 每工点形象进度偏移，避免各分项完成度完全一致（看起来太假）
PERCENT_OFFSETS = [0, 7, -6, 12, 3, -11, 16, 5]

WEEKDAY_PROCESS_SUFFIX = {
    0: "",
    1: "（雨后复工，先清表排水）",
    2: "",
    3: "（第三方试验室现场取样）",
    4: "",
    5: "（周末半天作业）",
}


def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")


def connect():
    if not os.path.exists(DB_PATH):
        sys.exit(f"找不到数据库：{DB_PATH}")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def load_manifest() -> dict:
    if os.path.exists(MANIFEST_PATH):
        with open(MANIFEST_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    return {"daily_logs": [], "images": [], "plans": [], "issues": [], "workpoints": [], "image_files": []}


def save_manifest(manifest: dict) -> None:
    with open(MANIFEST_PATH, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)


def reset(conn, manifest: dict) -> None:
    """只删除上一次灌入的数据，不动系统里其它内容。"""
    for table, key in (
        ("daily_logs", "daily_logs"),
        ("site_images", "images"),
        ("weekly_plan_tasks", "plans"),
        ("issues", "issues"),
    ):
        ids = manifest.get(key) or []
        for chunk_start in range(0, len(ids), 200):
            chunk = ids[chunk_start:chunk_start + 200]
            marks = ",".join("?" * len(chunk))
            conn.execute(f"DELETE FROM {table} WHERE id IN ({marks})", chunk)
    for wp_id in manifest.get("workpoints") or []:
        conn.execute(
            "UPDATE workpoints SET quantity_value=NULL, unit_price=NULL, output_value=NULL WHERE id=?",
            (wp_id,),
        )
    for path in manifest.get("image_files") or []:
        try:
            if os.path.isdir(path):
                shutil.rmtree(path, ignore_errors=True)
            elif os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
    conn.commit()
    print(f"已回滚上次灌入：日报 {len(manifest.get('daily_logs') or [])} 篇 / 影像 {len(manifest.get('images') or [])} 条 / 计划 {len(manifest.get('plans') or [])} 条")


def pick_workpoints(conn) -> list:
    project = conn.execute("SELECT id, name FROM projects WHERE code=?", (PROJECT_CODE,)).fetchone()
    if not project:
        sys.exit(f"找不到项目 {PROJECT_CODE}")
    picked = []
    for spec in WORKPOINT_SPECS:
        row = conn.execute(
            """
            SELECT w.id, w.name FROM workpoints w
            WHERE w.project_id=? AND w.name LIKE ? AND w.status='active'
              AND w.id NOT IN (SELECT parent_id FROM workpoints WHERE parent_id IS NOT NULL)
            ORDER BY length(w.name) LIMIT 1
            """,
            (project["id"], f"%{spec['match']}%"),
        ).fetchone()
        if not row:
            print(f"  ! 未找到匹配分项：{spec['match']}（跳过）")
            continue
        picked.append({"spec": spec, "id": row["id"], "name": row["name"]})
    if not picked:
        sys.exit("没有匹配到任何分项，请检查项目数据")
    print(f"命中 {len(picked)} 个分项（项目：{project['name']}）")
    return picked


def real_image_pool(conn) -> list:
    """可用的真实影像文件（只挑磁盘上真有的，供复制成演示影像）。"""
    rows = conn.execute("SELECT file_path FROM site_images").fetchall()
    pool = [r["file_path"] for r in rows if r["file_path"] and os.path.isfile(r["file_path"])]
    if not pool:
        print("  ! 库里没有可用的真实影像文件，演示影像将跳过（报表会显示影像缺失）")
    else:
        print(f"可用真实影像素材：{len(pool)} 个")
    return pool


def seed(conn, picked, pool, created: dict) -> None:
    admin = conn.execute("SELECT id FROM users ORDER BY created_at LIMIT 1").fetchone()
    if not admin:
        sys.exit("数据库里没有用户，无法确定 created_by")
    user_id = admin["id"]
    project_id = conn.execute("SELECT id FROM projects WHERE code=?", (PROJECT_CODE,)).fetchone()["id"]
    today = date.today()
    weeks = recent_weeks()
    print(f"  周次（含本周）：{weeks[0]} ~ {weeks[-1]}，今天 {today.isoformat()}")

    for wp_idx, entry in enumerate(picked):
        spec, wp_id, wp_name = entry["spec"], entry["id"], entry["name"]
        factor = ACHIEVE_FACTORS[wp_idx % len(ACHIEVE_FACTORS)]
        percent_offset = PERCENT_OFFSETS[wp_idx % len(PERCENT_OFFSETS)]

        # 1) 合同量 / 单价 / 合同产值
        contract_value = round(spec["contract_qty"] * spec["unit_price"], 2)
        conn.execute(
            "UPDATE workpoints SET quantity_value=?, quantity_unit=?, unit_price=?, output_value=? WHERE id=?",
            (spec["contract_qty"], spec["unit"], spec["unit_price"], contract_value, wp_id),
        )
        created["workpoints"].append(wp_id)

        # 2) 先生成 4 周每日工程量（含刻意缺报日），供计划目标反推
        low, high = spec["daily_qty"]
        week_daily: list = []
        for week_idx, week_start in enumerate(weeks):
            ws = date.fromisoformat(week_start)
            miss_idx = (week_idx * 2 + wp_idx) % 6  # 各工点缺报日不同，更接近真实
            days = []
            for day_idx in range(6):
                log_date = ws + timedelta(days=day_idx)
                if log_date > today or day_idx == miss_idx:
                    continue
                # 今天只让前几个分项已有日报，其余留给现场填（见 TODAY_FILLED_WORKPOINTS 说明）
                if log_date == today and wp_idx >= TODAY_FILLED_WORKPOINTS:
                    continue
                day_offset = week_idx * 6 + day_idx
                qty = round(low + (high - low) * (((day_offset + wp_idx * 13) * 37) % 100) / 100, 2)
                days.append((log_date, day_idx, day_offset, qty))
            week_daily.append(days)

        # 3) 周计划：目标 = 该周实际量 / 达成系数（制造达标/预警/滞后的真实分布）
        for week_idx, week_start in enumerate(weeks):
            actual_total = sum(d[3] for d in week_daily[week_idx])
            if actual_total <= 0:
                continue
            weekly_target = round(actual_total / factor, 0)
            plan_id = uuid.uuid4().hex
            target_value = round(weekly_target * spec["unit_price"], 2)
            conn.execute(
                """
                INSERT INTO weekly_plan_tasks
                (id, project_id, workpoint_id, week_start, name, description,
                 target_quantity, quantity_unit, unit_price, target_output_value,
                 owner_name, created_by, created_at, updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    plan_id, project_id, wp_id, week_start,
                    f"{spec['process']}（{week_start[5:]} 周计划）",
                    f"按 BOQ 单价 {spec['unit_price']} 元/{spec['unit']} 组织施工，周计划量 "
                    f"{weekly_target:g}{spec['unit']}",
                    weekly_target, spec["unit"], spec["unit_price"], target_value,
                    spec["crew"], user_id, now_iso(), now_iso(),
                ),
            )
            created["plans"].append(plan_id)

        # 4) 日报
        for week_idx, days in enumerate(week_daily):
            for (log_date, day_idx, day_offset, qty) in days:
                personnel = 8 + (day_offset * 5 + wp_idx * 3) % 16
                machinery = 2 + (day_offset * 3 + wp_idx) % 5
                percent = min(96, max(5, 12 + day_offset * 3 + (day_offset % 3) + percent_offset))
                value = round(qty * spec["unit_price"], 2)

                process_text = spec["process"] + WEEKDAY_PROCESS_SUFFIX.get(day_idx, "")
                personnel_text = f"{spec['crew']}{personnel}人"
                if day_idx == 3:
                    personnel_text += "、技术员2人、试验员1人"
                machinery_text = "、".join(
                    [f"{n}×{c}" for n, c in zip(
                        ["挖掘机", "自卸车", "压路机", "装载机", "混凝土罐车"],
                        [(machinery // 2) or 1, 2, 1, 1, max(1, machinery - 3)],
                    )]
                )
                completion = f"完成{spec['process']} {qty:g}{spec['unit']}，累计形象进度 {percent}%"
                if day_idx == 4:
                    completion += "，已报验"
                issues = "无"
                issue_id = None
                tpl = None
                if day_idx == 2 and week_idx in (1, 3):
                    tpl = ISSUE_TEMPLATES[(week_idx + wp_idx) % len(ISSUE_TEMPLATES)]
                    issues = tpl[0]
                    issue_id = uuid.uuid4().hex
                next_plan = f"继续{spec['process']}，计划完成 {round((low + high) / 2, 0):g}{spec['unit']}"

                ai_generated = 0
                ai_snapshot_json = None
                if log_date == today and wp_idx < AI_DRAFT_WORKPOINTS:
                    ai_generated = 1
                    # 模型给的"初稿"：比人工稿更粗、更模糊（人员写"约 N 人"、
                    # 完成情况写"待核实"），这样对照才看得出人工修正的价值
                    ai_snapshot_json = json.dumps({
                        "construction_part": spec["process"][:20],
                        "process": f"现场正在进行{spec['process']}",
                        "personnel": f"现场作业人员约 {personnel} 人",
                        "machinery": machinery_text,
                        # 与实际写入格式保持一致（含空格），否则会被判成"已修改"而虚增修改率
                        "materials": f"{qty:g} {spec['unit']}",
                        "completion": f"现场正在{spec['process']}，具体完成量待核实",
                        "issues": "未见明显异常",
                    }, ensure_ascii=False)

                log_id = uuid.uuid4().hex
                # 最近一周留作「待复核」：演示必须能看到项目经理复核这个环节，
                # 否则全部 submitted 时待复核列表为空，复核与批量复核无从展示。
                # 状态要能演示完整闭环，三者缺一不可：
                #   今天       → draft（技术员正在填，工作台「填了一半的日报」有内容）
                #   本周已过日 → pending_review（审核台有待审队列，可演示逐条/批量复核）
                #   上周及更早 → submitted（已进数据资产，产值/周月报/看板有沉淀）
                if log_date == today:
                    log_status = "draft"
                elif week_idx == len(weeks) - 1:
                    # 本周要"两头都有"：周初提交的已审核入账（产值/计划兑现看板才有 actual，
                    # 否则整页 actual=0，价值感直接归零），周四起的还在待复核（审核台有活可演示）
                    log_status = "pending_review" if day_idx >= 3 else "submitted"
                elif week_idx == len(weeks) - 2:
                    # 上一周：尾部留待复核（审核台积压），其余入账
                    log_status = "pending_review" if day_idx >= 4 else "submitted"
                else:
                    log_status = "submitted"
                submitted_at = now_iso() if log_status == "submitted" else None
                submitted_by = user_id if log_status == "submitted" else None
                conn.execute(
                    """
                    INSERT INTO daily_logs
                    (id, project_id, date, workpoint_id, weather, construction_part, process,
                     personnel, machinery, materials, completion, issues, next_day_plan,
                     status, created_by, version, created_at, updated_at, submitted_at,
                     ai_generated, ai_draft_snapshot, personnel_count, machinery_count,
                     quantity_done, quantity_unit,
                     completion_percent, daily_output_value, submitted_by, crew, template_version,
                     output_value_published_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        log_id, project_id, log_date.isoformat(), wp_id,
                        ["晴", "多云", "晴", "阵雨", "晴", "晴"][day_idx],
                        spec["process"][:20], process_text,
                        personnel_text, machinery_text, f"{qty:g} {spec['unit']}",
                        completion, issues, next_plan,
                        log_status, user_id, 1, now_iso(), now_iso(), submitted_at,
                        ai_generated, ai_snapshot_json, personnel, machinery, qty, spec["unit"], percent, value, submitted_by,
                        spec["crew"], 1,
                        # 产值发布标记：审批通过时后端会写 approved_at；种子数据模拟同一效果，
                        # 否则产值页/驾驶舱/对账单全部显示 0（口径：无标记=未批准=不入产值账）
                        submitted_at,
                    ),
                )
                created["daily_logs"].append(log_id)

                if issue_id and tpl:
                    issue_created = datetime.combine(log_date, datetime.min.time()).strftime("%Y-%m-%d %H:%M:%S")
                    conn.execute(
                        """
                        INSERT INTO issues
                        (id, project_id, workpoint_id, daily_log_id, title, category, risk_level,
                         control_measures, responsibility, deadline, status, created_by,
                         created_at, updated_at, resolved_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        (
                            issue_id, project_id, wp_id, log_id, tpl[0], tpl[1], tpl[2],
                            "现场整改并复检合格后报监理验收", spec["crew"],
                            (log_date + timedelta(days=tpl[3])).isoformat(),
                            "rectifying" if tpl[2] == "medium" else "open",
                            user_id, issue_created, issue_created, None,
                        ),
                    )
                    created["issues"].append(issue_id)

                # 5) 影像（每天 1 张真实文件副本，日期即拍摄日期）
                if pool:
                    src = pool[(day_offset + wp_idx) % len(pool)]
                    ext = os.path.splitext(src)[1] or ".jpg"
                    rel_dir = os.path.join("leki_demo", wp_id, log_date.isoformat())
                    abs_dir = os.path.join(UPLOAD_DIR, rel_dir)
                    os.makedirs(abs_dir, exist_ok=True)
                    fname = f"{spec['photo']}_{day_idx + 1:02d}{ext}"
                    dst = os.path.join(abs_dir, fname)
                    if not os.path.exists(dst):
                        shutil.copy2(src, dst)
                    capture = f"{log_date.isoformat()} {8 + day_idx:02d}:30:00"
                    image_id = uuid.uuid4().hex
                    conn.execute(
                        """
                        INSERT INTO site_images
                        (id, project_id, workpoint_id, file_path, thumbnail_path, original_filename,
                         file_size, file_type, capture_time, capture_method, recognition_status,
                         uploaded_by, exif_data, remark, created_at, file_size_bytes)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        (
                            image_id, project_id, wp_id, dst, dst, fname,
                            f"{os.path.getsize(dst) // 1024} KB", "image/jpeg", capture,
                            "phone", "pending", user_id, None,
                            f"{spec['process']} 现场影像", capture, os.path.getsize(dst),
                        ),
                    )
                    # 必须同时建立日报—影像关联：日报审核门禁要求至少 1 张影像，
                    # 只建影像不建关联会让日报在演示时过不了复核
                    # （曾漏写这一步，导致 193 篇日报零影像，影像覆盖率虚低）
                    conn.execute(
                        "INSERT INTO daily_log_images (id, daily_log_id, image_id, created_at)"
                        " VALUES (?,?,?,?)",
                        (uuid.uuid4().hex, log_id, image_id, capture),
                    )
                    created["images"].append(image_id)
                    created.setdefault("log_images", []).append(image_id)
                    created["image_files"].append(abs_dir)

        print(f"  ✓ {wp_name[:46]}：4 周 {len([d for d in created['daily_logs']])} 篇日报（累计）")

    # ====== 今天的「待归档影像」（不绑日报，留给技术员现场走查/演示用） ======
    # ⚠️ 影像绑定有业务约束「只能绑定施工日期当天的影像」——没有这一段，
    # 今天开工的日报从影像库选到的全是历史老照片，绑定必 422，
    # 「至少 1 张现场影像」门禁永远过不去，技术员演示流程直接卡死。
    today_iso = date.today().isoformat()
    up_dir = os.path.join("uploads", "未分类", today_iso)
    os.makedirs(up_dir, exist_ok=True)
    unassigned_n = 0
    for k in range(6):
        src = pool[k % len(pool)]
        fname = f"seed_unassigned_{today_iso}_{k}.jpg"
        dst = os.path.join(up_dir, fname)
        if not os.path.exists(dst):
            shutil.copy2(src, dst)
        thumb = os.path.join(up_dir, f"thumb_{fname}")
        if not os.path.exists(thumb):
            shutil.copy2(src, thumb)
        image_id = uuid.uuid4().hex
        capture = f"{today_iso} {9 + k:02d}:15:00"
        conn.execute(
            """
            INSERT INTO site_images
            (id, project_id, workpoint_id, file_path, thumbnail_path, original_filename,
             file_size, file_type, capture_time, capture_method, recognition_status,
             uploaded_by, exif_data, remark, created_at, file_size_bytes)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                image_id, project_id, None, dst, thumb, fname,
                f"{os.path.getsize(dst) // 1024} KB", "image/jpeg", capture,
                "phone", "pending", user_id, None,
                "今天现场拍摄（待归档）", capture, os.path.getsize(dst),
            ),
        )
        created["images"].append(image_id)
        created["image_files"].append(up_dir)
        unassigned_n += 1
    print(f"  ✓ 今天的待归档影像 {unassigned_n} 张（影像库选择器可绑定到今日日报）")


def main() -> None:
    parser = argparse.ArgumentParser(description="灌入莱基项目 4 周演示数据")
    parser.add_argument("--reset", action="store_true", help="先删除上次灌入的数据")
    args = parser.parse_args()

    conn = connect()
    manifest = load_manifest()
    if args.reset and any(manifest.get(k) for k in ("daily_logs", "images", "plans", "issues")):
        reset(conn, manifest)
        manifest = {"daily_logs": [], "images": [], "plans": [], "issues": [], "workpoints": [], "image_files": []}

    if manifest.get("daily_logs"):
        print("检测到已灌入演示数据；如需重建请加 --reset")
        conn.close()
        return

    picked = pick_workpoints(conn)
    pool = real_image_pool(conn)
    created = {"daily_logs": [], "images": [], "plans": [], "issues": [], "workpoints": [], "image_files": []}
    seed(conn, picked, pool, created)
    conn.commit()
    save_manifest(created)
    conn.close()
    print(
        f"完成：{len(picked)} 个分项 / {len(created['plans'])} 条周计划 / "
        f"{len(created['daily_logs'])} 篇日报 / {len(created['issues'])} 条问题 / "
        f"{len(created['images'])} 张影像"
    )
    print(f"回滚清单：{MANIFEST_PATH}")


if __name__ == "__main__":
    main()
