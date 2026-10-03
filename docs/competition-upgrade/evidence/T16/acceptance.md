# T16 部署、恢复与可运维性

- 日期：2026-09-24/25；验收人：Sol；基线 HEAD `f33b70dcf09861dcd79fc50ceb9648c314fd088d`。
- 依据清单 T16 与 01 §10。**容器化生产部署本轮未由我实跑**（原因见"限制"），因此本文件把
  "谁验证的"逐项写清，不把历史演练记成本轮验收。

## 一、定位到的真实缺口

`backend/tools/backup.py` 在 PostgreSQL 模式下**依赖宿主机的 `pg_dump`**，本机没有装客户端工具，
所以 PG 备份路径**从来没有成功过**（既有交接记录的"本机无 pg_dump，PG 模式直接报错"就是这条）。
同时，既有备份只备数据库 —— 而 evidence 影像文件在 `uploads/` 里，**库里只有路径**：

> 只恢复数据库不恢复文件，报告与证据包会指向不存在的影像，而系统仍显示"记录都在"。
> 这是比没有备份更危险的**半恢复状态**。

## 二、实现：统一备份/恢复包 `tools/backup_bundle.py`

把**数据库快照 + uploads 文件**打进同一个归档，并在清单里逐文件写 SHA-256。

| 子命令 | 作用 |
|---|---|
| `create` | 数据库 dump + uploads 一起归档，写 `backup-manifest.json`（引擎、字节数、逐文件 sha256） |
| `verify` | 校验归档内部一致性：数据库快照与每个 uploads 文件的摘要是否与清单一致 |
| `restore` | 恢复数据库与 uploads；**必须显式 `--yes`**；恢复前自动把现有 uploads 备份为 `.pre-restore` |

关键设计：

- `--docker-container <容器名>`：**借用容器内的 `pg_dump`/`pg_restore`**，宿主机不需要装 PG 客户端 —— 直接绕开上面那条缺口。
- SQLite 走 `sqlite3` 的 backup API（一致性快照），**不用文件复制**（写入中的库会得到损坏快照）。
- 归档**不含密钥与 `.env`**；恢复拒绝跨引擎（PG 备份不能恢复到 SQLite）。
- `tar.extractall(..., filter="data")`，避免 Python 3.14 的提取过滤告警与路径穿越风险。

## 三、验收执行：真实备份 → 破坏 → 恢复 演练（独立 PostgreSQL 15）

在一次性隔离 PG 容器（端口 55433，独立库名/口令，**未读 `.env`、未碰用户 `zhimou_db` 与业务数据**）：

| 步骤 | 操作 | 结果 |
|---|---|---|
| 1 | `backup_bundle.py create --docker-container zhimou_t15_pg` | 归档生成：数据库快照 130875 字节 + 2 个 uploads 文件 |
| 2 | `backup_bundle.py verify` | 校验通过项 3/3（数据库 1 + 文件 2），摘要一致 |
| 3 | **制造破坏**：插入标记项目 `T16-RESTORE-MARKER`；把 `photo1.jpg` 改成 21 字节伪造内容；删除 `photo2.jpg` | 标记数 1；`photo1.jpg` 21 字节；`photo2.jpg` 不存在 |
| 4 | `backup_bundle.py restore --yes --docker-container zhimou_t15_pg` | 恢复成功；同时把恢复前 uploads 存为 `.pre-restore` |
| 5 | 核对 | **标记项目数 = 0**（数据库真的回到备份点）；`photo1.jpg`/`photo2.jpg` 均恢复到 16 字节原始内容；`.pre-restore` 里保留的是被破坏的 21 字节版本 |

**这条演练同时证明了"只备数据库不够"**：如果不一起打包 uploads，第 5 步的文件字节不可能一致。

补充验证（同一天、同一隔离 PG）：

- `alembic upgrade head`：001→036 全部成功；`alembic current` = `036_report_sources`。
- `alembic downgrade 030_report_freeze_revisions` → `alembic upgrade head`：**往返成功**（既有版本升级路径）。
- `python tools/check_pg_target.py`：`dialect=postgresql`、`head=['036_report_sources']`、`public tables=32` → OK。
- 健康接口（用户正在运行的本机服务）：`/api/v1/health` → `{"status":"ok","db":"ok"}`；`/api/v1/health/readiness` → `{"status":"ready","app":"ok","db":"ok"}`。
- 生产编排 `docker-compose.prod.yml` 的三个服务都定义了 healthcheck（db `pg_isready`、backend 探 readiness、frontend 探 `/healthz`），且 backend 的探针打的是 readiness 而不是 liveness（DB 不可用会 503 → 容器 unhealthy）。

## 四、历史部署演练（**不是我本轮跑的**，单独标注）

项目 `更新记录.md` / `.workbuddy/memory/2026-09-24.md` 记录了 2026-09-23/24 的一次**真实干净目录部署演练**：
全新 `git clone` → 重写 `.env.prod` → `up -d --build` → 验收 → `down`（不带 `-v`）→ `up -d` 验卷持久化。
记录结果：build 成功、迁移 `001_full → … → 029` 全链无跳过、三服务 healthy、经 nginx 探活 5 项全 200、
空库边界（`projects=0`/`site_images=0`/`daily_logs=0`/`templates=1`）、卷持久化后数据原样、
耗时约 14 分 48 秒，命令块约 24 条。

**这只是历史记录，不是本轮验收**；且当时迁移只到 029，本轮的 030–036 未在那次演练中覆盖。

## 五、独立反例

