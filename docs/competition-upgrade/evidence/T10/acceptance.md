# T10 预警、通知与反馈

- 日期：2026-09-24；规则 R10（业务变更与账本/outbox 同事务）、R05 同类要求（同一责任人不得独立复查自己的处置）；验收人：Sol。
- 依据 01 §7.6/7.7（生命周期与 outbox）与 `domain-contracts.md` 第 1/2 节。**外部真实推送未接**：需用户授权目标后才做，本任务只做站内通知与持久 outbox。

## 一、为什么预警必须落表（而不是每次查询现算）

| 现算的三个必然问题 | 落表后的处理 |
|---|---|
| 无法追责闭环 | `warnings` 记责任人与期限，`warning_events` 只追加记录每次流转 |
| 重试会重复通知 | `outbox_deliveries` 唯一键 `(event_key, channel, recipient_ref)` —— 同一事件同一渠道同一收件人只投一次 |
| 阈值改了说不清"上月为什么报" | `rule_code` + `rule_version` + `rule_params` 随预警落库，口径可复算 |

## 二、实现

### 模型（`app/models/warning.py`）

- `Warning`：规则版本化三件套、口径（`as_of`/`fact_cutoff`/`plan_version`）、对象与证据引用、
  `evidence_sufficient`、责任人/期限、`linked_issue_id`（与现场问题台账打通，避免两套处置台账）、
  状态与轮次、`dedup_key` 唯一。
- `WarningEvent`：`round` + `action` + `from_status/to_status` + `actor` + `note`，只追加。
- `OutboxDelivery`：`event_key`/`channel`/`recipient_ref` 唯一，`attempt`/`next_attempt_at`/`receipt`/`last_error`。

### 规则（`app/services/warning_rules.py`）

五条 v1 规则，全部带阈值与版本：`P6_TASK_OVERDUE`、`P6_FLOAT_EXHAUSTED`（≤8h）、
`P6_PROGRESS_BEHIND`（>10pp）、`FACT_NOT_REPORTED`、`FACT_UNIT_INCOMPARABLE`。
**`FACT_NOT_REPORTED` 与 `FACT_UNIT_INCOMPARABLE` 标记为证据不足**：前者是"应报未报"（资料问题），
后者是"单位不可比"（不折算不相加）——这两类绝不与"实际落后"混计。

### 服务（`app/services/warning_service.py`）

- 扫描：`dedup_key = 规则版本 + 对象 + 口径`，重复扫描只刷新可变量，**不重置已有生命周期状态**（已关闭的不会被重新打开）。
- 生命周期：`open → acknowledged → in_progress → pending_review → closed`，另允许 `dismiss`（必须写原因）、
  从 `pending_review` 退回与从 `closed` 重开（`round + 1`，历史轮次保留）。
- 关闭前强校验：必须有 `submit_review` 记录，且**提交复查的人不能是关闭的人**；关闭必须写复查结论。
- 通知：`enqueue_notification` 与业务变更同事务写 outbox；`deliver_pending` 投递失败按 1/2/4 分钟退避重试，
  超过 3 次标记 `failed` 而不是无限打扰；**没有责任人时不发明收件人**（宁可不发）。
- 列表：证据不足的预警**排在最前**，并返回 `evidence_label` 供界面显式区分（不能只靠颜色）。
- 事件预加载用 `selectinload`，`to_dict` 在未加载时返回空列表 —— 避免 async 会话里懒加载导致 500。

### 接口（`/api/v1/warnings`）

`GET /rules`、`GET /`（按状态/严重度/证据/责任人筛选）、`GET /{id}`、`POST /scan`、
`POST /{id}/transition`、`GET /outbox/pending`。查看用 `p6:view`，扫描与流转用 `p6:manage`。

### 迁移

`034_warnings_outbox`（head → 034）：建三张表；状态列用 `VARCHAR+CHECK`（不建原生 ENUM，避免加值要 `ALTER TYPE`）。

