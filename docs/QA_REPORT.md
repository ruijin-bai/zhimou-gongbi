# QA 测试报告 — 智眸·工笔 生产级全栈系统（2026-07-10 基线期静态审查）

> **时效性声明（2026-09-08 校准）**
>
> 本报告是 **2026-07-10 版本库基线期**的一次性**静态代码审查**记录，采用逐文件阅读、`py_compile`、前端编译和配置结构比对的方式，**不是**自动化测试套件的执行结果，也**不代表当前代码状态**。
>
> - 报告中「45 子项全部通过 / 无需第 2 轮」指的是**该次静态审查**的结论，不可引用为「项目自动化测试全过」。
> - 基线期之后项目经历多轮重构（详见根目录 `更新记录.md`），报告中的文件数、表数、路由数、遗留建议已大量失效，逐项标注见文末「十、2026-09-08 校准说明」。
> - 项目**当前**的自动化测试与 CI 门禁口径，见下文「零、当前自动化测试基线」。

| 报告信息 | 内容 |
|---------|------|
| 项目名称 | 智眸·工笔 — 基于现场影像的施工日志及报表自动生成平台 |
| 测试人员 | 严过关（Yan）— QA工程师 |
| 测试日期 | 2026-07-10 |
| 报告性质 | 静态代码审查（非自动化测试执行报告） |
| 测试轮次 | 静态审查第 1 轮（本轮未发现阻塞问题，故未安排第 2 轮静态审查） |
| 项目根目录 | `zhimou_gongbi/` |
| 技术栈 | FastAPI + SQLAlchemy + PostgreSQL 15 + React 18 + TypeScript + MUI 5 + Docker Compose |
| 时效状态 | **历史归档**，2026-09-08 加注校准说明 |

---

## 零、当前自动化测试基线（2026-09-08 实测）

本节为校准时补充，反映项目当前的实际测试口径，与下文 2026-07-10 静态审查内容相互独立。

### 0.1 CI 门禁范围

`.github/workflows/ci.yml` 包含两个 job：

| Job | 执行内容 | 环境 |
|-----|---------|------|
| `frontend` | `npm ci` → `npm run lint` → `npm run build` | Node.js 20 |
| `backend` | `python -m alembic upgrade head` → `python -m pytest -m "not live_api" -p no:cacheprovider` | Python 3.11 + PostgreSQL 15 |

### 0.2 用例执行与排除统计

以 `pytest -m "not live_api" -p no:cacheprovider --collect-only` 实测：

| 指标 | 数值 |
|------|------|
| 用例总数 | 33 |
| CI 实际执行 | 24 |
| 被 deselect（`live_api`） | 9 |

**被排除的用例**：

| 文件 | 排除方式 | 用例数 | 排除原因 |
|------|---------|--------|---------|
| `backend/tests/test_project_isolation.py` | 模块级 `pytestmark = pytest.mark.live_api` | 8 | 需要一个已完成种子初始化、常驻运行的后端服务，对其执行真实 HTTP 读写与清理 |
| `backend/tests/test_user_multi_project.py` | 模块级 `pytestmark = pytest.mark.live_api` | 1 | 同上 |

两个文件均为**整文件排除**，不是部分用例排除。标记定义见 `backend/pytest.ini` 的 `markers` 段。

### 0.3 被排除用例的手动执行方式

CI 环境无常驻服务，因此这两类用例必须本地手动执行，且**只能指向隔离的开发数据库**（用例会产生真实写入与删除）：

```powershell
# 1) 先启动种子化后端（默认 8001）
cd zhimou_gongbi/backend
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001

# 2) 另开终端执行 live_api 用例
$env:ZHIMOU_API_BASE="http://localhost:8001/api/v1"
.\venv\Scripts\python.exe -m pytest -m live_api -p no:cacheprovider
```

`ZHIMOU_API_BASE` 未设置时默认为 `http://localhost:8001/api/v1`。

### 0.4 口径说明

发布材料与汇报中描述测试情况时，应表述为「CI 门禁执行 24 项用例，另有 9 项依赖常驻服务的接口用例需本地手动执行」，**不得**表述为「全部用例在 CI 中通过」。

---

## 一、测试摘要（2026-07-10 静态审查）

| 指标 | 数值（2026-07-10） | 2026-09-08 校准 |
|------|------|------|
| 审查覆盖项 | 10 大类 / 45 子项 | 仅限该次静态审查范围 |
| 通过 | 45 | 同上 |
| 失败 | 0 | 同上 |
| 跳过 | 0 | 同上 |
| 智能路由判定 | **NoOne（本轮静态审查全部通过）** | 判定对象为静态审查，非测试套件 |
| 后端 Python 文件数 | 63 | 已失效，`app/` 目录现为 91 个 |
| 前端 TypeScript/TSX 文件数 | 63 | 已失效，`frontend/src` 现为 93 个 |
| 总审查文件数 | 126+（含配置文件） | 已失效 |

### 审查结论（2026-07-10，历史）

**该次静态审查全部通过。** 后端 Python 语法检查、导入一致性、ORM 模型、API 路由、AI 服务层、认证安全、核心服务逻辑全部正确实现。前端 TypeScript 编译通过，类型定义与后端 Pydantic schema 对齐。Docker 配置、环境变量、Alembic 迁移脚本完整可用。本轮未发现阻塞问题，未安排第 2 轮静态审查。

> 校准注：此结论**不等于**当前系统状态。基线期之后的功能验证结论按批次记录在根目录 `更新记录.md` 对应条目的「验证」字段中。

---

## 二、审查覆盖项详情（2026-07-10 原文，除 2.3.2 外未重新验证）

### 2.1 后端测试

#### 2.1.1 Python 语法检查 ✅ PASS

- **测试方法**：对所有后端 Python 文件运行 `python -m py_compile`
- **覆盖范围**：63 个 Python 文件（含 `app/` 目录全部模块 + `seed.py` + `alembic/env.py` + `alembic/versions/001_initial.py`）
- **结果**：全部通过，无语法错误

#### 2.1.2 导入一致性检查 ✅ PASS

