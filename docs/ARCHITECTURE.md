# 智眸·工笔 — 系统架构设计文档

| 文档信息 | 内容 |
|---------|------|
| 文档版本 | **v3.0（生产级全栈架构）** |
| 编制人 | 高见远（架构师）/ 软件工坊 |
| 编制日期 | 2026-07-19 |
| 文档状态 | 现行有效（替代 v2.0），**部分内容已滞后**，见下方时效说明；最近校准 2026-09-08 |
| 技术栈 | FastAPI + SQLAlchemy 2.0(async) + PostgreSQL 15（生产）/ SQLite（本地开发）+ React 18 + TypeScript + MUI 5 + Tailwind CSS 3 + ECharts 5 + Docker Compose |
| 项目代号 | zhimou_gongbi |
| 项目性质 | 2026 年"人工智能+"创新大赛参赛作品 — **生产级系统**（力争一等奖） |

> **v3.0 变更说明（相对 v2.0）**：
> 1. 多项目管理落地：`Project` / `UserProjectLink` 实体 + 后端按归属 `project_id` 强制数据隔离（迁移 `002_project_isolation`）。
> 2. 工点管理重做：原独立 `ConstructionPart` 表废弃，改为 `Workpoint` **单一自引用多级树**（单位→分部→分项→检验批），并扩展进度/工程量/产值字段（迁移 `003_workpoint_tree`）。
> 3. AI 模型配置前端自助化：`system_config` 键值表 + `SystemConfigService`（Fernet 加密 Key）+ 启动从 DB 热同步。
> 4. 安全硬化（全检后）：CORS 显式化、统一安全响应头中间件、生产关 `/docs`、JWT `jti` 吊销、AI Key 加密落库、`.dockerignore`。
> 5. 前端视觉翻新：明亮工程台账风（主色 `#1565A0` / 强调 `#E07B39` / 底 `#F4F6F9`），去除 AI 感动效；影像识别合并进影像中心，系统设置拆分为三子页。

> **时效说明（2026-09-08 校准）**
>
> 本文正文对齐的是 2026-07-19 的代码状态。此后项目经历多轮迭代，以下内容**已滞后，正文尚未逐节改写**，引用时请以本说明和根目录 `更新记录.md` 为准：
>
> | 已滞后内容 | 当前实际 |
> |------|------|
> | 数据表「~13 张」 | **18 张**（新增日报模板与字段值、日报版本、识别任务、现场问题、周计划任务等） |
> | Alembic「当前 3 个版本」及第 8 节版本表 | **12 个版本**，且 `001_initial` / `002_project_isolation` / `003_workpoint_tree` 已被重整为 `001_full_schema` 基线 + 后续增量，旧文件名不再存在。清单见本文第 8 节（已更新） |
> | API 路由组「10 个」 | **17 个**（增加 projects、system、templates、issues、data-assets、production-cockpit、exceptions） |
> | 未覆盖的能力 | `/mobile/` 现场采集 PWA、现场问题闭环、识别任务台账与重试治理、数据资产中心、生产驾驶舱、异常处置、ZIP 证据包导出 |
> | 未覆盖的工程化改动（2026-09-08） | 后端权限点集中于 `app/core/permission_codes.py` 并由 `tests/test_permission_matrix.py` 自检；前端页面按路由 `React.lazy` + `manualChunks` 分包，并新增 `components/common/ErrorBoundary.tsx` 错误边界 |
>
> **端口约定**：本文架构图与部署章节的 `8000`/`80` 指 **Docker Compose 部署**口径（后端容器 8000、前端 Nginx 80、PostgreSQL 不对宿主机暴露）。**本地开发**口径不同：后端 `8001`、前端 `3000`、移动采集端 `3000/mobile/`。两者不可混用，详见 `README.md`。

---

## Part A: 系统设计

### 1. 整体架构

前后端分离，Docker Compose 编排三服务（前端 Nginx / 后端 FastAPI / 数据库）。本地开发可用 SQLite，生产用 PostgreSQL 15。

