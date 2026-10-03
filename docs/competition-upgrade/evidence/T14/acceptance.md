# T14 以任务为中心的工作页 — 验收证据

- 任务定义：`docs/competition-upgrade/03-施工与验收清单.md` §T14
- 验收人：Sol（独立执行，未经过 GPT→WorkBuddy 转派）
- 验收日期：2026-09-25
- 结论：**partial**（技术链与四类岗位动作已用真实浏览器走通；两处缺口需业务裁决/真机，见 §5）
- 上游依赖状态：T04 / T05 / T08 / T09 / T10 / T11 / T13 均已 accepted

---

## 1. 验收方式：真实浏览器 + 一次性隔离环境

T14 的验收条件是"各岗位能不能独立干完一件事"，接口全绿不等于人点得通，所以本次没有用接口自证，
而是**用真实 Chromium 走完整业务链**，并对每个关键步骤留截图。

| 项目 | 值 |
|---|---|
| 走查脚本 | `zhimou_gongbi/frontend/tools/e2e/walk-t14.mjs` |
| 启动冒烟 | `zhimou_gongbi/frontend/tools/e2e/smoke-app-boot.mjs` |
| 前端服务 | `vite preview`（**构建产物**，非 dev），`127.0.0.1:3917` |
| 后端服务 | 独立 uvicorn，`127.0.0.1:8021`，一次性 SQLite `.runtime/t14-e2e/e2e.db` |
| 数据 | 应用自身 `create_all` + `seed.py`（`SEED_TEST_ACCOUNTS=true`），4 个演示项目 |
| 隔离保证 | 脚本内 `assertIsDisposableTarget()`：必须显式 `ZHIMOU_E2E_ALLOW_WRITES=1`、必须回环地址、命中 3000/8000/8001 直接拒绝启动 |
| 未触碰 | 用户业务库 `zhimou_gongbi/backend/zhimou.db`、用户原始上传资料、用户 `:8000` 后端与 `:3000` 前端 |

执行命令（可复现）：

```
# 1) 一次性环境（清空 8021 + 一次性库）
powershell -NoProfile -File .runtime/t14-e2e/reset-env.ps1
# 2) 起隔离后端（8021）
# 3) 起构建产物预览（3917，代理 /api → 8021）
cd zhimou_gongbi/frontend
set ZHIMOU_E2E_ALLOW_WRITES=1 && set WB_BASE=http://127.0.0.1:3917 && node tools/e2e/walk-t14.mjs
```

结果：**9/9 场景通过**（`walkthrough-report.json` 的 `summary.passed = 9`），19 张截图存于 `screens/`。

---

## 2. 逐条对照 T14 验收条件

| # | 验收条件（原文） | 结果 | 证据 |
|---|---|---|---|
| 1 | 技术员一次采集到提交 | ✅ | S1：登录 → 上传真实 JPEG（带幂等键）→ 建日报 → 绑影像 → 就绪性检查 `ready:true` → 提交后 `status=pending_review` → 日报列表界面可回读 |
| 2 | 复核人证据比对与退回 | ✅ | S2：队列选中目标日报 → 键盘 `R` 开退回 → 填原因 → `POST /daily-logs/{id}/return → 200`，服务端回读 `status=returned` 且退回原因留痕（退回人=李经理） |
| 3 | 经理定位预警并处置 | ✅（角色为管理层） | S4：导入 P6 样例基线 → 对齐 2 条作业 → 扫描产生 4 条预警 → 界面可见 → 确认知悉 → 刷新后显示"已确认"与处置轨迹 |
| 4 | 资料员发布报告 | ❌ 受阻 | S5b：`POST /reports/weekly/generate` → **403 需要 reports:generate**。资料员在权限矩阵中是只读角色（2026-09-20 裁决），本条目与既有裁决冲突，**需业务裁决**，未单方面改权限矩阵 |
| 5 | 跨项目切换不串详情 | ✅ | S6：管理员切 LEKKI-LOT1 / SPFL-2024，台账页不再出现其它项目名（无串扰） |
| 6 | 键盘可操作 | ✅ | S2：`R` 打开退回对话框；`A`/`←`/`→` 同一处理器（本次修复见 §3.2） |
| 7 | 手机可操作 | ⚠️ 部分 | S7：390×844 窄屏 + 触摸 + 移动 UA 下 `/mobile/` 登录成功、进入采集界面、显示当前项目。**未做真机验收**，见 §5 |
| 8 | 不丢 T04/T05 保护 | ✅ | S3：修订推进版本 `v1 → v2`（原样重交不伪增版本）；T03 留底签名接口可用（`verification=unsigned`，提交阶段本无签名，未误报 tampered）；T05 上传幂等键生效 |
| 9 | 弱网状态与未知值可见 | ✅ | 前端 59 项单测覆盖（计数缺失不抛错、缺哈希显示 `—`、"无法核验≠通过"、AI 未确认字段不落入实绩）；S1 抽屉内 AI 观察面板对"无观察记录/识别失败"如实呈现 |

