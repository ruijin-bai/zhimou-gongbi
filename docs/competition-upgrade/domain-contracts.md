# 领域与接口契约（T07）

版本：2026-09-24 / 1.0（T07 产物）。依据 `01-顶层设计.md` 第 5 节实体表与 R01–R16。
本文件保留业务契约：新增代码遵守唯一键、单位、来源与审批规则。实体映射表中的缺失/待建为2026-09-24设计期描述；当前模型与迁移已落地，现状以CURRENT与源码为准，不重新执行历史任务。

约束：T07 **不批量实现业务**。本文只固定关系、唯一键、枚举、类型/时区/单位规则、权限与并发响应，并把逻辑实体映射到现有模型。迁移与模型落地在 T08/T09/T13 各自任务内完成。

---

## 1 实体映射总表

| 设计实体（01 §5） | 现状 | 落点与决定 |
|---|---|---|
| `ProjectSourceMapping` | **缺失** | T08 新建 `project_source_mappings`。外部权威出处映射；同一 `(project_id, source_system, external_id)` 唯一 |
| `WorkTask` | **缺失**（现用 `workpoints` + `weekly_plan_tasks`） | T08 新建 `work_tasks`。**不改造 workpoints 语义**：workpoints 仍是 WBS/BOQ 节点；WorkTask 是"某部位某工序的一次可计量任务" |
| `EvidenceAsset` | 部分具备 = `site_images` + `archive_signatures` | 以 `site_images` 为原件表（`file_path`/`thumbnail_path`/`content_sha256`/`capture_time`/`capture_method`/`uploaded_by`/`created_at`/`exif_data`）。T06 的"来源种类"字段并入 T08 迁移（见 §3.1） |
| `AIObservation` | 部分具备 = `recognition_results` / `recognition_jobs` | 保留表名；T11 补 `attempt_id`、`prompt_hash`、字段级来源引用；**新识别不覆盖已被正式记录引用的旧结果**（追加新行） |
| `FactRevision` | 部分具备 = `daily_logs` + `daily_log_versions` + `daily_log_field_values` | `daily_logs` 承接"当前事实"（字段原值/确认值同列，`daily_log_versions` 保存历史快照）；`daily_log_field_values.source`/`is_confirmed` 承接字段级来源与确认。T08 增加显式 `revision` 与来源引用（见 §3.2） |
| `ActualEntry` | **缺失** | T08 新建 `actual_entries`：唯一发布键；更正走冲正/替代，禁止原地改历史量 |
| `ApprovalRecord` | 部分具备 = `archive_signatures` + `operation_logs` + `daily_logs` 审批列 | 保留；T08 补 `expected_version`（日报审批已具备，见 T05/T04）与对象化审批记录。**审批人 ≠ 编制人**在服务层强校验 |
| `PlanSnapshot` / `Activity` / `Relation` | 部分具备 = `p6_imports` + `p6_tasks` | `p6_imports` = 来源批次/数据日期/文件 sha256；`p6_tasks` = 作业与对齐结果。T09 补日历、关系、浮时、关键标记、基线（见 §3.3） |
| `TaskPlanMapping` | 部分具备 = `p6_tasks.workpoint_id` + `align_method` | T09 改为**任务级**映射（`work_tasks.id` → `p6_tasks.id`），带分配规则与审核状态；一对一/多对多必须显式 |
| `Warning` / `WarningEvent` | **缺失** | T10 新建；`rule_version`/`plan_version`/`as_of`/`fact_cutoff` 必须落库 |
| `ReportRevision` / `ReportSource` | 已具备 = `weekly_reports` / `monthly_reports` 的 `scope_key`/`revision_number`/`revision_of_id`/`source_snapshot`/`source_state`/`metric_version`/`source_cutoff_at` | T03 已完成；T13 补来源逐条外键表与模板冻结 |
| `OutboxDelivery` | **缺失** | T10 新建；与业务事件**同事务**入库 |

---

## 2 唯一键与不变量