```
┌──────────────────────────────────────────────────────────────────┐
│                        Docker Compose / 本地开发                   │
│                                                                    │
│  ┌─────────────────┐  ┌──────────────────┐  ┌────────────────┐   │
│  │   Frontend       │  │    Backend        │  │  PostgreSQL 15 │   │
│  │   (Nginx:80)     │  │  (FastAPI:8000)   │  │   (PG:5432)    │   │
│  │                   │  │   /api/v1/*       │  │  生产持久化     │   │
│  │  React 18 SPA    │──│  RESTful API      │──│  18 张表       │   │
│  │  MUI5+Tailwind   │  │  SQLAlchemy ORM   │  │                │   │
│  │  ECharts 5       │  │  Alembic 迁移      │  │  ┌──────────┐ │   │
│  │  Axios + JWT     │  │  JWT 认证+RBAC     │  │  │ SQLite(本地)│ │   │
│  │  /api/* → proxy  │  │  项目隔离          │  │  └──────────┘ │   │
│  └─────────────────┘  │                    │  └────────────────┘   │
│                       │  ┌──────────────┐  │                       │
│                       │  │ AI 服务层     │  │                       │
│                       │  │ (多模型可配置) │  │                       │
│                       │  │ GLM-4V/Qwen/  │  │                       │
│                       │  │ GPT-4o/交融   │  │                       │
│                       │  └──────────────┘  │                       │
│                       │  ┌──────────────┐  │                       │
│                       │  │ SystemConfig  │  │  ← 前端自助配置 AI 参数 │
│                       │  │ (Fernet 加密) │  │                       │
│                       │  └──────────────┘  │                       │
│                       │  ┌──────────────┐  │                       │
│                       │  │ 文件存储层    │──│ uploads/ (本地卷)     │
│                       │  │ LocalFS      │  │                       │
│                       │  └──────────────┘  │                       │
│                       └──────────────────┘                       │
└──────────────────────────────────────────────────────────────────┘
```

### 2. 技术栈与选型

**后端（Python 3.11 / 本地可用 3.13）：**

| 库 | 版本（实际） | 选型理由 |
|----|------|---------|
| FastAPI | 0.109+ | 异步高性能，自动 OpenAPI，依赖注入 |
| Uvicorn | 0.27+ | ASGI 服务器 |
| SQLAlchemy 2.0 | 2.0.25 | 原生 async ORM |
| asyncpg / pymysql | — | PG 异步驱动（生产）；本地开发用 SQLite+aiosqlite |
| Alembic | 1.13+ | 迁移版本管理（截至 2026-09-08 共 12 个版本，见第 8 节） |
| Pydantic 2 | 2.5+ | 校验与序列化 |
| python-jose | 3.5.0 | JWT 编解码（HS256，支持 `jti` 吊销） |
| passlib[bcrypt] | 1.7.4 | 密码哈希 |
| **cryptography** | **49.0.0** | **AI Key 的 Fernet 对称加密落库** |
| Pillow / exifread | — | 缩略图 / EXIF 提取 |
| httpx | — | 异步调用 AI API |
| reportlab / openpyxl | — | PDF / Excel 导出 |
| python-multipart | — | 文件上传 |

**前端（React 18 + TypeScript）：**

| 库 | 版本 | 选型理由 |
|----|------|---------|
| Vite | ^5 | 极速冷启动 + HMR |
| React 18 / TypeScript 5 | ^18 / ^5.3 | 类型安全 |
| MUI 5 | ^5.15 | 企业级组件库（明亮主题 #1565A0/#E07B39） |
| Tailwind CSS 3 | ^3.4 | 原子化样式微调 |
| React Router 6 | ^6.22 | SPA 路由 + 路由级守卫 |
| Axios | ^1.6 | HTTP 客户端（JWT 拦截器 / 401 重定向 / Blob 鉴权） |
| ECharts 5 + echarts-for-react | ^5.5 | 看板可视化 |
| dayjs | ^1.11 | 日期/周月聚合 |

> 注：v2.0 中的 Framer Motion 扫描/粒子动效已随"去 AI 感"视觉翻新移除；当前 UI 为静态工程台账风格。

### 3. 核心子系统

#### 3.1 多项目管理与数据隔离
- `Project` 实体（含 `code` 唯一编码、`is_active` 生命周期开关、国家/位置/经理/起止日期）。
- `User.project_id` 单值归属 + `UserProjectLink` 多项目成员关联（新）。
- 后端在 Service/API 层通过 `assert_project_access()` / `effective_project_id` 注入，按登录用户归属项目强制过滤数据；非 admin 用户仅见自己项目的数据（迁移 `002`）。
- 删除项目默认拦截（有下挂数据返回 409 + 各表计数），`?force=true` 二次确认级联删；子表 FK 均 `ondelete=CASCADE` + `passive_deletes=True`。

