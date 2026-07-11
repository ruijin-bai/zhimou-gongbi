# 智眸·工笔 — 系统架构设计文档

| 文档信息 | 内容 |
|---------|------|
| 文档版本 | v2.0（生产级全栈架构） |
| 编制人 | 高见远（架构师） |
| 编制日期 | 2026 |
| 文档状态 | 初稿 |
| 技术栈 | FastAPI + SQLAlchemy + PostgreSQL 15 + React 18 + TypeScript + MUI 5 + Tailwind CSS 3 + ECharts 5 + Docker Compose |
| 项目代号 | zhimou_gongbi |
| 项目性质 | 2026年"人工智能+"创新大赛参赛作品 — **生产级系统**（力争一等奖） |

> **v2.0 变更说明**：项目方向从"纯前端演示原型"升级为"生产级全栈系统"。新增 FastAPI 后端、PostgreSQL 数据库、AI 多模型服务层（真实调用+降级）、JWT 认证、Docker Compose 部署。前端从 localStorage 改为 API 调用后端。

---

## Part A: 系统设计

### 1. 实现方案与框架选型

#### 1.1 整体架构

本项目为**全栈生产级系统**，采用前后端分离架构，Docker Compose 一键编排三服务（后端 + 前端 + 数据库）。

```
┌──────────────────────────────────────────────────────────────────┐
│                        Docker Compose                             │
│                                                                    │
│  ┌─────────────────┐  ┌──────────────────┐  ┌────────────────┐   │
│  │   Frontend       │  │    Backend        │  │  PostgreSQL 15 │   │
│  │   (Nginx:80)     │  │  (FastAPI:8000)   │  │   (PG:5432)    │   │
│  │                   │  │                    │  │                │   │
│  │  React 18 SPA    │──│  RESTful API      │──│  数据持久化     │   │
│  │  MUI + Tailwind  │  │  SQLAlchemy ORM   │  │  10张表         │   │
│  │  ECharts 5       │  │  Alembic 迁移      │  │                │   │
│  │  Axios + JWT     │  │  JWT 认证          │  └────────────────┘   │
│  │                   │  │  RBAC 权限         │           │            │
│  │  /api/* → proxy  │  │                    │           │            │
│  └─────────────────┘  │  ┌──────────────┐  │           │            │
│                       │  │ AI 服务层     │  │           │            │
│                       │  │ (多模型可配置) │  │           │            │
│                       │  │ GLM-4V/Qwen/  │  │           │            │
│                       │  │ GPT-4o/交融   │  │           │            │
│                       │  │ +规则引擎降级  │  │           │            │
│                       │  └──────────────┘  │           │            │
│                       │                    │           │            │
│                       │  ┌──────────────┐  │           │            │
│                       │  │ 文件存储层    │  │           │            │
│                       │  │ LocalFS      │──│ uploads/  │            │
│                       │  │ (可扩展MinIO) │  │ (持久卷)   │            │
│                       │  └──────────────┘  │           │            │
│                       └──────────────────┘           │            │
│                                │                       │            │
│                       ┌──────────────────┐            │            │
│                       │   .env 环境配置    │            │            │
│                       │  DATABASE_URL     │            │            │
│                       │  AI_PROVIDER      │            │            │
│                       │  AI_API_KEY       │            │            │
│                       │  JWT_SECRET       │            │            │
│                       └──────────────────┘            │            │
└──────────────────────────────────────────────────────────────────┘
```

#### 1.2 核心技术挑战与解决方案

| 挑战 | 解决方案 |
|------|---------|
| **AI 大模型多供应商可配置** | 后端 `ai/` 模块抽象统一接口 `AIRecognitionProvider`，通过环境变量 `AI_PROVIDER` 选择实现类（GLM-4V / Qwen-VL / GPT-4o / 交融），各实现封装该供应商 API 调用细节。`AIServiceFactory` 负责实例化 |
| **有 Key 真实调用 / 无 Key 降级** | 启动时 `AIServiceFactory.check_api_key()` 检测 `AI_API_KEY`：非空 → 真实调用对应 Provider；为空或调用异常 → 自动降级到 `RuleEngineProvider`（基于元数据 + 预置施工要素模板生成结果，标注 `source=rule_engine`）。降级自动触发且记录日志 |
| **真实影像存储** | `FileStorageService` 抽象存储层：默认 `LocalFileStorage`（本地 `uploads/{workpoint}/{date}/`），接口预留 MinIO/OSS 实现。上传时 Pillow 生成缩略图，exifread 提取 EXIF 元数据 |
| **JWT 无状态认证** | 登录签发 JWT（含 user_id, role, exp）；FastAPI `Depends` 依赖注入校验 Token；前端 Axios 拦截器自动携带 Authorization Header，401 时自动重定向登录 |
| **RBAC 角色权限** | 5 种角色（技术员/项目经理/管理层/资料员/管理员），后端 `core/permissions.py` 实现 API 级权限检查，前端按角色控制菜单可见性 |
| **数据真实持久化** | SQLAlchemy 2.0 async ORM 映射 10 张表到 PostgreSQL；Alembic 管理迁移；asyncpg 异步驱动；事务保证一致性 |
| **日报状态机** | `draft` → `pending_review` → `submitted`（可 `returned`），每次状态变更写入 `operation_logs` 审计表（操作人/时间/备注） |
| **影像识别性能** | 单张超时 60s；批量并发控制（信号量限 3-5 并发）；FastAPI BackgroundTasks 异步化（预留 Celery 扩展） |
| **可部署交付** | Docker Compose 编排 backend（Python+Uvicorn）+ frontend（Nginx）+ db（PostgreSQL 15）；`.env` 环境隔离；`/health` 健康检查 |

#### 1.3 框架与库选型理由

**后端（Python 3.11）：**

| 库 | 版本 | 选型理由 |
|----|------|---------|
| **FastAPI** | 0.109.0 | 异步高性能 Web 框架，自动生成 OpenAPI/Swagger 文档，依赖注入简洁 |
| **Uvicorn** | 0.27.0 | ASGI 服务器，配合 Gunicorn 用于生产部署 |
| **SQLAlchemy 2.0** | 2.0.25 | Python 生态最成熟 ORM，2.0 原生 async 支持 |
| **asyncpg** | 0.29.0 | PostgreSQL 异步驱动，高性能 |
| **Alembic** | 1.13.1 | SQLAlchemy 官方迁移工具，版本化管理数据库 schema |
| **Pydantic 2** | 2.5.3 | 数据验证与序列化，FastAPI 原生集成，性能比 v1 提升 5-10x |
| **python-jose** | 3.3.0 | JWT 编解码，支持 RS256/HS256 |
| **passlib** | 1.7.4 | 密码哈希（bcrypt），安全存储 |
| **Pillow** | 10.2.0 | 图片处理，缩略图生成 |
| **exifread** | 3.0.0 | EXIF 元数据提取（拍摄时间/GPS） |
| **httpx** | 0.26.0 | 异步 HTTP 客户端，调用 AI 大模型 API |
| **openpyxl** | 3.1.2 | Excel 导出 |
| **python-multipart** | 0.0.6 | multipart/form-data 解析（文件上传） |

**前端（React 18 + TypeScript）：**

| 库 | 版本 | 选型理由 |
|----|------|---------|
| **Vite** | ^5.1.0 | 极速冷启动 + HMR，TypeScript 零配置 |
| **React 18** | ^18.2.0 | 并发渲染，成熟生态 |
| **TypeScript** | ^5.3.0 | 类型安全，前后端类型对齐 |
| **MUI 5** | ^5.15.0 | 企业级组件库，深色主题完善 |
| **Tailwind CSS 3** | ^3.4.0 | 原子化 CSS，快速布局微调 |
| **React Router 6** | ^6.22.0 | SPA 路由，嵌套路由 |
| **Axios** | ^1.6.0 | HTTP 客户端，拦截器机制（JWT 携带/401 刷新） |
| **ECharts 5** | ^5.5.0 | 数据可视化（热力图/折线/柱状/饼图） |
| **echarts-for-react** | ^3.0.2 | ECharts React 封装 |
| **Framer Motion** | ^11.0.0 | 动画引擎（扫描动效/页面过渡） |
| **dayjs** | ^1.11.10 | 轻量日期处理（周/月聚合） |

