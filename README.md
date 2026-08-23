# 智眸·工笔

智眸·工笔是一套面向施工现场的影像证据与施工信息闭环平台。系统将现场采集、AI 识别、人工确认、施工日报、问题销项、周月报和管理看板连接在同一项目数据链中。

## 核心能力

- Web 管理端与 `/mobile/` 现场采集 PWA，共用账号、项目权限和分部分项树。
- 原始影像归档、识别任务与人工确认结果可追溯。
- 日报、问题整改、周月报及证据包围绕同一工程数据生成。
- FastAPI + SQLAlchemy + Alembic 后端，React + TypeScript + Vite 前端。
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
│  └─ CHANGELOG.md
└─ 更新记录.md              项目级实施与验证记录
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

   SQLite 开发模式由应用首次启动时创建当前表结构并自动执行种子初始化，不执行 Alembic；PostgreSQL 部署在启动前执行 `alembic upgrade head` 和 `python seed.py`。

3. 启动前端：

   ```powershell
   cd zhimou_gongbi/frontend
   npm ci
   npm run dev
   ```

浏览器访问 `http://localhost:3000`；移动采集端为 `http://localhost:3000/mobile/`。GPS、离线安装和 Service Worker 的完整能力需要 HTTPS。

## 验证

```powershell
cd zhimou_gongbi/frontend
npm run lint
npm run build

cd ../backend
.\venv\Scripts\python.exe -m pytest -m "not live_api" -p no:cacheprovider
```

`live_api` 测试会对运行中的种子化后端执行真实 HTTP 写入与清理，默认地址为 `http://localhost:8001/api/v1`。仅在隔离的开发数据库上运行：

```powershell
$env:ZHIMOU_API_BASE="http://localhost:8001/api/v1"
.\venv\Scripts\python.exe -m pytest -m live_api -p no:cacheprovider
```

## Docker Compose

在 `zhimou_gongbi` 目录准备 `.env`，首次启动至少设置 `POSTGRES_PASSWORD`、`ZHIMOU_JWT_SECRET` 和 `INITIAL_ADMIN_PASSWORD`，然后运行：

```powershell
docker compose up --build
```

## 安全与数据边界

- 不要提交 `.env`、数据库、上传文件、备份或真实 AI Key。
- 默认不会创建弱口令演示账号；首次部署使用 `INITIAL_ADMIN_PASSWORD`，初始化后从环境中移除。
- `seed_demo.py` 及固定测试凭据只用于隔离演示/自动化测试环境。
- 当前仓库未附加开源许可证；公开发布前由仓库所有者确定授权方式。

详细设计见 [总体架构](docs/ARCHITECTURE.md)、[产品需求](docs/PRD.md) 和 [移动采集说明](docs/MOBILE_CAPTURE.md)。