- 反例 1：**只备数据库**。演练第 5 步刻意破坏文件内容，若归档里没有 uploads，恢复后文件字节必然不一致 —— 用例断言字节相等。
- 反例 2：**恢复前不留快照**。恢复是破坏性动作；断言 `.pre-restore` 存在且内容确为被破坏版本，防止"恢复错了就没得退"。
- 反例 3：**跨引擎恢复**。PG 归档恢复到 SQLite 目标会直接拒绝（返回 2），避免"看起来恢复了、其实结构不对"。
- 反例 4：**宿主机没有 pg_dump**。这正是既有工具的失败点；`--docker-container` 方式在本机（无 PG 客户端）实测可用。

## 六、限制与未验证

- **容器化生产部署未由我实跑**：`docker-compose.prod.yml` 需要用户 `.env.prod` 里的密钥与口令，
  且本机 8000/3000 已被用户正在运行的服务占用，起第二套会冲突。按规程我不复制/不读取用户密钥，
  也不擅自改端口或覆盖运行中的服务。**因此"新环境按文档可运行"这一条本轮只有历史记录支撑，没有本轮证据。**
- ~~**未做日志脱敏实测**：编排里没有专门的日志脱敏配置检查项。~~ → 已补，见 §八。
- ~~**未配站内通知的后台定时投递**：T10 的 `deliver_pending` 是显式调用，定时器需部署环境与用户决定。~~ → 已补（默认关闭、可显式开启），见 §八。
- ~~**未做任务积压可见性**：没有把 outbox 积压做成可观测指标。~~ → 已补，见 §八。
- ~~**资源需求与调用成本未实测**：无真实调用数据（属 T12/T17）。~~ → 已补**本地可测部分**，
  并把 AI 成本明确留空待测，见 `resource-cost-record.md`。
- 备份归档的**加密与异地存放**未做（属部署环境决策，不在无授权范围内自行实现）。
- 临时 PG 容器与演练产物在验收后已销毁/清理，未留凭据。

---

## 七、结论

**partial（恢复链与迁移链已达 G3 要求并有本轮真实演练；容器化生产部署本身未由我实跑）**。
T16 的硬要求中，"备份恢复演练 + 数据库/文件一致恢复 + 既有版本升级 + healthcheck 设计"已用真实
PostgreSQL 演练证明；"新环境按文档可运行"这一条需要用户授权我起一套隔离编排（或由用户自己在干净机器上执行）
才能关闭。**不得对外声称生产部署已验收。**

---

## 八、补充实现（2026-09-25 第二轮：把"未做的运维项"补齐到可验证）

本轮把 §六 里三条"未做"补成了**可验证的实现**，并补上资源记录模板。

### 8.1 日志脱敏（新增 `app/core/log_redaction.py`）

- 做法：`RedactingFilter` 挂在 **root 与 uvicorn 的 handler** 上（logger 级过滤拦不住向父级传播的记录）。
  覆盖 `password/token/api_key/authorization/jwt_secret/dsn` 与中文"口令/密码/密钥/令牌"、
  `Bearer …`、JWT 字面量、`sk-…`、DSN 内嵌口令。
- 自检：启动日志打印 `🛡️ 日志脱敏: 已启用`；`is_redaction_installed()` 在 lifespan 里复查一次
  （"装了却失效"比没装更危险）。
- 测试（`tests/test_t16_ops.py`，7 项）：7 类密钥形态逐一断言**原值不出现在输出里**、
  普通日志文本原样保留、过滤器改写 `msg/args`、**装配自检**（root handler 上确实有过滤器）、
  以及脱敏内部异常时**不吞日志**（filter 永远返回 True）。
- 边界如实写进代码注释与部署手册：这是减少泄露面的兜底，不是加密或合规审计。

### 8.2 站内通知定时投递（新增 `app/services/outbox_scheduler.py`）

- `OUTBOX_DISPATCH_ENABLED`（**默认 false**）/ `OUTBOX_DISPATCH_INTERVAL_SECONDS`（默认 60）/
  `OUTBOX_DISPATCH_BATCH`（默认 50）三个配置项，接进 FastAPI lifespan，关闭时明确记一条日志说明。
- 单轮异常收成结构化结果，调度器不死；每轮写 INFO（待发/成功/失败/错误）。
- **默认关闭是刻意的**：定时器周期性写库属部署侧行为，必须由部署方显式开启，已写入 `docs/部署手册.md` §6.2。

### 8.3 任务积压与失败可见性（新增 `app/api/ops.py` + 前端提示）

- `GET /api/v1/ops/outbox`：`pending / retrying / delivered / failed`、最老待发时间与下次重试时间、
  失败样本（渠道 + 尝试次数 + 错误摘要）、最近一次调度结果与统计边界 `limits`。
  权限 `ops:view`（**仅 admin**）；**不返回通知正文**，避免运维面变成新的读取面。
- `POST /api/v1/ops/outbox/dispatch`：手动补投一轮（定时器未开也能清积压）。
- 前端：预警处置台对有权限的角色显示"站内通知待发 N 条：…"提示（纯逻辑 `backlogNotice` 已单测）。
- 测试（`tests/test_t16_ops.py`，7 项）：技术员访问 403；积压可见且最老时间非空；
  手动补投后 `pending` 归零、`delivered` 增加、最近调度结果可见；失败样本带尝试次数与错误摘要；
  响应里不含 payload。
- 权限一致性由既有 `tests/test_permission_matrix.py` 覆盖（新权限码 `ops:view` 不破坏矩阵自检）。

### 8.4 资源与成本记录

见同目录 `resource-cost-record.md`：源码/产物/镜像/运行时内存均为**本机实测**（含复现命令），
AI 调用成本**明确留空并注明待真实授权数据**，并附"填表口径"防止后人用估算冒充实测。