## 三、验收执行

### 服务层（`tests/test_t10_warnings.py`，10 passed）

| 用例 | 结果 |
|---|---|
| 同口径重复扫描 | 第二次 `created == 0`、`updated >= 1`，总数不变 |
| 证据不足单列 | 列表首条即 `FACT_NOT_REPORTED` 且 `evidence_sufficient=False`，`evidence_label` 含"证据不足" |
| 单位不一致 | 只出 `FACT_UNIT_INCOMPARABLE`（info），**不产生** `P6_TASK_OVERDUE` |
| 完整生命周期 | acknowledge→start→submit_review→close 全通；事件轨迹从 create 起完整 |
| 自查自纠 | 同一人提交并关闭 → `ForbiddenException("不得独立复查")` |
| 缺复查结论 | `ValidationException` |
| 重开 | `round` 1→2，`closed_at` 清空，历史轮次 `{1,2}` 都在 |
| 非法流转 | open 直接 close → `ConflictException`；dismiss 无原因 → `ValidationException` |
| outbox 去重 | 重复入队同一目标仍只有 1 行 |
| outbox 重试 | 失败后 `attempt=1` + 退避；未到点不重试；超 3 次转 `failed` 并留 `last_error`；另一渠道独立投递成功并留回执 |
| 无责任人 | 不产生任何 outbox 行（不发明收件人） |
| 规则目录 | 每条规则带版本，阈值可读 |

### 接口层（`tests/test_t10_warning_api.py`，8 passed）

规则目录可读；技术员扫描 403；无导入时扫描 `created == 0` 且 notes 说明"尚未导入"；非法 `as_of` 返回 422；
不存在的预警流转返回 404（不是 500）；跨项目访问 404/403（项目隔离）；待投递列表仅 `p6:manage` 可见；
三条路由已注册。

迁移守卫：head 034，`test_stage1b_guards` / `test_stage2a_guards` / `test_migration_fk_type_consistency` 15 passed。

## 四、独立反例

- 反例 1：`open` 直接 `close` —— 旧式实现往往允许"点一下就关"，本实现 409。
- 反例 2：同一人 `submit_review` 后自己 `close` —— 403 拦截。这是"处置闭环"最容易走过场的地方。
- 反例 3：同一事件重复入队 —— 唯一键保证仍只有一行；**我在写用例时先踩了"跨用例共用测试库导致计数串号"的坑（`visited`/`failed` 是全局计数），已改为只断言本用例那条投递**。这本身也说明：断言必须限定作用域，否则测试会假绿或假红。
- 反例 4：没有责任人时不应有通知 —— 断言 outbox 为空，防止"随便找个管理员当收件人"。

## 五、限制与未验证

- **外部渠道未接**：`channel` 支持 `in_app/email/sms/webhook`，但**只在测试里用注入的 sender 验证**；真实短信/邮件/webhook 目标与授权未提供（01 §11 列为未知条件）。站内通知为默认渠道，成功即写回执。
- **未做投递守护进程**：`deliver_pending` 是显式调用（可被定时任务/运维脚本调），本轮**没有**配置后台定时器（需部署环境与用户决定，属 T16）。
- **未与现场问题台账双向打通**：`linked_issue_id` 字段已就位，但没有"从预警一键登记问题"或反向关联的 API/UI（属 T14 工作页）。
- **未接前端界面**：本轮只到接口层，预警列表/处置界面未做（属 T14）。
- **未验证真实预警准确率**：规则阈值是 v1 工程默认值，未在真实项目数据上评估；官方"准确率 ≥75%"的分母口径仍未确认（01 §11），因此本任务**不声明任何准确率**。
- PG 未实跑；034 的 PG 分支只做静态审读。

## 结论

**accepted（技术链贯通，外部推送与准确率未验证）**。T10 的四条硬要求有可重跑证据：预警生命周期可审计且轮次保留、重试不重复通知、证据不足与实际落后分开、处置复查不允许自查自纠。
