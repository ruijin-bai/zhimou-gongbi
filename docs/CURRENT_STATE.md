# 智眸·工笔当前实现基线

> 状态日期：2026-08-26  
> 代码基线：`main@d7a2793b6ae5bc2c3d8af2c0fe726079cd520f48`（Production-like Browser Release Gate 已合并并在 main 复验）  
> Alembic head：`014_recognition_review_gate`  
> 用途：记录“当前代码已经实际具备什么、尚未具备什么”。当 PRD、历史架构文档、旧评估报告与本文件冲突时，以当前代码与本文件为准。

## 1. 当前阶段结论

智眸·工笔已经形成可运行的现场业务主链路：

`手机/Web 影像采集 → AI 识别 → 服务器端人工复核 → 日报草稿 → 完整性/可信 AI 门禁 → 提交/审批 → 周月报/数据资产 → 问题闭环/异常看板 → 证据导出`

当前阶段定义：**试点可运行，核心证据链、问题动作权限、Trusted AI 人工准入和第一层生产形态浏览器发布门禁均已完成收口；下一阶段重点转向移动弱网可靠性、上传幂等、灾备、异步任务和多实例治理。**

产品定位统一为：**施工现场影像驱动的生产记录、问题闭环与可追溯数据底座。**

## 2. 已核验的实现能力

| 能力 | 当前状态 | 代码/自动化事实 |
|---|---|---|
| 多项目与权限 | 已实现 | `UserProjectLink` + `effective_project_id()` + `assert_project_access()`；主要 API 按项目后端隔离 |
| 角色权限 | 已实现 | admin/manager/project_manager/technician/documenter 角色矩阵；问题管理按发现、派发、整改、复查、销项分动作授权 |
| 影像采集 | 已实现 | Web 上传；手机端照片/短视频、采集时间、备注、GPS；文件类型/魔数/大小校验 |
| 手机 PWA | 已实现主体 | `/mobile/` 独立入口、Service Worker、IndexedDB 待传队列、联网后前台自动续传 |
| AI 多模型识别 | 已实现 | 多供应商配置、真实调用、图片和短视频抽帧识别、失败不伪造结果 |
| AI 任务治理 | 部分实现 | 同步识别均生成 `recognition_jobs` 审计记录；尚不是异步 Worker 队列 |
| AI 人工可信门禁 | 已实现 | `pending_review / confirmed / rejected`；确认/驳回记录操作人、时间和说明；重新识别、重试或编辑会撤销旧确认并留痕 |
| AI→正式日报门禁 | 已实现 | AI 可先生成草稿；提交和审批时后端再次校验关联 AI 结果已人工确认；待确认/驳回均阻断正式流转 |
| 日报闭环 | 已实现 | 草稿、编辑、版本快照、提交、退回、审批；提交和审批均有后端 readiness 门禁 |
| 日报证据校验 | 已实现 | 影像必须同项目、同分部分项、同施工日期；正式流转至少要求 1 张现场影像 |
| 正式日报防删除 | 已实现 | 仅从未进入复核链路的 `draft` 可物理删除；进入复核链路后日报本体不可物理抹除 |
| 正式证据冻结 | 已实现 | 待复核/已批准日报禁止增删影像；退回后可纠正绑定但日报仍不可删除 |
| 引用影像防删除 | 已实现 | 被日报或问题发现/整改/复查引用的影像禁止物理删除 |
| 结构化生产数据 | 已实现 | 人数、机械、工程量、完成度、产值；BOQ 有单价时按工程量×单价计算 |
| 日报模板/信息资产 | 已实现 | 模板快照、版本、类型化扩展字段、字段来源和确认标记 |
| 问题整改闭环 | 已实现 | 发现→派发→整改→待复查→销项/作废；风险、责任、期限、整改/复查影像门禁完整 |
| 问题动作级 RBAC | 已实现 | 基础信息/派发/整改证据/复查证据/销项分别校验 `discover/dispatch/rectify/review/close` |
| 问题审计 | 已实现 | 独立记录派发、整改启动、整改提交、复查、销项、作废的操作人及时间 |
| 问题防物理删除 | 已实现 | 问题登记后不提供正常物理删除；登记错误走 `voided` 作废并保留记录 |
| 周报/月报/计划兑现/证据包 | 已实现主体 | 基于已审核日报聚合，支持计划兑现、数据资产、异常看板和证据追溯/导出 |
| PostgreSQL 迁移 | 已收口 | 生产只允许 Alembic；当前链顺序到 `014_recognition_review_gate`，启动校验数据库版本必须等于 head |
| 普通 CI | 已建立 | PostgreSQL 15 空库全量迁移 + 后端隔离测试 + 前端 typecheck/build |
| Production-like Compose Gate | 已实现 | CI 真正 build/start frontend + backend + PostgreSQL；空库执行 001→014、seed、health check，失败打印日志并清理容器/卷 |
| Browser E2E | 已实现第一层 | Chromium/Playwright 验证 admin 登录与项目切换、核心页面运行、退出；technician 项目锁定与管理员路由守卫；错误密码必须返回 401 并留在登录页 |