#### 1.4 架构模式

- **后端**：分层架构（Controller-Service-Model）。API 路由层（`api/`）→ 业务服务层（`services/`）→ 数据模型层（`models/`）。AI 服务层独立抽象（`ai/`），通过工厂模式实现多供应商可配置。
- **前端**：Context + Hooks 模式。`AuthContext` 管理认证状态，`UIContext` 管理 UI 状态。API 客户端层（`api/`）封装所有后端调用，组件通过 Hooks 访问。
- **数据流**：前端 → Axios → 后端 API → Service → ORM → PostgreSQL。文件上传 → 后端 → 文件存储 + DB 元数据。

---

### 2. 文件列表

项目根目录 `zhimou_gongbi/`，分为 `backend/` 和 `frontend/` 两个子项目。

```
zhimou_gongbi/
├── docker-compose.yml                      # Docker Compose 编排（backend+frontend+db）
├── .env.example                            # 环境变量模板
│
├── backend/                                # ===== 后端（Python FastAPI） =====
│   ├── Dockerfile                          # 后端镜像构建
│   ├── requirements.txt                    # Python 依赖
│   ├── alembic.ini                         # Alembic 迁移配置
│   ├── seed.py                             # 种子数据初始化脚本
│   │
│   ├── alembic/
│   │   ├── env.py                          # Alembic 迁移环境
│   │   ├── script.py.mako                  # 迁移脚本模板
│   │   └── versions/
│   │       └── 001_initial.py              # 初始迁移（建10张表）
│   │
│   └── app/
│       ├── __init__.py
│       ├── main.py                         # FastAPI 应用入口（路由注册/中间件/异常处理）
│       ├── config.py                       # Pydantic Settings（读取.env环境变量）
│       ├── database.py                     # SQLAlchemy async engine + session
│       ├── dependencies.py                 # FastAPI 依赖注入（get_db/get_current_user）
│       │
│       ├── models/                         # SQLAlchemy ORM 模型
│       │   ├── __init__.py
│       │   ├── user.py                     # User 用户表
│       │   ├── workpoint.py                # Workpoint 工点表 + ConstructionPart 施工部位表
│       │   ├── image.py                    # SiteImage 影像表
│       │   ├── recognition.py              # RecognitionResult 识别结果表
│       │   ├── daily_log.py                # DailyLog 日报表 + DailyLogImage 关联表
│       │   ├── report.py                   # WeeklyReport 周报 + MonthlyReport 月报
│       │   └── operation_log.py            # OperationLog 操作审计日志表
│       │
│       ├── schemas/                        # Pydantic 请求/响应模型
│       │   ├── __init__.py
│       │   ├── common.py                   # 通用响应格式 {code, message, data} + 分页
│       │   ├── auth.py                     # 登录请求/Token响应
│       │   ├── user.py                     # 用户 CRUD schema
│       │   ├── workpoint.py                # 工点/部位 schema
│       │   ├── image.py                    # 影像 schema
│       │   ├── recognition.py              # 识别结果 schema
│       │   ├── daily_log.py                # 日报 schema
│       │   ├── report.py                   # 周月报 schema
│       │   └── dashboard.py                # 看板数据 schema
│       │
│       ├── api/                            # API 路由（Controller 层）
│       │   ├── __init__.py
│       │   ├── router.py                   # 主路由聚合（注册全部子路由）
│       │   ├── auth.py                     # /auth/login /auth/refresh /auth/me
│       │   ├── users.py                    # /users CRUD
│       │   ├── workpoints.py               # /workpoints CRUD + /parts
│       │   ├── images.py                   # /images upload/list/detail/file/thumbnail
│       │   ├── recognition.py              # /recognition recognize/results/status
│       │   ├── daily_logs.py               # /daily-logs CRUD + submit/approve/return
│       │   ├── reports.py                  # /reports weekly/monthly generate/CRUD/submit
│       │   ├── dashboard.py                # /dashboard kpi/heatmap/trend/input/issues
│       │   ├── export.py                   # /export PDF/Excel/ZIP
│       │   └── health.py                   # /health 健康检查
│       │
│       ├── services/                       # 业务逻辑层
│       │   ├── __init__.py
│       │   ├── auth_service.py             # JWT 生成/验证/密码哈希
│       │   ├── user_service.py             # 用户 CRUD + 启用禁用
│       │   ├── workpoint_service.py        # 工点/部位 CRUD
│       │   ├── image_service.py            # 影像上传/列表/详情/删除/溯源
│       │   ├── file_storage_service.py     # 文件存储抽象 + LocalFileStorage 实现
│       │   ├── recognition_service.py      # AI识别调度 + 结果管理 + 日报草稿生成
│       │   ├── daily_log_service.py        # 日报 CRUD + 状态流转 + 影像绑定
│       │   ├── report_service.py           # 周月报聚合生成 + 编辑提交
│       │   ├── dashboard_service.py        # 看板数据聚合查询
│       │   └── export_service.py           # PDF/Excel/ZIP 导出
│       │
│       ├── ai/                             # AI 多模型服务层
│       │   ├── __init__.py
│       │   ├── base_provider.py            # AIRecognitionProvider 抽象基类
│       │   ├── glm_provider.py             # 智谱 GLM-4V 实现
│       │   ├── qwen_provider.py            # 通义千问 VL 实现
│       │   ├── openai_provider.py          # OpenAI GPT-4o 实现
│       │   ├── jiaorong_provider.py        # 交融大模型实现
│       │   ├── rule_engine.py              # 规则引擎降级实现
│       │   └── factory.py                  # AIServiceFactory（读取环境变量选择Provider）
│       │
│       ├── core/                           # 核心安全与权限
│       │   ├── __init__.py
│       │   ├── security.py                 # JWT 工具（create_token/verify_token）
│       │   ├── permissions.py              # RBAC 权限装饰器/依赖
│       │   └── exceptions.py               # 自定义异常 + 全局异常处理器
│       │
│       └── utils/                          # 工具函数
│           ├── __init__.py
│           ├── exif.py                     # EXIF 元数据提取（Pillow/exifread）
│           ├── thumbnail.py                # 缩略图生成（Pillow）
│           └── date_utils.py               # 日期工具（周/月计算）
│
├── frontend/                               # ===== 前端（React + TypeScript） =====
│   ├── Dockerfile                          # 前端镜像构建（多阶段：node构建→nginx托管）
│   ├── nginx.conf                          # Nginx 配置（SPA路由 + /api反代）
│   ├── package.json                        # npm 依赖
│   ├── vite.config.ts                      # Vite 配置（代理/api→backend:8000）
│   ├── tsconfig.json
│   ├── tsconfig.node.json
│   ├── tailwind.config.ts
│   ├── postcss.config.js
│   ├── index.html
│   │
│   └── src/
│       ├── main.tsx                        # 应用入口（ThemeProvider + RouterProvider + AuthProvider）
│       ├── App.tsx                         # 路由定义 + ProtectedRoute 守卫
│       ├── vite-env.d.ts
│       │
│       ├── theme/
│       │   └── theme.ts                    # MUI 主题（工程蓝#1E6FFF/橙#FF8A00）
│       │
│       ├── types/
│       │   └── index.ts                    # TypeScript 类型定义（与后端 schema 对齐）
│       │
│       ├── api/                            # API 客户端层
│       │   ├── client.ts                   # Axios 实例 + 拦截器（JWT携带/401重定向）
│       │   ├── auth.ts                     # 认证 API（login/refresh/me）
│       │   ├── images.ts                   # 影像 API（upload/list/detail/file）
│       │   ├── recognition.ts              # 识别 API（recognize/results/status）
│       │   ├── dailyLogs.ts                # 日报 API（CRUD/submit/approve/return/bindImages）
│       │   ├── reports.ts                  # 报表 API（weekly/monthly generate/CRUD/submit）
│       │   ├── dashboard.ts                # 看板 API（kpi/heatmap/trend/input/issues）
│       │   ├── workpoints.ts               # 工点 API（CRUD/parts）
│       │   └── users.ts                    # 用户 API（CRUD/resetPassword）
│       │
│       ├── store/
│       │   ├── AuthContext.tsx             # 认证状态（token/user/role/login/logout）
│       │   └── UIContext.tsx               # UI 状态（sidebar/demoMode/demoStep）
│       │
│       ├── hooks/
│       │   ├── useAuth.ts                  # 认证 Hook（封装 AuthContext）
│       │   ├── useApi.ts                   # 通用 API Hook（loading/error/data状态管理）
│       │   └── useDemoMode.ts              # 演示模式 Hook
│       │
│       ├── utils/
│       │   ├── constants.ts                # 常量（状态标签/角色/导航项/颜色）
│       │   ├── dateUtils.ts                # 日期工具
│       │   └── format.ts                   # 格式化工具（文件大小/数字/日期）
│       │
│       ├── components/
│       │   ├── layout/
│       │   │   ├── MainLayout.tsx          # 应用外壳（TopBar+SideNav+Content）
│       │   │   ├── TopBar.tsx              # 顶栏（Logo+搜索+用户+退出）
│       │   │   ├── SideNav.tsx             # 左侧导航（按角色显示）
│       │   │   └── FloatingTodo.tsx        # 悬浮待办面板
│       │   │
│       │   ├── common/
│       │   │   ├── StatusBadge.tsx         # 状态标签
│       │   │   ├── KpiCard.tsx             # KPI 卡片
│       │   │   ├── ConfirmDialog.tsx       # 确认对话框
│       │   │   ├── EmptyState.tsx          # 空状态
│       │   │   ├── PageHeader.tsx          # 页面标题栏
│       │   │   └── LoadingOverlay.tsx      # 加载遮罩
│       │   │
│       │   ├── charts/
│       │   │   ├── SubmissionHeatmap.tsx   # 提交状态热力图
│       │   │   ├── ProgressTrend.tsx       # 进度趋势折线图
│       │   │   ├── InputBarChart.tsx       # 投入柱状图
│       │   │   └── ProblemPieChart.tsx     # 问题分布饼图
│       │   │
│       │   ├── image/
│       │   │   ├── ImageUploader.tsx       # 拖拽批量上传（真实文件+元数据）
│       │   │   ├── ImageGrid.tsx           # 缩略图网格+识别状态角标
│       │   │   ├── ImageDrawer.tsx         # 大图抽屉（元数据+识别摘要+操作）
│       │   │   └── ImageFilterBar.tsx      # 筛选条
│       │   │
│       │   ├── recognition/
│       │   │   ├── RecognitionWorkbench.tsx # 三栏工作台（核心演示页）
│       │   │   ├── ScanAnimation.tsx       # 扫描动效
│       │   │   ├── DetectionOverlay.tsx    # 检测框标注叠加
│       │   │   └── ResultCard.tsx          # 6类要素结果卡片（可编辑）
│       │   │
│       │   ├── dailyLog/
│       │   │   ├── DailyLogEditor.tsx      # 日报编辑器（左右分栏）
│       │   │   ├── DailyLogForm.tsx        # 日报表单（8栏目）
│       │   │   ├── DailyLogTable.tsx       # 日报列表表格
│       │   │   └── BoundImages.tsx         # 绑定影像缩略图列表
│       │   │
│       │   ├── report/
│       │   │   ├── PeriodSelector.tsx      # 周期选择器
│       │   │   ├── ReportPreview.tsx       # 报表预览
│       │   │   └── ReportEditor.tsx        # 报表编辑器
│       │   │
│       │   ├── workpoint/
│       │   │   ├── WorkpointCard.tsx       # 工点卡片
│       │   │   └── PartTree.tsx            # 施工部位结构树
│       │   │
│       │   └── demo/
│       │       ├── DemoGuide.tsx           # 分步引导气泡
│       │       └── DemoProvider.tsx        # 演示模式 Context
│       │
│       ├── pages/
│       │   ├── LoginPage.tsx               # 登录页
│       │   ├── DashboardPage.tsx           # 项目看板
│       │   ├── ImageCenterPage.tsx         # 影像中心
│       │   ├── RecognitionPage.tsx         # AI识别工作台
│       │   ├── DailyLogListPage.tsx        # 日报列表/复核
│       │   ├── DailyLogEditPage.tsx        # 日报编辑器
│       │   ├── ReportPage.tsx              # 周报月报
│       │   ├── WorkpointPage.tsx           # 工点管理
│       │   └── SettingsPage.tsx            # 系统设置
│       │
│       └── styles/
│           └── globals.css                 # 全局样式（Tailwind指令+动效关键帧）
```