#### 3.2 工点分部分项树（方案 A）
- `Workpoint` 改为**单一自引用实体**承载多级树：字段 `parent_id`（自引用 FK，`ondelete=CASCADE`）、`hierarchy_level`、`node_type`（unit/division/subdivision/inspection_batch）。
- 扩展施工属性：`start_date`、`planned_end_date`、`progress_percent`（形象进度%）、`quantity_value`+`quantity_unit`（工程量）、`output_value`（产值，元）。
- 原 `ConstructionPart` 表**废弃**：保留表结构与 ORM 类仅用于维持 `site_images.part_id` 外键完整性（`ON DELETE SET NULL`），已停止一切写入路径。
- 前端「工点管理」为「左树 + 右详情四分区」，修活 CRUD/树增删改/级联删除/状态切换，并联动下挂日报与影像。

#### 3.3 影像采集与 AI 识别
- 上传：拖拽批量 → `ImageUploader` 传 `project_id`（工点可选）→ 后端 EXIF 提取 + Pillow 缩略图 → 落本地 `uploads/{project|workpoint}/{date}/`。
- 识别：`RecognitionService` 调 `AIServiceFactory.get_active_provider()`，将图片 + 工点/部位元数据 Prompt 发给大模型，结构化返回 **6 类施工要素**（施工部位/工序/人员/机械/材料/完成状态/现场问题）+ 置信度，`source='ai'`。
- 影像中心三 Tab（上传/检索/识别）合并原独立识别页；图片鉴权由 `?t=` 改为 `fetch + Blob + Authorization`。

#### 3.4 日报状态机
`draft → pending_review → submitted`，可 `returned`（退回原因）；每次状态变更写 `operation_logs` 审计；`version` 字段记录编辑版本。

#### 3.5 周/月报聚合与 BOQ 产值
- `POST /reports/weekly|monthly/generate` 聚合该周期内 `submitted` 日报 → 插入 `weekly_reports` / `monthly_reports`（草稿可编辑后提交）。
- 工点树自带「工程量 + 产值」字段，支撑 BOQ 产值核算（月度累计、按分部分项汇总）。BOQ 清单经 `boq-import` 导入、`boq-preview` 预览、`boq-import-items` 入库，与工点树节点关联；产值汇总走 `GET /workpoints/output-value-summary`（合同产值 = 工点静态 `output_value` + 已完成产值 = 已批准日报 `daily_output_value` 求和）。
- 多项目维度：`UserProjectLink` 承载「用户 ↔ 项目」多对多授权，非 admin 用户由 `effective_project_id` 强制注入归属项目，越权统一 403。

#### 3.6 AI 模型配置（前端自助 + 加密 + 热同步）
- `SystemConfig` 键值表持久化 `provider / api_key / api_base_url / model`。
- 管理员在「系统管理 → 模型配置」卡片自助填写；`SystemConfigService` 用 **Fernet（cryptography 49.0.0）** 加密 `api_key` 落库，前端仅见脱敏后 4 位、不回显明文。
- `AIServiceFactory.sync_runtime_config()` 在**应用启动**时从 DB 读取并热更新 `settings`，无需重启即生效；空 key 不覆盖现有值。

#### 3.7 安全架构（全检后硬化，已落地项经代码核验）
| 维度 | 实现 | 落点 |
|------|------|------|
| 传输/响应头 | `X-Content-Type-Options` / `X-Frame-Options:DENY` / `Referrer-Policy` / `CSP` / HTTPS 下 `HSTS` | `main.py` 中间件 |
| CORS | 显式来源/方法/头白名单，**绝不 `*`**，保留 credentials | `main.py` |
| 文档暴露 | 生产（`DEBUG=false`）不挂载 `/docs`、`/redoc` | `main.py` |
| 认证 | JWT（HS256，含 `jti` 支持吊销）；bcrypt 密码哈希 | `core/security.py`、`api/auth.py` |
| 授权/隔离 | `require_permission` + `ROLE_PERMISSIONS` 角色权限矩阵（权限码统一在 `permission_codes.py`）+ `assert_project_access` 跨 API 强制；`tests/test_permission_matrix.py` 防漂移自检（写端点必须鉴权） | `core/permissions.py`、`core/permission_codes.py` + 各 router |
| 密钥存储 | AI Key Fernet 加密落 `system_config` | `services/system_config_service.py` |
| 部署 | `.dockerignore` 排除 `.workbuddy/`、`node_modules`、`venv`、`.env`、`*.db`、`*.log`，密钥不进镜像 | `zhimou_gongbi/.dockerignore` |

