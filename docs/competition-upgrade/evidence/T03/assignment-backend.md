# T03 后端续作派单（WorkBuddy GLM-5.3-Flash）

- 日期/设计版本：2026-09-24 / 1.0；attempt-01；执行模型从界面核对 GLM-5.3-Flash。
- 施工根：`D:/桌面/CHEC/竞赛/人工智能+竞赛/作品开发/智眸工笔_产品开发_WB/.runtime/competition-upgrade-src`。这是隔离源码副本，无 `.git`；原工作区由 Sol 独占，不得写入。
- 状态：T02 已在原工作区验收并集成；T03 在施工副本中已有部分未验收代码和 `test_t03_report_freeze.py`。先读现状，不重建、不覆盖已有成果。`docs/competition-upgrade/03-施工与验收清单.md` 的 T03 为目标，`01-顶层设计.md` 的 R06/R10/R11 为业务边界。
- 问题：旧报表查重未带 project_id，B 项目重算可误删 A；已提交报表仍可编辑、重算、AI 综述覆盖；新报表缺来源日报 ID/版本、指标版本与截点；没有显式修订。
- 当前部分实现：服务层已加项目查重与 submitted 守卫；模型和迁移 030 已起草 scope_key、revision_number、source_snapshot 等；修订路由与测试已起草。它们尚未全面测试，可能有错误。你的任务是修正并完成后端 T03，不把“已起草”说成通过。
- 允许修改（仅施工副本中的这些文件）：`zhimou_gongbi/backend/app/services/report_service.py`、`app/api/reports.py`、`app/models/report.py`、`app/schemas/report.py`、`alembic/versions/030_report_freeze_revisions.py`、`tests/test_t03_report_freeze.py`、`tests/test_stage1b_guards.py`、`tests/test_stage2a_guards.py`；如确需新增迁移测试，只允许 `tests/test_t03_report_migration.py`。
- 必须保持：既有 `/api/v1/reports` 路径/响应兼容；历史正式报告原值不改；历史来源缺失标 `legacy_unknown`，不能伪造日志 ID；旧 `更新记录.md`、真实 `zhimou.db`、`.env`、uploads、用户 deliverables 不动；不得提交、推送、部署或启动 live API 写入。
- 验收用例：同周期 A/B 各有独立周/月报；B 重算不动 A；submitted 的普通编辑、重算、AI 覆写均 409 且旧内容不变；修订需原因，生成新草稿并指回旧报告，原版永存；新报表保存真实源日报 ID/版本与指标版本/生成截点；修订后可编辑并提交；唯一索引防止同项目/周期/范围/修订号重复；缺历史来源显示 `legacy_unknown`。已存在 SQLite/PG 迁移不得静默删除重复行，遇冲突给明确错误。
- 测试：先跑 `tests/test_t03_report_freeze.py` 定位剩余失败；按需要加有意义的迁移/并发反例；通过后跑相关报告测试与迁移守卫。测试使用施工副本 `.pytest_tmp` 的 SQLite、临时生成的 JWT/加密密钥，确认未设置 `ZHIMOU_TEST_PG_DSN`；不要读原工作区密钥。PG 不可用就记未验证。全量回归由 Sol 验收时决定。
- 特别检查：AI 综述 submitted 守卫是否在模型调用前；`regenerate` 对修订草稿的版本链是否保留；数据库唯一约束是否在并发下守住；migration 030 与 ORM 列/索引一致；原有固定 029 head 的测试只可随真实新增 030 迁移同步更新，不能削弱其他断言。
- 结束：停止写入并回复改动清单、关键 diff/设计决策、运行命令与通过/失败/跳过、迁移验证方式、未解决点。若隔离路径无法访问，说明原因，不改原工作区。
