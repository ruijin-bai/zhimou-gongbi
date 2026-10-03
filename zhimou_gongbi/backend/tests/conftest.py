"""测试共享夹具

- 统一开启 SEED_TEST_ACCOUNTS，使种子数据创建固定凭据的演示账号
  （admin/admin123 等），供隔离 TestClient 测试登录使用。
- 注意：测试自身在导入 app 前仍需单独设置 DATABASE_URL 指向临时 SQLite，
  避免污染开发库 zhimou.db（见 test_workpoint_tree.py 顶部）。
"""
import os
import tempfile
import uuid
from pathlib import Path

os.environ.setdefault("SEED_TEST_ACCOUNTS", "true")

# 测试临时目录固定在项目内（.pytest_tmp）。
# 不复用系统 tempfile.gettempdir()：Windows 下该目录常被权限策略/清理任务
# 干扰，导致隔离库与 tmp_path 用例在 setup 阶段随机崩溃（WinError 5）。
_PYTEST_TMP = os.environ.get("ZHIMOU_TEST_RUNTIME_ROOT") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".pytest_tmp"
)
os.makedirs(_PYTEST_TMP, exist_ok=True)

# 让 pytest 的 tmp_path/tmp_path_factory 也落到项目内。
# 用 PYTEST_DEBUG_TEMPROOT 而非 --basetemp：后者在目录已存在时会先清空重建，
# 在受限/带安全钩子的环境下会因删除被拦截而崩溃；前者只按编号新建子目录、
# 不删除根目录，幂等且可重跑。
#
# 2026-09-24 修正：历史运行曾在 .pytest_tmp 下留下 ACL 自锁的
# pytest-of-<user> 根目录（成因见 _install_tempdir_compat 的 mode=0o700 说明），
# 该目录当前进程既读不了也删不掉，会让 pytest 的 basetemp 创建失败 10 次后
# 直接 OSError。因此显式把 temproot 指到可用的 .pytest_tmp/pytest-root。
_PYTEST_TMP_ROOT = os.path.join(_PYTEST_TMP, "pytest-root")
os.makedirs(_PYTEST_TMP_ROOT, exist_ok=True)
os.environ["PYTEST_DEBUG_TEMPROOT"] = _PYTEST_TMP_ROOT


def _prepare_basetemp_root() -> str:
    """确保 pytest 即将使用的 pytest-of-<user> 根目录可读可写。

    历史运行可能用 mode=0o700 建过该目录并把它 ACL 自锁（见 _install_tempdir_compat）。
    自锁目录既删不掉也会让 pytest 的 basetemp 创建失败 10 次后 OSError，
    所以这里在 pytest 之前主动检查：只要不可列举，就换一个全新的根目录名，
    不动坏目录本身（也不假装它不存在）。
    """
    user = os.environ.get("USERNAME") or os.environ.get("USER") or "unknown"
    base_dir = _PYTEST_TMP_ROOT
    for attempt in range(100):
        name = f"pytest-of-{user}" if attempt == 0 else f"pytest-of-{user}-{attempt}"
        candidate = os.path.join(base_dir, name)
        try:
            os.makedirs(candidate, exist_ok=True)
            os.listdir(candidate)  # 关键探测：建得出来不等于进得去
        except OSError:
            continue
        return candidate
    return os.path.join(base_dir, f"pytest-of-{user}-fallback")


_BASETEMP_ROOT = _prepare_basetemp_root()
_BASETEMP_USER = os.path.basename(_BASETEMP_ROOT).replace("pytest-of-", "", 1)


def pytest_configure(config) -> None:  # noqa: ARG001
    """把 pytest 的 basetemp 根目录固定到已验证可用的那一个。

    pytest 的 getbasetemp() 会拼 `pytest-of-{get_user()}`（tmpdir 模块从
    _pytest.pathlib 导入 get_user），历史损坏目录让它每次都踩空，所以这里把
    两处 get_user 都换成已探测可用的名字，其余逻辑不动，tmp_path 的语义
    （numbered dir、cleanup、retention）保持原样。
    """
    try:
        import _pytest.pathlib as _pathlib_mod  # type: ignore
        import _pytest.tmpdir as _tmpdir  # type: ignore

        _pathlib_mod.get_user = lambda: _BASETEMP_USER  # type: ignore[assignment]
        _tmpdir.get_user = lambda: _BASETEMP_USER  # type: ignore[assignment]
    except Exception:
        pass