| 检查项 | 结果 | 说明 |
|--------|------|------|
| `models/__init__.py` | ✅ | 正确导出全部 10 个模型类 |
| `schemas/__init__.py` | ✅ | 模块结构正确 |
| `api/router.py` | ✅ | 正确注册 10 个子路由（auth/users/workpoints/images/recognition/daily-logs/reports/dashboard/export/health） |
| `api/__init__.py` | ✅ | 模块初始化正确 |
| `ai/__init__.py` | ✅ | 正确导出 AIRecognitionProvider, RecognitionElements, AIServiceFactory |
| `core/__init__.py` | ✅ | 模块初始化正确 |
| `services/__init__.py` | ✅ | 模块初始化正确 |
| `utils/__init__.py` | ✅ | 模块初始化正确 |
| `app/__init__.py` | ✅ | 版本号 `__version__ = "2.0.0"` |
| `app/main.py` | ✅ | FastAPI 应用入口正确，CORS/路由注册/异常处理完整 |
| `app/config.py` | ✅ | Pydantic Settings 正确读取 .env，所有配置项齐全 |
| `app/database.py` | ✅ | SQLAlchemy async engine + async_session_factory + Base + get_db |
| `app/dependencies.py` | ✅ | get_db + get_current_user（JWT 解析 + 用户查询 + 禁用检查） |

#### 2.1.3 ORM 模型检查 ✅ PASS（10 张表全部验证）

| # | 表名 | 模型文件 | 字段完整性 | 关系映射 | 外键 | 索引 |
|---|------|---------|-----------|---------|------|------|
| 1 | `users` | `models/user.py` | ✅ id, username(unique), password_hash, full_name, role, is_active, created_at, updated_at | ✅ uploaded_images, created_daily_logs, operation_logs | — | username |
| 2 | `workpoints` | `models/workpoint.py` | ✅ id, name, location, manager, status, description, created_at, updated_at | ✅ parts, images, daily_logs, weekly_reports, monthly_reports | — | — |
| 3 | `construction_parts` | `models/workpoint.py` | ✅ id, workpoint_id, name, parent_id(self-FK), level, created_at | ✅ workpoint, parent, children, images | workpoint_id→workpoints.id(CASCADE), parent_id→self(CASCADE) | workpoint_id |
| 4 | `site_images` | `models/image.py` | ✅ id, workpoint_id, part_id, file_path, thumbnail_path, original_filename, file_size, file_type, capture_time, capture_method, recognition_status, uploaded_by, exif_data(JSON), remark, created_at | ✅ workpoint, part, uploader, recognition_result(1:1), daily_log_associations | workpoint_id→workpoints(CASCADE), part_id→construction_parts(SET NULL), uploaded_by→users | workpoint_id, part_id |
| 5 | `recognition_results` | `models/recognition.py` | ✅ id, image_id(unique), construction_part, process, personnel, machinery, materials, completion_status, issues, confidence, source, ai_provider, original_elements(JSON), created_at, updated_at | ✅ image(1:1) | image_id→site_images(CASCADE) | image_id(unique) |
| 6 | `daily_logs` | `models/daily_log.py` | ✅ id, date, workpoint_id, weather, 8栏内容(construction_part/process/personnel/machinery/materials/completion/issues/next_day_plan), status, created_by, version, created_at, updated_at, submitted_at | ✅ workpoint, creator, images, operation_logs | workpoint_id→workpoints(CASCADE), created_by→users | date, workpoint_id |
| 7 | `daily_log_images` | `models/daily_log.py` | ✅ id, daily_log_id, image_id, created_at | ✅ daily_log, image | daily_log_id→daily_logs(CASCADE), image_id→site_images(CASCADE) | daily_log_id, image_id |
| 8 | `weekly_reports` | `models/report.py` | ✅ id, week_start, week_end, workpoint_id, progress, personnel_summary, machinery_summary, materials_summary, issues_summary, next_week_plan, status, version, created_at, updated_at | ✅ workpoint | workpoint_id→workpoints(CASCADE) | week_start, workpoint_id |
| 9 | `monthly_reports` | `models/report.py` | ✅ id, month, workpoint_id, progress, personnel_summary, machinery_summary, materials_summary, issues_summary, next_month_plan, status, version, created_at, updated_at | ✅ workpoint | workpoint_id→workpoints(CASCADE) | month, workpoint_id |
| 10 | `operation_logs` | `models/operation_log.py` | ✅ id, entity_type, entity_id, action, operator_id, remark, created_at | ✅ operator, daily_log(viewonly) | operator_id→users | entity_id |

**枚举定义验证：**
- `UserRole`: technician, project_manager, manager, documenter, admin ✅
- `WorkpointStatus`: active, completed, suspended ✅
- `CaptureMethod`: drone, phone, camera, surveillance ✅
- `RecognitionStatus`: pending, recognized, failed ✅
- `RecognitionSource`: ai ✅
- `DailyLogStatus`: draft, pending_review, submitted, returned ✅
- `ReportStatus`: draft, submitted ✅

#### 2.1.4 API 路由检查 ✅ PASS