---

## 3. 走查中发现并修复的真实缺陷

走查的价值在于它抓到了所有"静态检查全绿"都抓不到的问题。本轮共 4 项，均已修复并留证。

### 3.1 【严重】构建产物整站白屏（chunk 循环依赖）

- 现象：`npm run build` 成功、`tsc` 干净、单测全绿、HTML 与资源均 HTTP 200，但页面**全白**；
  控制台 `Uncaught ReferenceError: Cannot access 'Ht' before initialization`。
- 定位：`dist/assets` 中 `vendor-*.js → vendor-react-*.js` 与 `vendor-react-*.js → vendor-*.js` 互为 import
  （`framer-motion` 依赖 react；`react-dom` 依赖 `scheduler`，而 scheduler 被分到了 `vendor`）。
  Rollup 对这种跨 chunk 循环不报错，浏览器先执行哪个 chunk 就会读到另一个尚未初始化的导出（TDZ）。
- 修复：`vite.config.ts` 的 `manualChunks` 改为按路径段精确匹配，并把 React 运行时与 `scheduler`、
  echarts 家族与它依赖的 `tslib` 各自锁进同一组，保证组间单向依赖。
- 防复发：新增 `scripts/check-chunk-cycles.mjs`（构建产物 chunk 级循环检测），已接入 `npm run build`；
  并新增浏览器启动冒烟 `tools/e2e/smoke-app-boot.mjs`（桌面 + 手机入口必须真正渲染出登录表单）。
- 反向验证：对**修复前**的产物运行检测 → 报 `vendor-BlseOG7_.js → vendor-react-BaYflxPn.js → vendor-BlseOG7_.js`；
  对修复后产物 → `✅ chunk 依赖无循环（38 个 chunk）`。

### 3.2 复核台快捷键 `R` 把字符写进退回原因

- 现象：按 `R` 打开退回对话框后，原因输入框里出现一个孤立的 `r`，
  实测留痕为 `{"reason":"r；工程量与现场不符"}`。
- 原因：`keydown` 处理器没有 `preventDefault()`，对话框 `autoFocus` 抢到焦点后，
  同一个按键的字符输入落进了输入框。
- 修复：`ReviewDeskPage` 快捷键处理分支全部加 `e.preventDefault()`。复验留痕为 `工程量与现场不符`。

### 3.3 预警处置台对无权限角色露出可点按钮（点了才 403）

- 现象：项目经理（`project_manager` 仅有 `p6:view`）能进入预警处置台，
  "扫描计划偏差"与各处置按钮可见可点，点下去才返回 403 —— 现场会以为系统坏了。
- 修复（**不放宽后端权限**，只让界面诚实）：`utils/warningDesk.ts` 新增
  `canManageWarnings(role)` / `ROLE_READONLY_REASON`，`blockedActions` / `canAct` 支持按角色收窄；
  `WarningDeskPage` 对只读角色禁用扫描按钮并给出"需要管理层权限（当前角色只读）"说明。
- 测试：新增 4 项单测（角色判定、只读角色动作全禁用、不传 role 保持原行为、管理层仍受"不能自查自纠"约束）。

### 3.4 预警处置台没有页面标题

- 现象：`/warnings` 页面没有 `PageHeader`，页面不自报家门（走查脚本靠"未闭环"这类业务文案才认出是预警台）。
- 修复：补 `PageHeader title="预警处置台"`，副标题按角色区分（可处置/只读），并说明处置全程留痕。

### 3.5 只读角色进页面即产生一次 403（走查网络日志发现）

- 现象：新加的"站内通知待发 N 条"积压提示对所有角色都去查 `/warnings/outbox/pending`，
  而该接口要求 `p6:manage`，于是项目经理一进预警处置台就在网络日志里留下一条 403
  （界面被 catch 住看不见，但日志噪音与"越权尝试"的观感都不对）。
- 修复：只在 `canManageWarnings(user?.role)` 为真时才发起积压查询。复验：只读角色网络日志仅剩 `POST /auth/login → 200`。

---

## 4. 回归门禁（本轮实际执行）

| 门禁 | 命令 | 结果 |
|---|---|---|
| 类型检查 | `npm run lint`（tsc --noEmit） | 通过 |
| 前端单测 | `npm run test:unit` | **61 passed / 0 failed**（新增 `reportSources.test.ts` 9 项、`warningDesk` 角色权限 4 项 + 积压提示 2 项） |
| 源码可达性 | `npm run check:architecture` | 通过（2 入口 / 119 可达模块，无孤儿文件） |
| 循环 import（源码级） | `node scripts/check-cycles.mjs` | 0 个循环 |
| chunk 循环（产物级） | `node scripts/check-chunk-cycles.mjs` | 通过（38 chunk，无循环） |
| 构建 | `npm run build` | 通过 |
| 浏览器启动冒烟 | `node tools/e2e/smoke-app-boot.mjs` | 通过（桌面 /login、桌面深链接、手机 /mobile/） |
| 岗位走查 | `node tools/e2e/walk-t14.mjs` | **9/9 场景通过** |
| 后端全量（SQLite） | `pytest -m "not live_api"` | 见 §6 记录 |