**文件统计**：共约 **145 个文件**（后端 ~70 + 前端 ~73 + 根配置 2）。

---

### 3. 数据结构与接口（类图）

> 完整类图见 `docs/class-diagram.mermaid`，以下为嵌入式预览。

```mermaid
classDiagram
    class User {
        +UUID id
        +string username
        +string password_hash
        +string full_name
        +UserRole role
        +bool is_active
        +datetime created_at
    }
    class Workpoint {
        +UUID id
        +string name
        +string location
        +string manager
        +WorkpointStatus status
    }
    class ConstructionPart {
        +UUID id
        +UUID workpoint_id
        +string name
        +UUID parent_id
        +int level
    }
    class SiteImage {
        +UUID id
        +UUID workpoint_id
        +UUID part_id
        +string file_path
        +string thumbnail_path
        +datetime capture_time
        +CaptureMethod capture_method
        +RecognitionStatus recognition_status
        +UUID uploaded_by
        +json exif_data
    }
    class RecognitionResult {
        +UUID id
        +UUID image_id
        +string construction_part
        +string process
        +string personnel
        +string machinery
        +string materials
        +string completion_status
        +string issues
        +float confidence
        +RecognitionSource source
        +string ai_provider
        +json original_elements
    }
    class DailyLog {
        +UUID id
        +date date
        +UUID workpoint_id
        +string weather
        +string construction_part
        +string process
        +string personnel
        +string machinery
        +string materials
        +string completion
        +string issues
        +string next_day_plan
        +DailyLogStatus status
        +UUID created_by
        +int version
    }
    class WeeklyReport {
        +UUID id
        +date week_start
        +date week_end
        +UUID workpoint_id
        +string progress
        +string personnel_summary
        +string issues_summary
        +ReportStatus status
        +int version
    }
    class MonthlyReport {
        +UUID id
        +string month
        +UUID workpoint_id
        +string progress
        +string personnel_summary
        +ReportStatus status
        +int version
    }
    class OperationLog {
        +UUID id
        +string entity_type
        +UUID entity_id
        +string action
        +UUID operator_id
        +string remark
        +datetime created_at
    }
    class AIRecognitionProvider {
        <<abstract>>
        +async recognize(image_path, metadata) RecognitionResult
        +is_available() bool
    }
    class GLM4VProvider {
        +async recognize(image_path, metadata) RecognitionResult
    }
    class RuleEngineProvider {
        +async recognize(image_path, metadata) RecognitionResult
    }
    class AIServiceFactory {
        +create_provider() AIRecognitionProvider
        +get_active_provider() AIRecognitionProvider
        +check_api_key() bool
    }
    class AuthService {
        +login(username, password) TokenPair
        +verify_token(token) User
        +hash_password(pwd) string
    }
    class RecognitionService {
        +async recognize(image_id) RecognitionResult
        +async recognize_batch(image_ids) List
        +get_status() AIStatus
    }
    class DailyLogService {
        +create(data, user) DailyLog
        +submit(id, user) DailyLog
        +approve(id, user) DailyLog
        +return_log(id, reason, user) DailyLog
    }
    class FileStorageService {
        <<abstract>>
        +save_file(file, workpoint, date) FilePath
        +generate_thumbnail(file) string
    }
    class LocalFileStorage {
        +string upload_dir
        +save_file(file, workpoint, date) FilePath
    }

    User "1" --> "*" SiteImage : uploads
    User "1" --> "*" DailyLog : creates
    Workpoint "1" --> "*" ConstructionPart : has
    Workpoint "1" --> "*" SiteImage : has
    SiteImage "1" --> "0..1" RecognitionResult : produces
    DailyLog "*" --> "*" SiteImage : binds
    AIRecognitionProvider <|-- GLM4VProvider
    AIRecognitionProvider <|-- RuleEngineProvider
    AIServiceFactory --> AIRecognitionProvider : creates
    RecognitionService --> AIServiceFactory : uses
    FileStorageService <|-- LocalFileStorage
```