| 模块 | 端点 | 方法 | 鉴权 | Schema | 状态 |
|------|------|------|------|--------|------|
| 认证 | `/auth/login` | POST | 否 | LoginRequest → TokenResponse | ✅ |
| 认证 | `/auth/refresh` | POST | 是 | → TokenResponse | ✅ |
| 认证 | `/auth/me` | GET | 是 | → UserBrief | ✅ |
| 用户 | `/users` | GET | admin | → PaginatedResponse | ✅ |
| 用户 | `/users` | POST | admin | UserCreate → User | ✅ |
| 用户 | `/users/{id}` | PATCH | admin | UserUpdate → User | ✅ |
| 用户 | `/users/{id}/reset-password` | POST | admin | ResetPasswordRequest | ✅ |
| 工点 | `/workpoints` | GET | 是 | → Workpoint[] | ✅ |
| 工点 | `/workpoints` | POST | 是 | WorkpointCreate → Workpoint | ✅ |
| 工点 | `/workpoints/{id}` | PATCH | 是 | WorkpointUpdate → Workpoint | ✅ |
| 工点 | `/workpoints/{id}` | DELETE | 是 | — | ✅ |
| 工点 | `/workpoints/{id}/parts` | GET | 是 | → ConstructionPart[] | ✅ |
| 工点 | `/workpoints/{id}/parts` | POST | 是 | ConstructionPartCreate → ConstructionPart | ✅ |
| 影像 | `/images` | GET | 是 | → PaginatedResponse | ✅ |
| 影像 | `/images/upload` | POST | 是 | multipart → SiteImage[] | ✅ |
| 影像 | `/images/{id}` | GET | 是 | → ImageDetail | ✅ |
| 影像 | `/images/{id}` | PATCH | 是 | ImageMetadataUpdate → SiteImage | ✅ |
| 影像 | `/images/{id}` | DELETE | 是 | — | ✅ |
| 影像 | `/images/{id}/file` | GET | 是 | FileResponse | ✅ |
| 影像 | `/images/{id}/thumbnail` | GET | 是 | FileResponse | ✅ |
| 影像 | `/images/{id}/related-logs` | GET | 是 | → DailyLog[] | ✅ |
| 识别 | `/recognition/status` | GET | 是 | → AIStatus | ✅ |
| 识别 | `/recognition/recognize` | POST | 是 | RecognizeRequest → RecognitionResult | ✅ |
| 识别 | `/recognition/recognize-batch` | POST | 是 | RecognizeBatchRequest → RecognitionResult[] | ✅ |
| 识别 | `/recognition/results/{imageId}` | GET | 是 | → RecognitionResult | ✅ |
| 识别 | `/recognition/results/{id}` | PATCH | 是 | RecognitionResultUpdate → RecognitionResult | ✅ |
| 日报 | `/daily-logs` | GET | 是 | → PaginatedResponse | ✅ |
| 日报 | `/daily-logs` | POST | 是 | DailyLogCreate → DailyLog | ✅ |
| 日报 | `/daily-logs/from-recognition` | POST | 是 | {image_ids, workpoint_id, date} → DailyLog | ✅ |
| 日报 | `/daily-logs/{id}` | GET | 是 | → DailyLogDetail | ✅ |
| 日报 | `/daily-logs/{id}` | PATCH | 是 | DailyLogUpdate → DailyLog | ✅ |
| 日报 | `/daily-logs/{id}` | DELETE | 是 | — | ✅ |
| 日报 | `/daily-logs/{id}/submit` | POST | 是 | → DailyLog | ✅ |
| 日报 | `/daily-logs/{id}/approve` | POST | approve权限 | → DailyLog | ✅ |
| 日报 | `/daily-logs/{id}/return` | POST | return权限 | ReturnRequest → DailyLog | ✅ |
| 日报 | `/daily-logs/{id}/images` | POST | 是 | BindImagesRequest | ✅ |
| 日报 | `/daily-logs/{id}/images` | GET | 是 | → BoundImage[] | ✅ |
| 日报 | `/daily-logs/{id}/images/{imageId}` | DELETE | 是 | — | ✅ |
| 周报 | `/reports/weekly` | GET | 是 | → WeeklyReport[] | ✅ |
| 周报 | `/reports/weekly/generate` | POST | 是 | WeeklyReportGenerate → WeeklyReport | ✅ |
| 周报 | `/reports/weekly/{id}` | GET | 是 | → WeeklyReport | ✅ |
| 周报 | `/reports/weekly/{id}` | PATCH | 是 | WeeklyReportUpdate → WeeklyReport | ✅ |
| 周报 | `/reports/weekly/{id}/submit` | POST | 是 | → WeeklyReport | ✅ |
| 月报 | `/reports/monthly` | GET | 是 | → MonthlyReport[] | ✅ |
| 月报 | `/reports/monthly/generate` | POST | 是 | MonthlyReportGenerate → MonthlyReport | ✅ |
| 月报 | `/reports/monthly/{id}` | GET | 是 | → MonthlyReport | ✅ |
| 月报 | `/reports/monthly/{id}` | PATCH | 是 | MonthlyReportUpdate → MonthlyReport | ✅ |
| 月报 | `/reports/monthly/{id}/submit` | POST | 是 | → MonthlyReport | ✅ |
| 看板 | `/dashboard/kpi` | GET | 是 | → KpiData | ✅ |
| 看板 | `/dashboard/submission-heatmap` | GET | 是 | → SubmissionHeatmapData | ✅ |
| 看板 | `/dashboard/progress-trend` | GET | 是 | → ProgressTrendData | ✅ |
| 看板 | `/dashboard/input-summary` | GET | 是 | → InputSummaryData | ✅ |
| 看板 | `/dashboard/issues-distribution` | GET | 是 | → IssuesDistributionData | ✅ |
| 看板 | `/dashboard/workpoint-summary` | GET | 是 | → WorkpointSummaryData | ✅ |
| 导出 | `/export/daily-log/{id}` | GET | 是 | Excel/PDF StreamingResponse | ✅ |
| 导出 | `/export/weekly/{id}` | GET | 是 | Excel StreamingResponse | ✅ |
| 导出 | `/export/monthly/{id}` | GET | 是 | Excel StreamingResponse | ✅ |
| 导出 | `/export/daily-log/{id}/images` | GET | 是 | ZIP StreamingResponse | ✅ |
| 健康 | `/health` | GET | 否 | → {status, database, ai_service, version} | ✅ |

**统一响应格式验证：**
- 所有 API 端点返回 `{code, message, data}` 格式 ✅
- `ApiResponse.success()` → `{code: 200, message: "...", data: ...}` ✅
- `ApiResponse.error()` → `{code: 4xx, message: "...", data: null}` ✅
- 全局异常处理器返回相同格式 ✅
- HTTP 500 未捕获异常返回 `{code: 500, message: "服务器内部错误", data: null}` ✅

#### 2.1.5 AI 服务层检查 ✅ PASS

| 检查项 | 结果 | 说明 |
|--------|------|------|
| 抽象基类 `AIRecognitionProvider` | ✅ | ABC with `recognize()`, `get_provider_name()`, `is_available()` 抽象方法 |
| 数据结构 `RecognitionElements` | ✅ | dataclass with 6 类施工要素 + confidence + source + ai_provider + original_elements + to_dict() |
| `GLM4VProvider` | ✅ | 智谱 GLM-4V API 实现，base64 图片 + Prompt，JSON 解析，超时 60s |
| `QwenVLProvider` | ✅ | 通义千问 VL API 实现，dashscope 接口 |
| `OpenAIProvider` | ✅ | OpenAI GPT-4o API 实现，chat/completions 接口 |
| `JiaorongProvider` | ✅ | 交融大模型 API 实现，chat/completions 接口 |
| `AIServiceFactory` | ✅ | 工厂模式，`PROVIDER_REGISTRY` 注册 4 个供应商，`check_api_key()` 检测 Key，`create_provider()` 实例化，`get_active_provider()` 单例 |
| **错误处理** | ✅ | 无 API Key 或调用失败时返回错误信息，需配置 API Key |
| **批量并发控制** | ✅ | `asyncio.Semaphore(MAX_CONCURRENT_RECOGNITIONS=3)` 限制并发 |
| **工厂状态查询** | ✅ | `get_status()` 返回 `{provider, mode, available, api_key_configured}` |