> **已知未落地项（全检发现，需在后续迭代补齐，不在当前代码中）**：
> - 登录失败限流（app 代码无 `Limiter`/计数实现）；
> - 外链抓取 SSRF 域名白名单（app 代码无 `ssrf`/`whitelist` 实现）。
>
> **已治理（2026-09-08 闭环）**：AI 调用失败时的规则引擎降级已彻底移除——`AIServiceFactory` 在无 Key / 调用失败时抛 `AIServiceUnavailable`，绝不伪造规则引擎/演示结果；识别来源仅接受 `ai`，模型未返回置信度时置 `None`（前端显示「未评估」），不编造置信度数字。

### 4. 数据结构（14 个模型文件 / 19 张业务表）

> 注：库中另存一张已废弃的 `construction_parts` 表（工点重建前的遗留，仅保留结构维持外键完整性，无写入路径）。

> 完整类图见 `docs/class-diagram.mermaid`。

```mermaid
classDiagram
    class User {
        +UUID id
        +string username (uniq)
        +string password_hash
        +string full_name
        +UserRole role
        +bool is_active
        +UUID project_id (单值归属, 可空)
    }
    class Project {
        +UUID id
        +string code (uniq)
        +string name
        +string country / location / manager
        +ProjectStatus status
        +bool is_active
        +date start_date
    }
    class UserProjectLink {
        +UUID id
        +UUID user_id (FK)
        +UUID project_id (FK)
    }
    class Workpoint {
        +UUID id
        +UUID project_id (FK)
        +string name
        +UUID parent_id (自引用, 可空)
        +int hierarchy_level
        +NodeType node_type
        +date start_date / planned_end_date
        +int progress_percent
        +numeric quantity_value / output_value
    }
    class ConstructionPart {
        <<deprecated>>
        +UUID id
        +UUID workpoint_id (FK)
        +string name
        +UUID parent_id
    }
    class SiteImage {
        +UUID id
        +UUID project_id (FK)
        +UUID workpoint_id (FK)
        +UUID part_id (FK→ConstructionPart, SET NULL)
        +string file_path / thumbnail_path
        +datetime capture_time
        +RecognitionStatus recognition_status
        +UUID uploaded_by
        +json exif_data
    }
    class RecognitionResult {
        +UUID id
        +UUID image_id (FK,uniq)
        +string construction_part / process / personnel / machinery / materials / completion_status / issues
        +float confidence
        +RecognitionSource source
        +string ai_provider
        +json original_elements
    }
    class DailyLog {
        +UUID id
        +date date
        +UUID project_id (FK)
        +UUID workpoint_id (FK)
        +8 栏目字段
        +DailyLogStatus status
        +UUID created_by
        +int version
    }
    class WeeklyReport {
        +UUID id
        +date week_start / week_end
        +UUID project_id (FK)
        +UUID workpoint_id (FK)
        +ReportStatus status
    }
    class MonthlyReport {
        +UUID id
        +string month
        +UUID project_id (FK)
        +UUID workpoint_id (FK)
        +ReportStatus status
    }
    class OperationLog {
        +UUID id
        +string entity_type / entity_id / action
        +UUID operator_id
        +string remark
    }
    class SystemConfig {
        +UUID id
        +string key (uniq)
        +text value (Fernet 加密: api_key)
        +datetime updated_at
    }
    class AIRecognitionProvider {
        <<abstract>>
        +async recognize(image_path, metadata)
    }

    User "1" --> "*" SiteImage : uploads
    User "1" --> "*" DailyLog : creates
    User "1" --> "*" UserProjectLink
    Project "1" --> "*" UserProjectLink
    Project "1" --> "*" Workpoint : 树根/子
    Workpoint "1" --> "*" Workpoint : parent/children(自引用)
    Project "1" --> "*" SiteImage
    Workpoint "1" --> "*" SiteImage
    SiteImage "1" --> "0..1" RecognitionResult
    DailyLog "*" --> "*" SiteImage : binds
    SystemConfig ..> AIRecognitionProvider : 配置驱动
```

