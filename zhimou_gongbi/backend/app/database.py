"""SQLAlchemy 异步引擎 + 会话工厂 + 初始化迁移"""
# NOTE: 本文件改动会触发 uvicorn --reload 重启并重新执行 init_db 迁移（幂等）。
import logging
import os

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import inspect, text, Engine
from sqlalchemy import event

from app.config import settings

logger = logging.getLogger(__name__)

# 判断是否为 SQLite（开发环境）
_is_sqlite = settings.DATABASE_URL.startswith("sqlite")

# 异步引擎
if _is_sqlite:
    engine = create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,
    )
else:
    engine = create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,
        pool_size=10,
        max_overflow=20,
        pool_pre_ping=True,
    )

# 异步会话工厂
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """ORM 基类"""
    pass


@event.listens_for(Engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    """SQLite 需显式开启外键约束，否则 ON DELETE CASCADE / SET NULL 不生效。"""
    if _is_sqlite:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


async def get_db() -> AsyncSession:
    """获取数据库会话（FastAPI 依赖注入）"""
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


def _run_alembic_upgrade_head() -> None:
    """生产环境（PostgreSQL）：执行 Alembic 迁移（001 建表 + 002 加列）。"""
    try:
        from alembic.config import Config
        from alembic import command

        ini_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "alembic.ini")
        cfg = Config(ini_path)
        cfg.set_main_option(
            "script_location",
            os.path.join(os.path.dirname(ini_path), "alembic"),
        )
        command.upgrade(cfg, "head")
        logger.info("✅ Alembic 迁移完成（upgrade head）")
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️  Alembic 迁移失败（已回退至 create_all 兜底）：%s", exc)


def _migrate_sqlite_incremental_columns(conn) -> None:
    """SQLite 开发库增量加列（幂等，兼容存量库）。

    1. users.project_id（归属项目）
    2. projects.is_active（启用/停用）
    3. 将存量 demo 用户（technician/manager/leader/docs）绑定到 IBETO-2024
       项目，仅当其 project_id 仍为 NULL（幂等，不重复写）。
    """
    # 1. users.project_id
    existing = {row[1] for row in conn.execute(text("PRAGMA table_info(users)")).fetchall()}
    if "project_id" not in existing:
        conn.execute(text("ALTER TABLE users ADD COLUMN project_id VARCHAR"))
        try:
            conn.execute(text("CREATE INDEX ix_users_project_id ON users (project_id)"))
        except Exception:  # noqa: BLE001
            pass

    # 2. projects.is_active
    proj_existing = {row[1] for row in conn.execute(text("PRAGMA table_info(projects)")).fetchall()}
    if "is_active" not in proj_existing:
        conn.execute(text("ALTER TABLE projects ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 1"))

    # 3. 将存量 demo 用户绑定到 IBETO-2024（仅 NULL 才更新）
    ibeto = conn.execute(
        text("SELECT id FROM projects WHERE code = 'IBETO-2024' LIMIT 1")
    ).fetchone()
    if ibeto:
        ibeto_id = ibeto[0]
        conn.execute(
            text(
                "UPDATE users SET project_id = :pid "
                "WHERE project_id IS NULL "
                "AND username IN ('technician','manager','leader','docs')"
            ),
            {"pid": ibeto_id},
        )
    logger.info("✅ SQLite 增量列迁移完成")


async def init_db() -> None:
    """初始化数据库。

    - SQLite 开发库：001 迁移为 PostgreSQL 专有，无法在 SQLite 上运行；
      故直接以 create_all 兜底建表，再通过幂等 ALTER 加列（兼容存量 zhimou.db）。
    - PostgreSQL 生产库：优先执行 Alembic（001+002），再以 create_all 兜底。
    二者均保证不破坏存量 4 项目 + 5 用户数据。
    """
    if _is_sqlite:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(_migrate_sqlite_incremental_columns)
    else:
        _run_alembic_upgrade_head()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