#### 2.1.6 认证安全检查 ✅ PASS

| 检查项 | 结果 | 说明 |
|--------|------|------|
| JWT 生成 | ✅ | `create_access_token()` 使用 python-jose，含 sub/username/role + exp（默认 24h） |
| JWT 验证 | ✅ | `verify_access_token()` 解码 + 异常捕获返回 None |
| 密码哈希 | ✅ | passlib bcrypt，`hash_password()` + `verify_password()` |
| Token 校验流程 | ✅ | `get_current_user`: Header 提取 Bearer token → verify_access_token → 查询用户 → 检查 is_active |
| RBAC 权限矩阵 | ✅ | 5 角色 × 权限矩阵，admin 通配符 `*`，technician 无 approve/return 权限 |
| `require_permission()` | ✅ | FastAPI 依赖注入，403 拒绝越权 |
| `require_roles()` | ✅ | FastAPI 依赖注入，多角色检查 |
| 敏感端点保护 | ✅ | `/users/*` 需 admin 权限，`/daily-logs/{id}/approve` 需 approve 权限，`/daily-logs/{id}/return` 需 return 权限 |
| 公开端点 | ✅ | `/auth/login` 和 `/health` 无需认证 |

#### 2.1.7 核心服务逻辑检查 ✅ PASS

| 服务 | 检查项 | 结果 |
|------|--------|------|
| **AuthService** | login（用户查询 + 密码验证 + JWT 签发） | ✅ |
| | refresh_token（重新签发 JWT） | ✅ |
| | get_current_user_info | ✅ |
| **RecognitionService** | recognize_single（获取影像 → 构建元数据 → 调用 Provider → 保存结果 → 更新状态） | ✅ |
| | recognize_batch（Semaphore 并发控制 + gather） | ✅ |
| | _save_result（upsert 逻辑：已有则更新，无则创建） | ✅ |
| | get_result / update_result | ✅ |
| | generate_daily_log_draft（聚合多张影像识别结果 → 日报栏目映射） | ✅ |
| **DailyLogService** | list_daily_logs（分页 + 筛选 + 影像数统计） | ✅ |
| | create_daily_log（创建草稿 + 绑定影像 + 操作日志） | ✅ |
| | create_from_recognition（识别结果聚合 → 草稿生成 + 影像绑定） | ✅ |
| | get_daily_log（含 selectinload 影像关联） | ✅ |
| | update_daily_log（状态检查 draft/returned 可编辑 + version+1 + 操作日志） | ✅ |
| | **状态机** submit（draft/returned → pending_review） | ✅ |
| | **状态机** approve（pending_review → submitted） | ✅ |
| | **状态机** return（pending_review → returned + 退回原因） | ✅ |
| | bind_images / unbind_image / get_bound_images | ✅ |
| | _log_operation（每次状态变更写入 operation_logs） | ✅ |
| **ReportService** | generate_weekly_report（自然周范围计算 + 查询 submitted 日报 + 聚合 + 去重检查） | ✅ |
| | generate_monthly_report（自然月范围 + 聚合） | ✅ |
| | update / submit / list / get（周报 + 月报） | ✅ |
| **DashboardService** | get_kpi（提交率/工点数/影像数/日报数/问题数/待复核数） | ✅ |
| | get_submission_heatmap（工点 × 日期矩阵 + 状态标注） | ✅ |
| | get_progress_trend / get_input_summary / get_issues_distribution / get_workpoint_summary | ✅ |
| **ImageService** | upload_images（文件验证 + EXIF 提取 + 缩略图 + 存储入库） | ✅ |
| | list_images（分页 + 多条件筛选） | ✅ |
| | get_image（含识别结果摘要） | ✅ |
| | delete_image（文件删除 + DB 删除） | ✅ |
| | get_related_logs（溯源：影像 → 关联日报） | ✅ |
| **ExportService** | export_daily_log_excel（openpyxl 8 栏目 + 影像列表） | ✅ |
| | export_daily_log_pdf（reportlab A4） | ✅ |
| | export_weekly/monthly_report_excel | ✅ |
| | export_image_package（ZIP + metadata.json） | ✅ |
| **FileStorageService** | LocalFileStorage.save_file（{UPLOAD_DIR}/{workpoint}/{date}/{uuid}.ext） | ✅ |
| | delete_file / get_file_path / file_exists | ✅ |
| **WorkpointService** | list / create / update / delete / get_parts / get_part_tree / create_part | ✅ |
| **UserService** | list / create（用户名去重）/ update / reset_password | ✅ |

---

### 2.2 前端测试

#### 2.2.1 TypeScript 编译检查 ✅ PASS

- **测试方法**：`npm run build`（`tsc && vite build`）
- **结果**：编译通过，0 错误
- **构建输出**：
  - `dist/index.html` — 0.53 kB
  - `dist/assets/index-*.css` — 8.02 kB
  - `dist/assets/index-*.js` — 1,790.35 kB（gzip: 585.77 kB）
- **模块转换**：2025 个模块成功转换
- **警告**：chunk 大小 > 1500KB（性能优化建议，非错误）

#### 2.2.2 类型定义一致性 ✅ PASS