#### 3.1 数据库表设计（PostgreSQL）

| 表名 | 说明 | 关键字段 | 关系 |
|------|------|---------|------|
| `users` | 用户 | id, username(uniq), password_hash, full_name, role, is_active | → images, daily_logs, operation_logs |
| `workpoints` | 工点 | id, name, location, manager, status | → parts, images, daily_logs, reports |
| `construction_parts` | 施工部位 | id, workpoint_id(FK), name, parent_id(self-FK), level | → images |
| `site_images` | 影像 | id, workpoint_id(FK), part_id(FK), file_path, thumbnail_path, capture_time, capture_method, recognition_status, uploaded_by(FK), exif_data(JSONB) | → recognition_results |
| `recognition_results` | 识别结果 | id, image_id(FK,uniq), construction_part, process, personnel, machinery, materials, completion_status, issues, confidence, source, ai_provider, original_elements(JSONB) | 1:1 images |
| `daily_logs` | 日报 | id, date, workpoint_id(FK), weather, construction_part, process, personnel, machinery, materials, completion, issues, next_day_plan, status, created_by(FK), version | N:N images |
| `daily_log_images` | 日报-影像关联 | daily_log_id(FK), image_id(FK) | junction |
| `weekly_reports` | 周报 | id, week_start, week_end, workpoint_id(FK), progress, personnel_summary, machinery_summary, issues_summary, next_week_plan, status, version | → workpoints |
| `monthly_reports` | 月报 | id, month, workpoint_id(FK), progress, ..., status, version | → workpoints |
| `operation_logs` | 操作审计 | id, entity_type, entity_id, action, operator_id(FK), remark | 审计所有实体 |

#### 3.2 AI 服务层架构

```
AIServiceFactory（读取 AI_PROVIDER + AI_API_KEY 环境变量）
    │
    ├─ AI_API_KEY 非空 → 实例化对应 Provider
    │   ├─ glm-4v   → GLM4VProvider（智谱 GLM-4V API）
    │   ├─ qwen-vl  → QwenVLProvider（通义千问 VL API）
    │   ├─ gpt-4o   → OpenAIProvider（OpenAI GPT-4o API）
    │   └─ jiaorong → JiaorongProvider（交融大模型 API）
    │
    └─ AI_API_KEY 为空 或 Provider 调用异常
        └─ RuleEngineProvider（基于元数据+预置模板生成结果）
```

每个 Provider 实现统一接口：
```python
class AIRecognitionProvider(ABC):
    async def recognize(self, image_path: str, metadata: dict) -> RecognitionElements:
        """识别6类施工要素：施工部位/工序/人员/机械/材料/完成状态/现场问题"""
    def get_provider_name(self) -> str: ...
    def is_available(self) -> bool: ...
```

---

### 4. 程序调用流程（时序图）

> 完整时序图见 `docs/sequence-diagram.mermaid`，以下为核心流程嵌入式预览。

```mermaid
sequenceDiagram
    actor Tech as 技术员
    actor Mgr as 项目经理
    participant FE as 前端(React)
    participant BE as 后端(FastAPI)
    participant DB as PostgreSQL
    participant FS as 文件存储
    participant AI as AI服务层

    rect rgb(30, 111, 255, 0.08)
        Note over Tech,DB: 1. JWT登录
        Tech->>FE: 用户名/密码
        FE->>BE: POST /api/v1/auth/login
        BE->>DB: 查询用户+验证密码
        BE->>BE: 生成JWT(user_id,role,exp)
        BE-->>FE: {token, user}
    end

    rect rgb(255, 138, 0, 0.08)
        Note over Tech,FS: 2. 影像上传
        Tech->>FE: 拖拽≥10张照片
        FE->>BE: POST /images/upload (multipart+JWT)
        BE->>BE: EXIF解析+缩略图生成
        BE->>FS: 保存文件 uploads/{workpoint}/{date}/
        BE->>DB: INSERT site_images
        BE-->>FE: images[]
    end

    rect rgb(30, 111, 255, 0.08)
        Note over Tech,AI: 3. AI识别(真实/降级)
        Tech->>FE: 点击"开始识别"
        FE->>BE: POST /recognition/recognize-batch
        BE->>AI: recognize_batch(image_ids)
        alt 有API Key
            AI->>AI: 调用GLM-4V API(图片base64+Prompt)
            AI->>DB: INSERT results(source='ai')
        else 无Key/失败
            AI->>AI: 降级RuleEngine(元数据+模板)
            AI->>DB: INSERT results(source='rule_engine')
        end
        BE-->>FE: 6类要素结果
    end

    rect rgb(255, 138, 0, 0.08)
        Note over Tech,DB: 4. 日报生成→编辑→提交→复核
        Tech->>FE: "生成日报草稿"
        FE->>BE: POST /daily-logs (识别结果→模板映射)
        BE->>DB: INSERT daily_logs(status='draft')
        Tech->>FE: 编辑+提交
        FE->>BE: PATCH + POST /submit
        BE->>DB: status→pending_review + INSERT operation_logs
        Mgr->>FE: 复核通过
        FE->>BE: POST /approve
        BE->>DB: status→submitted
    end

    rect rgb(30, 111, 255, 0.08)
        Note over Mgr,DB: 5. 看板+周月报
        Mgr->>FE: 进入看板
        FE->>BE: GET /dashboard/kpi (DB实时聚合)
        BE-->>FE: 4类图表数据
        Mgr->>FE: 生成周报
        FE->>BE: POST /reports/weekly/generate
        BE->>DB: 聚合submitted日报→INSERT weekly_reports
        BE-->>FE: 周报草稿
    end
```

#### 4.1 关键流程说明

**流程1：JWT 登录认证**
1. 前端发送 `POST /api/v1/auth/login`（用户名+密码）
2. 后端 `AuthService` 查询 users 表，bcrypt 验证密码
3. 签发 JWT（含 user_id, role, exp=24h），返回 `{access_token, token_type}`
4. 前端存储 token 到 localStorage，Axios 拦截器自动携带 `Authorization: Bearer <token>`
5. 401 响应时自动清除 token 并重定向到 `/login`