# 必须在 pytest 收集任何测试模块之前锁定隔离库；否则先被导入的
# app.database 会把后续 TestClient 测试错误地绑定到开发库。
def _install_tempdir_compat() -> str | None:
    """兼容层：把 tempfile.mkdtemp 换成不传 mode 的实现。

    独立复现（2026-09-24，本机 Windows）：用 mode=0o700 建目录（tempfile.mkdtemp
    内部即 os.mkdir(path, 0o700)，pytest 的 make_numbered_dir / basetemp 同）会写成
    "仅 owner SID 可访问" 的 ACL，而本进程 token 的 owner SID 与之不一致，于是目录
    建完立刻自锁：listdir 报 WinError 5、sqlite 报 "unable to open database file"。
    不传 mode 时一切正常。对照实验见 docs/competition-upgrade/evidence/T03/acceptance.md。

    影响面：pytest 的 tmp_path 与所有直接用 mkdtemp 的用例会在 setup 阶段就崩，
    等于让门禁不可用，因此在这里统一修正。只改临时目录的创建方式，
    不改任何断言与产物逻辑。设 ZHIMOU_TEST_DISABLE_TMPDIR_COMPAT=1 可关闭。
    """
    marker = os.getenv("ZHIMOU_TEST_DISABLE_TMPDIR_COMPAT")
    if marker == "1":
        return None

    def _safe_mkdtemp(suffix: str | None = None, prefix: str | None = None, dir: str | None = None) -> str:
        base = Path(dir) if dir else Path(tempfile.gettempdir())
        base.mkdir(parents=True, exist_ok=True)
        name = f"{prefix or 'tmp'}{uuid.uuid4().hex}{suffix or ''}"
        path = base / name
        # 关键：不能传 0o700。Windows 上 mode=0o700 会写成"仅 owner SID"的 ACL，
        # 本进程 token 的 owner SID 与之不一致，于是建完立刻自锁（listdir/write 全 WinError 5）。
        os.mkdir(path)
        return str(path)

    # 1) Python 标准库入口（用例里的 tempfile.mkdtemp / TemporaryDirectory）
    tempfile.mkdtemp = _safe_mkdtemp  # type: ignore[assignment]

    # 2) pytest 内部：_pytest.pathlib 直接用 tempfile.mkdtemp 做 basetemp
    try:
        import _pytest.pathlib as _pathlib  # type: ignore
        _pathlib.tempfile.mkdtemp = _safe_mkdtemp  # type: ignore[attr-defined]
    except Exception:
        pass

    # 3) 已存在的损坏临时根目录无法 scandir 时，不要让它拖垮整个门禁
    try:
        import _pytest.pathlib as _pathlib  # type: ignore

        _original_find_suffixes = _pathlib.find_suffixes

        def _tolerant_find_suffixes(root, prefix):  # type: ignore[no-untyped-def]
            try:
                yield from _original_find_suffixes(root, prefix)
            except OSError:
                return

        _pathlib.find_suffixes = _tolerant_find_suffixes  # type: ignore[assignment]
    except Exception:
        pass

    # 4) 兜底：Windows 上任何 mode=0o700 的目录创建都会立即自锁。
    #    pytest 的 basetemp（0o700）、每个用例的 tmp_path 子目录（0o700）、
    #    tempfile.mkdtemp（0o700）都是这条路径，统一在 os.mkdir 这一层把
    #    "仅 owner 可访问" 的权限位放宽为 0o755。只放宽，不改变目录归属与语义。
    if os.name == "nt":
        _original_os_mkdir = os.mkdir

        def _mkdir_mode_safe(path, mode=0o777, *args, **kwargs):  # type: ignore[no-untyped-def]
            if isinstance(mode, int) and (mode & 0o077) == 0:
                mode = 0o755
            return _original_os_mkdir(path, mode, *args, **kwargs)

        os.mkdir = _mkdir_mode_safe  # type: ignore[assignment]

        try:
            import _pytest.pathlib as _pathlib_mod  # type: ignore
            import _pytest.tmpdir as _tmpdir  # type: ignore

            # basetemp 与 numbered dir 的 mode 由 pytest 显式传入，一并放宽
            _original_numbered = _tmpdir.make_numbered_dir_with_cleanup

            def _numbered_mode_free(*args, **kwargs):  # type: ignore[no-untyped-def]
                kwargs["mode"] = 0o755
                return _original_numbered(*args, **kwargs)

            _tmpdir.make_numbered_dir_with_cleanup = _numbered_mode_free  # type: ignore[assignment]

            _original_numbered_plain = _pathlib_mod.make_numbered_dir

            def _numbered_plain_mode_free(root, prefix, mode=0o755):  # type: ignore[no-untyped-def]
                return _original_numbered_plain(root, prefix, mode=0o755)

            _pathlib_mod.make_numbered_dir = _numbered_plain_mode_free  # type: ignore[assignment]
        except Exception:
            pass

    # 探测一次真实可用性，便于在证据里区分「兼容层生效」与「本来就是好的」
    probe_base = Path(tempfile.gettempdir())
    try:
        probe = Path(_safe_mkdtemp(dir=str(probe_base)))
        os.listdir(probe)
        os.rmdir(probe)
        return "safe-mkdir" if os.name == "nt" else "native-ok"
    except Exception:
        return "safe-mkdir (probe failed)"