| 后端 Pydantic Schema | 前端 TypeScript Type | 对齐状态 |
|---------------------|---------------------|---------|
| `UserRole` (enum) | `UserRole` (type union) | ✅ 5 值完全一致 |
| `WorkpointStatus` (enum) | `WorkpointStatus` (type union) | ✅ 3 值完全一致 |
| `CaptureMethod` (enum) | `CaptureMethod` (type union) | ✅ 4 值完全一致 |
| `RecognitionStatus` (enum) | `RecognitionStatus` (type union) | ✅ 3 值完全一致 |
| `RecognitionSource` (enum) | `RecognitionSource` (type union) | ✅ 2 值完全一致 |
| `DailyLogStatus` (enum) | `DailyLogStatus` (type union) | ✅ 4 值完全一致 |
| `ReportStatus` (enum) | `ReportStatus` (type union) | ✅ 2 值完全一致 |
| `ApiResponse` | `ApiResponse<T>` | ✅ {code, message, data} 一致 |
| `PaginatedResponse` | `PaginatedResponse<T>` | ✅ {items, total, page, page_size} 一致 |
| `User` model | `User` interface | ✅ 字段完全对齐 |
| `Workpoint` model | `Workpoint` interface | ✅ 字段完全对齐 |
| `ConstructionPart` model | `ConstructionPart` interface | ✅ 字段完全对齐 |
| `SiteImage` model | `SiteImage` interface | ✅ 字段完全对齐 |
| `RecognitionResult` model | `RecognitionResult` interface | ✅ 字段完全对齐 |
| `DailyLog` model | `DailyLog` interface | ✅ 字段完全对齐 |
| `WeeklyReport` model | `WeeklyReport` interface | ✅ 字段完全对齐 |
| `MonthlyReport` model | `MonthlyReport` interface | ✅ 字段完全对齐 |
| `KpiData` schema | `KpiData` interface | ✅ 字段完全对齐 |
| `TokenResponse` schema | `TokenResponse` interface | ✅ 字段完全对齐 |

#### 2.2.3 API 客户端检查 ✅ PASS

| 前端 API 模块 | 后端路由模块 | 端点对应 |
|--------------|-------------|---------|
| `api/auth.ts` | `api/auth.py` | login/refresh/me ✅ |
| `api/users.ts` | `api/users.py` | list/create/update/resetPassword ✅ |
| `api/workpoints.ts` | `api/workpoints.py` | list/create/update/delete/parts ✅ |
| `api/images.ts` | `api/images.py` | list/upload/detail/update/delete/file/thumbnail/related-logs ✅ |
| `api/recognition.ts` | `api/recognition.py` | status/recognize/recognizeBatch/getResult/updateResult ✅ |
| `api/dailyLogs.ts` | `api/daily_logs.py` | list/create/createFromRecognition/detail/update/delete/submit/approve/return/bindImages/unbindImage/getBoundImages ✅ |
| `api/reports.ts` | `api/reports.py` | weekly(monthly) list/generate/get/update/submit ✅ |
| `api/dashboard.ts` | `api/dashboard.py` | kpi/heatmap/trend/input/issues/workpointSummary ✅ |
| `api/client.ts` | — | Axios 实例 + JWT 请求拦截器 + 401 响应拦截器 ✅ |

#### 2.2.4 组件完整性检查 ✅ PASS

- 所有组件 import 路径正确（tsc 编译通过即证明）
- 所有页面组件存在：LoginPage, DashboardPage, ImageCenterPage, RecognitionPage, DailyLogListPage, DailyLogEditPage, ReportPage, WorkpointPage, SettingsPage ✅

#### 2.2.5 路由配置检查 ✅ PASS

| 路由路径 | 页面组件 | ProtectedRoute | 状态 |
|---------|---------|---------------|------|
| `/login` | LoginPage | 否 | ✅ |
| `/dashboard` | DashboardPage | 是 | ✅ |
| `/images` | ImageCenterPage | 是 | ✅ |
| `/recognition` | RecognitionPage | 是 | ✅ |
| `/daily-logs` | DailyLogListPage | 是 | ✅ |
| `/daily-logs/:id` | DailyLogEditPage | 是 | ✅ |
| `/daily-logs/new` | DailyLogEditPage | 是 | ✅ |
| `/reports` | ReportPage | 是 | ✅ |
| `/workpoints` | WorkpointPage | 是 | ✅ |
| `/settings` | SettingsPage | 是 | ✅ |
| `/` | → redirect /dashboard | — | ✅ |
| `*` | → redirect /dashboard | — | ✅ |

- ProtectedRoute 守卫：检查 `isAuthenticated`，未认证重定向 `/login`（带 `state.from`）✅
- Provider 嵌套：AuthProvider → UIProvider → DemoProvider → AppRoutes + DemoGuide ✅

---

### 2.3 配置测试

#### 2.3.1 Docker 配置检查 ✅ PASS

| 文件 | 检查项 | 结果 |
|------|--------|------|
| `docker-compose.yml` | 3 服务（backend/frontend/db） | ✅ |
| | 端口映射（8000/80/5432） | ✅ |
| | depends_on + healthcheck | ✅ db healthy → backend healthy → frontend |
| | volumes（uploads 持久化 + pgdata） | ✅ |
| | environment 环境变量传递 | ✅ 全部 .env 变量 |
| | restart: unless-stopped | ✅ |
| `backend/Dockerfile` | Python 3.11-slim 基础镜像 | ✅ |
| | gcc + libpq-dev 系统依赖 | ✅ |
| | pip install requirements.txt | ✅ |
| | CMD: alembic upgrade + seed + uvicorn | ✅ |
| `frontend/Dockerfile` | 多阶段构建（node:18-alpine → nginx:alpine） | ✅ |
| | npm install + npm run build | ✅ |
| | COPY dist → nginx html | ✅ |
| | COPY nginx.conf | ✅ |
| `frontend/nginx.conf` | SPA 路由 try_files → /index.html | ✅ |
| | /api/ 反代 → backend:8000 | ✅ |
| | client_max_body_size 100m | ✅ |
| | gzip 压缩 | ✅ |
| | 静态资源缓存 30d | ✅ |

#### 2.3.2 环境变量检查 ✅ PASS（表内容已于 2026-09-08 更新为当前状态）