**流程2：真实影像上传 + EXIF 提取**
1. 前端 `POST /api/v1/images/upload`（multipart/form-data + JWT）
2. 后端 `ImageService` 逐文件处理：exifread 提取拍摄时间/GPS → Pillow 生成缩略图 → `LocalFileStorage` 保存到 `uploads/{workpoint}/{date}/{uuid}.jpg`
3. INSERT `site_images`（元数据 + 文件路径 + EXIF JSONB）
4. 支持真实 JPG/PNG/MP4，单文件 ≤ 50MB，批量 ≥ 10 张

**流程3：AI 多模态识别（核心 — 真实调用 + 降级）**
1. 前端 `POST /api/v1/recognition/recognize-batch`（imageIds[]）
2. 后端 `RecognitionService` 调用 `AIServiceFactory.get_active_provider()`
3. **有 API Key**：对应 Provider 将图片 base64 + Prompt 发送至大模型 API，接收 6 类施工要素结构化结果 + 置信度，`source='ai'`
4. **无 API Key 或调用失败**：自动降级到 `RuleEngineProvider`，基于影像元数据（工点/部位/采集方式）+ 预置施工要素模板生成结果，`source='rule_engine'`
5. INSERT `recognition_results`，UPDATE `site_images.recognition_status = 'recognized'`
6. 前端三栏展示：真实 AI 结果显示置信度；规则引擎结果标注"规则引擎生成"

**流程4：日报生成 → 编辑 → 提交 → 复核（状态机）**
1. 识别结果 → 日报模板映射 → `POST /daily-logs` 创建草稿（status=draft）
2. 编辑器在线编辑 8 栏目 → `PATCH /daily-logs/{id}`（version+1）
3. 提交复核 → `POST /daily-logs/{id}/submit`（status: draft→pending_review）
4. 项目经理复核 → `POST /approve`（→submitted）或 `POST /return`（→returned + 退回原因）
5. 每次状态变更 INSERT `operation_logs`（审计留痕）

**流程5：周报/月报聚合**
1. `POST /reports/weekly/generate`（weekStart, workpointId）
2. 后端 SELECT 该自然周内所有 `submitted` 日报
3. 聚合：进度合并 / 投入合并 / 问题汇总 / 计划提取
4. INSERT `weekly_reports`（status=draft），可编辑后提交

---

### 5. 待明确事项与假设

| # | 待明确事项 | 当前假设 | 影响范围 |
|---|-----------|---------|---------|
| 1 | 智谱 GLM-4V API Key 是否已申请 | 假设尚未申请，降级机制必须完整可用 | AI 服务层、部署 |
| 2 | 交融大模型 API 对接文档 | 假设可获取，JiaorongProvider 预留接口框架 | ai/jiaorong_provider.py |
| 3 | 日报模板是否严格对齐公司标准 | 采用通用道路工程日报格式（8 栏目） | 模板映射、日报编辑器 |
| 4 | 异步任务队列选型 | 初期用 FastAPI BackgroundTasks，预留 Celery 扩展 | recognition_service.py |
| 5 | 文件存储扩展 | 本期 LocalFileStorage + 接口抽象，P2 扩展 MinIO | file_storage_service.py |
| 6 | 权限粒度 | API 级 + 菜单级，按钮级按需 | core/permissions.py |
| 7 | 多项目/多标段 | 本期单项目，数据模型预留 project_id 字段 | models/ |
| 8 | 部署服务器规格 | 假设 4C8G+，Docker Compose 单机部署 | docker-compose.yml |
| 9 | 影像数据合规 | 假设试点阶段使用授权影像，无特殊合规要求 | 影像上传 |
| 10 | PDF 导出方案 | 使用 reportlab 或 HTML→PDF 方案（避开 weasyprint 系统依赖） | export_service.py |

---

## Part B: 任务分解

### 6. 依赖包列表

#### 6.1 后端（backend/requirements.txt）

```
# Web 框架
fastapi==0.109.0
uvicorn[standard]==0.27.0
gunicorn==21.2.0

# 数据库
sqlalchemy[asyncio]==2.0.25
asyncpg==0.29.0
alembic==1.13.1

# 数据验证
pydantic==2.5.3
pydantic-settings==2.1.0

# 认证
python-jose[cryptography]==3.3.0
passlib[bcrypt]==1.7.4

# 文件处理
python-multipart==0.0.6
pillow==10.2.0
exifread==3.0.0

# HTTP 客户端（AI API 调用）
httpx==0.26.0

# 导出
openpyxl==3.1.2
reportlab==4.0.9

# 配置
python-dotenv==1.0.0
```

#### 6.2 前端（frontend/package.json dependencies）

```json
{
  "dependencies": {
    "react": "^18.2.0",
    "react-dom": "^18.2.0",
    "react-router-dom": "^6.22.0",
    "@mui/material": "^5.15.0",
    "@mui/icons-material": "^5.15.0",
    "@emotion/react": "^11.11.0",
    "@emotion/styled": "^11.11.0",
    "axios": "^1.6.0",
    "echarts": "^5.5.0",
    "echarts-for-react": "^3.0.2",
    "framer-motion": "^11.0.0",
    "dayjs": "^1.11.10"
  },
  "devDependencies": {
    "@types/react": "^18.2.0",
    "@types/react-dom": "^18.2.0",
    "@vitejs/plugin-react": "^4.2.0",
    "typescript": "^5.3.0",
    "vite": "^5.1.0",
    "tailwindcss": "^3.4.0",
    "postcss": "^8.4.0",
    "autoprefixer": "^10.4.0"
  }
}
```

---

### 7. 任务列表

> 遵循规则：最多 5 个任务，每任务 ≥3 文件，按功能模块分组，T01 为项目基础设施。

