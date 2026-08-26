# 智眸·工笔

智眸·工笔是一套面向施工现场的**影像驱动生产记录与证据闭环平台**。系统将现场采集、AI 识别、人工确认、施工日报、问题整改销项、周月报、数据资产和管理看板连接在同一项目数据链中。

## 当前实现基线

截至 2026-08-26，当前 `main` 基线为 `10722b1`。项目已具备完整试点主链路和基础工程化能力，但尚不能把“异步 AI 任务、多实例高可用、不可物理删除工程档案、完整浏览器/灾备验收”等目标态描述为已经完成。

- 当前代码能力与 P0/P1/P2 缺口：[`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md)
- 文档使用规则与历史文档定位：[`docs/README.md`](docs/README.md)
- 最新 QA/CI 结论：[`docs/QA_REPORT.md`](docs/QA_REPORT.md)
- 手机采集端能力边界：[`docs/MOBILE_CAPTURE.md`](docs/MOBILE_CAPTURE.md)

> `docs/PRD.md` 和 `deliverables/` 中的部分内容属于产品目标或阶段快照。判断“当前是否已实现”时，以当前代码和 `docs/CURRENT_STATE.md` 为准。

## 核心能力

- Web 管理端与 `/mobile/` 现场采集 PWA，共用账号、项目权限和分部分项树。
- 原始影像归档、识别任务审计与人工校核结果可追溯。
- 日报、问题整改、周月报及证据包围绕同一工程数据生成。
- 日报提交/审批具备后端完整性门禁，影像证据校验项目、分项和施工日期一致性。
- FastAPI + SQLAlchemy + Alembic 后端，React + TypeScript + Vite 前端。
- 支持 SQLite 本地开发和 PostgreSQL + Docker Compose 部署。
- AI 识别当前仍在 HTTP 请求内同步执行；`recognition_jobs` 用于任务审计、失败记录、反馈和重试，不等同于异步 Worker 队列。
- 手机端弱网能力为 IndexedDB 本地暂存 + 页面恢复联网后的前台自动续传；Service Worker 当前不承担后台上传。

## 仓库结构

```text
.
├─ docs/                    当前状态、产品、架构、移动端与 QA 文档
├─ deliverables/            阶段产品评估与迭代规划快照
├─ zhimou_gongbi/
│  ├─ backend/              FastAPI、Alembic、种子与测试
│  ├─ frontend/             Web 端与移动采集端
│  ├─ docker-compose.yml
│  └─ CHANGELOG.md
└─ 更新记录.md              项目级实施与验证历史记录
```

数据库、上传原图、备份、日志、依赖目录和单次业务数据修复脚本只保留在本地，不进入 Git。

## 本地开发

要求：Python 3.11+、Node.js 20+、npm。

1. 复制 `zhimou_gongbi/.env.example` 为 `zhimou_gongbi/backend/.env`，设置随机 `ZHIMOU_JWT_SECRET`。本地快速体验可增加：

   ```env
   DATABASE_URL=sqlite+aiosqlite:///./zhimou.db
   INITIAL_ADMIN_PASSWORD=your-local-admin-password
   UPLOAD_DIR=./uploads
   DEBUG=true
   ```

2. 启动后端：

   ```powershell
   cd zhimou_gongbi/backend
   py -3.11 -m venv venv
   .\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
   .\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
   ```

   SQLite 开发模式由应用首次启动时创建当前表结构并执行必要的开发库兼容补列；PostgreSQL 部署必须在应用启动前执行 `alembic upgrade head`。生产应用启动会校验数据库 Alembic 版本必须与当前 head 一致，迁移缺失或落后时直接失败。

3. 启动前端：

   ```powershell
   cd zhimou_gongbi/frontend
   npm ci
   npm run dev
   ```

浏览器访问 `http://localhost:3000`；移动采集端为 `http://localhost:3000/mobile/`。GPS、Service Worker 和 PWA 安装等完整能力需要安全上下文，正式试点应使用 HTTPS。

## 验证

```powershell
cd zhimou_gongbi/frontend
npm run lint
npm run build

cd ../backend
.\venv\Scripts\python.exe -m pytest -m "not live_api" -p no:cacheprovider
```

当前 `npm run lint` 实际执行 TypeScript 类型检查（`tsc --noEmit`）。最新 GitHub Actions 同时在 PostgreSQL 15 空库上执行完整 Alembic 迁移链和上述后端测试。

`live_api` 测试会对运行中的种子化后端执行真实 HTTP 写入与清理，默认地址为 `http://localhost:8001/api/v1`。仅在隔离的开发数据库上运行：

```powershell
$env:ZHIMOU_API_BASE="http://localhost:8001/api/v1"
.\venv\Scripts\python.exe -m pytest -m live_api -p no:cacheprovider
```

注意：当前 GitHub Actions 默认**不执行** `live_api`、浏览器 E2E、真实 AI、移动弱网设备测试、Docker Compose 灾备和安全扫描；CI 全绿不能替代这些生产验收。

## Docker Compose

在 `zhimou_gongbi` 目录准备 `.env`，首次启动至少设置 `POSTGRES_PASSWORD`、`ZHIMOU_JWT_SECRET` 和 `INITIAL_ADMIN_PASSWORD`，然后运行：

```powershell
docker compose up --build
```

Docker Compose 当前编排前端、单实例 FastAPI 后端和 PostgreSQL 15。Token 吊销状态目前保存在后端进程内存中，因此多 worker/多实例部署前应迁移到 Redis 等共享存储。

## 安全与数据边界

- 不要提交 `.env`、数据库、上传文件、备份或真实 AI Key。
- 默认不会创建弱口令演示账号；首次部署使用 `INITIAL_ADMIN_PASSWORD`，初始化后从环境中移除。
- `seed_demo.py` 及固定测试凭据只用于隔离演示/自动化测试环境。
- 正式试点前应完成 `docs/CURRENT_STATE.md` 中的 P0：正式日报/证据防物理删除，以及问题管理动作级 RBAC 收口。
- 当前仓库未附加开源许可证；公开发布前由仓库所有者确定授权方式。

详细产品目标见 [产品需求](docs/PRD.md)，总体架构见 [架构文档](docs/ARCHITECTURE.md)。涉及“当前已经实现到什么程度”的判断，优先查看 [当前实现基线](docs/CURRENT_STATE.md)。