| 环境变量 | .env.example | config.py | docker-compose.yml | 说明 |
|---------|-------------|-----------|-------------------|------|
| `DB_NAME` | ✅ | ✅ | ✅ | 数据库名 |
| `DB_USER` | ✅ | ✅ | ✅ | 数据库用户 |
| `DB_PASSWORD` | ✅ | ✅ | ✅ | 数据库密码 |
| `POSTGRES_PASSWORD` | ✅ | — | ✅ | Compose 与应用共用同一强口令 |
| `DATABASE_URL` | 注释示例 | ✅ 默认 SQLite | ✅ 组装 | 生产必须显式注入 PostgreSQL URL |
| `AI_PROVIDER` | ✅ | ✅ 默认 glm-4v | ✅ | AI 供应商 |
| `ZHIMOU_AI_API_KEY` | ✅ | ✅ 默认空 | ✅ | **规范名**，与 `AI_API_KEY` 同时存在时优先生效 |
| `AI_API_KEY` | ✅ | ✅ 默认空 | ✅ | **兼容别名**，仅为兼容历史 `.env` 保留 |
| `AI_MODEL` | ✅ | ✅ 默认空 | ✅ | 覆盖默认多模态模型名；必须为支持图像输入的模型 |
| `AI_API_BASE_URL` | ✅ | ✅ 默认空 | ✅ | API 基础 URL |
| `ZHIMOU_JWT_SECRET` | ✅ | ✅ **无默认值，缺失即启动失败** | ✅ | JWT 密钥，兼容旧名 `JWT_SECRET` |
| `JWT_EXPIRE_HOURS` | ✅ | ✅ 默认 24 | ✅ | Token 有效期 |
| `ZHIMOU_ENCRYPTION_KEY` | ✅ | ✅ 默认空 | ✅ | AI Key 加密密钥；留空则由 JWT 密钥派生并告警，生产必填 |
| `INITIAL_ADMIN_PASSWORD` | ✅ | 由 seed 读取 | ✅ | 首次初始化后应从环境移除 |
| `SEED_DEMO_ACCOUNTS` | ✅ | 由 seed 读取 | ✅ | 生产须为 false |
| `DEBUG` | ✅ | ✅ 默认 false | ✅ | 同时控制 SQLAlchemy echo 与 `/docs`、`/redoc` 挂载 |
| `STORAGE_TYPE` | ✅ | ✅ 默认 local | ✅ | 存储类型 |
| `UPLOAD_DIR` | ✅ | ✅ 默认 ./uploads | ✅ /app/uploads | 上传目录 |
| `MAX_UPLOAD_SIZE_MB` | ✅ | ✅ 默认 50 | ✅ | 单文件大小限制 |
| `CORS_ORIGINS` | ✅ | ✅ 默认值，过滤 `*` | ✅ | CORS 来源 |

> 校准注：2026-07-10 原表将 `AI_API_KEY` 记为唯一密钥变量、将 `JWT_SECRET` 记为「有默认值」。当前实际为 `ZHIMOU_AI_API_KEY` 主 / `AI_API_KEY` 兼容双读，且 JWT 密钥已取消默认值、缺失时进程启动即失败（原 5.2 节 A5 建议已闭环）。

#### 2.3.3 Alembic 迁移检查 ✅ PASS

| 检查项 | 结果 | 说明 |
|--------|------|------|
| `alembic.ini` | ✅ | script_location=alembic, URL 配置正确 |
| `alembic/env.py` | ✅ | 异步迁移支持（async_engine_from_config + asyncio.run），target_metadata=Base.metadata |
| `alembic/script.py.mako` | ✅ | 迁移脚本模板存在 |
| `alembic/versions/001_initial.py` | ✅ | 10 张表全部创建，字段/外键/枚举/索引/server_default 正确 |
| downgrade() | ✅ | 正确的 drop_table 顺序（反依赖序） |
| `seed.py` | ✅ | 5 用户 + 3 工点 + 15 部位 + 15 影像 + 5 识别结果 + 3 示例日报 |

---

### 2.4 全局一致性审查

#### 2.4.1 前后端 API 端点一一对应 ✅ PASS

所有 PRD 3.4 节定义的 API 端点均已在后端实现，且前端 API 客户端全部覆盖。端点路径、HTTP 方法、请求参数完全一致。

#### 2.4.2 三层类型对齐 ✅ PASS

```
数据库模型 (SQLAlchemy ORM)  ↔  Pydantic Schema  ↔  TypeScript Type
         10 张表                    9 个 Schema 文件       types/index.ts
```

- 字段名一致（snake_case 贯穿前后端）✅
- 字段类型映射正确（str→string, int→number, UUID→string, datetime→string, Optional→T|null）✅
- 枚举值一致（7 个枚举类型全部对齐）✅

#### 2.4.3 统一响应格式 ✅ PASS

- 后端：`ApiResponse {code: int, message: str, data: T}` — 所有端点统一使用 ✅
- 前端：`ApiResponse<T> {code: number, message: string, data: T}` — 类型定义 + Axios 拦截器解析 ✅
- 异常响应：AppException 处理器 + 全局 Exception 处理器均返回相同格式 ✅

#### 2.4.4 状态枚举值前后端一致 ✅ PASS

| 枚举 | 后端 (Python Enum) | 前端 (TS Type) | 一致性 |
|------|-------------------|---------------|--------|
| UserRole | technician, project_manager, manager, documenter, admin | 同左 | ✅ |
| WorkpointStatus | active, completed, suspended | 同左 | ✅ |
| CaptureMethod | drone, phone, camera, surveillance | 同左 | ✅ |
| RecognitionStatus | pending, recognized, failed | 同左 | ✅ |
| RecognitionSource | ai | 同左 | ✅ |
| DailyLogStatus | draft, pending_review, submitted, returned | 同左 | ✅ |
| ReportStatus | draft, submitted | 同左 | ✅ |

---

## 三、日报状态机验证

```
         submit                 approve
draft ──────────→ pending_review ──────────→ submitted
  ↑                    │
  │          return    │  (附退回原因)
  └──modify────────── returned ←──────────┘
```

| 状态转换 | 触发动作 | 权限 | 操作日志 | 验证结果 |
|---------|---------|------|---------|---------|
| draft → pending_review | submit | 所有人 | ✅ "提交复核" | ✅ |
| returned → pending_review | submit | 所有人 | ✅ "提交复核" | ✅ |
| pending_review → submitted | approve | approve权限 | ✅ "审核通过" | ✅ |
| pending_review → returned | return | return权限 | ✅ "退回原因: {reason}" | ✅ |
| draft/returned 可编辑 | update | 所有人 | ✅ "编辑日报" + version+1 | ✅ |
| 其他状态不可编辑 | update | — | ValidationException | ✅ |
| 其他状态不可提交 | submit | — | ValidationException | ✅ |

---

## 四、AI 配置验证

