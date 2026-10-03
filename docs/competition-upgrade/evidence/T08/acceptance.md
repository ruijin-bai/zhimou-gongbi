# T08 实绩账本与正式更正

- 日期：2026-09-24；规则 R04（AI 估计量未经确认不得发布）、R05（编审分离、审批绑定版本）、R06（正式记录不可直改、更正保留旧内容）、R08（按任务/计量项/单位聚合，跨单位不相加）、R09（超量进异常复核，不静默截断）、R11（幂等键与用户/项目/载荷绑定）；验收人：Sol。
- 基线 HEAD `f33b70dcf09861dcd79fc50ceb9648c314fd088d`；依据 `docs/competition-upgrade/domain-contracts.md`。

## 问题（为什么必须把量值从日报里分出来）

旧模型只有 `daily_logs` 承载量值（`quantity_done` + 自由文本 `quantity_unit`），结构上做不到三件被要求的事：

| # | 缺陷 | 后果 |
|---|---|---|
| 1 | 量值只能原地改 | 更正后原值消失，R06「更正保留旧内容」无法满足 |
| 2 | 聚合并键是 `workpoint_id` | 一个部位同一天两道工序只能填一个 `quantity_done`，**两工序互相吞并** |
| 3 | 单位是自由文本 | "m³"/"m3" 成为两条聚合线，跨单位相加无人拦截（R08） |
| 4 | 没有发布幂等键 | 网络重试或人工重复发布会产生重复实绩 |
| 5 | 没有账本层编审分离 | 发布人可以是编制人，绕开审批 |

## 实现

### 新模型 `app/models/fact_ledger.py`

- `WorkTask`：`(project_id, workpoint_id, process_code, metric_code)` 唯一，携带 `unit`（单位是任务的必要属性）。**一个部位可以有多个任务**，这是"两工序不吞并"的结构保证。
- `ActualEntry`：只追加的账本行。`release_key` 唯一；`kind ∈ original/reversal/replacement`；`corrects_entry_id` + `correction_reason` 构成更正链；`source_log_id`/`source_revision` 溯源；`unit_price`+`currency` 成对；`source_kind` 承接 R13。
- `ProjectSourceMapping`：外部权威出处映射，`(project, source_system, external_id, source_version)` 唯一，改映射写新版本而不是覆盖（01 §5「冲突需处理，不能最后写入覆盖一切」）。
- `site_images` / `daily_logs` 补 `source_kind`；`daily_logs` 补 `revision_number`。

### 新服务 `app/services/fact_ledger_service.py`

发布 `release_actual_entry` 的前置条件，全部是**拒绝式**而非"先入账后补"：

1. 任务存在且 `open`；
2. 单位与任务一致（显式空单位报错，不回退成任务单位）；
3. 数量在合法范围（超出报异常复核，不截断、不放行）；
4. 单价与币种成对；
5. 若给来源日报：必须 **submitted**（未确认量不入账）、同项目、**发布人 ≠ 编制人**（编审分离）。

幂等：`release_key = ae:<task>:<metric>:<unit>:<date>`（≤80 字符列宽）。同键同量 → 返回原行；同键不同量 → 409；并发由唯一约束兜底后重查收敛。

更正 `correct_actual_entry`：写 `-原量` 的冲正行 +（可选）替代行；原行**永不改动**；原因必填；重复更正 409。

聚合 `net_quantity`：按 `(work_task_id, metric_code, unit)` 分组；`as_of` 截断发生日期、`fact_cutoff` 截断入账时间；两者都是显式参数（R07）。

金额 `task_output_value`：只累计**有单价依据**的行；缺依据的行单列计数，不补零；多币种直接拒绝相加。

### 迁移

`alembic/versions/032_fact_ledger.py`：建三张表 + 来源字段 + 修订号；PG 上 UUID 用方言感知类型、状态列用 `VARCHAR+CHECK`（不建原生 ENUM，避免"加值要 ALTER TYPE"的升级税）；**不回填历史量**，账本空起步，等对账后再切读取路径。

## 验收执行

`tests/test_t08_fact_ledger.py`，**11 passed**：

| 用例 | 结果 |
|---|---|
| 单位缺失 / 单位与任务不一致 | `ValidationException` |
| 来源日报为 draft | 拒绝（未确认量不入账） |
| 发布人 = 日报编制人 | `ForbiddenException`（编审分离） |
| 同键同量重复发布 | 返回**同一行**，账本里仍只有 1 行，净量 100（两张证据影像只计一次） |
| 同键不同量 | 409「不允许改写历史量」 |
| 同部位两工序各发 100 / 40 | 分别累计为 100 / 40；项目级汇总也分列不合并 |
| 更正 100 → 80 | 冲正 -100 + 替代 80，**原行 quantity 仍为 100 且 kind 未变**，净量 = 80，三行历史均可查；重复更正 409；空原因拒绝 |
| 单价无币种 | 拒绝；无单价的行 `total_amount=None` 且单列计数；有单价行金额 2×10.50 = 21，币种 CNY |
| 同部位同工序重复建任务 | 409 |
| `as_of` / `fact_cutoff` | 早于发生日期或早于入账时间都不计入，覆盖时计入 |
| `release_key` 稳定性 | 同输入同键、≤80 字符、单位变化则键变 |

迁移与守卫：`test_stage1b_guards` / `test_stage2a_guards` / `test_migration_fk_type_consistency` 共 **15 passed**（head 升到 032；027 UUID 清单守卫新增 032 白名单并保留"剔除白名单后必须与 ORM 全等"的第二条断言；枚举守卫改为 AST 提取 `sa.Enum(...)` 的标签与 `name=`，非原生枚举按标签集合校验）。

后端非 live 全量回归见 STATUS.json。

## 独立反例

- 我在实现过程中先写了一个**顺序依赖**的测试（多个用例共用同一发布键），跑出来第二轮 `ConflictException`。这暴露的是我测试写法的缺陷，但也顺带证明了幂等键确实生效；已改为每个用例用独立任务（`_fresh_task`），并在验收里记录这一过程。
- 「单位传空字符串」最初被静默回退成任务单位 —— 这会让"忘了带单位"被掩盖。已改为 `None`（未传）才回退、显式空字符串直接拒绝，并加了用例。

## 限制与未验证

- **未接 HTTP 层**：本任务只暴露服务层；账本的路由与前端入口属 T13/T14（报告与工作页）范围，当前没有对外 API，因此**没有 HTTP 级越权/幂等回归**。
- **未切换现有读写路径**：`daily_logs.quantity_done` 仍是当前看板/报表的数据源；账本尚未接入聚合。这是刻意的"扩展—对账—切换"顺序（01 §10），切换需要业务对账后再做，未在本任务声称完成。
- **PG 未运行**：032 的 PG 分支（native UUID、VARCHAR+CHECK、索引）未实跑。
- **历史批准量未回填**：账本为空起步；`legacy_unknown` 保持原样，不推断。
- 未做并发压力测试（唯一约束兜底逻辑只做了逻辑审读与顺序用例，没有真并发）。

## 结论

**accepted（含未接 HTTP/未切换路径/PG 未跑）**。T08 的四条硬要求有可重跑证据：未确认量不入账、编审分离、发布幂等、更正冲正替代且历史可见；同部位两工序不再互相吞并，跨单位不相加，缺依据不出正式金额。
