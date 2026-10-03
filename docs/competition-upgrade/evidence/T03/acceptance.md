# T03 独立验收

- 日期：2026-09-24；规则 R06（正式记录不可直接编辑删除、更正保留旧内容）、R10（已发布报告不可被重算覆盖）、R11（幂等键与冲突）；验收人：Sol。
- 基线 HEAD `f33b70dcf09861dcd79fc50ceb9648c314fd088d`；主工作区与隔离副本 `.runtime/competition-upgrade-src` 的 T03 相关 10 个文件 SHA-256 逐一致（`report.py` B01A162B1B83、`reports.py`(api) B46A1F12F639、`report_service.py` E3B29A123505、`schemas/report.py` 80375F313C3D、`030_report_freeze_revisions.py` 450CDDDE6441、`test_t03_report_freeze.py` 995CEF36669C、`test_t03_report_migration.py` C43BE4524B0B）。

## 一、先修掉让门禁不可用的环境阻碍（不是产物缺陷）

初次执行 T03 定向测试：`3 failed, 15 passed`，失败全部是 `sqlite3.OperationalError: unable to open database file`。逐步定位后确认是**本机 Windows 的 `mode=0o700` 目录自锁**，与 T03 代码无关。

对照实验（同一进程、同一父目录）：

| 创建方式 | 结果 |
|---|---|
| `Path.mkdir()`（默认 mode） | listdir OK、写入 OK |
| `Path.mkdir(mode=0o700)` | listdir `WinError 5`、写入 `WinError 5` |
| `os.mkdir(p, 0o700)` | 同上失败 |
| `os.mkdir(p)` | OK |
| `os.makedirs(p, mode=0o700)` | 同上失败 |
| `tempfile.mkdtemp(dir=...)` | 建出来的目录立刻不可访问 |
| `tempfile.TemporaryDirectory(dir=...)` | 同上失败 |

- 成因：Windows 上 `mode=0o700` 会被写成"仅 owner SID 可访问"的 ACL，而本进程 token 的 owner SID 与之不一致，于是创建者本身被挡在外面。`tempfile.mkdtemp` 内部是 `os.mkdir(path, 0o700)`，pytest 的 `make_numbered_dir`/basetemp/每个用例的 `tmp_path` 子目录也都传 `0o700`，因此整条链一起崩。
- 现场证据：`.pytest_tmp\pytest-of-baiRuijin` 就是这样被锁死的历史目录，当前进程**读不了、删不掉、改不了 ACL**（`icacls /reset /T` 报 Access denied，`rmdir /s /q`、`robocopy /MIR` 同样拒绝）。
- 影响面：`test_eval_harness.py`、`test_sqlite_connection_robustness.py`、`test_mobile_capture.py`、`test_stage6_prechecks.py`、`test_standard_vocabulary.py` 等 **13 个用例在 setup 阶段 ERROR**，全量门禁等于不可用。

修法（只动测试基础设施，不动任何断言与产物逻辑）：

- `tests/conftest.py`：新增 `_install_tempdir_compat()`，把 `tempfile.mkdtemp` 换成不传 mode 的实现（用 `os.mkdir(path)`），在 `os.mkdir` 这一层把"仅 owner"权限位放宽为 `0o755`，并把 pytest 的 `make_numbered_dir_with_cleanup`/`make_numbered_dir` 的 mode 参数改为 `0o755`；新增 `_prepare_basetemp_root()` 探测可用 basetemp 根目录并在 `pytest_configure` 固定，避开锁死的历史目录。设 `ZHIMOU_TEST_DISABLE_TMPDIR_COMPAT=1` 可关闭。
- `pytest.ini`：新增 `norecursedirs`，不把临时/探针目录当测试包收集。
- `tests/test_migration_fk_type_consistency.py`：`py_compile.compile(..., doraise=True)` 会在迁移目录旁写 `.pyc`，在本机受限环境直接 `PermissionError`；改为等价的 `compile(source, ..., "exec")`，只做语法校验、无写入副作用。

修完后：定向 `18 passed`；含 `tmp_path` 的 39 项 `39 passed`；`-m "not live_api"` 全量 `190 passed, 1 skipped, 9 deselected`（63s）。

## 二、逐条验收（实际执行）