```json
[
  {
    "id": "T01",
    "name": "项目基础设施搭建（Docker + 后端骨架 + 前端骨架 + 主题）",
    "description": "创建项目根目录结构，编写 docker-compose.yml（backend+frontend+db 三服务编排）和 .env.example；搭建后端 FastAPI 骨架（main.py 应用入口、config.py 环境配置、database.py SQLAlchemy async engine+session、Dockerfile、requirements.txt、alembic 初始化）；搭建前端 Vite+React+TS 骨架（package.json、vite.config.ts 代理/api、tsconfig、tailwind、postcss、Dockerfile 多阶段构建、nginx.conf 反代、index.html、main.tsx 入口、App.tsx 路由骨架、theme.ts 深色主题工程蓝#1E6FFF/橙#FF8A00、globals.css 全局样式含动效关键帧）",
    "dependencies": [],
    "priority": "P0",
    "files": [
      "docker-compose.yml",
      ".env.example",
      "backend/Dockerfile",
      "backend/requirements.txt",
      "backend/alembic.ini",
      "backend/alembic/env.py",
      "backend/alembic/script.py.mako",
      "backend/app/__init__.py",
      "backend/app/main.py",
      "backend/app/config.py",
      "backend/app/database.py",
      "frontend/Dockerfile",
      "frontend/nginx.conf",
      "frontend/package.json",
      "frontend/vite.config.ts",
      "frontend/tsconfig.json",
      "frontend/tsconfig.node.json",
      "frontend/tailwind.config.ts",
      "frontend/postcss.config.js",
      "frontend/index.html",
      "frontend/src/main.tsx",
      "frontend/src/App.tsx",
      "frontend/src/vite-env.d.ts",
      "frontend/src/theme/theme.ts",
      "frontend/src/styles/globals.css"
    ]
  },
  {
    "id": "T02",
    "name": "后端完整实现（ORM模型 + Schemas + 服务层 + AI多模型服务层 + API路由 + 认证 + 工具 + 迁移 + 种子数据）",
    "description": "实现后端全部代码：(1) ORM模型层：10张表（users/workpoints/construction_parts/site_images/recognition_results/daily_logs/daily_log_images/weekly_reports/monthly_reports/operation_logs）SQLAlchemy模型+关系映射；(2) Pydantic Schemas：全部请求/响应模型+统一响应格式{code,message,data}+分页；(3) 服务层：AuthService(JWT生成/验证/bcrypt)、ImageService(上传/EXIF/缩略图/溯源)、FileStorageService(抽象+LocalFileStorage实现)、RecognitionService(识别调度+结果管理+日报草稿生成)、DailyLogService(CRUD+状态机+影像绑定)、ReportService(周月报聚合)、DashboardService(6类聚合查询)、ExportService(PDF/Excel/ZIP)、WorkpointService、UserService；(4) AI服务层：AIRecognitionProvider抽象基类+GLM4VProvider+QwenVLProvider+OpenAIProvider+JiaorongProvider+RuleEngineProvider降级+AIServiceFactory工厂(读环境变量)；(5) API路由层：全部RESTful端点(auth/users/workpoints/images/recognition/daily-logs/reports/dashboard/export/health)；(6) 核心安全：JWT工具+RBAC权限依赖+自定义异常处理；(7) 工具：EXIF提取/缩略图生成/日期工具；(8) Alembic初始迁移+种子数据脚本(3工点×5部位×15影像+预置用户+示例日报)",
    "dependencies": ["T01"],
    "priority": "P0",
    "files": [
      "backend/app/models/__init__.py",
      "backend/app/models/user.py",
      "backend/app/models/workpoint.py",
      "backend/app/models/image.py",
      "backend/app/models/recognition.py",
      "backend/app/models/daily_log.py",
      "backend/app/models/report.py",
      "backend/app/models/operation_log.py",
      "backend/app/schemas/__init__.py",
      "backend/app/schemas/common.py",
      "backend/app/schemas/auth.py",
      "backend/app/schemas/user.py",
      "backend/app/schemas/workpoint.py",
      "backend/app/schemas/image.py",
      "backend/app/schemas/recognition.py",
      "backend/app/schemas/daily_log.py",
      "backend/app/schemas/report.py",
      "backend/app/schemas/dashboard.py",
      "backend/app/services/__init__.py",
      "backend/app/services/auth_service.py",
      "backend/app/services/user_service.py",
      "backend/app/services/workpoint_service.py",
      "backend/app/services/image_service.py",
      "backend/app/services/file_storage_service.py",
      "backend/app/services/recognition_service.py",
      "backend/app/services/daily_log_service.py",
      "backend/app/services/report_service.py",
      "backend/app/services/dashboard_service.py",
      "backend/app/services/export_service.py",
      "backend/app/ai/__init__.py",
      "backend/app/ai/base_provider.py",
      "backend/app/ai/glm_provider.py",
      "backend/app/ai/qwen_provider.py",
      "backend/app/ai/openai_provider.py",
      "backend/app/ai/jiaorong_provider.py",
      "backend/app/ai/rule_engine.py",
      "backend/app/ai/factory.py",
      "backend/app/api/__init__.py",
      "backend/app/api/router.py",
      "backend/app/api/auth.py",
      "backend/app/api/users.py",
      "backend/app/api/workpoints.py",
      "backend/app/api/images.py",
      "backend/app/api/recognition.py",
      "backend/app/api/daily_logs.py",
      "backend/app/api/reports.py",
      "backend/app/api/dashboard.py",
      "backend/app/api/export.py",
      "backend/app/api/health.py",
      "backend/app/core/__init__.py",
      "backend/app/core/security.py",
      "backend/app/core/permissions.py",
      "backend/app/core/exceptions.py",
      "backend/app/utils/__init__.py",
      "backend/app/utils/exif.py",
      "backend/app/utils/thumbnail.py",
      "backend/app/utils/date_utils.py",
      "backend/app/dependencies.py",
      "backend/alembic/versions/001_initial.py",
      "backend/seed.py"
    ]
  },
  {
    "id": "T03",
    "name": "前端基础层（API客户端 + 类型定义 + 状态管理 + Hooks + 工具 + 布局外壳 + 通用组件 + 图表 + 演示模式）",
    "description": "实现前端基础架构：(1) TypeScript类型定义（与后端Pydantic schema对齐的全部实体类型+枚举）；(2) API客户端层：Axios实例+JWT拦截器(请求携带Token/401重定向登录)、8个API模块(auth/images/recognition/dailyLogs/reports/dashboard/workpoints/users)；(3) 状态管理：AuthContext(token/user/role/login/logout)、UIContext(sidebar/demoMode)；(4) Hooks：useAuth/useApi(loading/error/data通用状态)/useDemoMode；(5) 工具：constants(状态标签/角色/导航项)/dateUtils/format；(6) 布局外壳：MainLayout(TopBar+SideNav+Content+FloatingTodo)、TopBar(Logo+搜索+用户+退出)、SideNav(按角色显示7+菜单项)、FloatingTodo(悬浮待办)；(7) 通用组件：StatusBadge/KpiCard/ConfirmDialog/EmptyState/PageHeader/LoadingOverlay；(8) 图表：4类ECharts组件(提交热力图/进度趋势/投入柱状/问题饼图)；(9) 演示模式：DemoProvider+DemoGuide分步引导气泡",
    "dependencies": ["T01"],
    "priority": "P0",
    "files": [
      "frontend/src/types/index.ts",
      "frontend/src/api/client.ts",
      "frontend/src/api/auth.ts",
      "frontend/src/api/images.ts",
      "frontend/src/api/recognition.ts",
      "frontend/src/api/dailyLogs.ts",
      "frontend/src/api/reports.ts",
      "frontend/src/api/dashboard.ts",
      "frontend/src/api/workpoints.ts",
      "frontend/src/api/users.ts",
      "frontend/src/store/AuthContext.tsx",
      "frontend/src/store/UIContext.tsx",
      "frontend/src/hooks/useAuth.ts",
      "frontend/src/hooks/useApi.ts",
      "frontend/src/hooks/useDemoMode.ts",
      "frontend/src/utils/constants.ts",
      "frontend/src/utils/dateUtils.ts",
      "frontend/src/utils/format.ts",
      "frontend/src/components/layout/MainLayout.tsx",
      "frontend/src/components/layout/TopBar.tsx",
      "frontend/src/components/layout/SideNav.tsx",
      "frontend/src/components/layout/FloatingTodo.tsx",
      "frontend/src/components/common/StatusBadge.tsx",
      "frontend/src/components/common/KpiCard.tsx",
      "frontend/src/components/common/ConfirmDialog.tsx",
      "frontend/src/components/common/EmptyState.tsx",
      "frontend/src/components/common/PageHeader.tsx",
      "frontend/src/components/common/LoadingOverlay.tsx",
      "frontend/src/components/charts/SubmissionHeatmap.tsx",
      "frontend/src/components/charts/ProgressTrend.tsx",
      "frontend/src/components/charts/InputBarChart.tsx",
      "frontend/src/components/charts/ProblemPieChart.tsx",
      "frontend/src/components/demo/DemoGuide.tsx",
      "frontend/src/components/demo/DemoProvider.tsx"
    ]
  },
  {
    "id": "T04",
    "name": "前端核心业务组件（影像 + AI识别工作台 + 日报 + 报表 + 工点）",
    "description": "实现5大业务模块全部组件：(1) 影像模块：ImageUploader(拖拽批量上传真实文件+工点/部位选择+采集方式)、ImageGrid(缩略图网格+识别状态角标+分页)、ImageDrawer(大图抽屉+元数据+识别摘要+操作按钮)、ImageFilterBar(工点/部位/时间/采集方式/识别状态筛选)；(2) AI识别模块(核心演示)：RecognitionWorkbench(三栏布局：影像列表/大图+标注/6类要素卡片)、ScanAnimation(Framer Motion扫描线/粒子动效)、DetectionOverlay(检测框标注叠加)、ResultCard(6类要素可编辑卡片+来源标识AI/规则引擎+置信度)；(3) 日报模块：DailyLogEditor(左右分栏表单+绑定影像)、DailyLogForm(8栏目表单)、DailyLogTable(列表+状态Tab+行操作)、BoundImages(绑定影像缩略图+增删+溯源)；(4) 报表模块：PeriodSelector(周/月切换+日期+工点)、ReportPreview(分块预览)、ReportEditor(在线编辑+版本)；(5) 工点模块：WorkpointCard(工点信息卡片)、PartTree(施工部位结构树)",
    "dependencies": ["T01", "T03"],
    "priority": "P0",
    "files": [
      "frontend/src/components/image/ImageUploader.tsx",
      "frontend/src/components/image/ImageGrid.tsx",
      "frontend/src/components/image/ImageDrawer.tsx",
      "frontend/src/components/image/ImageFilterBar.tsx",
      "frontend/src/components/recognition/RecognitionWorkbench.tsx",
      "frontend/src/components/recognition/ScanAnimation.tsx",
      "frontend/src/components/recognition/DetectionOverlay.tsx",
      "frontend/src/components/recognition/ResultCard.tsx",
      "frontend/src/components/dailyLog/DailyLogEditor.tsx",
      "frontend/src/components/dailyLog/DailyLogForm.tsx",
      "frontend/src/components/dailyLog/DailyLogTable.tsx",
      "frontend/src/components/dailyLog/BoundImages.tsx",
      "frontend/src/components/report/PeriodSelector.tsx",
      "frontend/src/components/report/ReportPreview.tsx",
      "frontend/src/components/report/ReportEditor.tsx",
      "frontend/src/components/workpoint/WorkpointCard.tsx",
      "frontend/src/components/workpoint/PartTree.tsx"
    ]
  },
  {
    "id": "T05",
    "name": "前端页面集成 + 路由配置 + 全栈联调",
    "description": "实现9个页面组件，将T03/T04组件组合为完整页面，配置React Router路由表与ProtectedRoute守卫，完成App.tsx路由集成与Provider嵌套(AuthProvider+UIProvider+DemoProvider+ThemeProvider+RouterProvider)。页面包含：LoginPage(登录表单+JWT存储)、DashboardPage(4KPI+4图表+待办)、ImageCenterPage(筛选+网格+上传+抽屉)、RecognitionPage(三栏工作台+识别进度+生成日报)、DailyLogListPage(表格+状态Tab+行操作)、DailyLogEditPage(编辑器+操作栏)、ReportPage(周期选择+预览编辑+提交)、WorkpointPage(卡片+部位树)、SettingsPage(用户管理+重置数据)。实现页面间跳转(识别→日报编辑器带参、日报→溯源)。完成全栈联调：登录→上传→识别→日报→复核→周月报→看板→溯源闭环走查",
    "dependencies": ["T02", "T03", "T04"],
    "priority": "P0",
    "files": [
      "frontend/src/pages/LoginPage.tsx",
      "frontend/src/pages/DashboardPage.tsx",
      "frontend/src/pages/ImageCenterPage.tsx",
      "frontend/src/pages/RecognitionPage.tsx",
      "frontend/src/pages/DailyLogListPage.tsx",
      "frontend/src/pages/DailyLogEditPage.tsx",
      "frontend/src/pages/ReportPage.tsx",
      "frontend/src/pages/WorkpointPage.tsx",
      "frontend/src/pages/SettingsPage.tsx",
      "frontend/src/App.tsx"
    ]
  }
]
```