## 3. 已完成的生产级收口

### 3.1 正式证据不可普通物理抹除

- 日报仅纯草稿允许删除；`pending_review`、`submitted`、`returned` 均禁止物理删除；
- `pending_review/submitted` 的日报证据绑定被冻结；`returned` 允许业务纠错后重新提交；
- 影像只要被日报或问题闭环引用，即禁止物理删除；
- 问题单不再通过 DELETE 物理删除，登记错误统一走 `voided` 作废。

### 3.2 问题闭环权限与全过程审计

- 问题描述/类别/风险/分项：`issues:discover`；
- 责任、期限、管控措施：`issues:dispatch`；
- 整改说明和整改影像：`issues:rectify`；
- 复查结论和复查影像：`issues:review`；
- 销项/作废：`issues:close`；正式销项同时要求 `issues:review` + `issues:close`。

并持久化派发、整改启动、整改提交、复查、销项、作废的操作人及时间。

### 3.3 Trusted AI Gate

- `review_status`：`pending_review / confirmed / rejected`；
- 保存 `reviewed_by / reviewed_at / review_note`；
- 确认、驳回、旧确认撤销写入 `OperationLog`；
- 每次重新识别、失败重试或人工修改识别文本，原确认自动失效；
- 历史识别结果升级后统一视为 `pending_review`；
- AI 日报允许先形成草稿，但提交和批准都由后端再次执行可信 AI 门禁；
- 手工日报不会仅因绑定了未确认识别影像而被误伤。

准确表述：**AI 输出是建议，人工确认后的结果才可作为 AI 来源数据进入正式日报口径。**

### 3.4 Production-like Browser Release Gate

PR #6 把发布验证从“编译/单测通过”提升到真实生产形态：

- Docker Compose 真实构建前端、后端并启动 PostgreSQL 15；
- PostgreSQL 空库执行 Alembic `001_full → 014_recognition_review_gate`；
- CI 显式启用测试账号，生产默认 `SEED_TEST_ACCOUNTS=false`；
- backend/frontend 健康检查均通过后才进入浏览器测试；
- Chromium 验证 admin 登录、项目选择、核心页面、退出；
- 验证 technician 项目选择被锁定、无权进入管理员用户页；
- 错误密码必须收到 HTTP 401、停留登录页并显示错误提示；
- 捕获页面运行时异常；失败自动输出 Compose 日志，结束清理容器和卷。

该门禁不调用真实 AI Key，避免供应商波动把代码发布门禁变成随机结果。

### 3.5 PostgreSQL 时间口径缺陷已修复

真实 Compose 首次启动实际发现并修复了普通 CI 未暴露的问题：现有历史 schema 使用 `TIMESTAMP WITHOUT TIME ZONE`，部分 ORM 默认值/API 输入却可能写入 timezone-aware datetime，asyncpg 会抛出：

`can't subtract offset-naive and offset-aware datetimes`

当前处理原则：

- 现有数据库 DateTime 继续按 **UTC 语义 + naive datetime** 持久化，不在本轮引入高风险 schema 改造；
- ORM 时间默认值统一使用 `utcnow_naive`；
- ORM `before_flush` 对写入 `DateTime(timezone=False)` 的 aware datetime 统一转为 UTC-naive；
- flush 兜底只处理当前已载入属性，避免额外懒加载 SQL；
- JWT/安全时间计算继续保持 timezone-aware，不受此数据库持久化口径影响。

本轮没有新增 Alembic migration，head 仍为 `014_recognition_review_gate`。

## 4. 仍需继续处理的 P1

