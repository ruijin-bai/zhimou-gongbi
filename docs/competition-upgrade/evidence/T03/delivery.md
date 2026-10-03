# T03 后端交付记录（Sol 独立核验后整理）

- 日期：2026-09-24；设计版本 1.0；基线 HEAD `f33b70dcf09861dcd79fc50ceb9648c314fd088d`。
- 说明：WorkBuddy/GLM 侧只留下 `.workbuddy/memory/2026-09-24.md` 的口述摘要，没有按派单要求提交独立 `delivery.md`。本文件是 Sol 依据实际 diff、文件哈希和实跑结果整理的交付认定，不是 GLM 自报。

## 实际改动清单

后端源码（T03 实现，副本与主工作区逐文件 SHA-256 一致）：

| 文件 | 变化 |
|---|---|
| `app/models/report.py` | Weekly/MonthlyReport 各新增 `scope_key`/`revision_number`/`revision_of_id`/`revision_reason`/`source_snapshot`/`source_state`/`metric_version`/`source_cutoff_at`；新增唯一索引 `ux_{weekly,monthly}_report_scope_revision`；新增 `before_insert` 事件按 `workpoint_id` 推导 `scope_key` |
| `app/schemas/report.py` | 新增 `ReportRevisionRequest`（reason 3–500 字符，必填） |
| `app/api/reports.py` | 列表/生成改用 `resolve_project_query_scope`；新增 `POST /weekly/{id}/revisions`、`POST /monthly/{id}/revisions`，写前做 `assert_project_access` |
| `app/services/report_service.py` | 查重带 `project_id` + `scope_key`；submitted 在重算、直改、AI 综述三处均先拦截返 409；生成时写 `source_snapshot`/`source_state=captured`/`metric_version`/`source_cutoff_at`；新增 `create_weekly_revision`/`create_monthly_revision`；新增 `_source_snapshot`、`REPORT_METRIC_VERSION="report-metric-v1"` |
| `alembic/versions/030_report_freeze_revisions.py` | 新增迁移：加列、按 `workpoint_id` 回填 `scope_key`、遗留行 `source_state=legacy_unknown`、建唯一索引、PG 建自引用 FK；发现同项目/周期/范围/修订号重复行时显式 `RuntimeError` 且不删行 |

测试：

| 文件 | 变化 |
|---|---|
| `tests/test_t03_report_freeze.py`（新增） | HTTP 级：同周期 A/B 项目各自成报、B 重算不动 A、submitted 的 PATCH/regenerate/AI 综述均 409 且旧内容逐字段不变、草稿仍可改、修订生成 rev2 草稿并指回原件、重复修订 409、原因缺失/过短 422、修订可编辑再提交、重算修订草稿保留版本链 |
| `tests/test_t03_report_migration.py`（新增） | 编程式直跑 030 `upgrade()`/`downgrade()`：正文原值不动、遗留行 `legacy_unknown` 且不伪造日报 ID、唯一索引真实拦截重复插入、遗留重复行显式报错且回滚后两行俱在、降级还原列与索引 |
| `tests/test_stage1b_guards.py` | head 029→030、revision 数 29→30、新增 030 的 `down_revision` 必须为 `029_idempotency_unique` 的断言 |
| `tests/test_stage2a_guards.py` | head 断言改 030；027 `UUID_COLUMNS` 守卫改为"白名单恰好为 `revision_of_id` + 剔除白名单后仍与 ORM 全等"两条断言（收紧而非放松） |
| `tests/test_migration_fk_type_consistency.py` | 迁移数 29→30 |

## 未由 GLM 完成、由 Sol 处理的部分

1. **环境阻碍**：`.pytest_tmp` 下历史遗留的 `mode=0o700` 目录自锁，导致 `tmp_path` 与 `mkdtemp` 系用例在 setup 阶段整批崩溃。根因与修法见 `acceptance.md`。
2. **`test_migration_fk_type_consistency` 的 pyc 写入副作用**：改为 `compile()` 内存校验，语义等价、无写入副作用。
3. **PostgreSQL 路径未验证**：本机没有可销毁的测试 PG 实例，030 的 PG 分支（native UUID、自引用 FK、`ALTER`）**未运行**，只做了静态审读。不得记为通过。

## 未解决事项

- 030 迁移在 PostgreSQL 上未实跑；需要 `ZHIMOU_TEST_PG_DSN` 指向可销毁库后单独验收。
- 报表删除入口在当前 API 中不存在（无 `DELETE /reports/...`），因此"submitted 不可删除"是结构性成立，没有专门的 409 用例；若后续新增删除入口必须补用例。
