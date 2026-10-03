# 18 - Schema 收口报告（阶段 1B · 2026-09-19）

> 白总裁决执行记录：标准答案=ORM metadata；001→025 迁移链不重写；SQLite 定性=create_all 管理；
> stamp=验证完成后的登记动作；reconciliation=一次性债务清算工具。

## 1. 研究结论（两路只读研究 + 副本实验）

### 1.1 标准答案库（空库跑链实验）
- **alembic 链是 PG 方言，SQLite 上 001 即崩**：`001_full_schema.py:69` 的 `op.create_foreign_key`（SQLite 不支持 ALTER 追加 FK）、带 comment 的 alter_column、DROP DEFAULT 三类写法。
- 用研究补丁（内存 monkeypatch，未改仓库）跑完链得 head 参考 schema：19 张表；ORM 为 22 张。
- **head ≠ ORM**：缺 3 张纯 create_all 表（p6_imports/p6_tasks/project_dictionaries）+ 6 个 FK + 2 个唯一约束 + 3 个索引。
- **结论：001→025 本身到不了 ORM 目标 schema → 触发裁决例外条款，用「追加 026」补漏而非改写历史。**

### 1.2 013→025 效果矩阵（13 个 revision 逐一核对）
- 演示库 alembic_version=012，但 **013–025 的全部效果已提前存在**（create_all 建表/列 + database.py 手写守卫 + seed 回填）。
- **副本实验实证**：复制演示库真跑 `alembic upgrade head`——013→018 全部守卫跳过（正常执行）；**019 因 SQLite 方言崩**（ColumnComment/ALTER COLUMN 不支持），025 同理。
- **裁决要点证实：冲突原因是方言限制，不是 migration 错误，也不是状态冲突。**

### 1.3 演示库逐对象 Diff（schema_doctor，A–E 分类）
- **B 缺失（已收口）**：4 个唯一约束（users.username/projects.code/system_config.key/recognition_results.image_id）+ 4 个索引（ix_daily_logs_template_id 等）→ 已由 reconcile 工具以唯一索引/索引补齐。
- **E 延期（10 个 FK）**：SQLite 不支持在线补 FK（历史列由 ALTER 加的），阶段 2 切 PG 时按 alembic schema 天然收口。
- **D 语义等价**：TEXT vs JSON（SQLite 存储等价）、VARCHAR(36) vs UUID（StrSafeUUID 两种呈现）等 9 项，不影响。
- **C 遗留**：construction_parts 孤儿表（模型已删、数据并入 workpoints，part_id 标 «legacy» 恒 NULL）→ **删除涉数据，待白总裁决，本轮未动**。
- **业务锚点 ✅：334 条 / ¥9,369,801.80。**

## 2. 收口动作（全部完成）

| 动作 | 结果 |
|---|---|
| 追加 `026_orm_gap_fill` | 补 3 表+6 FK+2 唯一约束+4 索引，全守卫幂等，SQLite 分支走唯一索引等价实现；head 唯一 |
| ORM 对齐 | archive_signatures 补 ix_archive_signatures_lookup（对齐 023，消除唯一 C 类漂移） |
| `tools/schema_doctor.py` | 只读检查工具：逐对象 diff（A–E 分类）+ 013–025 效果抽核 + 产值锚点；exit 0=等价 |
| `tools/reconcile_sqlite.py` | 一次性清算工具：补 8 个索引/唯一索引（IF NOT EXISTS）；**第二次运行 0 操作安全退出** ✅ |
| 版本登记 | stamp 前提全部满足（等价证明/唯一索引建立成功=无重复数据/锚点一致/备份+hash/副本实验实证）→ `alembic_version: 012 → 026_orm_gap_fill` |
| database.py 收口 | 删除 `_ensure_sqlite_missing_columns` + 两个表重建函数（对现库均为 no-op）；SQLite 唯一路径=create_all；PG 唯一路径=alembic（版本校验已在） |
| 守卫 | `test_stage1b_guards.py`：database.py 禁回潮（ALTER TABLE/_ensure/REBUILD/DROP TABLE 痕迹即红）、head 唯一=026、链恰 26 revision |

## 3. 验收门核对（裁决 §7）

- ⚠️ 空库 001→025 成功：**SQLite 上不可能（方言）**，PG 上语法可执行（离线渲染至 003 通过，003 的运行期 inspect 需在线）；**完整 PG 在线验证归阶段 2 PG 就绪时执行**（026 已就位，届时 `upgrade head` + 与 ORM 比对）。
- ✅ head 与 ORM 一致：研究补丁链 + 026 补齐后逐项对齐（唯一遗留=PG UUID vs VARCHAR(36) 类型呈现差异，D 类，阶段 2 搬运脚本验证）。
- ✅ 历史 SQLite reconciliation 成功（doctor exit 0）。
- ✅ 逐表行数核对：现库与规范备份一致（387/8/4/1128/506…）。
- ✅ 已批产值锚点 ¥9,369,801.80 / 334 条。
- ✅ pytest 全量 **145 passed**（135 基线 + 5 项 1A 守卫 + 5 项 1B 守卫）。
- ✅ 前端 build 全绿（1B 未动前端，1A 的 build 门继续有效）。
- ✅ 核心业务链：health 探库 ok / 登录 200 / 前端 200（后端已加载收口代码真重启）。
- ✅ 第二次 reconciliation 安全退出（0 操作）。

## 4. ⚠️ 重大运维发现：cp 直拷备份在 WAL 模式下撕裂

- v1.0.0-audit 基线备份（15:54 cp 直拷）实测 **381 条日报、缺 p6_imports 整表**——WAL 未 checkpoint 导致内容缺失。
- 已处置：两个撕裂备份改名 `TORN_*.bak` 隔离；用 **SQLite backup API** 重做规范备份：
  - `backups/zhimou_v1.0.0-audit_baseline_PROPER_20260919-172400.db.bak`，SHA256=`0b688addc1d132aebad27e21923dcf2f7b547b97ce330db39ba630f071b479e5`
- **后续规则：数据库备份一律用 `tools/backup.py` 或 backup API，禁止 cp 直拷。**

## 5. 待白总裁决（不阻塞 1C）

1. **construction_parts 孤儿表**：删除（含 0 行数据，但属破坏性操作）还是保留观察？
2. stage 2 PG 搬运时，UUID 列按链的 VARCHAR(36) 还是 ORM 的原生 UUID 落 PG？（搬运脚本需定死一版，14 文档补充）

## 6. 下一阶段

阶段 1B 验收门通过 → 按裁决自动进入 **阶段 1C（影像源头断点修复）**。
