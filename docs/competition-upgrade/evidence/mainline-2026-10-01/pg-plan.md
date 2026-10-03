# M11 隔离 PostgreSQL 执行器与验收方案

日期：2026-10-01。交付状态：submitted，等待 Sol 独立验收。本文与执行器的生成、AST/帮助入口检查不代表 PostgreSQL 验收已执行；本轮没有启动容器、迁移数据库或运行 pytest。

## 执行入口及隔离边界

执行器：`zhimou_gongbi/backend/tools/mainline_pg_acceptance.py`。它仅使用已缓存的 `postgres:15-alpine`，每次生成新的 `zhimou_m11_pg_<uuid>` 容器，`--pull=never`，Docker 分配 `127.0.0.1::5432` 随机主机端口，数据目录为临时 tmpfs。数据库、用户、口令、JWT 与加密密钥每次独立生成。结束时核对本次容器 ID 与完整名称后删除；不执行 compose、prune、旧 stage2b 或已有容器的删除。

只读环境检查曾确认本机 Docker 客户端/服务端 29.7.2，Linux Engine，`postgres:15-alpine` 已缓存。已有 `zhimou_db` 监听 127.0.0.1:55432，本方案不连接它。Docker 元数据检查使用项目内独立 `--config`，未读取容器 Env、产品 `.env` 或业务库；正式执行仍须重新确认 Docker 可达性。

所有新运行文件固定在仓库 `.runtime/mainline-pg-<UTC>-<随机值>/`：子进程引导代码、独立 Docker 配置、临时目录、上传目录、日志、JUnit、备份及摘要。路径 resolve 后必须在 `.runtime` 内，执行器不提供任意输出目录或容器名参数，不删除历史运行目录。子进程从白名单环境构建，不继承业务 DSN、AI 密钥、运行态 API 地址或 Docker 认证。临时凭据通过环境注入，命令行、摘要不含 DSN 与密钥。子进程输出保存前替换临时密钥、PostgreSQL URL、Bearer 与 JWT；JUnit 同样脱敏。

`Settings` 默认仍有 `env_file='.env'`，所以子进程在任何应用导入前同时阻断 `DotEnvSettingsSource._read_env_files` 与 `__call__`。仅阻断 `__call__` 的返回值不足以防止构造阶段读取 `.env`。显式关闭演示灌数、外部 AI 与 outbox 调度；pytest 引导还禁止调用产品 `seed.seed()`，要求独立测试夹具提供数据。

帮助入口只导入 Python 标准库；不创建目录、不调用应用或 Docker。正式执行需在根完成共享源码及下述 conftest 前置改动并独立验收后进行：

```powershell
zhimou_gongbi/backend/venv/Scripts/python.exe zhimou_gongbi/backend/tools/mainline_pg_acceptance.py --help
zhimou_gongbi/backend/venv/Scripts/python.exe zhimou_gongbi/backend/tools/mainline_pg_acceptance.py --execute --restore-check
```

## 执行器已准备的门槛

1. 新建专属容器，确认唯一随机回环端口，有限时间等待 `pg_isready`。
2. 对新库执行当前代码 `alembic upgrade head`；不硬编码迁移号、不回填历史业务数据。
3. 运行 `tools/check_pg_target.py`，实际 PostgreSQL 方言、库中版本及代码 heads 必须一致。
4. 运行 `tools/pg_schema_diff.py`，PG 实际表、列、约束和索引与 ORM 对照；失败即停止，不忽略漂移。
5. 运行全量 `tests`，显式 `-m 'not live_api'`，输出 JUnit。pytest 会话启动前验证全局引擎确为本次 PG URL、pool 为 NullPool、上传与 pytest 临时目录仍在本次运行根下、演示灌数关闭；缺前置实现直接失败。JUnit 没有实际用例或含 failure/error 同样失败。
6. 对 public 基础表逐表记录行数及排序后 JSON 行内容 SHA-256，摘要不输出原始记录。
7. 用现有 `backup_bundle.py` 备份本次 PG 与本次 uploads，并执行清单摘要校验。默认恢复状态仅为 `prepared`。
8. 加 `--restore-check` 时在本次容器内创建第二个新数据库，以严格 `pg_restore --exit-on-error` 恢复；不沿用旧工具接受 pg_restore 退出码 1 的宽松逻辑。恢复到独立上传目录，校验每个文件 SHA-256；再次检查 PG heads，并与备份前逐表行数/内容摘要比较。
9. 无论成功或失败，仅清理本次容器，保留运行证据。安全 JSON 的 `status` 只描述执行器这些门槛；默认 prepared 不等于恢复通过。清理无法证实也返回失败。

恢复检查验证数据库内容和上传字节，不代表恢复后所有 HTTP 报告/证据包入口已通过；第二个上传目录未重写数据库中原有路径。运行态文件读取、签名包来源校验等仍须在后续专门的隔离恢复 API 用例中验证。全量 pytest 中既有独立 SQLite 单元用例仍属于 SQLite 证据，应在验收矩阵单独标注，不能把整轮用例数都称为 PG 业务覆盖。

