# T07 领域与接口契约固化 —— 独立验收

- 日期：2026-09-24；验收人：Sol；基线 HEAD `f33b70dcf09861dcd79fc50ceb9648c314fd088d`。
- 产物：`docs/competition-upgrade/domain-contracts.md`（唯一新增文件；本任务不批量实现业务，未改任何源码与数据库）。

## 一、做了什么

按 `01-顶层设计.md` 第 5 节逐一映射 14 个逻辑实体到现有模型，明确"已具备 / 部分具备 / 缺失"，并把缺失项的落点分配到 T08/T09/T10/T11/T13，避免同一实体在两个任务里各建一套。

## 二、映射结论与证据

用实际存在的模型文件核对（不是凭印象）：

| 设计实体 | 实际落点 | 核对方式 |
|---|---|---|
| `EvidenceAsset` | `site_images`（含 `content_sha256`、`idempotency_key`、`exif_data`、`capture_method`） | 读 `app/models/image.py` |
| `FactRevision` | `daily_logs` + `daily_log_versions` + `daily_log_field_values`（含 `source`/`is_confirmed`） | 读 `app/models/daily_log.py` |
| `PlanSnapshot`/`Activity` | `p6_imports`（sha256、xer_project_name）+ `p6_tasks`（planned_*、phys_complete_pct、align_*） | 读 `app/models/p6.py` |
| `TaskPlanMapping`（现状） | `p6_tasks.workpoint_id` + `align_method` + `align_confidence` + `excluded` | 同上 |
| 计划任务与唯一键 | `weekly_plan_tasks`，`UniqueConstraint(project_id, workpoint_id, week_start)` | 读 `app/models/production_plan.py` |
| `ReportRevision`/`ReportSource` | T03 已落地（`scope_key`/`revision_number`/`revision_of_id`/`source_snapshot`/`source_state`/`metric_version`/`source_cutoff_at` + 唯一索引） | T03 acceptance 与 030 迁移 |
| 缺失项 | `ProjectSourceMapping`、`WorkTask`、`ActualEntry`、`Warning`/`WarningEvent`、`OutboxDelivery` | 模型目录 18 个文件中无对应表 |

## 三、固定的契约要点

1. **唯一键**：周报/月报 `(project_id, 周期, scope_key, revision_number)`；影像 `idempotency_key`（同键同内容，异内容 409）；分项计划 `(project_id, workpoint_id, week_start)`；日报字段值 `(daily_log_id, field_key)`；P6 作业 `(import_id, task_id)`；T08 账本以 `release_key` 唯一。
2. **类型与时间**：数量 `Numeric(18,3)`、金额 `Numeric(18,2)`、百分比 `Numeric(5,2)`，禁用 float 累加；库内 naive-UTC；`as_of` 与 `fact_cutoff` 是**两个参数**，历史重现查询必须同时显式给出。
3. **缺值与零分离**：`None` = 未知，`0` = 确实为零；未知不得当零参与聚合。
4. **单位**：跨单位不得相加；聚合键含 `unit`；单位不一致返回"无法比较"。
5. **并发与响应**：403 越权 / 404 不存在 / 409 状态或版本或幂等键冲突 / 422 参数；批量操作**整批拒绝、无部分写入**；状态流转一律 CAS + rowcount 判定。
6. **来源枚举固定**：`evidence_source_kind ∈ {real_capture, demo, synthetic, legacy_unknown}`；"不在演示清单里 ≠ 真实"。
7. **禁止平行体系**：旧端点必须经共享领域服务写入；`RecognitionResult`/`DailyLog` 等既有表不另建同义表。

## 四、五个样例推演结论

| 样例 | 推演结果 | 是否有歧义 |
|---|---|---|
| 同部位两工序 | 两个 WorkTask，实绩按 `(work_task_id, metric_code, unit)` 分别累计，不互相吞并 | 无 |
| 一个任务两张图 | 实绩只计一次，不按影像数重复计量 | 无 |
| 实绩修正 | 冲正 -100 + 替代 80 → 净量 80；原行不改，可解释 | 无（初稿曾把净量写错，已修正为 80） |
| 旧数据无来源 | `legacy_unknown`，不推断、不回填、不计入真实成效 | 无 |
| 两作业共用部位 | 映射必须显式；未明确映射时不计算计划完成度（返回"无法判断"），不按比例摊派 | 无 |

## 五、限制与未验证

- **本任务只出契约文档，未实现**：`work_tasks`、`actual_entries`、`project_source_mappings`、来源字段、`Warning`/`OutboxDelivery` 均为 T08/T10 的施工内容。T07 验收不代表这些能力存在。
- **未做数据库约束落地**：文档里写的唯一键中，尚未实现的部分只有文档约束力，数据库层约束在对应迁移中落地后才有效。
- **未与业务方确认**第 8 节的 3 项未决（WorkTask 与周计划任务的精确关系、官方准确率分母、外部通知授权）。
- 未运行任何测试（本任务无代码改动）；未触碰业务库。

## 结论

**accepted**。契约已固化并可作为 T08/T09/T10/T11/T13 的共同依据；缺口清单明确、落点唯一，未出现同一实体两处建表的冲突。
