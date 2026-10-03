# 智眸·工笔

> 本文档修订日期：2026-10-03；当前 GitHub 基线为 R27 最新已验收源码与两人协作配置。

智眸·工笔是一套面向施工现场的影像证据与施工信息闭环平台。系统将现场采集、AI 识别、人工确认、施工日报、问题销项、周月报和管理看板连接在同一项目数据链中。

**两人同时开发（2026-10-03）请从 [实操协作入口](docs/collaboration/README.md) 开始。** 当前竞赛新成果使用 `main`；协作脚本固定 Node 24、独立 PostgreSQL、个人配置与明确后台端口。下方旧快速体验入口不作为本轮协作启动方式。

## 核心能力

- Web 管理端与 `/mobile/` 现场采集 PWA，共用账号、项目权限和分部分项树。
- 原始影像归档、识别任务与人工确认结果可追溯。
- 日报、问题整改、周月报及证据包围绕同一工程数据生成。
- FastAPI + SQLAlchemy + Alembic 后端，React + TypeScript + Vite 前端。
- 后端权限点集中定义于 `app/core/permission_codes.py`，并由 `tests/test_permission_matrix.py` 做权限矩阵自检。
- 前端页面按路由 `React.lazy` 分包，并由 `components/common/ErrorBoundary.tsx` 统一兜住渲染异常。
- 支持 SQLite 本地开发和 PostgreSQL + Docker Compose 部署。

## 仓库结构

```text
.
├─ docs/                    产品、架构、移动端与 QA 文档
├─ deliverables/            产品评估与迭代规划
├─ zhimou_gongbi/
│  ├─ backend/              FastAPI、迁移、种子与测试
│  ├─ frontend/             Web 端与移动采集端
│  ├─ docker-compose.yml
│  ├─ .env.example          环境变量模板（唯一权威变量清单）
│  └─ CHANGELOG.md          已并入根目录 更新记录.md，仅保留指向说明
└─ 更新记录.md              项目唯一权威变更日志（日期倒序）
```

数据库、上传原图、备份、日志、依赖目录和单次业务数据修复脚本只保留在本地，不进入 Git。

变更记录只写入根目录 `更新记录.md`，不要再向 `zhimou_gongbi/CHANGELOG.md` 追加内容。

## 本地开发

要求：Python 3.11 或 3.12、Node.js 24 LTS、npm。CI 使用 Python 3.11 与 Node.js 24；两人协作按上方实操入口启动。

1. 复制 `zhimou_gongbi/.env.example` 为 `zhimou_gongbi/backend/.env`，设置随机 `ZHIMOU_JWT_SECRET`。本地快速体验可增加：

   ```env
   DATABASE_URL=sqlite+aiosqlite:///./zhimou.db
   INITIAL_ADMIN_PASSWORD=your-local-admin-password
   UPLOAD_DIR=./uploads
   DEBUG=true
   ```

   **环境变量命名约定**（详见 `.env.example` 注释）：

   | 变量 | 状态 | 说明 |
   |------|------|------|
   | `ZHIMOU_AI_API_KEY` | 规范名 | AI 密钥请填这一个 |
   | `AI_API_KEY` | 兼容别名 | 仅为兼容历史 `.env` 保留；与规范名同时存在时，`ZHIMOU_AI_API_KEY` 优先生效 |
   | `ZHIMOU_JWT_SECRET` | 规范名，必填 | 缺失时后端启动直接失败；兼容旧名 `JWT_SECRET` |
   | `ZHIMOU_ENCRYPTION_KEY` | 可选，生产必填 | 加密数据库中存储的 AI Key。留空时后端用 `ZHIMOU_JWT_SECRET` 派生并在启动日志告警，该降级仅限开发环境；兼容旧名 `ENCRYPTION_KEY` |

   两个 AI 密钥变量不要同时填写，避免部署人员误判实际生效值。`ZHIMOU_AI_API_KEY` 与 `AI_API_KEY` 均为空时，影像识别会明确提示未配置，不产生伪造结论。

2. 启动后端：

   ```powershell
   cd zhimou_gongbi/backend
   py -3.11 -m venv venv
   .\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
   .\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
   ```

   SQLite 开发模式由应用首次启动时创建当前表结构并自动执行种子初始化，不执行 Alembic；PostgreSQL 部署在启动前执行 `alembic upgrade head` 和 `python seed.py`。

3. 启动前端：

   ```powershell
   cd zhimou_gongbi/frontend
   npm ci
   npm run dev
   ```

浏览器访问 `http://localhost:3000`；移动采集端为 `http://localhost:3000/mobile/`。GPS、离线安装和 Service Worker 的完整能力需要 HTTPS。

**本地开发端口约定**：后端 `8001`、前端 `3000`、移动采集端 `3000/mobile/`。后端端口固定为 8001，用于避免本机遗留 8000 服务导致请求落到不同数据源；前端代理目标可用 `VITE_API_PROXY_TARGET` 覆盖。Docker Compose 部署的端口不同，见下文。

## 验证

```powershell
cd zhimou_gongbi/frontend
npm run lint
npm run build

cd ../backend
.\venv\Scripts\python.exe -m pytest -m "not live_api" -p no:cacheprovider
```

