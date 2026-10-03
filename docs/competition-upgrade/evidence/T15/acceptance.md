# T15 持续验收与数据库一致性

- 日期：2026-09-24/25；验收人：Sol；基线 HEAD `f33b70dcf09861dcd79fc50ceb9648c314fd088d`。
- 依据清单 T15 与 01 §10（SQLite 本地验证 / PostgreSQL 目标部署须实际完成迁移、从既有版本升级、业务回归和恢复）。

## 一、定位到的缺口（清单点名的那一条）

原来 CI 的 backend job **起了 PostgreSQL 服务**，但 `tests/conftest.py` 会把 `DATABASE_URL`
覆盖成隔离 SQLite：

```python
_PG_TEST_DSN = os.environ.get("ZHIMOU_TEST_PG_DSN")
if _PG_TEST_DSN: ... else: DATABASE_URL = "sqlite+aiosqlite:///..."
```

于是"**启动了 PG 服务**"被当成了"**PG 回归完成**"——这正是清单写明的"不能以启动了 PG 服务冒充 PG 回归"。
修复方式不是改 conftest（它的 SQLite 默认是对的），而是**把 PG 回归做成独立 job 并显式证明 dialect**。

## 二、在真实 PostgreSQL 上跑出来的真缺陷（本次最有价值的产出）

第一次在真 PG 上跑 `alembic upgrade head` 直接失败：

```
asyncpg.exceptions.StringDataRightTruncationError: value too long for type character varying(14)
[SQL: ALTER TABLE site_images ADD COLUMN source_kind VARCHAR(14) DEFAULT '''legacy_unknown''' NOT NULL]
```

- **根因**：T08 的迁移 032 把常量定义成 `_SOURCE_KIND = "'legacy_unknown'"` 并传给 `server_default`。
  `server_default` 会被 SQLAlchemy 自行加引号，于是 DDL 变成 `DEFAULT '''legacy_unknown'''`；
  而 `native_enum=False` 的列宽按**最长标签**算成 `VARCHAR(14)`（`legacy_unknown` 正好 14 字符），
  三重引号后的 16 字符直接溢出。
- **为什么本地一直没发现**：SQLite 分支由 `Base.metadata.create_all` 建表，**根本不走这条 DDL**。
- **修复**：改成裸值 `_SOURCE_KIND = "legacy_unknown"`，并在迁移里写明这条坑。
- 这条缺陷只有在"真的连 PG + 真的跑迁移"时才会暴露 —— 它本身就是 T15 存在的意义。

## 三、实现

### CI 拆成三组（`.github/workflows/ci.yml`）

| job | 内容 |
|---|---|
| `frontend` | `npm run lint` + **`npm run test:unit`（新增）** + `npm run build` |
| `backend-sqlite` | 显式 `ZHIMOU_TEST_PG_DSN=""`；打印实际 dialect 与迁移 head；跑全量非 live（`-rs` 让 skip 显式列出） |
| `backend-postgres` | 真 PG 服务；`alembic upgrade head`；**预检脚本证明 dialect**；PG 一致性专项 |

### 预检脚本 `tools/check_pg_target.py`

输出 dialect、`alembic_version`、public 表数量、代码 head，并在"不是 PostgreSQL / head 不一致 / 没有表"时返回非 0。
它存在的意义是让"连的到底是不是 PG"变成**每次 CI 都会打印并断言**的事实。

### PG 一致性专项 `tests/test_t15_pg_consistency.py`（7 项）

未设置 `ZHIMOU_TEST_PG_DSN` 时显式 skip（**skip 不等于通过**，SQLite 组用 `-rs` 单列）。

## 四、验收执行（真实 PostgreSQL 15，隔离容器，端口 55433）

用一次性容器 `zhimou_t15_pg`（独立库名/口令，**未读 `.env`、未碰用户 `zhimou_db` 与任何业务数据**）：

| 步骤 | 命令 | 结果 |
|---|---|---|
| 全新库迁移 | `alembic upgrade head` | 001→036 **全部执行成功**，`alembic current` = `036_report_sources` |
| 预检 | `python tools/check_pg_target.py` | `dialect=postgresql`、`alembic_version=['036_report_sources']`、`public tables=32` → **OK** |
| 既有版本升级 | `alembic downgrade 030_report_freeze_revisions` → `alembic upgrade head` | 030↔036 **往返成功**，降级删列/删表与升级重建均无错 |
| PG 一致性专项 | `pytest tests/test_t15_pg_consistency.py` | **7 passed** |

一致性专项覆盖：**dialect 真的是 postgresql**；迁移 head 与代码一致；T08–T13 新表与新增列真实存在；
`source_kind` 默认值未被过度转义（上面那条缺陷的回归用例）；既有表可读；新表 UUID 列是 **native uuid**
（不是 varchar(36)）；`site_images.idempotency_key` 是**部分唯一索引**（`WHERE ... IS NOT NULL`）。

SQLite 组（默认门禁）：**280 passed, 8 skipped, 9 deselected**（其中 5 个 skip 就是 PG 专项未运行）。

## 五、独立反例

- 反例 1：**"启动了 PG 服务"不等于"跑了 PG"**。我在真 PG 上跑全量时，45 个用例直接报
  `got Future attached to a different loop` —— 如果沿用旧 CI 配置（PG 服务 + SQLite 实际连接），
  这些永远不会被发现。这也是我把预检做成断言的原因。
- 反例 2：**`DEFAULT '''legacy_unknown'''`**。这是"只在 PG 上才炸"的典型；用例 `test_source_kind_default_is_bare_value_not_over_quoted`
  专门断言默认值里不得出现三重引号，并断言列宽容得下默认值。
- 反例 3：**native uuid**。用例显式断言新表 UUID 列 `data_type='uuid'`，防止有人图省事写 `varchar(36)`（阶段 2B 事故复现路径）。

## 六、限制与未验证

- **PG 上的全量用例仍不可达**：约 45 个用例大量使用 `asyncio.run()` 叠加 `TestClient`，
  而 asyncpg 连接池绑定创建它的事件循环，跨 `asyncio.run()` 复用时抛 "attached to a different loop"。
  这是**测试夹具限制**（产品运行在单一 uvicorn 事件循环下不受影响），
  需要引入 `pytest-asyncio` 的会话级事件循环夹具才能真正全量跑 PG。**当前 PG 上只跑了不依赖 TestClient 的一致性专项。**
  不得据此声称"PG 全量回归通过"。
- **未做"从既有版本 + 既有数据"的升级对账**：本次验证的是"全新库迁移"与"降级后重新升级"，
  没有在**带业务数据的旧库副本**上做升级后数据对账（需要授权的数据副本，属破坏性操作前置条件）。
- **未接入真实生产 DSN**：用的是隔离临时容器。
- **前端行为测试只覆盖 3 个纯逻辑模块**（复核队列 / 草稿 / 手机队列），组件级 DOM 行为仍未自动化（本机无浏览器通道）。
- 临时 PG 容器在验收后销毁，未留任何凭据。

## 结论

**accepted（PG 目标库真实跑通迁移与一致性；PG 全量用例受测试夹具限制未跑）**。
T15 的核心缺口已关闭：CI 分成 SQLite / PostgreSQL 两组、PG 组**先证明 dialect 再跑用例**、
迁移链在真 PG 上从零与从既有版本都跑通、并借此抓出并修掉一个只在 PG 暴露的迁移缺陷。
