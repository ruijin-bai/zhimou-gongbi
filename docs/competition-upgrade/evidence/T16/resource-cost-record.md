# T16 资源需求与调用成本记录

- 记录人：Sol（独立执行）；记录日期：2026-09-25
- 原则：**实测与估算分开写，未知不补零**。本文件里标"实测"的数字都可以用同一条命令复现；
  标"待测"的空格是真实空缺，不拿估算冒充。

---

## 一、实测（本机 Windows 开发环境，2026-09-25）

### 1.1 源码与构建产物

| 对象 | 实测值 | 命令 |
|---|---|---|
| 后端源码 `backend/app` | 998 KB / 127 个 .py | `Get-ChildItem backend/app -Recurse -File -Filter *.py \| Measure-Object Length -Sum` |
| 前端源码 `frontend/src` | 882 KB / 123 个文件 | 同上（无 -Filter） |
| 前端构建产物 `frontend/dist` | 2.14 MB / 46 个文件 | 同上，路径 `frontend/dist` |
| 后端运行环境 `backend/venv` | 199.5 MB / 6204 个文件 | 同上，路径 `backend/venv`（仅本地开发态；容器态看 §1.2） |

### 1.2 容器镜像（2026-09-23 实际构建产物，本机 `docker images` 只读查询）

| 镜像 | `docker images` SIZE | 镜像自身层大小 | 说明 |
|---|---|---|---|
| `zhimou-prod-backend:latest` | 796 MB | 200.5 MB（`docker image inspect .Size`） | 含基础层的显示值与镜像层和不同口径，两者都如实列出 |
| `zhimou-prod-frontend:latest` | 76.7 MB | 21.7 MB | 同上 |
| `postgres:15-alpine`（推荐部署用） | 417 MB | — | 编排里的 db 服务基线 |

> 镜像由 2026-09-23 的部署演练构建，**不是本轮构建**；本轮未重新构建镜像（容器化部署需用户授权，见 T16 限制）。

### 1.3 运行时内存（隔离验收环境实测）

| 场景 | 实测值 | 命令 |
|---|---|---|
| 后端单进程（uvicorn 单 worker，SQLite 一次性库，加载全部模型与路由） | 工作集 121 MB / 私有内存 100 MB | `Get-Process -Id <8021 监听进程>` |
| 一次性业务数据（4 演示项目 / 分项树 / 影像行 / 日报，SQLite WAL 未 checkpoint） | ≈ 2.3 MB（`e2e.db` 4 KB + `-wal` 2.27 MB） | `Get-ChildItem .runtime/t14-e2e` |

**未测**：并发用户下的内存与 CPU、PG 数据量增长曲线、上传影像的存储占用速率
（这些需要真实业务量与压测，不在本轮可做范围）。

---

## 二、AI 调用成本（**待测，不填估算**）

本轮**没有任何真实 AI 调用数据**：测试环境的 AI Key 未配置（`mode=unavailable`），
所有涉及 AI 的验收都走"AI 不可用时的人工通路"，这正是产品的降级设计（不伪造结果）。

| 计量项 | 单位 | 实测值 | 数据来源 |
|---|---|---|---|
| 单张影像识别 | 输入 token / 输出 token / 时延 / 费用 | 待测 | 需真实 Key 与授权（T17） |
| 单份日报草稿生成 | 同上 | 待测 | 同上 |
| 单份周报/月报叙述起草 | 同上 | 待测 | 同上 |
| 识别失败的额外重试成本 | 次数 × 单价 | 待测 | 同上 |
| 每日/每项目调用次数 | 次/日 | 待测 | 同上 |

> 记录口径（填表时必须遵守）：**时延与费用必须来自同一次真实调用的日志或账单**，
> 不得由"模型标称速度 × 图片数"推得；未取得账单时该格留空并注明"未取得账单"。

---

## 三、部署资源需求（设计值 vs 实测）

| 资源 | 编排中的设计值 | 本轮实测 | 结论 |
|---|---|---|---|
| 后端 worker 数 | 1（强制，见部署手册 §8.1：token 撤销名单为进程内状态） | 1 | 一致 |
| 后端容器内存 | 编排未设 memory limit | 121 MB（本机开发态单进程） | 未设限；建议按 512 MB 起配，**未经压测验证** |
| DB 容器 | `postgres:15-alpine` + 持久卷 | 未起（需授权） | 未验证 |
| 磁盘（DB + 影像） | 未设配额 | 一次性库 2.3 MB（演示数据量） | 生产容量需按影像数量估算，**待真实数据** |
| 备份归档体积 | — | T16 演练：数据库快照 130,875 字节 + 2 个影像文件 | 真实演练数据，见 `evidence/T16/acceptance.md` §三 |

---

## 四、复现命令汇总

```powershell
# 源码/产物体积
Get-ChildItem zhimou_gongbi/frontend/dist -Recurse -File | Measure-Object -Property Length -Sum

# 容器镜像（只读）
docker images --format "{{.Repository}}:{{.Tag}} {{.Size}}"
docker image inspect zhimou-prod-backend:latest --format "{{.Created}} {{.Size}}"

# 运行时内存（隔离环境 8021）
$pid8021 = (Get-NetTCPConnection -State Listen -LocalPort 8021).OwningProcess
Get-Process -Id $pid8021 | Select-Object WorkingSet64, PrivateMemorySize64
```

## 五、明确不声称的内容

- 不声称"生产资源需求已验证"：容器化生产部署未由执行者实跑（需用户授权与密钥）。
- 不声称任何 AI 成本数字：无真实调用与账单。
- 不把本机开发态内存当成容器态内存。