#### 任务概览表

| 任务ID | 任务名称 | 文件数 | 依赖 | 优先级 |
|--------|---------|--------|------|--------|
| T01 | 项目基础设施（Docker+后端骨架+前端骨架+主题） | 25 | — | P0 |
| T02 | 后端完整（ORM+Schemas+Services+AI+API+Auth+Utils+迁移+种子） | 59 | T01 | P0 |
| T03 | 前端基础层（API客户端+类型+Store+Hooks+布局+通用+图表+演示） | 34 | T01 | P0 |
| T04 | 前端业务组件（影像+AI识别+日报+报表+工点） | 17 | T01,T03 | P0 |
| T05 | 前端页面+路由+全栈联调 | 10 | T02,T03,T04 | P0 |

---

### 8. 共享知识（跨文件约定）

#### 8.1 命名规范

| 类别 | 规范 | 示例 |
|------|------|------|
| 后端文件 | snake_case | `daily_log_service.py` |
| 后端类 | PascalCase | `DailyLogService` |
| 后端函数 | snake_case | `generate_weekly_report` |
| 前端组件文件 | PascalCase | `DailyLogEditor.tsx` |
| 前端函数/API | camelCase | `fetchDailyLogs` |
| 前端类型/接口 | PascalCase | `DailyLog`, `RecognitionElements` |
| 数据库表 | snake_case 复数 | `daily_logs`, `site_images` |
| 数据库字段 | snake_case | `created_at`, `workpoint_id` |
| 枚举值 | lowercase | `draft`, `pending_review`, `rule_engine` |
| API 端点 | kebab-case | `/api/v1/daily-logs/{id}/submit` |

#### 8.2 API 约定

- **统一前缀**：`/api/v1`
- **统一响应格式**：`{ code: number, message: string, data: T }`
  - `code=200` 成功，`code=400` 客户端错误，`code=401` 未认证，`code=403` 无权限，`code=404` 未找到，`code=500` 服务器错误
- **鉴权**：除 `/auth/login` 和 `/health` 外，所有接口需 `Authorization: Bearer <JWT>` 头
- **分页**：`GET /xxx?page=1&page_size=20` → `{ items: [], total: number, page: number, page_size: number }`
- **日期格式**：ISO 8601（`YYYY-MM-DD` 日期，`YYYY-MM-DDTHH:mm:ss` 时间戳）

#### 8.3 前后端类型对齐

前端 `types/index.ts` 中的 TypeScript 接口必须与后端 `schemas/` 中的 Pydantic 模型字段名和类型完全对齐：

| 后端 Pydantic | 前端 TypeScript | 说明 |
|---------------|-----------------|------|
| `str` | `string` | 字符串 |
| `int` | `number` | 整数 |
| `float` | `number` | 浮点数 |
| `bool` | `boolean` | 布尔 |
| `datetime` | `string` | ISO 8601 字符串 |
| `date` | `string` | YYYY-MM-DD 字符串 |
| `UUID` | `string` | UUID 字符串 |
| `Optional[T]` | `T \| null` | 可空 |
| `List[T]` | `T[]` | 数组 |
| `dict` / `JSONB` | `Record<string, any>` | JSON 对象 |

#### 8.4 认证流程约定

```
登录 → POST /auth/login → { token, user } → localStorage.setItem('token', ...)
    ↓
每次请求 → Axios拦截器自动添加 Authorization: Bearer <token>
    ↓
401响应 → 清除token → 重定向 /login
    ↓
Token过期 → POST /auth/refresh → 新token（或直接重定向登录）
```

#### 8.5 日报状态机约定

```
draft ──submit──→ pending_review ──approve──→ submitted
  ↑                    │
  └──modify────────── returned ←──return──┘
```

- `draft` → 技术员可编辑/提交
- `pending_review` → 项目经理可审核通过/退回
- `submitted` → 最终状态，可溯源
- `returned` → 技术员修改后重新提交
- 每次状态变更写入 `operation_logs`（entity_type, entity_id, action, operator_id, remark）

#### 8.6 AI 降级机制约定

```
AIServiceFactory.get_active_provider()
    │
    ├─ AI_API_KEY 非空？
    │   ├─ 是 → 返回对应 Provider（GLM-4V/Qwen-VL/GPT-4o/交融）
    │   │        └─ Provider.recognize() 调用失败？
    │   │            └─ 是 → 自动降级到 RuleEngineProvider，记录警告日志
    │   └─ 否 → 返回 RuleEngineProvider
    │
    └─ RecognitionResult.source:
        ├─ 'ai' → 真实AI结果，显示置信度
        └─ 'rule_engine' → 降级结果，标注"规则引擎生成"
```