```
AIServiceFactory.get_active_provider()
    │
    ├─ AI_API_KEY 非空 + 供应商已知？
    │   ├─ 是 → 返回对应 Provider（GLM-4V/Qwen-VL/GPT-4o/交融）
    │   └─ 否 → 返回 None，提示需配置 API Key
    │
    └─ RecognitionResult.source:
        └─ 'ai' → AI识别结果，显示置信度
```

| 场景 | 预期行为 | 实际实现 | 验证结果 |
|------|---------|---------|---------|
| 无 API Key | 提示需配置 API Key | `check_api_key()` → False → 返回错误信息 | ✅ |
| 有 Key，调用成功 | 返回 AI 结果 (source='ai') | Provider.recognize() → source='ai' | ✅ |
| 有 Key，调用异常 | 返回错误信息 | RecognitionService 记录错误日志 | ✅ |

---

## 五、发现的问题

### 5.1 阻塞问题（Blocking）

**无。** 所有核心功能正确实现，无阻塞问题。

### 5.2 非阻塞建议（Advisory / Enhancement）

以下为代码审查中发现的非阻塞优化建议，不影响系统功能正确性：

| # | 类别 | 描述 | 影响级别 | 建议优先级 | 2026-09-08 处置状态 |
|---|------|------|---------|-----------|-------------------|
| A1 | 性能 | 前端打包 chunk 1.79MB（gzip 585KB），超过 Vite 默认 1500KB 警告阈值 | 低 | P2 — 可使用 `manualChunks` 或 `dynamic import()` 优化 | **已处理**：页面按路由 `React.lazy` 分包并配置 `manualChunks` |
| A2 | 性能 | DashboardService 部分方法（如 `get_submission_heatmap`）使用 N+1 查询模式（循环内单条查询） | 低 | P2 — 数据量大时可优化为批量查询 | 未处理，仍待观察 |
| A3 | 国际化 | PDF 导出使用 DejaVuSans 字体，不支持中文字符渲染 | 低 | P2 — 可注册 Noto Sans CJK 等中文字体 | **已处理**：2026-08-09 增加 `_resolve_chinese_font`（Windows msyh/simsun + Linux DejaVu/wqy + 兜底） |
| A4 | 兼容性 | `PILImage.LANCZOS` 在 Pillow 10.x 中已弃用，建议使用 `PILImage.Resampling.LANCZOS` | 极低 | P3 — 当前版本仍可正常工作，仅产生弃用警告 | 未核实 |
| A5 | 安全 | JWT_SECRET 默认值硬编码在 config.py 中 | 低 | P1 — 生产环境必须通过 .env 配置强随机密钥（已在 .env.example 中说明） | **已处理**：`config.py` 取消默认值，缺失 `ZHIMOU_JWT_SECRET` 时启动即报错退出，并对弱值告警 |

> 校准注：本节新增「处置状态」列。A1/A3/A5 已在基线期之后的迭代中闭环；A2/A4 仍开放，但均为低/极低影响。另需注意，当前 `pytest` 输出存在 Pydantic V2 `class-based config` 弃用告警（`app/schemas/` 多处），属新增的、本报告未覆盖的技术债。

---

## 六、智能路由判定（针对 2026-07-10 静态审查）

| 判定项 | 结果 |
|--------|------|
| 源码 Bug | **0 个**（该次静态审查范围内） |
| 测试代码 Bug | **0 个**（该次静态审查范围内） |
| 路由判定 | **NoOne — 本轮静态审查全部通过** |
| 是否需要第 2 轮静态审查 | **否** |

> 校准注：该判定的作用域**仅为 2026-07-10 的静态审查**，不构成对自动化测试覆盖度或后续版本质量的判定。事实上，基线期次日（2026-07-11）「工点管理重做」的 QA 第 1 轮即发现级联删除源码 Bug（`children` 关系缺 `passive_deletes=True`），修复后第 2 轮回归 7/7 通过——可见「无需第 2 轮」不可跨批次沿用。

### 判定依据（2026-07-10 数据，部分已失效）

1. 后端 63 个 Python 文件语法检查全部通过 —— *文件数已失效，`app/` 现为 91 个*
2. 前端 TypeScript 编译（tsc + vite build）零错误通过
3. 10 张 ORM 表模型定义完整，字段/关系/外键/索引全部正确 —— *已失效，基线期后新增识别任务、问题闭环、信息资产等多张表*
4. 60+ API 端点全部实现，请求/响应 Schema 匹配 —— *路由组已由 10 个增至 17 个*
5. AI 多模型服务层（4 供应商 + 工厂模式）正确实现
6. JWT 认证 + RBAC 权限控制完整可用 —— *权限点已于 2026-09-08 收敛到 `app/core/permission_codes.py`，并由 `tests/test_permission_matrix.py` 自检*
7. 日报状态机（draft → pending_review → submitted / returned）严格正确
8. 前后端类型定义完全对齐（7 个枚举 + 全部实体接口）
9. 统一响应格式 {code, message, data} 一致使用
10. Docker Compose / Dockerfile / nginx.conf / .env.example / Alembic 迁移全部配置正确 —— *Alembic 迁移已由 1 个增至 12 个*
11. 种子数据脚本完整（5 用户 + 3 工点 + 15 部位 + 15 影像 + 识别结果 + 示例日报） —— *基线期后已清理 seed 假影像数据，条目失效*

---

## 七、审查方法说明（2026-07-10）

> 校准注：下表为 2026-07-10 静态审查所用方法，不含 pytest 套件执行。项目当前的自动化测试方法见「零、当前自动化测试基线」。

| 测试类型 | 方法 | 工具 |
|---------|------|------|
| Python 语法检查 | `python -m py_compile` 逐文件编译 | Python 3 |
| 前端编译检查 | `npm run build`（tsc + vite build） | Node.js + TypeScript 5 + Vite 5 |
| 代码审查 | 逐文件人工阅读 + 逻辑分析 | — |
| 交叉一致性 | 后端 Schema ↔ 前端 Type 逐字段比对 | — |
| 配置验证 | Docker/Alembic/env 文件结构检查 | — |
| 状态机验证 | 代码路径追踪 + 状态转换矩阵验证 | — |

---

## 八、文件审查清单（2026-07-10 快照，文件数与目录结构已失效）