TMPDIR_COMPAT_MODE = _install_tempdir_compat()


def pytest_report_header(config) -> str:  # noqa: ARG001
    return f"tempdir compat: {TMPDIR_COMPAT_MODE or 'disabled'}"


_PG_TEST_DSN = os.environ.get("ZHIMOU_TEST_PG_DSN")
if _PG_TEST_DSN:
    # PG 测试模式（阶段 2B 验收脚本注入）：库必须已 alembic upgrade head
    # （app.database.init_db 的 PG 分支只校验版本不建表，由验收脚本负责建库）。
    os.environ["DATABASE_URL"] = _PG_TEST_DSN
    # TestClient 与 asyncio.run 创建不同事件循环，隔离测试不能复用跨循环连接。
    # 仅测试池使用 NullPool，生产池保持原配置。
    import app.database as _database
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool
    _database.engine = create_async_engine(_PG_TEST_DSN, poolclass=NullPool)
    _database.async_session_factory.configure(bind=_database.engine)
else:
    _PYTEST_DB = os.path.join(_PYTEST_TMP, f"zhimou_pytest_{os.getpid()}.db")
    if os.path.exists(_PYTEST_DB):
        os.remove(_PYTEST_DB)
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_PYTEST_DB}"


import pytest


@pytest.fixture(scope="session", autouse=True)
def _minimal_pg_application_fixture():
    """仅新建隔离库的合成兼容夹具；不调用演示灌数，不生成已批准实绩。"""
    if os.environ.get("ZHIMOU_TEST_SYNTHETIC_FIXTURES") != "1":
        return
    import asyncio

    async def prepare():
        from datetime import date, datetime
        from PIL import Image
        from sqlalchemy import select
        from app.database import async_session_factory, init_db
        from app.models import DailyLog, Project, SiteImage, User, UserRole, Workpoint
        from app.models.user_project_link import UserProjectLink
        from app.models.workpoint import NodeType
        from app.core.security import hash_password
        from app.config import settings
        from app.database import engine
        if not _PG_TEST_DSN:
            database_path = Path(engine.url.database).resolve()
            if engine.dialect.name != "sqlite" or not database_path.is_relative_to(Path(_PYTEST_TMP).resolve()):
                raise RuntimeError("合成夹具只允许本次隔离SQLite路径，不写其他业务库")
        await init_db()
        async with async_session_factory() as db:
            if await db.scalar(select(User.id).limit(1)):
                raise RuntimeError("隔离夹具要求全新空业务表，拒绝覆盖既有用户")
            project = Project(code="IBETO-2024", name="Synthetic PG acceptance fixture")
            foreign = Project(code="SYNTHETIC-PG-FOREIGN", name="Synthetic permission boundary")
            db.add_all([project, foreign])
            await db.flush()
            accounts = [("admin", "admin123", UserRole.admin), ("technician", "tech123", UserRole.technician),
                ("manager", "mgr123", UserRole.project_manager), ("leader", "leader123", UserRole.manager),
                ("docs", "docs123", UserRole.documenter)]
            users = []
            for username, password, role in accounts:
                user = User(username=username, password_hash=hash_password(password), full_name="Synthetic " + username,
                    role=role, project_id=project.id)
                db.add(user)
                await db.flush()
                users.append(user)
                if role != UserRole.admin:
                    db.add(UserProjectLink(user_id=user.id, project_id=project.id))
            wp = Workpoint(project_id=project.id, name="Synthetic fixture unit", code="SYN-PG-UNIT", node_type=NodeType.unit)
            db.add(wp)
            await db.flush()
            upload = Path(settings.UPLOAD_DIR).resolve()
            runtime = Path(_PYTEST_TMP).resolve()
            if not upload.is_relative_to(runtime.parent) and not upload.is_relative_to(runtime):
                raise RuntimeError("隔离上传路径必须位于本次独立运行目录内")
            upload.mkdir(parents=True, exist_ok=True)
            for i in range(3):
                path = upload / f"synthetic-pg-fixture-{i}.png"
                Image.new("RGB", (8, 8), (i * 30, 30, 90)).save(path)
                db.add(SiteImage(project_id=project.id, workpoint_id=wp.id, uploaded_by=users[1].id,
                    file_path=str(path), capture_time=datetime(2026, 10, 1, 12), source_kind="synthetic"))
            db.add(DailyLog(project_id=project.id, workpoint_id=wp.id, created_by=users[1].id,
                date=date(2026, 10, 1), process="Synthetic fixture only", source_kind="synthetic"))
            await db.commit()
    asyncio.run(prepare())
