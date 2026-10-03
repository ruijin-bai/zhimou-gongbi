# T11 AI 观察、证据引用与确认

- 日期：2026-09-24；规则 R03（模型输出/人工确认/内部批准/工程验收分别表达）、R04（AI 估计工程量未经确认不得发布）、R16（AI 失败不得伪装成功）；验收人：Sol。
- 依据 01 §5（`AIObservation`）与 §8（AI 创新与评测）。基线 HEAD `f33b70dcf09861dcd79fc50ceb9648c314fd088d`。

## 一、定位到的结构性问题

现有 `recognition_results` 与影像 **1:1**（`image_id` 唯一约束），语义是"这张图现在的结果"。于是：

| 问题 | 后果 |
|---|---|
| 重识别覆盖旧结果 | **"当时那条正式日报引用的 AI 依据"消失** —— 证据链断裂，事后无法回答"这条量值当时凭什么给的" |
| 没有字段级证据引用 | 无法回答"这个值来自哪张图"，评委问"证据在哪"只能给一句"模型说的" |
| AI 输出与人工确认混在同一行 | 分不清"AI 给的"和"人改过的"，也无法统计 AI 字段修改率 |
| 失败即无记录 | 调用失败时无痕，无法证明"失败时保留了人工通路" |

## 二、实现

### 模型（`app/models/ai_observation.py`）

- `AIObservation`：**只追加**的识别尝试历史。`job_id` 唯一（一次尝试一行，重试是新 job → 新观察）；
  `input_image_ids` + `input_image_sha256` 固定"看的是哪一版原件"；
  `provider/model_name/prompt_version/prompt_hash` 可复算当时用的模型与提示词；
  `fields` + `field_citations`（字段→输入影像）、`rationale`（模型原文，不加工成结论）；
  `sufficiency` / `contradictions` / `suggested_actions` **均为建议**；
  `status ∈ pending/confirmed/rejected/failed`；`daily_log_id` + `referenced_at` 记录被正式记录引用。
  **刻意没有 confidence 列** —— 设计明确禁止编造置信度。
- `ObservationFieldConfirmation`：字段级人工确认（`ai_value` / `confirmed_value` / `is_modified` / `unknown` / 确认人 / 时间 / 备注）。

### 服务（`app/services/ai_observation_service.py`）

- `record_attempt`：同 job 重复上报返回既有行（不覆盖）；带 `failure_code` 时记为 `failed` 且不写任何字段。
- `confirm_fields`：与 AI 值不同 → `is_modified=True`；`unknown=True` → 记为无法判断，**`confirmed_value` 保持 None，不写 0**；
  确认 AI 没提过的字段允许（现场补充是常态），`ai_value` 留空以便与"AI 给的"区分。
- `assert_quantity_releasable`：发布门禁 —— 数量必须已确认、不能是"无法判断"、单位必须已确认且非空。
- `reference_from_daily_log`：正式记录引用后该观察锁定（不得改挂别的日报、不得标记不可用，要走更正流程）。
- `reject`：必须写原因；已被引用的观察不允许标记不可用。

### 接口（`/api/v1/ai-observations`）

`GET /by-image/{id}`（**全部**尝试，含历史与失败）、`GET /{id}`、`GET /{id}/confirmed-values`（未确认的不返回）、
`POST /{id}/confirm`、`POST /{id}/reject`、`GET /{id}/release-check`。

### 迁移

`035_ai_observations`（head → 035）：建两张表；状态列 `VARCHAR+CHECK`。

## 三、验收执行（`tests/test_t11_ai_observation.py`，11 passed）

| 用例 | 结果 |
|---|---|
| 只追加 | 同 job 重复上报返回同一行；重试（新 job）产生**新**观察，旧观察内容未变 |
| 字段级引用 | `field_citations` 落库；**无证据的字段保留空数组**（不省略、不假装有依据） |
| 不编置信度 | `to_dict` 里没有 `confidence` 键 |
| 建议 ≠ 结论 | 充分性/矛盾落库但状态仍是 `pending`；未确认时 `assert_quantity_releasable` 报"尚未经人工确认" |
| 确认留痕 | 人工改过 → `is_modified=True`；AI 没提过的字段被人工补上 → 也记为修改（否则"AI 字段修改率"会漏掉补充字段）；`ai_value` 留空以区分 |
| 无法判断 ≠ 0 | `unknown=True` 时 `confirmed_value is None`；据此发布实绩被拒（"无法判断"） |
| 数量必须带单位 | 只确认数量不确认单位 → 拒绝；两者都确认后返回 `{200, m3}` |
| 失败留痕 | `status=failed` + `failure_code` 保留，`fields` 为空；不能确认字段 |
| 拒绝需原因 | 空原因拒绝；拒绝后不能确认字段 |
| 引用即锁定 | 被日报 A 引用后不能改挂日报 B；不能标记不可用 |
| 失败观察不可被引用 | 409 |
| 不存在的观察 | 404 |

迁移守卫：head 035，15 passed。

## 四、独立反例

- 反例 1：**重识别后旧依据**。用例先建 job A 观察，再建 job B（重试）观察，断言两条都在、且 A 的内容未被 B 覆盖 —— 旧实现（1:1 表）在这里必然只剩一条。
- 反例 2：**"看不清"被写成 0**。断言 `unknown=True` 时 `confirmed_value is None`，且发布门禁拒绝 —— 这堵住了这类系统最常见的隐性造假路径。
- 反例 3：**AI 失败被伪装成空结果**。断言 `status=failed` 且 `fields == {}`，并验证失败观察不能被日报引用。
- 反例 4：**已引用的观察被事后改掉**。断言引用后不可改挂、不可标记不可用。

## 五、限制与未验证

- **未接入真实识别链路**：`record_attempt` 已就位，但**现有 `RecognitionService` 尚未调用它**，因此线上识别不会自动产生 `AIObservation`。接线属后续（T12 评测工具与 T14 工作页需要它）。这意味着"业务链路里已有 AI 观察历史"这一说法**当前不成立**。
- **未做前端界面**：确认/拒绝/证据查看的界面属 T14；本轮只到接口层，未做浏览器实操。
- **未验证模型输出质量**：本任务不评估识别准确率（属 T12），也不主张任何准确率数字。
- **未接真实交融调用记录**：`input_image_sha256` 记录了输入原件摘要，但"交融实际调用留痕"依赖 T12/T17 的授权与真实调用。
- PG 未实跑。

## 结论

**accepted（技术边界已固化并测试，业务链路尚未接线）**。T11 的四条硬要求有可重跑证据：每次尝试留存且不被覆盖、字段可追溯到输入影像、充分性与矛盾只作建议（确认前不可发布实绩）、失败与"无法判断"都如实留痕而非伪装成功。