---

## 5. 未验证与缺口（不得当成已满足）

1. **资料员发布报告（T14 验收第 4 条）**：权限矩阵（`app/core/permissions.py`）中 documenter 只有
   `reports:view`，生成/提交需要 `reports:generate`/`reports:submit`。这是 2026-09-20 的业务裁决
   （文档员对报表只读），与 T14 验收文案直接冲突。
   **处置：不擅自改审批权限，登记为待裁决缺口**，两个出口二选一：
   (a) 业务同意后给 documenter 加 `reports:generate`/`reports:submit`；
   (b) 把该验收条目改为"项目经理发布报告、资料员只读查阅"。
2. **手机可操作**：仅用 Chromium 模拟窄屏 + 触摸 + 移动 UA，**不是真机验收**；
   相机直调、相册多选、弱网重连、离线队列在真机上的表现未验证。
3. **弱网/断网**：仅在单测层面覆盖（计数缺失、未知值显示），未做真实网络抖动/断网重启走查。
4. **真实数据**：全部使用演示种子数据与仓库自带**样例** XER（`tests/fixtures/leki_sample.xer`，
   文件内自述 SAMPLE）。本证据不构成真实项目、真实准确率或效率提升的证据。
5. **演示种子的影像无真实文件**：`seed.py` 写入的影像 `file_path` 指向不存在的文件，
   因此走查中 9 次 `GET /images/{id}/thumbnail → 404`、评审截图中缩略图为黑块。
   属演示数据本身的性质，不是接口缺陷；真实上传的影像缩略图正常（S1 中自传影像）。
6. **未覆盖的 T14 步骤原文**："角色默认待办""旧页面渐进引导"只做了入口与只读边界核验，
   未逐页核对默认待办排序是否符合岗位预期。

---

## 6. 后端全量回归

命令：`cd zhimou_gongbi/backend && pytest -m "not live_api" -p no:cacheprovider -q -rs`
（SQLite 隔离库，`ZHIMOU_TEST_PG_DSN` 置空）

结果：**300 passed, 8 skipped, 9 deselected**（71.34s，exit 0）。
其中 8 个 skip 全部是"未设置 `ZHIMOU_TEST_PG_DSN` 时跳过 PG 一致性套件"，
另 1 个是 `test_permission_matrix` 的 admin 旁路用例 —— 即**没有靠 skip 换绿灯**。

T14 新增的后端用例 `tests/test_t14_task_center.py`（6 项）与 `tests/test_t13_report_sources.py`、
`tests/test_t11_ai_observation.py` 同批评分通过；另有 T16 的 `tests/test_t16_ops.py`（14 项）同批通过。

PG 一致性套件（`tests/test_t15_pg_consistency.py`）本轮未重跑（T15 已 accepted 并留证），
其"全量套件在 PG 上跑不通"的测试夹具限制保持不变（见 `STATUS.json` 的 T15 blocker）。

---

## 7. 产物清单

- `docs/competition-upgrade/evidence/T14/walkthrough-report.json`（9 场景、每步 ok/detail、写请求与失败响应、页面级 JS 报错）
- `docs/competition-upgrade/evidence/T14/screens/*.png`（19 张：四岗位关键页 + 预警处置前后 + 只读边界 + 报表来源面板 + 手机端）
- 新增/修改代码：
  - `zhimou_gongbi/frontend/vite.config.ts`（chunk 分组修正 + `preview` 代理）
  - `zhimou_gongbi/frontend/scripts/check-chunk-cycles.mjs`、`scripts/check-cycles.mjs`
  - `zhimou_gongbi/frontend/tools/e2e/walk-t14.mjs`、`tools/e2e/smoke-app-boot.mjs`
  - `zhimou_gongbi/frontend/src/utils/reportSources.ts` + `tests/reportSources.test.ts`
  - `zhimou_gongbi/frontend/src/utils/warningDesk.ts`（角色权限收窄）+ `tests/warningDesk.test.ts`
  - `zhimou_gongbi/frontend/src/components/report/ReportSourcesPanel.tsx`
  - `zhimou_gongbi/frontend/src/components/ai/AiObservationPanel.tsx`（挂到影像详情抽屉）
  - `zhimou_gongbi/frontend/src/components/image/ImageDrawer.tsx`、`src/pages/WarningDeskPage.tsx`、
    `src/pages/ReviewDeskPage.tsx`、`src/pages/ImageCenterPage.tsx`、`src/pages/ReportPage.tsx`、
    `src/pages/ExceptionBoardPage.tsx`（接入路由 `/exceptions`）、`src/App.tsx`、`src/utils/constants.ts`
  - `zhimou_gongbi/backend/app/api/fact_ledger.py` + `app/services/fact_ledger_service.py`（任务中心聚合）
  - `zhimou_gongbi/backend/tests/test_t14_task_center.py`