| 对象 | 唯一键 | 不变量 |
|---|---|---|
| 周报 | `(project_id, week_start, scope_key, revision_number)` | `scope_key = 'project'` 或 `'workpoint:<id>'`；正式修订号连续且不回退 |
| 月报 | `(project_id, month, scope_key, revision_number)` | 同上 |
| 影像原件 | `site_images.idempotency_key`（唯一，NULL 不受限） | 同键必须同内容（`content_sha256`）；同键不同内容 → 409 |
| 分项计划 | `(project_id, workpoint_id, week_start)` | 同一节点同一周只允许一个任务：防止同一笔实际量被多任务重复计入 |
| 日报字段值 | `(daily_log_id, field_key)` | 一行一值；`source` + `is_confirmed` 必填 |
| P6 作业 | `(import_id, task_id)` | 同批次内源作业唯一 |
| 实绩账本（T08） | `(work_task_id, metric_code, unit, occurrence_date, release_key)` 中的 `release_key` 唯一 | 一笔实绩只能发布一次；重试同键返回原记录；冲正/替代生成新行，旧行不改 |
| 预警（T10） | `(rule_version, subject_type, subject_id, as_of, fact_cutoff)` + 事件轮次 | 同一事件多次重试只产生一次有效通知 |

---

## 3 类型、时间与单位规则

### 3.1 来源与证据

- 来源字段（T08 迁移新增，命名固定）：
  - `evidence_source_kind`：`real_capture` / `demo` / `synthetic` / `legacy_unknown`（**枚举值固定**，R13）
  - `source_state`：沿用 T03 已落地的 `captured` / `legacy_unknown`
- 规则：**不在演示清单里 ≠ 真实**。只有存在可判定证据（真实采集通道、业务确认）才可标 `real_capture`；否则一律 `legacy_unknown`。
- 哈希只证明内容一致性，不证明工程事实真实（R15）；不得在 UI/报告里表述为"签章"或"真实性证明"。

### 3.2 事实与账本

- 数量与单位必须成对：`quantity_done` 非空则 `quantity_unit` 必填（既有门禁已实现，T08 保持）。
- 缺值与零必须区分：`None` = 未知/未填；`0` = 确实为零。**未知不得当零参与聚合**（R08）。
- 数值类型：数量 `Numeric(18,3)`，金额 `Numeric(18,2)`，百分比 `Numeric(5,2)`。禁止用 float 做工程量/金额累加。
- 时间：库内统一 **naive-UTC**（`utcnow_naive()`）；对外 JSON 为 ISO-8601 字符串。`as_of`（查询发生日期）与 `fact_cutoff`（已知事实截点）是**两个不同参数**，任何历史重现查询都必须同时显式给出（R07）。
- 单位：跨单位不得相加（R08）。聚合键 = `(work_task_id, metric_code, unit)`；单位不一致时返回"无法比较"而不是折算。

### 3.3 计划与进度

- P6 是计划权威来源：保留导入批次、数据日期、选定基线；`physical_complete_pct`（P6 报出的实物完成）**不得**当作计划完成度使用（T09）。
- 没有日历/关系/浮时数据时降级为"无法判断关键路径"，不伪造精度。

---

## 4 权限与并发响应契约

- 项目范围必须显式（R01）：普通用户无项目 = 403；管理员全局路径必须走显式分支（已由 `resolve_project_query_scope` 统一）。
- 越权返回 **403**，不存在的同项目对象返回 **404**；不得用 404 掩盖越权判定顺序。
- 状态冲突 / 版本过期 / 幂等键冲突返回 **409**（`ConflictException`）：
  - 已提交（submitted）报告不可直改/重算/AI 覆写（T03 已实现）；
  - 审批带 `expected_version` 且版本已变化（T04 已实现）；
  - 同幂等键不同内容（T05 已实现）。
- 参数校验失败返回 **422**；服务端业务规则拒绝返回 **409** 或 **400**，不得把业务冲突伪装成参数错误。
- 批量操作：**整批拒绝，无部分写入**（T02 固定策略）。任一项无权限/状态不允许 → 整批 409/403，不写任何行。
- 并发一致性：状态流转一律用"状态条件更新（CAS）+ 行数判定"，命中 0 行即冲突；不得用"先读后写"的 check-then-act 作为唯一保护。

---

## 5 接口契约（对外形状）

- 路由前缀保持 `/api/v1`；响应统一 `ApiResponse`（`code`/`message`/`data`）。
- 失败必须可区分：无权限(403) / 未找到(404) / 状态或版本冲突(409) / 数据不足(422 或明确 message) / 外部服务异常(503)。
- 前端类型与响应契约同步更新（`frontend/src/types/index.ts` 为唯一类型源）。
- 旧端点必须通过共享领域服务写入，**不能新旧两条链各算一套数**（01 §4）。

---