## 根需补齐的 conftest 前置实现

只修改测试路径，生产 `app/database.py` 的池策略保持原语义。PG 模式需在收集业务测试前，用本次 `ZHIMOU_TEST_PG_DSN` 构造 `create_async_engine(..., poolclass=NullPool)`，替换 `app.database.engine`，并将现有 `async_session_factory.configure(bind=新引擎)`。使用现有 session factory 对象可保留已导入的引用。原因：默认 asyncpg 连接池会把连接留给另一个 `asyncio.run()` 或 TestClient portal 事件循环，造成 Future/transport attached to different loop；仅调整 pytest 的 loop scope 无法统一 TestClient 的独立循环。

PG 临时根需尊重执行器的 `ZHIMOU_TEST_RUNTIME_ROOT`，将 `_PYTEST_TMP`、`_PYTEST_TMP_ROOT` 与 `PYTEST_DEBUG_TEMPROOT` 放到该目录子路径；当前 conftest 强制 backend/.pytest_tmp 会触发执行器隔离保护。合成夹具开关为 `ZHIMOU_TEST_SYNTHETIC_FIXTURES=1`，仅在非空 PG 测试 DSN 且本次运行根有效时使用。session/autouse 夹具必须在第一个 TestClient lifespan 前准备完成，不调用 `seed()`、不创建正式已批准实绩。

最小合成数据由测试模型写入本次新库：

| 实体 | 必要字段与约束 |
|---|---|
| User | UUID id、唯一 username、`hash_password` 后的 password_hash、full_name、真实 UserRole、is_active=True；created_at/updated_at 可沿用 ORM 默认。 |
| Project | 新 UUID、name 明示“合成测试”、code=`IBETO-2024`、status=active、is_active=True；不沿用真实项目说明/位置/成效。另建独立 QA 项目供越权对照。 |
| UserProjectLink | 非 admin 显式 (user_id, IBETO项目id)；技术员只绑定 IBETO。admin 不需要项目归属。不可仅写 deprecated User.project_id。 |
| Workpoint | IBETO 下一个根 unit：id、project_id、name、node_type=unit、hierarchy_level=0、parent_id=None、status=active；不填虚构合同工程量/进度/产值。 |
| SiteImage ×3 | 全部绑定上述根 unit；id、project_id、workpoint_id、独立 file_path、uploaded_by、source_kind=`synthetic`、capture_method=phone、recognition_status=pending，建议 content_sha256/file_size_bytes/file_type。3 个小 PNG 在本次 uploads 生成，文件名/remark 标 synthetic，不借用原始上传。 |
| DailyLog ×1 | id、project_id、workpoint_id、date、created_by、status=draft、source_kind=`synthetic`、version/revision_number=1；无批准/发布标记，无虚构完成工程量。用于已有过滤用例的非空对照。 |
| DailyLogTemplate | 一个 project_id=None 全局活动模板，name 标测试、version=1、sections 为 weather/construction_part/process/personnel/machinery/materials/completion/issues/next_day_plan，保持现有字段 key/label/enabled 结构。 |

账号兼容现有非 live 用例；固定口令仅属于新隔离库，不输出到运行摘要：

| username | 测试口令 | UserRole | 不可放宽的权限对照 |
|---|---|---|---|
| admin | admin123 | admin | 按现有 `*` 全权限。 |
| technician | tech123 | technician | 可采集/编写/提交，不能批准或管理 P6。 |
| manager | mgr123 | project_manager | 可批准日报及管理工点，P6 仅 view。 |
| leader | leader123 | manager | 按现有权限可 P6 manage。 |
| docs | docs123 | documenter | 查看/导出，不能报告写入或审批。 |

角色权限沿用 `app/core/permissions.py`，不使用统一 admin/token 绕过阴性用例。`tests/test_workpoint_tree.py:320` 旧非 live 用例要求首个 IBETO unit 恰有 3 张影像、至少一个 unit 有日报，因此不能只建账号与项目；这几个合成记录是该断言的测试夹具，不是试点或演示业务数据。

## 后续独立验收与证据边界

本轮提交只允许两个新文件，没有改 CI、conftest、数据库模块、STATUS 或已有测试。根需检查实际 diff、嵌套 CHILD_SOURCE AST、CLI --help 与 SHA-256 后再执行。正式运行证据需保留 `summary.json`、各阶段脱敏日志、JUnit、备份摘要、恢复前后逐表摘要；不能记录完整 DSN、环境转储、密钥或 docker inspect Env。

运行通过后仍需补：真实旧版本带哨兵数据升级到新 head 的保留用例（空库 upgrade 不能证明历史保持）、主线 HTTP 全链路与并发双批准/批量失败隔离的明确 PG 用例、隔离恢复后的 API 文件/报告/来源清单回读。T15 旧测试中 `count >= 0` 不能充当迁移前后数据保留证据。原有内存 SQLite 服务用例与当前 PG 用例分别列证据，不降低既有验收条件。真实交融、外部推送、真实试点与效益均不在此执行器的完成声明内。
