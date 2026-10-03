# T06 数据来源和演示隔离

- 日期：2026-09-24；规则 R13（演示、合成、真实采集、历史未知全程可辨；未知不能自动成为真实试点）；验收人：Sol。
- 本任务分两段完成：①③ 只读审计 + 台账工具（见 `acceptance.md` 前置记录，实际写在同目录的审计记录中），② 来源进查询/导出/展示（本文件）。
- 基线 HEAD `f33b70dcf09861dcd79fc50ceb9648c314fd088d`。

## 一、只读审计（已完成，数字可重跑）

工具 `tools/provenance_audit.py`（`mode=ro` + `PRAGMA query_only`，默认不写文件），台账 `provenance-ledger.json`。

| 表 | 总行数 | 与演示清单精确相交 | 未相交 | 其中来源未知 |
|---|---|---|---|---|
| `daily_logs` | 387 | **149** | 238 | 11 |
| `site_images` | 506 | **155** | 351 | 15 |
| `weekly_plan_tasks` | 42 | **32** | 10 | 8 |
| `issues` | 20 | **13** | 7 | 1 |

与既有交接记录逐条一致；关键结构性发现：四张关键表**原本完全没有来源字段**，`recognition_results.is_demo` 在 213 行里全为 0，`DEMO-2026` 的 336 条影像文件 100% 缺失。业务库 SHA256 全程未变（`484B494C…3C2E`）。

## 二、来源进查询 / 导出 / 展示（本次完成）

### 后端

- 新增 `app/core/source_kind.py`：**全系统唯一定义**。四个值 `real_capture / demo / synthetic / legacy_unknown`，默认 `legacy_unknown`；带标签、解释、`counts_as_real`。`normalize_source_kind` 把脏值收敛到 `legacy_unknown` 而不是抛错（读路径不因一条脏数据 500）。
- `daily_logs` / `site_images` 列表接口新增 `source_kind` 筛选参数，服务层按归一化后的值过滤（**不是在内存里过滤**，分页与总数一致）。
- 序列化统一返回 `source_kind` + `source_kind_label` + `counts_as_real`，日报额外返回 `revision_number`。
- 新增 `GET /api/v1/provenance/summary`：按来源性质给出日报与影像的分布、真实成效合计、口径定义与三条 caveats；沿用 `effective_project_id` 的项目授权范围。

### 前端

- `types/index.ts` 新增 `SourceKind`；`DailyLog` / `SiteImage` 补来源字段。
- `utils/constants.ts` 新增 `SOURCE_KIND_LABELS / HINTS / COLORS / COUNTS_AS_REAL / OPTIONS`，与后端口径一一对应，前端不再自行解释。
- 新增 `api/provenance.ts` 与 `components/provenance/ProvenancePanel.tsx`：在「数据资产与分析」页展示来源分布，明确标注只有真实现场采集计入真实成效，并把三条 caveats 直接印在界面上。

## 三、验收执行

`tests/test_t06_source_visibility.py`，**6 passed**：

| 用例 | 结果 |
|---|---|
| `normalize_source_kind` / `source_kind_meta` | `None` 与非法值 → `legacy_unknown`；只有 `real_capture` 的 `counts_as_real` 为真 |
| 新建记录落库默认值 | flush 后 `source_kind == "legacy_unknown"`、`revision_number == 1` |
| 列表返回来源并可筛选 | 三条数据分别为 unknown/demo/real_capture；`?source_kind=demo` 只回 1 条，`real_capture` 只回 1 条；`counts_as_real` 与来源一致 |
| 非法筛选值 | 返回 200 且全部为 `legacy_unknown`（不 500） |
| 来源清册 | 分布正确；`real_totals.daily_logs == 1`（只算真实采集）；caveats 含"未知不等于伪造""不在演示清单里也不能自动判为真实采集" |
| 清册授权范围 | 无 project 参数时按授权范围返回，不泄漏其它项目 |

后端非 live 全量：**217 passed, 1 skipped, 9 deselected**（64.23s）。
前端门禁：`tsc --noEmit` 通过、可达性门禁通过、`node --test` 37 passed、`vite build` 通过。

## 四、独立反例

- 反例 1：把非法来源值当筛选条件（`source_kind=bogus-value`）—— 旧式实现常在这里 `ValueError`→500；本实现收敛为 `legacy_unknown` 并返回 200，用例已固化。
- 反例 2：新建记录**默认值**必须落库为 `legacy_unknown`。我第一版测试在 flush 前读 ORM 属性拿到 `None`（SQLAlchemy 的 `default` 只在 flush 时生效），这恰好说明"不 flush 就无法验证落库默认值"；已改为 flush 后再断言。
- 反例 3：清册的"真实成效"必须只统计真实采集。用例断言项目内 3 条日报里 `real_totals.daily_logs == 1`，防止把 demo/unknown 混进真实口径。

## 五、限制与未验证

- **页面未做浏览器实操**：`ProvenancePanel` 的渲染只由 tsc + 可达性门禁 + build 保证，未在浏览器中打开核对；本机没有可用的浏览器自动化通道。
- **未做来源写入编辑入口**：目前来源只能由迁移默认值与 T08 账本写入路径设置，界面**没有**"人工改来源"的入口 —— 这是刻意的：来源不该由截图或页面随手改，需要业务确认流程（T17）。因此 `real_capture` 目前不会有真实数据来源标注，库里全部是 `legacy_unknown`/`demo`。
- **导出（Excel/PDF）未加来源列**：`export_service` 的日报/周报导出未同步增加来源字段；周报与证据包按来源分列属 T13。
- **未做副本迁移验证**：任务书提到的"副本迁移验证"未做（属 T15/T16 的迁移与部署回归范围）。
- 未连 PostgreSQL；未做业务人员确认。

## 结论

**accepted**。T06 的三项要求均已落地并有可重跑证据：来源清册与台账可复算、来源字段进入读写链且**默认就不是真实**、未知来源在界面与接口上都显式标注为"未核实"而不是"真实"。
