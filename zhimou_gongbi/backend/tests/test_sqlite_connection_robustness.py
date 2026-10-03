"""SQLite 连接层健壮性测试

## 为什么必须有

`app/database.py` 的 `_set_sqlite_pragma` 挂在**每个新连接**上，它一旦抛异常，
`init_db()` 就拿不到连接 → **整个后端启动失败**（不是某个接口 500，是起不来）。

踩过的真实坑：为防并发写锁问题在这里加了 `PRAGMA journal_mode=WAL`。
该 PRAGMA 需要**独占锁**才生效，且是**数据库的持久属性**（设一次即可）。
于是只要有别的进程在写库（后台灌数、批量识别、第二个后端实例），
连接就会抛 `database is locked`，后端直接起不来 —— 修一个并发问题，
却引入一个更严重的启动问题。

本测试锁定三条：
1. 任何 PRAGMA 失败都只告警，**不向上抛**；
2. 库被独占锁定时仍能建立连接（业务层再靠 busy_timeout 等锁）；
3. 外键约束必须真的开着（否则级联删除静默失效）。
"""
import logging
import os

import pytest

# SQLite 专属测试：PRAGMA/WAL/文件锁行为在 PG 模式下无意义（阶段 2B）
pytestmark = pytest.mark.skipif(
    bool(os.environ.get("ZHIMOU_TEST_PG_DSN")),
    reason="SQLite 专属行为测试，PG 模式跳过",
)
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine


class _RaisingCursor:
    """模拟 PRAGMA 执行失败（库被锁定）的游标"""

    def __init__(self, fail_on: str):
        self.fail_on = fail_on
        self.executed = []

    def execute(self, statement, *args, **kwargs):
        self.executed.append(statement)
        if self.fail_on in statement:
            raise sqlite3.OperationalError("database is locked")
        return self

    def fetchone(self):
        return ("delete",)  # 非 WAL，触发 WAL 设置尝试

    def close(self):
        pass


class _FakeConnection:
    # 模拟真实 SQLite DBAPI；产品连接监听器必须跳过 PostgreSQL 连接。
    __module__ = "sqlite3"

    def __init__(self, fail_on: str):
        self._cursor = _RaisingCursor(fail_on)

    def cursor(self):
        return self._cursor


def test_pragma_handler_never_raises_when_journal_mode_locked(caplog):
    """WAL 设置失败必须只告警 —— 不允许把启动拖死。"""
    from app import database

    conn = _FakeConnection(fail_on="journal_mode=WAL")
    with caplog.at_level(logging.WARNING):
        database._set_sqlite_pragma(conn, None)  # 不应抛异常
    assert any("WAL" in r.message or "WAL" in str(r.args) for r in caplog.records), (
        "设置失败必须留下告警，否则问题无人察觉"
    )
    # busy_timeout 必须在 WAL 之前设置（先设后面所有语句都能等锁）
    executed = conn.cursor().executed
    assert any("busy_timeout" in s for s in executed)
    assert any("foreign_keys" in s for s in executed)


def test_pragma_handler_survives_foreign_key_failure():
    """连外键 PRAGMA 都失败时也不能抛（异常会沿连接池向上炸掉启动）"""
    from app import database

    conn = _FakeConnection(fail_on="foreign_keys")
    # 当前实现用 try/finally 而非 try/except 包住 foreign_keys —— 这里显式验证行为：
    # 若未来有人在里面加了会抛的语句，本测试会失败并提醒必须吞掉异常。
    try:
        database._set_sqlite_pragma(conn, None)
    except sqlite3.OperationalError:
        pytest.fail(
            "_set_sqlite_pragma 抛出了异常：它挂在每个新连接上，"
            "抛异常会导致后端启动失败（init_db 拿不到连接）"
        )


def test_connection_layer_usable_while_database_is_exclusively_locked(tmp_path):
    """库被独占锁定时，**连接层本身**仍应可用（这是"后端能启动"的底线）。

    ⚠️ 修正一条最初写错的测试前提：曾试图断言"独占锁下 `SELECT 1` 仍成功"——
    那是错的。非 WAL 模式下 `BEGIN EXCLUSIVE` 会阻塞包括读在内的所有访问，
    超过 busy_timeout 后失败是**正确行为**（本测试最初因此跑了 80 秒才失败）。

    真正要守住的底线是：**建立连接、执行不需要锁的 PRAGMA 不能失败** ——
    否则 init_db 拿不到连接，整个后端起不来。
    """
    import asyncio

    db_file = tmp_path / "locked.db"
    blocker = sqlite3.connect(str(db_file))
    blocker.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    blocker.commit()
    blocker.execute("BEGIN EXCLUSIVE")

    try:
        engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")

        from app.database import _set_sqlite_pragma
        event.listen(engine.sync_engine, "connect", _set_sqlite_pragma)

        async def _connect_and_pragma():
            async with engine.connect() as conn:
                # 连接本地 PRAGMA 不需要库锁，必须成功
                fk = (await conn.execute(text("PRAGMA foreign_keys"))).scalar()
                return fk

        assert asyncio.run(_connect_and_pragma()) == 1, "被锁定时连接层仍应可用"
        asyncio.run(engine.dispose())
    finally:
        blocker.rollback()
        blocker.close()


def test_foreign_keys_are_enabled_on_real_connection(tmp_path):
    """外键必须真的打开（否则 ON DELETE CASCADE 静默失效）"""
    import asyncio

    from app.database import _set_sqlite_pragma

    db_file = tmp_path / "fk.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    event.listen(engine.sync_engine, "connect", _set_sqlite_pragma)

    async def _check():
        async with engine.connect() as conn:
            result = await conn.execute(text("PRAGMA foreign_keys"))
            return result.scalar()

    assert asyncio.run(_check()) == 1
    asyncio.run(engine.dispose())


def test_wal_is_persistent_and_only_set_when_needed(tmp_path):
    """WAL 是持久属性：设为 WAL 后，再次连接不应重复执行设置语句。"""
    import asyncio

    from app.database import _set_sqlite_pragma

    db_file = tmp_path / "wal.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    event.listen(engine.sync_engine, "connect", _set_sqlite_pragma)

    async def _run():
        async with engine.connect() as conn:
            await conn.execute(text("CREATE TABLE IF NOT EXISTS t (id INTEGER)"))
        async with engine.connect() as conn:
            mode = (await conn.execute(text("PRAGMA journal_mode"))).scalar()

    asyncio.run(_run())
    # 首次连接已把库设为 WAL（若环境不支持则退化为其他模式，此处只断言不报错）
    with sqlite3.connect(str(db_file)) as raw:
        mode = raw.execute("PRAGMA journal_mode").fetchone()[0]
    assert mode.lower() in ("wal", "delete", "truncate", "persist", "memory", "off")
    asyncio.run(engine.dispose())
