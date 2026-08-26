# 智眸·工笔文档索引

本目录同时包含“当前事实文档”和“历史设计/规划文档”。为避免代码快速迭代后出现文档口径冲突，统一按以下优先级使用。

## 当前事实源

1. **`CURRENT_STATE.md`**：当前 `main` 代码已实现能力、实现边界、P0/P1/P2 缺口。判断“现在有没有做”时优先看这里。
2. **根目录 `README.md`**：运行入口、开发/部署方式、验证命令与安全边界。
3. **`QA_REPORT.md`**：最近一次自动化验证基线以及没有被 CI 覆盖的风险。
4. **`MOBILE_CAPTURE.md`**：手机采集端当前行为、离线队列与 PWA 能力边界。

## 需求与架构文档

- `PRD.md`：产品目标、需求池和验收目标。其 P0/P1/P2 是产品目标态，不等同于当前全部完成。
- `ARCHITECTURE.md`：总体架构演进文档。涉及表数量、迁移数量、页面结构和阶段结论时，以 `CURRENT_STATE.md` 和当前代码为准。
- `ARCHITECTURE_MULTIPROJECT.md`：多项目架构设计。
- `ARCHITECTURE_BOQ_OUTPUT.md`：BOQ/产值设计。
- `ARCHITECTURE_INCREMENTAL.md`、`ARCHITECTURE_WORKPOINT_INCREMENTAL.md`：阶段增量设计记录。

## 历史评估与交付件

根目录 `deliverables/` 下的专家评估、路线图、初选对比等文件是**当时的阶段快照**。例如 2026-08-17 的专家评估中列出的部分缺口已在 8 月 18—23 日完成，不能直接用作当前缺口清单。

## 更新规则

每次涉及核心业务状态机、权限、数据库迁移、AI 调度方式、移动端离线策略或 CI 门禁的代码合并后，应同步检查：

- `CURRENT_STATE.md`
- `README.md`
- `QA_REPORT.md`
- 对应专项文档

需求目标未变但实现状态改变时，优先更新 `CURRENT_STATE.md`，不要把 PRD 的目标态描述误改成“当前已完成”。
