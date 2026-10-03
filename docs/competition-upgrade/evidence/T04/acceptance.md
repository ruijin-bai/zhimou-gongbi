# T04 复核对象绑定与草稿防丢

- 日期：2026-09-24；规则 R05（复核人不能是编制人；审批绑定对象与已展示 revision，过期版本返回冲突）、R06；验收人：Sol。
- 基线 HEAD `f33b70dcf09861dcd79fc50ceb9648c314fd088d`。
- 执行方式变更：本轮起由当前执行者直接实施 + 独立验收，不再经 WorkBuddy/GLM 施工。

## 问题（旧实现的实际缺陷）

| # | 缺陷 | 成因 | 后果 |
|---|---|---|---|
| 1 | 快捷键可能批错条目 | 键盘监听 effect 只依赖 `[queue.length, returnOpen]`，处理器闭包捕获注册时的 `current`/`handleApprove`；切到第二条后按 A 仍然调用旧闭包 | 批的是另一条日报（越权级别的事故） |
| 2 | 详情加载中/失败仍可批准 | 按钮只判 `busy || !detail`，没有判 `loadingDetail`；详情失败时 `detail=null` 使按钮禁用，但加载中那一瞬仍可点，且切换条目时旧详情未清空 | 用上一条的内容完成审批 |
| 3 | 审批未绑定已展示版本 | `approve/return` 只收 `log_id`，无 revision | 复核期间被合法修订后，仍按旧内容批准 |
| 4 | 队列刷新会换人 | 刷新后只夹取旧下标 | 复核对象被静默换成另一条 |
| 5 | 桌面端草稿不落本地 | 表单值只在组件 state；补图/刷新/误关页即丢 | 长文录入丢失；已有源码风险记录（T00 交接） |

## 修复

### 前端

- 新增 `src/utils/reviewQueue.ts`（纯逻辑）：`reviewActionBlockReason`（无当前条目/详情加载中/详情加载失败/处理中 一律不可动作）、`shouldIgnoreShortcut`、`nextIndexAfterRemoval`、`clampIndex`、`indexAfterReload`（按 id 找回当前条，找不到才夹取旧下标）。
- `ReviewDeskPage.tsx`：
  - 键盘监听只注册一次，动作与状态经 `shortcutStateRef` 每次渲染后刷新 —— 快捷键永远作用于当前条目；
  - 切换条目时立即清空上一条详情，并用 `detailLoadToken` + `alive` 丢弃过期响应；
  - 批准/退回按钮与快捷键统一走 `canDecide`；
  - 批准/退回带上 `expected_version = detail.version`；冲突时重新拉队列而不是继续批旧内容。
- 新增 `src/utils/dailyLogDraft.ts`：按日报 ID 分片的本地草稿（schema 版本化、含服务器版本基线），`evaluateDraft` 返回 `recoverable / conflict / stale / none`；任何存储异常都降级为"没有草稿"，绝不阻断填报；不落任何凭据字段。
- `DailyLogWorkbench.tsx`：
  - 初始化时评估草稿：本地有改动用本地值并给出提示条（一键恢复 / 丢弃）；远端已更新时**不覆盖**，明确提示冲突并要求选择；
  - 有改动且可编辑时 600ms 防抖写入本地草稿；保存/提交成功后清除草稿；
  - 有未保存改动时注册 `beforeunload` 原生确认。
- `api/dailyLogs.ts`：`approve(id, expectedVersion?)`、`return(id, reason, expectedVersion?)`。

### 后端（版本绑定，权威侧）

- `schemas/daily_log.py`：新增 `ApproveRequest`，`ReturnRequest` 增加可选 `expected_version`（`ge=1`）。
- `services/daily_log_service.py`：`approve_daily_log` / `return_daily_log` 增加可选 `expected_version`；与当前 `version` 不一致时抛 `ConflictException`（409）。保留既有状态 CAS 并发保护。
- `api/daily_logs.py`：两个端点透传 `expected_version`；不带 body 的旧调用仍走默认值。

## 验收执行

### 后端（HTTP 级，`tests/test_t04_review_binding.py`，7 passed）

| 用例 | 结果 |
|---|---|
| `approve` 带过期版本 | 409，且状态仍 `pending_review`、`version` 未变（无写入） |
| `return` 带过期版本 | 409，无写入 |
| `approve`/`return` 带匹配版本 | 200 |
| 不带 `expected_version` 的旧调用（无 body / 只有 reason） | 200，行为不变 |
| `expected_version` 为 0 或负数 | 422（参数层拒绝） |

### 前端（`node --test`，24 passed）

- `tests/reviewQueue.test.ts`：详情加载中/失败/队列空/处理中不可动作；输入框与对话框不劫持快捷键；删条后下标语义；`indexAfterReload` 按 id 找回。
- `tests/dailyLogDraft.test.ts`：写入可读回、按日报分片不串号、空字符串照原样保存、写失败返回 false 不抛错、损坏 JSON 与错误 schema 版本按"无草稿"处理、`changedKeys` 按 trim 比较、`recoverable/conflict/stale/none` 四态、草稿不含凭据字段。

### 门禁

- `npm run lint`（tsc --noEmit）：通过。
- `npm run check:architecture`（可达性）：通过，2 入口 / 107 可达模块。
- `npm run test:unit`：24 passed。
- `npm run build`（含可达性 + 单测 + tsc + vite build）：通过。

## 独立反例（未照抄既有用例）

- 后端：构造"证据齐备的待复核日报 + 过期 expected_version"，证明旧签名（无版本）会 200 通过、新逻辑 409 且**状态与版本零变化**；同时验证不带版本的旧调用仍 200，确认兼容而非"顺手把旧路径砍掉"。
- 前端：`evaluateDraft` 在"编辑期间远端已更新"时返回 `conflict` 而不是 `recoverable`，即草稿恢复不会悄悄覆盖别人的修订。

## 限制与未验证

- **未做真实浏览器操作**：本机没有可用的浏览器自动化通道，React 组件的真实 DOM 行为（快捷键实际按键、`beforeunload` 弹窗、MUI Alert 交互）未在浏览器中实操；行为规则已抽成纯函数并被单测覆盖，但"组件是否按规则接线"只由 tsc + 可达性门禁 + 代码审读保证。这是本任务最主要的未验证项。
- 本地草稿只覆盖桌面端填报页；手机端队列保护属 T05。
- 未验证跨浏览器（仅按 `localStorage` 标准 API 使用并做了失败降级）。

## 结论

**accepted（含浏览器实操未验证项）**。T04 的四类缺陷已修复并有可重跑的自动化证据：复核动作绑定已加载完成的当前条目与其展示版本，本地未保存内容可恢复、冲突不静默覆盖。