| 表名 | 说明 | 关键字段 | 关系 |
|------|------|---------|------|
| `users` | 用户 | username(uniq), password_hash, role, is_active, **project_id**(单值归属) | → images, daily_logs, operation_logs, user_project_links |
| `projects` | 项目 | code(uniq), name, status, **is_active**, start_date | → workpoints, images, reports, links |
| `user_project_links` | 用户-项目多对多 | user_id(FK), project_id(FK) | junction |
| `workpoints` | 工点（自引用树） | project_id(FK), **parent_id**(自引用), hierarchy_level, node_type, progress_percent, quantity_value, output_value | → images, daily_logs, reports |
| `construction_parts` | **@deprecated** 施工部位 | workpoint_id(FK), parent_id(自引用), level | 仅维持 site_images.part_id 外键 |
| `site_images` | 影像 | project_id(FK), workpoint_id(FK), part_id(FK→废弃表 SET NULL), file_path, thumbnail_path, exif_data(JSONB) | → recognition_results |
| `recognition_results` | 识别结果 | image_id(FK,uniq), 6 要素, confidence, **source**, ai_provider | 1:1 images |
| `daily_logs` | 日报 | project_id(FK), workpoint_id(FK), 8 栏目, status, version | N:N images |
| `daily_log_images` | 日报-影像关联 | daily_log_id(FK), image_id(FK) | junction |
| `weekly_reports` | 周报 | project_id(FK), workpoint_id(FK), status | → workpoints |
| `monthly_reports` | 月报 | project_id(FK), workpoint_id(FK), status | → workpoints |
| `operation_logs` | 操作审计 | entity_type, entity_id, action, operator_id | 审计所有实体 |
| `system_config` | 系统配置(k-v) | key(uniq), value(**Fernet 加密 api_key**) | 驱动 AI 服务层 |

### 5. 接口与关键流程

**统一约定**：前缀 `/api/v1`；响应 `{code,message,data}`；除 `/auth/login`、`/health` 外需 `Authorization: Bearer <JWT>`；分页 `?page&page_size`。

**路由模块（当前 13 个）**：`auth` / `users` / `projects` / `workpoints` / `images` / `recognition` / `daily_logs` / `reports` / `dashboard` / `export` / `system_config` / `health` + 聚合路由 `router.py`。

**核心流程**：
1. **登录**：`POST /auth/login` → bcrypt 验密 → 签发 JWT（user_id, role, exp, **jti**）→ 前端存 localStorage，Axios 拦截器携带；401 清 token 重定向登录。
2. **影像上传**：`POST /images/upload`（multipart+JWT，工点可选）→ EXIF+缩略图 → 落盘 + 写 `site_images`（带 `project_id`）。
3. **AI 识别**：`POST /recognition/recognize-batch` → `RecognitionService` → Provider(base64+Prompt) → 写 `recognition_results`（`source='ai'`）+ `site_images` 置 `recognized`。失败时按配置降级规则引擎。
4. **日报闭环**：识别结果→模板映射→`POST /daily-logs`(draft)→`submit`→`approve|return`→写 `operation_logs`。
5. **周月报/产值**：`/reports/{weekly,monthly}/generate` 聚合 submitted 日报；工点树工程量/产值字段支撑 BOQ 核算。
6. **看板**：`GET /dashboard/kpi|heatmap|trend|input|issues` 实时聚合（DB 查询，非伪造常量）。

### 6. 部署

| 服务 | 镜像 | 端口 | 依赖 |
|------|------|------|------|
| `backend` | Python 3.11 + FastAPI + Uvicorn | 8000 | db |
| `frontend` | Node 构建 → Nginx | 80 | backend |
| `db` | postgres:15 | 5432 | — |

- 后端启动 Alembic 自动迁移（当前 3 版本：001 初始 / 002 项目隔离 / 003 工点树）；并 `init_db()` + 种子（首次）。
- 前端 Nginx 反代 `/api/*` → `backend:8000`；`uploads/` 卷持久化。
- **`.dockerignore`** 防止 `.workbuddy/`、`node_modules`、`venv`、`.env`、`*.db`、`*.log` 进入镜像。
- `.env` 集中配置（含 `JWT_SECRET` 应强随机、`CORS_ORIGINS` 显式来源、`AI_PROVIDER` 默认 `jiaorong`）。

---

## Part B: 工程约定与依赖

### 7. 共享约定

- **命名**：后端 snake_case 文件/函数、PascalCase 类；前端 PascalCase 组件、camelCase 函数/API；表 snake_case 复数；枚举 lowercase；端点 kebab-case。
- **前后端类型对齐**：`frontend/src/types/index.ts` 与 `backend/app/schemas/*` 字段名/类型一致（str→string, UUID→string, JSONB→Record, datetime→ISO8601 字符串）。
- **AI 配置加载**：启动 `AIServiceFactory.sync_runtime_config()` 从 `system_config` 同步；无 key → 降级规则引擎（生产应配置真实 key）。
- **日报状态机**：`draft→pending_review→submitted`，可 `returned`；每次变更写审计。