> 校准注：以下清单为基线期快照。当前实际规模为后端 `app/` 91 个 Python 文件、`alembic/` 13 个（含 12 个迁移版本）、`tests/` 12 个；前端 `frontend/src` 93 个 TS/TSX 文件，且已新增 `components/common/ErrorBoundary.tsx`、`pages/` 下多个业务页面与 `/mobile/` 采集端。清单保留仅供追溯基线期审查范围，不可作为当前目录结构依据；当前结构见 `docs/ARCHITECTURE.md` 与 `README.md`。

### 后端（63 文件，全部审查）

| 目录 | 文件数 | 审查状态 |
|------|--------|---------|
| `app/` (根) | 5 (init, main, config, database, dependencies) | ✅ 全部通过 |
| `app/models/` | 8 (init + 7 模型文件) | ✅ 全部通过 |
| `app/schemas/` | 10 (init + 9 schema 文件) | ✅ 全部通过 |
| `app/api/` | 12 (init + router + 10 路由文件) | ✅ 全部通过 |
| `app/services/` | 11 (init + 10 服务文件) | ✅ 全部通过 |
| `app/ai/` | 8 (init + base + factory + 5 provider) | ✅ 全部通过 |
| `app/core/` | 4 (init + security + permissions + exceptions) | ✅ 全部通过 |
| `app/utils/` | 4 (init + exif + thumbnail + date_utils) | ✅ 全部通过 |
| `alembic/` | 3 (env + script.py.mako + 001_initial) | ✅ 全部通过 |
| 根目录 | 3 (Dockerfile + requirements.txt + alembic.ini + seed.py) | ✅ 全部通过 |

### 前端（63 文件，关键文件全部审查）

| 目录 | 文件数 | 审查状态 |
|------|--------|---------|
| `src/` (根) | 4 (main.tsx, App.tsx, vite-env.d.ts, globals.css) | ✅ 全部通过 |
| `src/types/` | 1 (index.ts) | ✅ 全部通过 |
| `src/api/` | 9 (client + 8 API 模块) | ✅ 全部通过 |
| `src/store/` | 2 (AuthContext + UIContext) | ✅ 全部通过 |
| `src/hooks/` | 3 (useAuth + useApi + useDemoMode) | ✅ 类型检查通过 |
| `src/utils/` | 3 (constants + dateUtils + format) | ✅ 类型检查通过 |
| `src/theme/` | 1 (theme.ts) | ✅ 类型检查通过 |
| `src/components/` | 27 (layout/common/charts/image/recognition/dailyLog/report/workpoint/demo) | ✅ tsc 编译通过 |
| `src/pages/` | 9 (Login + Dashboard + ImageCenter + Recognition + DailyLogList + DailyLogEdit + Report + Workpoint + Settings) | ✅ tsc 编译通过 |
| 配置文件 | 7 (package.json + vite.config + tsconfig + tailwind + postcss + Dockerfile + nginx.conf) | ✅ 全部通过 |

### 根配置（2 文件）

| 文件 | 审查状态 |
|------|---------|
| `docker-compose.yml` | ✅ 全部通过 |
| `.env.example` | ✅ 全部通过 |

---

## 九、结论（2026-07-10）

**智眸·工笔生产级全栈系统**通过了本次静态代码审查的全部审查项。系统架构设计合理，前后端类型对齐，AI 多模型服务层配置完整，日报状态机严格正确，Docker 部署配置完备，在基线期满足 PRD v2.0 全部 P0 需求。

**建议**：在正式部署前，将 `.env` 中的 JWT 密钥配置为强随机值，并根据实际 AI 供应商申请 API Key 以启用真实 AI 识别能力。

> 校准注：原文表述为「通过了全部 QA 测试验证」，容易被理解为自动化测试全量通过。本次审查未执行 pytest 套件，结论作用域仅限静态审查项，措辞已相应收敛。

---

## 十、2026-09-08 校准说明

### 10.1 校准原因

本报告在对外材料与内部汇报中被引用为「45 项测试全过、无需第 2 轮」，与实际情况有两处偏差：

1. **性质偏差**：本报告是静态代码审查，不是自动化测试执行报告。CI 的实际测试门禁为 `pytest -m "not live_api"`，与本报告的 45 个审查项无对应关系。
2. **范围偏差**：CI 通过 `-m "not live_api"` 排除了 9 项依赖常驻后端服务的接口用例（`test_project_isolation.py` 8 项、`test_user_multi_project.py` 1 项），因此不存在「全部用例在 CI 中通过」的情形。当前口径为 33 项用例中 24 项在 CI 执行、9 项需本地手动执行，详见「零、当前自动化测试基线」。

### 10.2 本次改动清单

| 位置 | 改动 |
|------|------|
| 标题与页首 | 增加时效性声明，明确报告性质为静态审查、状态为历史归档 |
| 报告信息表 | 增加「报告性质」「时效状态」行；「测试轮次」限定为静态审查轮次 |
| 新增「零」章 | 补当前 CI 门禁范围、用例执行/排除统计、被排除用例清单与手动执行方式、对外口径要求 |
| 一、测试摘要 | 增加校准列，标注文件数等已失效数字；结论标题限定为「2026-07-10，历史」 |
| 2.3.2 环境变量检查 | 表格更新为当前 20 个变量，写明 `ZHIMOU_AI_API_KEY` 为规范名、`AI_API_KEY` 为兼容别名 |
| 5.2 非阻塞建议 | 增加「处置状态」列，标注 A1/A3/A5 已闭环、A2/A4 仍开放，并补 Pydantic V2 弃用告警技术债 |
| 六、智能路由判定 | 限定判定作用域，补 2026-07-11 发现源码 Bug 的反例；逐条标注已失效的判定依据 |
| 八、文件审查清单 | 加注当前实际规模，声明清单不可作为当前目录结构依据 |
| 九、结论 | 「通过全部 QA 测试验证」收敛为「通过本次静态代码审查的全部审查项」 |

### 10.3 未改动但需注意

- 报告正文第二章至第四章（导入一致性、ORM 模型、API 路由、类型对齐、日报状态机、AI 配置矩阵等）**未逐项重新验证**，仅保留基线期原文。若需引用其中具体结论，应对照当前代码复核。
- 本报告不再更新。后续各批次的验证结论以根目录 `更新记录.md` 对应条目的「验证」字段为准；如需新的完整 QA 报告，应另建文件而非续写本文件。

---

*— 报告结束（正文 2026-07-10，校准 2026-09-08）—*
