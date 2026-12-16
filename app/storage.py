"""Workspace layout shared by launchers and offline tools. Never import app.config here."""
from pathlib import Path
import os
import sqlite3
from contextlib import closing

SCHEMA_VERSION = 17


def check_version(version):
    if version < 0 or version > SCHEMA_VERSION:
        raise ValueError(f"数据库版本 {version} 与当前程序不兼容（最高 {SCHEMA_VERSION}），请使用配套版本，禁止降级覆盖")


ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT.parent / "智眸工笔_数据"
BACKUPS = ROOT.parent / "智眸工笔_备份"
FOLDERS = {"real": "01_真实项目", "demo": "02_竞赛仿真/当前演示数据",
           "showcase": "03_展示数据", "assets": "04_仿真素材", "dev": "05_开发测试"}
LEGACY = {"real": "data", "demo": "data_codex", "showcase": "data_showcase",
          "assets": "sim_assets", "dev": "data_dev"}


def managed():
    return (ROOT / ".zb-separated").is_file()


def folder(role):
    return HOME / FOLDERS[role] if managed() else ROOT / LEGACY[role]


def require(role):
    path = folder(role)
    if not managed():
        raise ValueError("此仓库未配置分离数据目录")
    marker = path / ".zb-role"
    if (path.resolve() != path or not marker.is_file()
            or marker.read_text(encoding="utf-8").strip() != role):
        raise ValueError(f"目录标识不匹配，已停止：{path}")
    if role != "assets":
        db = path / "zhimou.db"
        if not db.is_file() or db.resolve() != db or db.stat().st_nlink != 1 or not db.stat().st_size:
            raise ValueError(f"数据库缺失或为链接，禁止自动初始化：{path}")
    return path


def verify_db(path, role, *, immutable=False):
    db = path / "zhimou.db"
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro" + ("&immutable=1" if immutable else ""), uri=True)) as c:
        check_version(c.execute("PRAGMA user_version").fetchone()[0])
        total, sim, road = c.execute(
            "SELECT count(*), sum(CASE WHEN json_extract(config_json,'$.simulation')=1 THEN 1 ELSE 0 END),"
            "sum(code='SIM-ROAD') FROM projects").fetchone()
        if not total or (role == "real" and sim == total) or (role != "real" and (sim != total or road != 1)):
            raise ValueError("项目类型与启动环境不匹配，已停止")


def guard_target(path, *allowed):
    """Keep temporary test directories usable without allowing tools into protected trees."""
    path = Path(path).resolve()
    if managed():
        if (any(path.is_relative_to((ROOT / name).resolve()) for name in LEGACY.values())
                or path.is_relative_to(BACKUPS.resolve())):
            raise ValueError("禁止写入旧数据目录或备份")
        if path.is_relative_to(HOME.resolve()):
            for role in allowed:
                if path == folder(role).resolve():
                    return require(role)
            raise ValueError("此工具不允许使用指定数据目录")
    return path


def offline(role):
    # Do not inherit mail, webhook, API credentials or a previous environment.
    for key in list(os.environ):
        if key.startswith(("ZB_", "ZHIMOU_")):
            os.environ.pop(key)
    os.environ.update(ZB_DATA_DIR=str(require(role)), ZB_ENV_FILE=os.devnull,
                      ZB_SCHEDULER="0", ZB_DEV_LOGIN="1", ZB_DEV_PROJECT="SIM-ROAD",
                      ZB_AI_PROVIDER="mock" if role == "dev" else "disabled", ZB_HOST="127.0.0.1")
    if role == "demo":
        os.environ["ZB_DEMO_DAY"] = "2026-10-11"