### 8. Alembic 迁移版本（2026-09-08 更新，共 12 个）

原 v3.0 列出的 `001_initial` / `002_project_isolation` / `003_workpoint_tree` 已被重整：`001_full_schema` 作为与 ORM 模型对齐的全量基线，项目隔离与工点树结构并入基线，后续按增量编号。当前清单：

| 版本 | 内容 |
|------|------|
| `001_full_schema` | 基线迁移，与当前 ORM 模型全量对齐（含 `projects` / `user_project_links` 与 `workpoints` 自引用树） |
| `002_template` | 日报模板表 `daily_log_templates` |
| `003_unit_price` | `workpoints.unit_price`（BOQ 认价，产值 = 工程量 × 单价） |
| `004_issue` | 现场问题表 `issues`（责任 / 期限 / 状态） |
| `005_approval` | 日报审批签名列 + 历史版本表 |
| `006_normalize` | 数据规范化：文件字节数、识别标记升列 |
| `007_crew` | `daily_logs.crew`（分包 / 班组维度） |
| `008_information_assets` | 日报模板字段版本与结构化信息资产；UUID 列按数据库方言生成（2026-08-23 修复 PostgreSQL 兼容） |
| `009_recognition_jobs` | AI 识别任务台账 |
| `010_production_cockpit` | 计划兑现（生产驾驶舱）任务 |
| `011_issue_closure` | 问题闭环：风险分级、管控措施、整改前后影像与作废状态 |
| `012_recognition_job_governance` | 识别任务治理：重试链、尝试次数、供应商费用字段 |

CI 在 PostgreSQL 15 上执行 `alembic upgrade head` 作为全量迁移门禁。

### 9. 目录结构（要点）

```
zhimou_gongbi/
├── docker-compose.yml · .env.example · .dockerignore
├── backend/
│   ├── app/
│   │   ├── main.py                 # 入口：路由/安全头中间件/CORS/生命周期(建表+种子+AI同步)
│   │   ├── config.py · database.py · dependencies.py
│   │   ├── models/                 # user, project, user_project_link, workpoint(+ConstructionPart deprecated),
│   │   │                           #   image, recognition, daily_log, report, operation_log, system_config
│   │   ├── schemas/ · api/          # 13 路由模块（见 §5）
│   │   ├── services/               # auth/user/workpoint/image/file_storage/recognition/
│   │   │                           #   daily_log/report/dashboard/export + system_config_service(Fernet)
│   │   ├── ai/                     # base_provider + glm/qwen/openai/jiaorong + factory(热同步)
│   │   └── core/                   # security(JWT+jti) · permissions(assert_project_access/require_*) · exceptions
│   ├── alembic/versions/           # 001/002/003
│   └── seed.py
└── frontend/
    └── src/
        ├── theme/theme.ts          # MUI 明亮主题 #1565A0 / #E07B39 / #F4F6F9
        ├── api/                     # client(auth拦截+Blob鉴权) + auth/images/recognition/dailyLogs/
        │                           #   reports/dashboard/workpoints/users/projects/aiConfig
        ├── store/                   # AuthContext(含 try/catch) + ProjectContext(切换重载隔离)
        ├── components/              # layout / common / charts / image / recognition / dailyLog / report / workpoint
        └── pages/                   # Login / Dashboard / ImageCenter(含识别) / DailyLogList|Edit /
                                      #   Report / Workpoint / Settings(users|projects|ai-model 三子页)
```

### 10. 相关文档索引

- 需求基线：`docs/PRD.md`；质量报告：`docs/QA_REPORT.md`；移动采集说明：`docs/MOBILE_CAPTURE.md`
- 类图 / 时序图：`docs/class-diagram.mermaid`、`docs/sequence-diagram.mermaid`
- BOQ 业务参考：`docs/boq_sample_lot2_analysis.md`
- 产品演进与迭代规划：`deliverables/`（产品专家团评估、迭代规划、初选规划对比、产品演进全景图）

---

*— 文档结束（v3.1：2026-09-08 校准时效说明、迁移数与迁移清单，并修正数据结构表数、移除规则引擎降级表述、合并已删增量文档的 BOQ/多项目要点）—*