## 6 五个样例手工推演（T07 验收）

### 样例 1：同部位两工序
部位 W 上"路基填筑"与"级配碎石"各建一个 WorkTask（`work_tasks`），`process_code` 不同。日报可在同一天分别确认两个任务的量。
- 结果：两条 ActualEntry，`(work_task_id, metric_code, unit)` 不同 → 各自累计，不互相吞并。
- 反例守门：若把两者建成同一个 WorkTask，累计量会被合并 → 已由"一个部位可有多个任务"的模型排除。

### 样例 2：一个任务两张图
WorkTask T 的 ActualEntry A 引用的证据来自 2 张影像（`daily_log_images` 两行）。聚合按**实绩**计一次，不按影像数计两次（R08）。
- 结果：`A_quantity` 只计一次；两图各自的 `content_sha256` 可回读。

### 样例 3：实绩修正
已发布实绩 A（100 m³）发现应为 80 m³。
- 结果：新增冲正行（-100 m³）+ 替代行（80 m³），A 原行保持不变；该任务该计量项净量 = 100 - 100 + 80 = **80 m³**（正确值），历史行仍可查、可解释"为什么少了 20"。
- 禁止：原地把 A 改成 80（那样就没有任何痕迹说明发生过更正）。

### 样例 4：旧数据无来源
历史日报（T06 审计中的 `unknown_source`，如 LEKKI 3 条未相交日报）。
- 结果：`evidence_source_kind = legacy_unknown`；不推断、不回填、不计入真实试点成效。

### 样例 5：两作业共用部位
P6 作业 A1、A2 都映射到部位 W。
- 结果：映射必须显式（`TaskPlanMapping`），且**同一实绩不得完整复制给多个作业**；未明确映射时**不计算**计划完成度（返回"无法判断"），不按比例摊派。

---

## 7 兼容与迁移路径

- 扩展—迁移—切换（01 §10）：先加可空列与兼容层 → 独立副本跑迁移与对账 → 再切读写路径；删列另需决策。
- SQLite（本地/演示）由 `create_all` 管理；PG（目标部署）由 Alembic 管理。当前 head = `031_image_content_sha256`。
- T08 迁移将一并落地：来源字段、`work_tasks`、`actual_entries`、`project_source_mappings`。

---

## 8 未决事项（需业务/用户决定，不阻塞技术工作）

1. `WorkTask` 与现有 `weekly_plan_tasks` 的关系：是"周计划任务可派生多个 WorkTask"，还是"WorkTask 就是计划任务的执行实体"？当前按前者实现，`weekly_plan_tasks` 保持不变。
2. 官方"准确率 ≥75%"的分母口径未确认（01 §11）；T12 只产出候选口径与混淆矩阵。
3. 外部通知渠道与授权目标未提供；T10 先做站内通知与持久 outbox。


### 手机本人归属与可选站内消息（053）

- GET `/mobile-settings/membership?project_id=`只返回当前登录者归属，空值不造班组。责任范围由独立mobile_memberships记录维护，不把项目可见部位当责任部位；不修改Issue.owner_id、账号项目授权或工程实绩。
- 管理员GET/PUT `/mobile-settings/membership/{user_id}?project_id=`维护当前项目启用成员；班组长须项目有效成员，部位须当前项目，职责不空/不重复。版本从0开始，过期409；维护审计只记录项目/版本/数量，不记录号码。本人GET仅展示已授权号码；管理员维护读可读原号码和授权位。无授权或负责人已离开时不可拨号。
- GET/PUT `/mobile-settings/preferences?project_id=`服务器固定user_id=调用者，拒绝额外user_id、未知字段、非布尔值，项目越界403、无登录401、过期版本409；默认result/comments=true，likes=false。该路径为本人自服务，不赋予预警处置权限。
- 只对后续新增in_app可选消息生效，不删历史/改变已读/改变业务状态；结果通知（问题关闭/作废、日报批准）受result控制；退回、整改派发/提交复查、预警及其他原必要通知保留。评论通知发本人影像/回复相关人且排除自己，重试不重复；点赞同影像同UTC日最多一条，受likes控制。失效项目成员不再接互动消息，但评论/点赞本身可按现有权限继续。
- 推送、免打扰和外部渠道未接入；页面不能请求或伪装系统通知已开启。SQLite沿显式增量升级，PG追加单head053，迁移不得改旧业务行；本轮不自动升级生产或原业务库。