上述后端命令即 CI 的门禁范围。截至 2026-09-08，用例总数 33 项，其中 **24 项**参与该命令，**9 项**因带 `live_api` 标记被 deselect。带标记的两个文件为 `tests/test_project_isolation.py` 和 `tests/test_user_multi_project.py`（模块级 `pytestmark`，整文件排除）。

`live_api` 测试会对运行中的种子化后端执行真实 HTTP 写入与清理，默认地址为 `http://localhost:8001/api/v1`。因依赖常驻服务，CI 不执行，需本地手动运行，且仅在隔离的开发数据库上运行：

```powershell
$env:ZHIMOU_API_BASE="http://localhost:8001/api/v1"
.\venv\Scripts\python.exe -m pytest -m live_api -p no:cacheprovider
```

CI（`.github/workflows/ci.yml`）另在 PostgreSQL 15 上执行 `alembic upgrade head` 全量迁移门禁。

## Docker Compose

在 `zhimou_gongbi` 目录准备 `.env`，首次启动至少设置 `POSTGRES_PASSWORD`、`ZHIMOU_JWT_SECRET` 和 `INITIAL_ADMIN_PASSWORD`，然后运行：

```powershell
docker compose up --build
```

Compose 的端口与本地开发不同：后端映射 `8000:8000`，前端经 Nginx 映射 `80:80`，PostgreSQL 不向宿主机暴露、仅容器内网访问。

## 安全与数据边界

- 不要提交 `.env`、数据库、上传文件、备份或真实 AI Key。
- 默认不会创建弱口令演示账号；首次部署使用 `INITIAL_ADMIN_PASSWORD`，初始化后从环境中移除。
- `seed_demo.py` 及固定测试凭据只用于隔离演示/自动化测试环境。
- 当前仓库未附加开源许可证；公开发布前由仓库所有者确定授权方式。

## 文档索引

| 文档 | 说明 |
|------|------|
| [更新记录.md](更新记录.md) | 项目唯一权威变更日志，日期倒序 |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 总体架构 v3.1，文首附时效说明 |
| [docs/PRD.md](docs/PRD.md) | 产品需求 v2.0 需求基线，文首附时效说明 |
| [docs/MOBILE_CAPTURE.md](docs/MOBILE_CAPTURE.md) | 移动采集端入口、数据契约与 HTTPS 要求 |
| [docs/QA_REPORT.md](docs/QA_REPORT.md) | 2026-07-10 基线期静态代码审查报告，**历史归档**；当前测试口径见其「零、当前自动化测试基线」一节 |

> 各增量批次（多项目、BOQ 产值、工点重建、项目管理）的过程设计稿已于 2026-09-08 归档删除，关键设计决策沉淀在 `更新记录.md`，功能现状见 `ARCHITECTURE.md` 与 `PRD.md`。

---

## 部署（生产）

目标：一台干净机器照文档即可部署、升级、备份、恢复。**完整步骤见 `docs/部署手册.md`。**

| 内容 | 位置 / 命令 |
|---|---|
| 生产编排 | `docker-compose.prod.yml`（PG15 + backend + nginx 前端；持久卷；readiness 健康检查） |
| 启动入口 | `backend/entrypoint.prod.sh`（等 DB → `alembic upgrade head` → 失败即停 → 启动，单 worker） |
| 环境变量模板 | `.env.prod.example`（只含变量名与安全说明，真实密钥不入库） |
| 备份 | `bash tools/backup.sh`（PG custom dump + 上传影像 + 配置 + sha256 + manifest，保留 14 份） |
| 恢复 | `bash tools/restore.sh <dump> <目标库>`（默认拒绝覆盖正式库；演练用 disposable 库） |
| 定时备份 | `tools/backup-cron.sh`（crontab 示例见部署手册第 3 节） |
| 密钥扫描 | `bash tools/secret-scan.sh`（CI / pre-commit 同款；规则见 `.gitleaks.toml`） |

快速开始（首次部署）：

```bash
cd zhimou_gongbi
cp .env.prod.example .env.prod        # 需填：ZHIMOU_JWT_SECRET 与 ZHIMOU_ENCRYPTION_KEY（各用 openssl rand -hex 32 生成）、POSTGRES_PASSWORD、INITIAL_ADMIN_PASSWORD（空库首启建管理员，缺了拒绝启动）
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
curl -s http://localhost/api/v1/health/readiness
```

> 空库首启只写入 admin 账号与全局默认日报模板，**不会**灌入 4 个演示项目/影像
> （`SEED_DEMO_DATA` 默认 false；开发态 SQLite 不受影响）。见 `docs/部署手册.md` §1。
>
> 升级/重启一律 `docker compose ... down`（**不带 `-v`**）：`-v` 会删除数据卷（=删库 + 删上传影像）。

**已知部署限制**（如实记录）：backend 固定单 worker（token 撤销名单仍是进程内状态）；
无分布式迁移锁（单实例编排）；AI 需自配 Key（不降级伪造）；历史 145 条孤儿留底签名作为
数据卫生债保留（当前路径不再新增，见 `tests/test_stage6_prechecks.py`）。
