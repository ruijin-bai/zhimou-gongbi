"""T15 预检：确认测试库真的是 PostgreSQL，且迁移 head 与代码一致。

## 为什么单独一个脚本

CI 里原本"起了 PostgreSQL 服务"就等于"PG 回归通过"，但 `conftest.py` 会把
`DATABASE_URL` 覆盖成 SQLite —— 于是这条断言从来没被人看见过。
把预检做成脚本，就能在迁移步骤之后、跑用例之前**先证明 dialect**。

用法：
    ZHIMOU_TEST_PG_DSN=postgresql+asyncpg://... python tools/check_pg_target.py
退出码：0 通过；3 前置条件不满足（未设置 DSN）；2 校验失败。
"""
import asyncio
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

DSN = os.environ.get("ZHIMOU_TEST_PG_DSN")


async def _main() -> int:
    if not DSN:
        print("未设置 ZHIMOU_TEST_PG_DSN：PostgreSQL 预检未运行")
        return 3

    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    expected_head = sorted(ScriptDirectory.from_config(cfg).get_heads())

    engine = create_async_engine(DSN, pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            dialect = engine.dialect.name
            versions = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalars().all()
            tables = (await conn.execute(text(
                "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'"
            ))).scalar()
        print(f"dialect        = {dialect}")
        print(f"alembic_version= {sorted(versions)}")
        print(f"public tables  = {tables}")
        print(f"code head      = {expected_head}")
    finally:
        await engine.dispose()

    if dialect != "postgresql":
        print("FAIL：测试库不是 PostgreSQL —— 这正是 T15 要堵的缺口（conftest 把 URL 换成了 SQLite）")
        return 2
    if sorted(versions) != expected_head:
        print(f"FAIL：库内 head 与代码不一致（库 {sorted(versions)} vs 代码 {expected_head}）")
        return 2
    if not tables:
        print("FAIL：public schema 里没有任何表，迁移可能没跑到")
        return 2
    print("OK：目标库是真实 PostgreSQL，且迁移 head 与代码一致")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