| 验收项 | 操作 | 结果 |
|---|---|---|
| 同周 A/B 项目可各有报告 | 两项目同周期各生成周报/月报 | 通过，各自独立 `project_id` |
| 重算 B 不影响 A | B 带 `regenerate=true` 重算后回读 A | 通过，A 内容与 `project_id` 不变 |
| submitted 普通编辑无写入 | `PATCH` 已提交报告 | `409`，且前后 GET 响应**逐字段相等** |
| submitted 重算无写入 | `regenerate=true` | `409` |
| submitted AI 综述无写入 | `POST .../ai-narrative` | `409`（无 Key 环境下返 409 而非 503，证明守卫在模型调用**之前**） |
| 草稿仍可更新 | 对草稿 `PATCH` | `200`，值生效 |
| 修订保留旧版本 | `POST .../revisions` | 新草稿 `revision_number=2`、`revision_of_id` 指回原件、原提交件回读仍等于修订前快照 |
| 修订必须给原因 | body 缺失 / `reason="ab"` | 均 `422` |
| 修订链不被重算破坏 | 对修订草稿 `regenerate` | 新草稿沿用 `revision_number=2`/`revision_of_id`/`revision_reason`，未回退成 rev1 |
| 新报表存来源与口径 | 生成后读响应 | `source_snapshot={"daily_logs":[{"id":...,"version":3}]}`、`source_state="captured"`、`metric_version="report-metric-v1"`、`source_cutoff_at` 非空 |
| 唯一索引防重复 | 030 迁移后重复插入同项目/周期/范围/修订号 | `UNIQUE` 约束真实拒绝 |
| 遗留行不伪造来源 | 030 直跑 upgrade 后读列 | `source_state="legacy_unknown"`，`revision_of_id`/`source_snapshot`/`metric_version`/`source_cutoff_at` 均为 NULL，正文原值不动 |
| 遗留重复行不静默删重 | 造两行同 scope 遗留数据后 upgrade | 显式 `RuntimeError("duplicate legacy report scope")`，回滚后两行正式报告都在 |
| 降级还原 | 030 直跑 `downgrade()` | 新增列与索引移除，正文数据完好 |

## 三、独立反例（未照抄 GLM 用例）

- 我用 `Path.mkdir(mode=0o700)` / `os.mkdir(p,0o700)` / `tempfile.mkdtemp` / `TemporaryDirectory` 四种写法在**全新父目录**下逐项复现"建完即锁"，并用 `Path.mkdir()` / `os.mkdir(p)` 作为对照组证明是权限位而非沙箱目录策略；这是 GLM 未做、也不在其派单范围内的反例。
- 我核对到"报表没有任何 DELETE 入口"（`grep` 全 `app/api/*.py` 只有 daily_logs/images/issues/p6/projects/templates/users/workpoints 有 delete），因此"submitted 不可删除"当前是结构性成立而非用例覆盖；已记入 `delivery.md` 未解决事项，后续若新增删除入口必须补 409 用例。

## 四、范围与保护

- 本任务只触碰派单白名单内的后端报表文件与守卫测试；未改业务库、未跑 seed、未提交/推送/部署。
- 用户原有未提交内容（`更新记录.md`、`_c23.txt`、`_staged.txt`、`更新记录.md.tmp2`、两组未跟踪 deliverables）保持原状。
- 仓库部分 loose object 读取权限问题仍存在；本次范围审查用逐文件 SHA-256 + `git diff` 可用部分交叉核对，未依赖副本 git 命令。

## 五、限制与未验证

- **PostgreSQL 未运行**：030 的 PG 分支（native UUID、自引用 FK、`ALTER`）只做静态审读，未实跑；不得记为通过。
- 未运行浏览器与生产 API 验收。
- 环境兼容层本身是**测试基础设施修改**：它让门禁在这台机器上可用，但也意味着"这些用例在本机通过"包含该层的作用；无该层的环境（如仓库 CI 的 Linux）行为不变，因为补丁按 `os.name == "nt"` 生效且只放宽权限位。

## 结论

**accepted**（不含 PostgreSQL 路径）。T03 的产品行为满足 R06/R10/R11：正式报告不可直改/不可被重算覆盖，修订走显式入口并保留旧件，新报表带来源快照与指标口径，遗留数据标 `legacy_unknown` 且不伪造来源，数据库层唯一约束在重复插入时拒绝。