1. **移动弱网 E2E + 上传幂等**：IndexedDB 前台续传已实现，但仍需真实验证断网/恢复、失败重试，并增加服务端幂等，防止“服务器已收件、客户端未收到响应”造成重复上传。
2. **AI 异步化**：视频和批量识别仍占用 HTTP 请求，需要 Worker + 队列支撑长耗时、并发、重试与恢复。
3. **Token 吊销/登录限流共享状态**：当前仍是单进程内存状态，多 worker/多实例需迁移 Redis 等共享存储。
4. **备份/恢复与升级演练**：生产形态 Compose 启动已自动验证，但备份恢复、升级回滚、TLS/反向代理、灾备仍未形成发布门禁。
5. **安全依赖审计**：本轮生产构建的 `npm ci` 报告 7 个依赖漏洞（4 moderate、3 high），需逐项确认影响和升级路径；不能直接用 `npm audit fix --force` 粗暴处理。
6. **移动本地队列容量治理**：IndexedDB 保存原始 Blob，尚无显式配额、过期清理和存储不足策略。
7. **前端拆包/性能**：当前 Vite 主 bundle 约 1.85 MB（minified，gzip 约 605 KB），主要页面仍以静态导入为主，需要路由级 lazy split 和依赖拆分。
8. **更强不可篡改**：当前已解决普通业务接口不可删除和关键动作留痕；后续可增加归档哈希/签名、数据库审计等。
9. **浏览器黄金业务链仍需扩展**：当前 E2E 是发布级登录/权限/核心页面烟测，尚未把真实影像上传→识别→人工确认→日报提交/审批→问题销项全链放进 Chromium 自动化。

## 5. 关键实现边界

### 5.1 AI 识别任务仍不是异步队列

`RecognitionJob` 当前承担同步识别调用的可审计任务台账。识别仍在 HTTP 请求周期内执行；批量识别当前逐张串行处理。

### 5.2 Trusted AI Gate 是业务准入门禁，不是模型质量评测平台

`needs_review` 表示模型输出质量风险，`review_status` 表示业务上是否已经明确人工复核。当前完成的是正式数据准入门禁；准确率基准集、字段级采纳率、成本/延迟评测仍需继续建设。

### 5.3 手机弱网是“前台续传”，不是后台同步

手机端待传 Blob/元数据保存在 IndexedDB；页面在线且用户仍登录时自动续传。Service Worker 负责应用壳/静态资源缓存，没有 Background Sync。因此关闭浏览器或页面被系统回收后，不宣称仍会后台上传。

### 5.4 Browser E2E 不是完整业务 E2E

当前第一层门禁证明“生产形态栈能从空库启动、用户能从真实浏览器进入系统、项目/角色守卫和核心页面基本可运行”。它还没有证明真实 AI、移动弱网、完整日报审批或问题销项黄金链。

## 6. 回退与迁移原则

2026-08-26 P0 收口前固定安全分支：`backup/2026-08-26-before-p0`。

关键 squash：

- P0 证据/RBAC：`c747d3594e78d83160731fd629fefb9d6c661dba`；
- Trusted AI Gate：`d2f3c7ae48e9cdac27df7fc815d809a14b15b433`；
- Production-like Browser Release Gate：`d7a2793b6ae5bc2c3d8af2c0fe726079cd520f48`。

`013_issue_audit` 与 `014_recognition_review_gate` 主要为新增列/索引/外键。PR #6 **没有新增数据库迁移**；如果本轮发布门禁/时间归一化代码出现应用问题，可直接 revert `d7a2793b...`，Alembic 仍保持 014，无需为本轮单独 downgrade。

## 7. 文档使用规则

| 文档 | 定位 |
|---|---|
| `docs/CURRENT_STATE.md` | 当前代码能力与缺口事实基线，优先级最高 |
| `README.md` | 项目入口、运行方法和简要边界 |
| `docs/PRD.md` | 产品目标和需求池；目标态不等于已实现 |
| `docs/ARCHITECTURE.md` | 架构演进文档；历史阶段数字可能早于当前基线 |
| `docs/MOBILE_CAPTURE.md` | 手机采集端当前实现及边界 |
| `docs/QA_REPORT.md` | 自动化验证、验证边界和已知未覆盖项 |
| `deliverables/*` | 阶段评估/规划快照，不直接视为当前状态 |

## 8. 下一轮顺序

1. **移动弱网/续传 E2E + 服务端上传幂等**；
2. **备份恢复/升级回滚门禁**；
3. **Redis 共享状态 + AI 异步 Worker**；
4. 依赖漏洞/SAST/容量与性能基线；
5. 浏览器完整业务黄金链、路由拆包、AI 评测指标与竞赛展示优化。