#### 8.7 Docker 部署约定

| 服务 | 镜像 | 端口 | 依赖 |
|------|------|------|------|
| `backend` | 自建（Python 3.11 + FastAPI + Uvicorn） | 8000 | db |
| `frontend` | 自建（Node 构建 → Nginx 托管） | 80 | backend |
| `db` | postgres:15 | 5432 | — |

- 后端启动时 Alembic 自动执行迁移
- 前端 Nginx 反向代理 `/api/*` → `backend:8000`
- `uploads/` 目录通过 volume 持久化
- `.env` 文件统一配置所有环境变量

#### 8.8 环境变量约定

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `DATABASE_URL` | PostgreSQL 连接串 | `postgresql://user:pass@db:5432/zhimou` |
| `AI_PROVIDER` | AI 供应商 | `glm-4v` |
| `AI_API_KEY` | AI API Key（空则降级） | `` |
| `AI_API_BASE_URL` | AI API 基础 URL（可选） | 各供应商默认 |
| `JWT_SECRET` | JWT 签名密钥 | 随机字符串 |
| `JWT_EXPIRE_HOURS` | Token 有效期 | `24` |
| `STORAGE_TYPE` | 存储类型 | `local` |
| `UPLOAD_DIR` | 上传目录 | `/app/uploads` |
| `MAX_UPLOAD_SIZE_MB` | 单文件大小限制 | `50` |
| `CORS_ORIGINS` | 允许的前端源 | `http://localhost` |

---

### 9. 任务依赖图

```mermaid
graph LR
    T01["T01: 项目基础设施<br/>Docker+后端骨架+前端骨架+主题<br/>25文件"]
    T02["T02: 后端完整<br/>ORM+Schemas+Services+AI+API+Auth<br/>59文件"]
    T03["T03: 前端基础层<br/>API客户端+类型+Store+布局+通用+图表<br/>34文件"]
    T04["T04: 前端业务组件<br/>影像+AI识别+日报+报表+工点<br/>17文件"]
    T05["T05: 前端页面+路由+联调<br/>9页面+App路由+全栈联调<br/>10文件"]

    T01 --> T02
    T01 --> T03
    T03 --> T04
    T02 --> T05
    T03 --> T05
    T04 --> T05

    style T01 fill:#1E6FFF,stroke:#1E6FFF,color:#fff
    style T02 fill:#FF8A00,stroke:#FF8A00,color:#fff
    style T03 fill:#1E6FFF,stroke:#1E6FFF,color:#fff
    style T04 fill:#FF8A00,stroke:#FF8A00,color:#fff
    style T05 fill:#00C853,stroke:#00C853,color:#fff
```

#### 依赖关系说明与并行策略

| 任务 | 依赖 | 可并行？ | 说明 |
|------|------|---------|------|
| T01 | — | 最先执行 | 搭建项目骨架，后端和前端各创建基本结构 |
| T02 | T01 | T02 与 T03 **可并行** | T01 完成后，后端(T02)和前端基础(T03)可同时开发 |
| T03 | T01 | T03 与 T02 **可并行** | 同上 |
| T04 | T01, T03 | T04 需等 T03 | 前端业务组件依赖前端基础层（API客户端/类型/通用组件） |
| T05 | T02, T03, T04 | 最后执行 | 页面集成需要后端API(T02) + 前端基础(T03) + 业务组件(T04) 全部就绪 |

**建议执行顺序**：
```
阶段1: T01（项目基础设施）
阶段2: T02（后端）‖ T03（前端基础）← 并行
阶段3: T04（前端业务组件）
阶段4: T05（页面集成+全栈联调）
```

**关键路径**：T01 → T03 → T04 → T05（前端路径）
**并行优化**：T02 与 T03 并行可节省约 30% 开发时间

---

## 附录：架构设计要点总结

### A1. AI 多模型服务层设计（核心创新点）

```
┌─────────────────────────────────────────────┐
│              AIServiceFactory                 │
│  读取 AI_PROVIDER + AI_API_KEY 环境变量        │
└──────────────────┬──────────────────────────┘
                   │
     ┌─────────────┴─────────────┐
     ▼                           ▼
┌──────────┐            ┌──────────────┐
│ 真实AI   │            │ RuleEngine   │
│ Provider │            │ (降级)        │
└────┬─────┘            └──────┬───────┘
     │                         │
     ├─ GLM4VProvider          ├─ 基于工点+部位元数据
     ├─ QwenVLProvider         ├─ 匹配预置施工要素模板
     ├─ OpenAIProvider         ├─ 生成6类要素结构化结果
     ├─ JiaorongProvider       ├─ source='rule_engine'
     │                         └─ 标注"规则引擎生成"
     └─ 调用失败 → 自动降级 ──→│
```

- **统一接口**：所有 Provider 实现 `AIRecognitionProvider` 抽象基类
- **真实调用**：图片 base64 + Prompt 发送至大模型 API，接收 6 类施工要素 + 置信度
- **自动降级**：无 Key 或调用异常时，自动切换 RuleEngineProvider，服务不中断
- **来源标识**：识别结果记录 `source` 字段（ai/rule_engine），前端差异化展示

### A2. 日报状态机设计

```
         submit                 approve
draft ──────────→ pending_review ──────────→ submitted
  ↑                    │
  │          return    │
  └────────────────────┘
     (附退回原因)
```

- 每次状态变更写入 `operation_logs` 表（审计留痕）
- `version` 字段记录编辑版本号
- API 级别权限控制：技术员可 submit，项目经理可 approve/return

### A3. 核心演示页设计（AI识别工作台）

```
┌──────────────────────────────────────────────────────────────┐
│  识别进度条 [████████████░░░░] 60%    [开始识别] [生成日报]    │
│  当前AI供应商: 智谱GLM-4V | 模式: 真实调用 | 置信度: 92%       │
├──────────┬────────────────────────┬──────────────────────────┤
│          │                        │                          │
│  影像列表  │    大图 + 检测框标注     │    识别结果卡片           │
│          │                        │                          │
│  [img1]● │   ┌──────────────┐     │  ▸ 施工部位: K15+200填方段 │
│  [img2]● │   │   扫描动效     │     │  ▸ 工序: 路基填筑碾压      │
│  [img3]○ │   │   ████████    │     │  ▸ 人员: 12人(填筑组)     │
│  [img4]○ │   │   检测框叠加   │     │  ▸ 机械: 压路机×2,挖掘机×1│
│  [img5]○ │   └──────────────┘     │  ▸ 材料: 碎石土 800m³     │
│          │                        │  ▸ 完成状态: 填筑至第3层   │
│  ●已识别  │   元数据: 工点/时间/方式  │  ▸ 现场问题: 无           │
│  ○待识别  │                        │    [逐项编辑]             │
│          │                        │    来源: AI识别(92%)       │
├──────────┴────────────────────────┴──────────────────────────┤
│                    底部操作栏：生成日报草稿                      │
└──────────────────────────────────────────────────────────────┘
```

### A4. 数据闭环全景

```
真实影像上传 ──→ AI真实识别 ──→ 日报草稿 ──→ 人工复核 ──→ 日报提交
(文件存储)        (多模型/降级)    (模板映射)   (状态机)     (PostgreSQL)
    ↑                                              │
    │                                              ↓
    │                                         周报/月报汇总
    │                                         (数据库聚合)
    │                                              │
    │                                              ↓
    └──── 影像溯源 ←──── 看板 ←──── 报表查询 ←──────┘
         (双向可查)    (ECharts)   (PDF/Excel导出)
```

---

*— 文档结束 —*
