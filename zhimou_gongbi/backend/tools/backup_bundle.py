"""统一备份/恢复包 —— 数据库 + 上传文件一起备（T16）

## 为什么必须"一起备"

只备份数据库是不完整备份：evidence 影像文件在 `uploads/` 里，
**库里只有路径**。只恢复库不恢复文件，报告和证据包就会指向不存在的影像，
而系统还会显示"记录都在"——这比没有备份更危险（让人以为已经安全）。

所以本工具把**数据库快照 + 已声明文件范围**打进同一个归档，并在清单里
逐文件写 SHA-256，恢复后可以逐项校验。

## 为什么单独做（不改 `tools/backup.py`）

`backup.py` 是既有工具（数据库优先），且**在 PG 模式下依赖宿主机的 `pg_dump`** ——
本机没有装客户端工具，所以 PG 备份路径实际上从来没成功过（既有交接记录也提到过这点）。
本工具支持 `--docker-container` 用容器内的 `pg_dump`，不需要在宿主机装 PG 客户端。

## 安全与范围

- 不读取 `.env`，不跟随文件链接；数据库dump可能含业务私密数据，归档应按私有资料保管。
- 显式 `--effect-attachments-dir` 生成v2双根清单；旧v1不包含费用原件，不能称完整效果备份。
- 恢复需要显式 `--yes`，完整归档预检后才写目标；恢复前副本使用唯一名称，不覆盖旧回退版本。
- 摘要只证明字节一致；同一业务时点需先暂停写入，数据库引用与费用真实性另核验。

用法：
    python tools/backup_bundle.py create --out backups/bundle.tar.gz \
        --effect-attachments-dir /private/effect-attachments
    python tools/backup_bundle.py create --docker-container zhimou_db --out backups/b.tar.gz
    python tools/backup_bundle.py verify --archive backups/b.tar.gz
    python tools/backup_bundle.py restore --archive backups/b.tar.gz --yes \
        --effect-attachments-dir /private/effect-attachments [--docker-container zhimou_db]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
import uuid

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

MANIFEST_NAME = "backup-manifest.json"
DB_DUMP_NAME = "database.dump"
ROOT_PREFIXES = {"uploads": "uploads", "effect_attachments": "effect-attachments"}
LEGACY_NOTICE = "未包含费用原件，不是完整效果备份"


class BundleError(RuntimeError):
    """Only fixed operational messages and numeric exit codes may reach stdout."""


FAILURES = (OSError, ValueError, RuntimeError, tarfile.TarError, sqlite3.Error, subprocess.SubprocessError)


def _failure_message(error) -> str:
    if isinstance(error, BundleError):
        return str(error)
    if isinstance(error, subprocess.CalledProcessError):
        return f"子进程失败（退出码{int(error.returncode)}）"
    return type(error).__name__


def _checked_process(command, step: str, *, stdout=subprocess.PIPE):
    try:
        result = subprocess.run(command, stdout=stdout, stderr=subprocess.PIPE, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        raise BundleError(f"{step}失败（{_failure_message(error)}）") from None
    if result.returncode != 0:
        raise BundleError(f"{step}失败（退出码{int(result.returncode)}）")
    return result


# --------------------------------------------------------------------------- #
# 数据库
# --------------------------------------------------------------------------- #

def _engine_kind(url: str) -> str:
    if url.startswith("postgresql"):
        return "postgresql"
    if url.startswith("sqlite"):
        return "sqlite"
    raise BundleError("不支持的数据库URL方案")


def _sqlite_path(url: str) -> Path:
    raw = url.replace("sqlite+aiosqlite:///", "").replace("sqlite:///", "")
    if raw == ":memory:":
        raise BundleError("内存数据库无备份意义")
    return Path(raw)


def _validated_sqlite_path(url: str) -> Path:
    supplied = _sqlite_path(url).absolute()
    if any(_linked(part) for part in (supplied, *supplied.parents)):
        raise BundleError("SQLite数据库及其父链不得是链接或目录联接")
    if any(part.exists() and not part.is_dir() for part in supplied.parents):
        raise BundleError("SQLite数据库父链存在文件/目录类型冲突")
    if supplied.exists() and not supplied.is_file():
        raise BundleError("SQLite数据库目标不是普通文件")
    return supplied.resolve()


def _sqlite_validate_dump(dump: Path) -> None:
    # immutable prevents sidecar creation and ignores unrelated WAL files.
    source = sqlite3.connect(dump.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        if source.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise BundleError("SQLite快照完整性检查失败")
    finally:
        source.close()


def _pg_dump_to(url: str, dest: Path, docker_container: str | None) -> None:
    """导出 PostgreSQL。容器模式下用容器内的 pg_dump（宿主机无需装客户端）。"""
    if docker_container:
        # 用 postgres 官方镜像里的 pg_dump，直连 127.0.0.1 对容器不可达，
        # 因此走容器内部 localhost；用户名/库名从 DSN 里取（不含口令）。
        from urllib.parse import urlparse

        parsed = urlparse(url.replace("+asyncpg", "").replace("+psycopg", ""))
        db_name = (parsed.path or "/").lstrip("/") or "postgres"
        user = parsed.username or "postgres"
        with open(dest, "wb") as handle:
            _checked_process(
                ["docker", "exec", docker_container, "pg_dump", "-U", user, "-d", db_name, "--format=custom"],
                "容器数据库快照", stdout=handle,
            )
        return

    pg_dump = shutil.which("pg_dump")
    if not pg_dump:
        raise BundleError(
            "宿主机没有 pg_dump。请二选一：① 安装 PostgreSQL 客户端；"
            "② 用 --docker-container <容器名> 借用容器内的 pg_dump（推荐）"
        )
    with open(dest, "wb") as handle:
        _checked_process(
            [pg_dump, url.replace("+asyncpg", "").replace("+psycopg", ""), "--format=custom"],
            "数据库快照", stdout=handle,
        )


def _sqlite_dump_to(url: str, dest: Path) -> None:
    src_path = _validated_sqlite_path(url)
    if not src_path.exists():
        raise BundleError("SQLite数据库不存在")
    src = sqlite3.connect(src_path.as_uri() + "?mode=ro", uri=True)
    dst = sqlite3.connect(str(dest))
    try:
        with dst:
            src.backup(dst)   # 一致性快照；不要用文件复制（写入中的库会得到损坏快照）
    finally:
        src.close()
        dst.close()


def _pg_restore_from(url: str, dump: Path, docker_container: str | None, *, expected_sha256: str | None = None) -> None:
    expected = expected_sha256 or _sha256(dump)
    if _sha256(dump) != expected:
        raise BundleError("恢复快照与归档预检摘要不一致")
    if docker_container:
        from urllib.parse import urlparse
        parsed = urlparse(url.replace("+asyncpg", "").replace("+psycopg", ""))
        db_name = (parsed.path or "/").lstrip("/") or "postgres"
        user = parsed.username or "postgres"
        private_dir = "/tmp/zhimou-restore-" + uuid.uuid4().hex
        private_file = private_dir + "/" + DB_DUMP_NAME
        _checked_process(["docker", "exec", docker_container, "mkdir", "-m", "700", private_dir], "容器私有恢复目录")
        try:
            _checked_process(["docker", "cp", str(dump), f"{docker_container}:{private_file}"], "容器快照复制")
            checked = _checked_process(["docker", "exec", docker_container, "sha256sum", private_file], "容器快照摘要核验")
            actual = (checked.stdout or b"").decode("ascii", "replace").split()
            if not actual or not re.fullmatch(r"[0-9a-f]{64}", actual[0]) or actual[0] != expected:
                raise BundleError("容器快照摘要不一致，未执行数据库恢复")
            _checked_process(
                ["docker", "exec", docker_container, "pg_restore", "-U", user, "-d", db_name,
                 "--exit-on-error", "--clean", "--if-exists", private_file], "容器数据库恢复")
        finally:
            # Only this invocation's fixed-prefix UUID directory is touched.
            _checked_process(["docker", "exec", docker_container, "rm", "-f", "--", private_file], "容器私有快照清理")
            _checked_process(["docker", "exec", docker_container, "rmdir", "--", private_dir], "容器私有目录清理")
        return

    pg_restore = shutil.which("pg_restore")
    if not pg_restore:
        raise BundleError("宿主机没有 pg_restore，请用 --docker-container <容器名>")
    _checked_process(
        [pg_restore, "--exit-on-error", "--clean", "--if-exists", "--dbname",
         url.replace("+asyncpg", "").replace("+psycopg", ""), str(dump)],
        "数据库恢复",
    )


def _sqlite_restore_from(url: str, dump: Path) -> None:
    _sqlite_validate_dump(dump)
    target = _validated_sqlite_path(url)
    target.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(dump.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    destination = sqlite3.connect(str(target), timeout=0.2, isolation_level=None)
    try:
        destination.execute("PRAGMA locking_mode=EXCLUSIVE")
        # A live WAL connection or writer must release its lock before restore.
        destination.execute("SELECT count(*) FROM sqlite_master").fetchone()
        deadline = time.monotonic() + 2
        def progress(status, remaining, total):
            if time.monotonic() > deadline:
                raise BundleError("SQLite恢复锁等待超时，请停止业务连接后重试")
        source.backup(destination, pages=128, progress=progress, sleep=0.01)
        if destination.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise BundleError("SQLite恢复后完整性检查失败")
        checkpoint = destination.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if checkpoint and checkpoint[0] != 0:
            raise BundleError("SQLite恢复后WAL检查点未完成")
    finally:
        source.close()
        destination.close()
    _sqlite_validate_dump(target)


# --------------------------------------------------------------------------- #
# 摘要与清单
# --------------------------------------------------------------------------- #

def _sha256(path: Path, chunk: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


def _linked(path: Path) -> bool:
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _storage_root(raw, *, required: bool) -> Path:
    if (not isinstance(raw, (str, Path)) or not str(raw) or "\x00" in str(raw)
            or str(raw).startswith(("\\\\", "//")) or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", str(raw))):
        raise BundleError("必须显式指定有效的文件根目录")
    supplied = Path(raw).absolute()
    if any(_linked(part) for part in (supplied, *supplied.parents)):
        raise BundleError("文件根目录及其父级不得是符号链接或目录联接")
    root = supplied.resolve()
    if root == Path(root.anchor):
        raise BundleError("文件根目录不能是磁盘或文件系统根")
    if required and not root.is_dir():
        raise BundleError("文件根目录缺失，不能将未取得的原件范围记为空备份")
    if root.exists() and not root.is_dir():
        raise BundleError("文件根目录不是目录")
    return root


def _separate_roots(roots: dict[str, Path]) -> None:
    values = list(roots.values())
    if len(values) == 2 and (values[0].is_relative_to(values[1]) or values[1].is_relative_to(values[0])):
        raise BundleError("上传根和私有费用根必须独立，不能相等或互相嵌套")


def _relative_path(value) -> str:
    reserved = {"CON", "PRN", "AUX", "NUL", *("COM" + str(i) for i in range(1, 10)),
                *("LPT" + str(i) for i in range(1, 10))}
    if (not isinstance(value, str) or not value or "\x00" in value or "\\" in value
            or any(char in value for char in ':<>|?*"') or any(ord(char) < 32 for char in value)
            or any(part in {"", ".", ".."} or part.endswith((" ", "."))
                   or part.split(".", 1)[0].upper() in reserved for part in value.split("/"))):
        raise BundleError("归档文件路径必须是无逃逸的相对路径")
    return value


def _iter_uploads(uploads_dir: Path):
    """只遍历实际普通文件；不跟随目录联接，不读取疑似环境密钥文件。"""
    if not uploads_dir.exists():
        return
    pending = [uploads_dir]
    while pending:
        current = pending.pop()
        for path in sorted(current.iterdir()):
            if _linked(path) or not path.resolve().is_relative_to(uploads_dir):
                raise BundleError("文件范围内存在链接或逃逸路径")
            if path.name == ".env" or path.name.startswith(".env."):
                raise BundleError("文件范围内包含环境配置文件，拒绝读取或归档")
            if path.is_dir():
                pending.append(path)
            elif path.is_file():
                yield path
            else:
                raise BundleError("文件范围内存在非普通文件")


def _snapshot_file(source: Path, destination: Path) -> dict:
    """摘要来自即将归档的副本；变化的源文件不能产生自相矛盾清单。"""
    before = source.stat(follow_symlinks=False)
    if not stat.S_ISREG(before.st_mode) or _linked(source):
        raise BundleError("只可捕获普通文件")
    destination.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    digest, count = hashlib.sha256(), 0
    with os.fdopen(os.open(source, flags), "rb") as reader, destination.open("xb") as writer:
        opened = os.fstat(reader.fileno())
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino) or not stat.S_ISREG(opened.st_mode):
            raise BundleError("文件在捕获前已变化")
        for block in iter(lambda: reader.read(1024 * 1024), b""):
            writer.write(block)
            digest.update(block)
            count += len(block)
        after = os.fstat(reader.fileno())
    current = source.stat(follow_symlinks=False)
    identity = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns)
    if identity(before) != identity(after) or identity(before) != identity(current) or count != before.st_size:
        raise BundleError("文件在捕获期间变化，请暂停写入后重新备份")
    return {"bytes": count, "sha256": digest.hexdigest()}


def _target_roots(args, names: list[str], *, required: bool) -> dict[str, Path]:
    roots = {"uploads": _storage_root(args.uploads_dir, required=required)}
    if "effect_attachments" in names:
        raw = getattr(args, "effect_attachments_dir", None)
        if not raw:
            raise BundleError("v2费用原件范围需要显式 --effect-attachments-dir")
        roots["effect_attachments"] = _storage_root(raw, required=required)
    _separate_roots(roots)
    return roots


def _outside_roots(path: Path, roots: dict[str, Path]) -> None:
    if any(path.resolve().is_relative_to(root) for root in roots.values()):
        raise BundleError("数据库快照或备份归档不能放在被捕获的文件根内")


def _manifest_roots(manifest: dict) -> dict[str, dict]:
    version = manifest.get("schema_version", 1)
    if type(version) is not int or version not in {1, 2}:
        raise BundleError("不支持的备份清单版本")
    if manifest.get("engine") not in {"sqlite", "postgresql"}:
        raise BundleError("备份清单的数据库引擎无效")
    if not isinstance(manifest.get("created_at"), str):
        raise BundleError("备份清单缺少创建时间")
    if version == 1:
        if "roots" in manifest:
            raise BundleError("旧版清单不能附带未声明的私有范围")
        return {"uploads": {"archive_prefix": "uploads", "files": manifest.get("files")}}
    roots = manifest.get("roots")
    if not isinstance(roots, dict) or set(roots) != set(ROOT_PREFIXES):
        raise BundleError("v2必须声明上传和私有费用两个已知范围")
    for name, root in roots.items():
        if (not isinstance(root, dict) or set(root) != {"archive_prefix", "files"}
                or root["archive_prefix"] != ROOT_PREFIXES[name]):
            raise BundleError("备份文件范围声明无效")
    # 保留files给旧uploads消费者；不同清单不能同时成为事实来源。
    if manifest.get("files") != roots["uploads"]["files"]:
        raise BundleError("上传兼容清单与v2范围清单冲突")
    return roots


def _entry(entry: dict, *, database=False) -> tuple[str, int, str]:
    fields = {"name", "bytes", "sha256"} if database else {"path", "bytes", "sha256"}
    if not isinstance(entry, dict) or set(entry) != fields:
        raise BundleError("备份文件清单条目无效")
    name = _relative_path(entry["name" if database else "path"])
    if database and name != DB_DUMP_NAME:
        raise BundleError("数据库快照名称无效")
    if type(entry["bytes"]) is not int or entry["bytes"] < 0:
        raise BundleError("备份文件字节数无效")
    if not isinstance(entry["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
        raise BundleError("备份文件摘要无效")
    return name, entry["bytes"], entry["sha256"]


def _unique_json_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise BundleError("备份清单存在重复JSON字段")
        result[key] = value
    return result


def _file_destination(root: Path, relative: str) -> Path:
    destination = root / relative
    if (any(_linked(part) for part in (destination, *destination.parents))
            or not destination.resolve().is_relative_to(root.resolve())):
        raise BundleError("目标文件范围发生变化，拒绝链接或越界写入")
    if destination.exists() and not destination.is_file():
        raise BundleError("目标文件存在文件/目录类型冲突")
    if any(part.exists() and not part.is_dir() for part in destination.parents):
        raise BundleError("目标文件父链存在文件/目录类型冲突")
    return destination


def _stage_verified_archive(archive: Path, work: Path) -> tuple[dict, dict[str, dict]]:
    """完整预检并暂存到自有临时目录；此函数不接触任何恢复目标。"""
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        indexed = {}
        for member in members:
            name = _relative_path(member.name)
            if name in indexed or not member.isfile():
                raise BundleError("归档存在重复成员或非普通文件")
            indexed[name] = member
        if MANIFEST_NAME not in indexed:
            raise BundleError("归档缺少备份清单")
        handle = tar.extractfile(indexed[MANIFEST_NAME])
        manifest = json.load(handle, object_pairs_hook=_unique_json_fields)
        if not isinstance(manifest, dict):
            raise BundleError("备份清单必须是对象")
        roots = _manifest_roots(manifest)
        name, size, digest = _entry(manifest.get("database_dump"), database=True)
        expected = {name: (size, digest)}
        for root in roots.values():
            entries = root["files"]
            if not isinstance(entries, list):
                raise BundleError("备份范围缺少文件清单")
            for entry in entries:
                relative, size, digest = _entry(entry)
                name = root["archive_prefix"] + "/" + relative
                if name in expected:
                    raise BundleError("备份清单存在重复文件")
                expected[name] = (size, digest)
        if set(indexed) != {MANIFEST_NAME, *expected}:
            raise BundleError("归档成员与清单不一致，存在缺失或未声明文件")
        for name, (size, digest) in expected.items():
            member = indexed[name]
            if member.size != size:
                raise BundleError("归档文件字节数与清单不一致")
            destination = _file_destination(work, name)
            destination.parent.mkdir(parents=True, exist_ok=True)
            actual, count = hashlib.sha256(), 0
            with tar.extractfile(member) as reader, destination.open("xb") as writer:
                for block in iter(lambda: reader.read(1024 * 1024), b""):
                    writer.write(block)
                    actual.update(block)
                    count += len(block)
            if count != size or actual.hexdigest() != digest:
                raise BundleError("归档文件摘要与清单不一致")
        if manifest["engine"] == "sqlite":
            _sqlite_validate_dump(work / DB_DUMP_NAME)
        return manifest, roots


# --------------------------------------------------------------------------- #
# create / verify / restore
# --------------------------------------------------------------------------- #

def create(args) -> int:
    url = args.database_url or os.environ.get("DATABASE_URL")
    if not url:
        print("缺少 DATABASE_URL（或用 --database-url 指定）")
        return 3
    try:
        return _create(args, url)
    except FAILURES as error:
        print(f"备份失败：{_failure_message(error)}")
        return 2


def _create(args, url: str) -> int:
    kind = _engine_kind(url)
    names = list(ROOT_PREFIXES) if getattr(args, "effect_attachments_dir", None) else ["uploads"]
    roots = _target_roots(args, names, required=True)
    out_path = Path(args.out).resolve()
    _outside_roots(out_path, roots)
    if kind == "sqlite":
        _outside_roots(_validated_sqlite_path(url), roots)
    if out_path.exists():
        raise BundleError("备份输出已存在，拒绝覆盖既有回退版本")
    # 先枚举并校验范围，避免读取链接、环境文件或递归包含自己的输出。
    sources = {name: list(_iter_uploads(root)) for name, root in roots.items()}

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        dump_path = work / DB_DUMP_NAME
        if kind == "postgresql":
            _pg_dump_to(url, dump_path, args.docker_container)
        else:
            _sqlite_dump_to(url, dump_path)

        manifest = {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "engine": kind,
            "database_dump": {"name": DB_DUMP_NAME, "bytes": dump_path.stat().st_size, "sha256": _sha256(dump_path)},
            "uploads_dir": str(roots["uploads"]),
            "files": [],
            "notes": [
                "文件摘要证明归档内字节一致，不认证费用、施工事实或数据库与文件的事务一致性。",
                "数据库和各文件范围逐次捕获；要求同一业务时点时应先暂停业务写入。",
            ],
        }

        staged_roots = {}
        for name, root in roots.items():
            entries = []
            for path in sources[name]:
                rel = _relative_path(path.relative_to(root).as_posix())
                detail = _snapshot_file(path, work / ROOT_PREFIXES[name] / rel)
                entries.append({"path": rel, **detail})
            staged_roots[name] = {"archive_prefix": ROOT_PREFIXES[name], "files": entries}
        manifest["files"] = staged_roots["uploads"]["files"]
        if "effect_attachments" in roots:
            manifest.update({"schema_version": 2, "roots": staged_roots})
        else:
            manifest["notes"].append(LEGACY_NOTICE)

        staged_archive = work / "bundle.tar.gz"
        with tarfile.open(staged_archive, "w:gz") as tar:
            tar.add(dump_path, arcname=DB_DUMP_NAME)
            for root in staged_roots.values():
                for entry in root["files"]:
                    name = root["archive_prefix"] + "/" + entry["path"]
                    tar.add(work / name, arcname=name)
            manifest_path = work / MANIFEST_NAME
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            tar.add(manifest_path, arcname=MANIFEST_NAME)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with staged_archive.open("rb") as source, out_path.open("xb") as target:
            shutil.copyfileobj(source, target)

    print(f"已创建备份：{out_path}")
    print(f"  引擎        : {manifest['engine']}")
    print(f"  数据库快照  : {manifest['database_dump']['bytes']} 字节")
    print(f"  uploads 文件: {len(manifest['files'])} 个")
    if "effect_attachments" in roots:
        print(f"  私有费用原件: {len(staged_roots['effect_attachments']['files'])} 个（范围已纳入，业务一致性另核验）")
    else:
        print(f"  范围限制：{LEGACY_NOTICE}")
    return 0


def _read_manifest(archive: Path) -> dict:
    with tarfile.open(archive, "r:gz") as tar:
        member = tar.getmember(MANIFEST_NAME)
        handle = tar.extractfile(member)
        return json.loads(handle.read().decode("utf-8"))


def verify(args) -> int:
    """校验归档内部一致性：清单里的摘要与实际内容是否一致。"""
    archive = Path(args.archive)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            manifest, roots = _stage_verified_archive(archive, Path(tmp))
    except FAILURES as error:
        print(f"归档校验失败：{_failure_message(error)}")
        return 2
    print(f"归档：{archive}")
    print(f"engine={manifest['engine']}；校验通过项：{1 + sum(len(root['files']) for root in roots.values())}")
    print("OK：已声明的数据库快照与各文件范围字节数、摘要一致")
    if "effect_attachments" not in roots:
        print(f"范围限制：{LEGACY_NOTICE}")
    return 0


def restore(args) -> int:
    if not args.yes:
        print("恢复会覆盖目标数据库与已声明文件范围。确认后加 --yes 重跑。")
        return 3
    url = args.database_url or os.environ.get("DATABASE_URL")
    if not url:
        print("缺少 DATABASE_URL（或用 --database-url 指定）")
        return 3
    try:
        return _restore(args, url)
    except FAILURES as error:
        print(f"恢复失败，未报告成功；已产生的恢复前副本保留：{_failure_message(error)}")
        return 2


def _restore(args, url: str) -> int:
    kind, archive = _engine_kind(url), Path(args.archive)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        # 所有归档原件均验证完毕，才解析目标范围及执行任何目标写入。
        manifest, scopes = _stage_verified_archive(archive, work)
        if manifest["engine"] != kind:
            raise BundleError("归档与目标数据库引擎不同，拒绝跨引擎恢复")
        roots = _target_roots(args, list(scopes), required=False)
        _outside_roots(archive, roots)
        if kind == "sqlite":
            _outside_roots(_validated_sqlite_path(url), roots)
        # Includes missing parents, existing type conflicts and all parent links.
        for name, scope in scopes.items():
            for entry in scope["files"]:
                _file_destination(roots[name], entry["path"])
        existing = {name: list(_iter_uploads(root)) for name, root in roots.items()}
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
        for name, root in roots.items():
            if not root.exists():
                continue
            pre = root.with_name(root.name + ".pre-restore-" + stamp)
            pre.mkdir(parents=True, exist_ok=False)
            for path in existing[name]:
                _snapshot_file(path, pre / path.relative_to(root))
            print(f"已保留恢复前 {name} 文件副本：{pre}")
        # 原库也留独立快照；没有目标SQLite库时明确属于新目标恢复。
        if kind == "postgresql":
            pre_dump = archive.resolve().with_name("database.pre-restore-" + stamp + ".dump")
            _pg_dump_to(url, pre_dump, args.docker_container)
            print(f"已保留恢复前数据库快照：{pre_dump}")
        elif _sqlite_path(url).exists():
            target = _sqlite_path(url).resolve()
            pre_dump = target.with_name(target.name + ".pre-restore-" + stamp)
            _sqlite_dump_to(url, pre_dump)
            print(f"已保留恢复前数据库快照：{pre_dump}")
        dump = work / DB_DUMP_NAME
        if kind == "postgresql":
            _pg_restore_from(url, dump, args.docker_container, expected_sha256=manifest["database_dump"]["sha256"])
        else:
            _sqlite_restore_from(url, dump)
        restored = {}
        for name, root in roots.items():
            root.mkdir(parents=True, exist_ok=True)
            restored[name] = 0
            for entry in scopes[name]["files"]:
                destination = _file_destination(root, entry["path"])
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(work / scopes[name]["archive_prefix"] / entry["path"], destination)
                if destination.stat().st_size != entry["bytes"] or _sha256(destination) != entry["sha256"]:
                    raise BundleError("恢复后文件字节或摘要不一致")
                restored[name] += 1
    print(f"已恢复数据库（{kind}）与已声明原件：{restored}")
    print("原件字节已核验；数据库引用、业务一致性和实际费用须另行核对。")
    if "effect_attachments" not in roots:
        print(f"范围限制：{LEGACY_NOTICE}；未执行私有费用原件恢复。")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="统一备份/恢复包（数据库 + uploads + 显式私有费用原件）")
    sub = parser.add_subparsers(dest="command", required=True)

    def _common(p):
        p.add_argument("--database-url", default=None, help="默认取 DATABASE_URL")
        p.add_argument("--uploads-dir", default=str(BACKEND_DIR / "uploads"))
        p.add_argument("--effect-attachments-dir", default=None,
                       help="显式独立私有费用根；创建v2或恢复v2时指定，不从.env读取")
        p.add_argument("--docker-container", default=None, help="用容器内的 pg_dump/pg_restore（宿主机无需装客户端）")

    p_create = sub.add_parser("create", help="创建备份归档")
    _common(p_create)
    p_create.add_argument("--out", required=True)
    p_create.set_defaults(func=create)

    p_verify = sub.add_parser("verify", help="校验归档摘要")
    p_verify.add_argument("--archive", required=True)
    p_verify.set_defaults(func=verify)

    p_restore = sub.add_parser("restore", help="恢复（破坏性，需 --yes）")
    _common(p_restore)
    p_restore.add_argument("--archive", required=True)
    p_restore.add_argument("--yes", action="store_true")
    p_restore.set_defaults(func=restore)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
