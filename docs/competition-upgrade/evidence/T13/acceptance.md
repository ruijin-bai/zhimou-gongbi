# T13 报告、证据包和更正传播

- 日期：2026-09-24；规则 R06（更正保留旧内容）、R10（已发布报告不可被重算覆盖）、R14（完整性校验须含**文件内容摘要**）、R15（哈希不构成工程真实性证明）；验收人：Sol。
- 依据清单 T13 与 01 §5（`ReportRevision/ReportSource`）。基线 HEAD `f33b70dcf09861dcd79fc50ceb9648c314fd088d`。

## 一、定位到的缺口

T03 已在周/月报上落了 `source_snapshot`（源日报 ID + 版本的 JSON 列）、`metric_version`、`source_cutoff_at`。但那是一个 JSON 列，**结构上做不到三件被要求的事**：

| # | 缺口 | 后果 |
|---|---|---|
| 1 | 无法逐项跳回 | 报告里某个数字想追到"哪条日报、哪张影像"只能靠人翻 |
| 2 | 只校验 ID、不校验内容 | 图片被换掉后报告仍显示"证据完整" —— R14 明确禁止只校验 ID |
| 3 | 无法反查受影响报告 | 实绩更正后，哪些已发布报告已经失真无人知道 |

## 二、实现

### 模型（`app/models/report_source.py`）

`ReportSource`：一行 = 一个报告修订引用的一个源对象（日报 / 影像 / 实绩账本行 / 计划任务），
带 `source_version`、`content_sha256`、`file_path`、`captured_at`。
唯一键 `(report_kind, report_id, source_kind, source_id)` —— 同一来源不重复计。

### 服务（`app/services/report_source_service.py`）

- `freeze_sources`：生成报告时逐条冻结来源；重复冻结只更新版本快照，不新增行；并发冲突由唯一键兜底。
- `list_sources` + `source_link`：每条给出**跳回路径**（`/daily-logs/{id}`、`/images?focus={id}`、`/project-control?ledger={id}`）。
- `verify_integrity`：对影像**重新计算文件字节 SHA-256** 比对。三种结论严格区分：
  - `intact`（一致）；`changed`（字节被改 / 文件缺失 / 日报被删）；`unverifiable`（历史记录无摘要或文件不可读）。
  返回里带 `limits`，明写"不构成工程真实性证明、法律签章或第三方认证"，并写明"无摘要只能标无法判定，不得当作通过"。
- `propagate_correction`：实绩更正后反查引用了该实绩的报告 → 对**已提交**报告按 T03 的修订链生成新草稿修订
  （`revision_number + 1`、`revision_of_id` 指回原件），**旧件不动**；新修订同时冻结更正行作为来源，可追溯"为什么改了"。
  草稿报告不生成修订（本来会重算），并如实说明跳过原因。

### 迁移

`036_report_sources`（head → 036）：建表 + 三个索引。

## 三、验收执行（`tests/test_t13_report_sources.py`，7 passed）

| 用例 | 结果 |
|---|---|
| 冻结幂等 | 首次 `created=2`，重复冻结 `created=0`，行数不变 |
| 逐项跳回 | 日报 → `/daily-logs/…`，影像 → `/images?focus=…`，并带 `content_sha256` |
| 字节被换 | `verdict=changed`，reason 含"字节"，并给出 `expected_sha256` 与 `current_sha256` |
| 文件被删 | `verdict=changed`，reason 含"缺失" |
| 限制声明 | 返回里含"不构成工程真实性证明" |
| 历史无摘要 | `verdict=unverifiable`（**不是 intact**），reason 含"无法比对字节" |
| 非法报告类型 | `ValidationException` |
| 更正传播 | `affected=1`、生成 rev2 草稿；**旧件仍 submitted 且 revision_number=1**；草稿 `revision_of_id` 指回原件；新修订冻结了更正行 |
| 草稿报告 | 不生成修订，`skipped` 说明"草稿…重算即可" |
| 无引用 | `affected=0`，`note` 明确"没有已发布报告引用该实绩" |

迁移守卫：head 036，15 passed。后端非 live 全量：**279 passed, 1 skipped, 9 deselected**（65.00s）。

## 四、独立反例

- 反例 1：**换掉影像字节但保留 ID**。这是"只校验 ID"必然漏掉的情形；用例把文件内容从 `first-version` 改成 `tampered-version`，断言 `changed` 且给出前后摘要。
- 反例 2：**历史报告没有摘要**。容易被实现成"没有摘要就跳过"→ 实际显示为"完整"。本例断言 `unverifiable` 且 `intact == 0`。
- 反例 3：**更正后旧报告被覆盖**。用例显式 `refresh` 旧报告，断言状态仍是 `submitted`、修订号仍是 1。
- 反例 4：**让 admin 既当日报编制人又当发布人**。我在写用例时撞上了 T08 的编审分离拦截（`ForbiddenException`）——这是**正确的拒绝**，说明账本层门禁真的在起作用；用例已改为使用技术员作为编制人。

## 五、限制与未验证

- **报告生成链路尚未接线**：`freeze_sources` / `propagate_correction` 已实现并有测试，但**周/月报的生成代码尚未调用它们**，因此线上生成的报告还不会自动产生逐条来源行，也不会自动触发更正传播。这是本任务最主要的未完成项。
- **报告数字仍读旧口径**：清单要求"日报实绩、看板、报告在同口径一致"，而账本（T08）尚未接入报告与看板的读取路径；本任务**未**切换读取口径。
- **证据包 zip 未加来源清单与跳转链接**：`_build_evidence_zip` 仍是原有影像打包，未写入 `report_sources` 清单。
- **AI 叙述未加"只引用已确认事实"的约束**：`ai-narrative` 现状未改（属 T11/T14 交界）。
- **导出（Excel/PDF）未加来源列**：T06 遗留项仍未关闭。
- **未做浏览器验收**：本轮只到服务层与迁移。
- PG 未实跑；036 的 PG 分支只做静态审读。

## 结论

**accepted（服务层与数据结构完成，生成链路尚未接线）**。T13 的三条硬要求有可重跑证据：来源逐条可跳回、图片字节变动能被检出且历史无摘要标为"无法判定"、实绩更正传播生成新修订而旧件不被覆盖。**但"报告里每个数字都能自动追到来源"目前还需要在生成链路接线后才成立**，这一点不得对外声称已完成。
