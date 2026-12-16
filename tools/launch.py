"""本机分离环境入口。仅使用预先验证过的目录，不隐式创建项目。"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import socket
import sqlite3
import sys
import tempfile
import zipfile
from contextlib import closing, contextmanager, nullcontext
from datetime import datetime
from pathlib import Path

from app import storage

PORTS = {"real": 8600, "demo": 8663, "dev": 8630}
LABELS = {"real": "真实项目", "demo": "决赛演示", "dev": "开发测试"}


@contextmanager
def demo_lock():
    """Lock survives for the server lifetime and is released by the OS on exit."""
    parent = storage.folder("demo").parent
    if not storage.managed() or not parent.is_dir() or parent.resolve() != parent:
        raise ValueError("竞赛目录不存在或指向其他位置")
    with (parent / ".demo.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("演示正在运行或恢复中，请先关闭演示窗口") from exc
        yield


def check_standard_files(dst):
    """只在解包暂存区校验。压缩包摘要正确也可能打包时就已丢件。"""
    def attachment(folder, name):
        base = dst / folder
        if not isinstance(name, str) or not name or Path(name).anchor or ".." in Path(name).parts:
            raise ValueError("标准包附件路径无效")
        file = (base / name).resolve()
        if base not in file.parents or not file.is_file() or not file.stat().st_size:
            raise ValueError("标准包缺少关联附件，未切换")
        return file

    uri = (dst / "zhimou.db").as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as c:
        if c.execute("PRAGMA integrity_check").fetchone() != ("ok",) or c.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("标准包完整性或外键校验失败")
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "media" in tables:
            for name, ai, thumb, expected in c.execute("SELECT file,ai_file,thumb,sha256 FROM media"):
                original = attachment("media", name)
                attachment("media", ai)
                attachment("media", thumb)
                if hashlib.sha256(original.read_bytes()).hexdigest() != expected:
                    raise ValueError("标准包照片与原单摘要不符，未切换")
        if "dm_files" in tables:
            for name, thumb in c.execute("SELECT file,thumb FROM dm_files"):
                attachment("media", name)
                attachment("media", thumb)
        # 演示标准包不允许带项目网盘与录音目录，存在对应引用时不能静默丢件。
        if (("drive_files" in tables and c.execute("SELECT 1 FROM drive_files WHERE deleted_at IS NULL").fetchone())
                or ("voice_pending" in tables and c.execute("SELECT 1 FROM voice_pending WHERE audio_file<>''").fetchone())):
            raise ValueError("标准包引用未纳入的资料或录音，请重制纯仿真包")


def unpack_standard(dst, role):
    if role not in ("dev", "demo") or dst.resolve() != dst or any(dst.iterdir()):
        raise ValueError("只能解包到空的仿真目录")
    archive = storage.folder("demo").parent / "标准演示数据.zip"
    with archive.open("rb") as stream:
        if hashlib.sha256(stream.read()).hexdigest() != archive.with_suffix(".sha256").read_text().strip():
            raise ValueError("标准演示数据校验失败，未替换现有数据")
        stream.seek(0)
        with zipfile.ZipFile(stream) as z:
            for item in z.infolist():
                rel = Path(item.filename)
                if (rel.drive or rel.root or ".." in rel.parts or
                        (rel.parts[0] not in ("media", "p6") and item.filename not in
                         ("zhimou.db", "manifest.json", "daily_quantity_source.json", "month_source.json"))):
                    raise ValueError("标准包中出现非仿真文件")
                z.extract(item, dst)
    storage.verify_db(dst, role, immutable=True)
    check_standard_files(dst)
    (dst / ".zb-role").write_text(role, encoding="utf-8")


def restore():
    with demo_lock():
        current = storage.require("demo")
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", PORTS["demo"]))
            except OSError as exc:
                raise ValueError("请先停止 8663 演示服务") from exc
        storage.verify_db(current, "demo", immutable=not (current / "zhimou.db-wal").exists())
        backup = storage.BACKUPS / "竞赛仿真备份" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        if backup.resolve() != backup:
            raise ValueError("备份目录不能是链接")
        stage = Path(tempfile.mkdtemp(prefix=".restore-", dir=current.parent))
        try:
            unpack_standard(stage, "demo")
            backup.parent.mkdir(parents=True, exist_ok=True)
            current.rename(backup)
            try:
                stage.rename(current)
            except BaseException:
                backup.rename(current)
                raise
        finally:
            if stage.exists():
                shutil.rmtree(stage)
        print(f"已恢复标准演示数据。恢复前副本保存在 {backup}")


def prepare(role):
    target = storage.require(role)
    wal = target / "zhimou.db-wal"
    storage.verify_db(target, role, immutable=not wal.exists() or not wal.stat().st_size)
    if role == "real":
        env = target / ".env"
        if not env.is_file() or env.resolve() != env:
            raise ValueError("真实项目缺少独立配置")
        os.environ.update(ZB_PROFILE="real", ZB_DATA_DIR=str(target), ZB_ENV_FILE=str(env),
                          ZB_DEV_LOGIN="local", ZB_DEMO_DAY="", ZB_DEV_PROJECT="")
    else:
        storage.offline(role)
    os.environ.update(ZB_PORT=str(PORTS[role]), ZB_HOST="127.0.0.1")
    return target


def serve(role, check):
    target = prepare(role)
    if check:
        print(f"{LABELS[role]} 预检通过 | {target} | {PORTS[role]}")
        return
    import uvicorn
    clock = nullcontext()
    if role == "demo":
        import time_machine
        clock = time_machine.travel("2026-10-11T09:00:00+01:00", tick=False)
    print(f"{LABELS[role]}  http://127.0.0.1:{PORTS[role]}  （Ctrl+C 停止）", flush=True)
    with clock:
        uvicorn.run("app.main:app", host="127.0.0.1", port=PORTS[role], access_log=False,
                    proxy_headers=role != "real")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=[*PORTS, "restore"])
    parser.add_argument("--check", action="store_true", help="只检查路径和库类型，不启动")
    args = parser.parse_args()
    try:
        if args.role == "restore":
            if args.check:
                parser.error("恢复不支持 --check")
            restore()
        elif args.role == "demo":
            with demo_lock():
                serve("demo", args.check)
        else:
            serve(args.role, args.check)
    except (OSError, ValueError, sqlite3.Error, zipfile.BadZipFile, ImportError) as exc:
        print(f"操作已停止：{exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
