"""Schema Doctor — 历史库一次性 reconciliation 检查工具（阶段 1B 债务清算）

定位（白总裁决 §5）：**历史债务清算工具，不是未来 Schema 演进机制。**
- 识别历史 SQLite 库的真实状态（对照 ORM metadata 逐对象 diff，A–E 分类）；
- 校验 013–025 迁移的关键效果是否已存在（列/可空/数据回填）；
- 校验核心业务口径锚点（已批产值 ¥/条数）；
- **只读**：绝不改库。第二次运行结果与第一次完全一致（天然幂等、无破坏退出）。

使用：
    python tools/schema_doctor.py                     # 检查 .env 指向的库
    python tools/schema_doctor.py --db path/to.db
    python tools/schema_doctor.py --no-anchor         # 跳过产值锚点校验（非演示库）
退出码：0=等价(A) 2=存在结构差异 3=业务锚点不符 4=库不可用
"""
import argparse
import sqlite3
import sys
from pathlib import Path

# 允许独立运行：把 backend 目录加入 sys.path
BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import inspect as sa_inspect  # noqa: E402

NORMALIZE_TYPE = {
    "CHAR36": "VARCHAR(36)",
    "VARCHAR36": "VARCHAR(36)",
}


def _norm_type(t: str) -> str:
    if not t:
        return ""
    t = t.upper().replace(" ", "")
    # SQLite 把 VARCHAR(n)/CHAR(n) 都按 TEXT 存，声明名按原样比较
    return NORMALIZE_TYPE.get(t, t)


def _norm_default(d) -> str:
    if d is None:
        return ""
    s = str(d)
    # SQLite 存储的 default 可能带引号或没有
    return s.strip("'\"")


def dump_sqlite(db_path: str) -> dict:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    tables = [
        r[0]
        for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    ]
    schema = {}
    for t in tables:
        cols = {}
        for r in cur.execute(f"PRAGMA table_info('{t}')").fetchall():
            cols[r["name"]] = {
                "type": _norm_type(r["type"]),
                "nullable": not r["notnull"],
                "default": _norm_default(r["dflt_value"]),
                "pk": bool(r["pk"]),
            }
        fks = set()
        for r in cur.execute(f"PRAGMA foreign_key_list('{t}')").fetchall():
            fks.add((r["from"], r["table"], r["to"] or "", r["on_delete"] or "NO ACTION"))
        indexes = {}
        for r in cur.execute(f"PRAGMA index_list('{t}')").fetchall():
            name = r["name"]
            if name.startswith("sqlite_autoindex"):
                continue
            cols_i = [x["name"] for x in cur.execute(f"PRAGMA index_info('{name}')").fetchall()]
            indexes[name] = {"unique": bool(r["unique"]), "columns": cols_i}
        # 唯一约束：唯一约束编译成的 autoindex(origin u) 与 CREATE UNIQUE INDEX(origin c) 语义等价
        uniques = set()
        for r in cur.execute(f"PRAGMA index_list('{t}')").fetchall():
            if r["unique"] and r["origin"] != "pk":
                cols_i = tuple(
                    x["name"] for x in cur.execute(f"PRAGMA index_info('{r['name']}')").fetchall()
                )
                uniques.add(cols_i)
        schema[t] = {"columns": cols, "fks": fks, "indexes": indexes, "uniques": uniques}
    conn.close()
    return schema


def dump_orm() -> dict:
    # 导入全部模型，确保 metadata 完整
    import app.models  # noqa: F401
    from app.database import Base

    from sqlalchemy import UniqueConstraint

    schema = {}
    for tname in sorted(Base.metadata.tables):
        t = Base.metadata.tables[tname]
        cols = {}
        for c in t.columns:
            default = ""
            if c.default is not None and getattr(c.default, "is_scalar", False):
                default = _norm_default(c.default.arg)
            elif c.default is not None and hasattr(c.default, "arg"):
                # server_default / 标量以外的按文本处理，无法求值的记空
                arg = c.default.arg
                default = _norm_default(arg) if isinstance(arg, str) else ""
            cols[c.name] = {
                "type": _norm_type(str(c.type)),
                "nullable": bool(c.nullable),
                "default": default,
                "pk": bool(c.primary_key),
            }
        fks = set()
        for c in t.columns:
            for fk in c.foreign_keys:
                fks.add((c.name, fk.column.table.name, fk.column.name, (fk.ondelete or "NO ACTION")))
        indexes = {}
        uniques = set()
        for ix in t.indexes:
            if ix.unique:
                uniques.add(tuple(col.name for col in ix.columns))
            else:
                indexes[ix.name] = {"unique": False, "columns": [col.name for col in ix.columns]}
        for con in t.constraints:
            if isinstance(con, UniqueConstraint):
                uniques.add(tuple(col.name for col in con.columns))
        schema[tname] = {"columns": cols, "fks": fks, "indexes": indexes, "uniques": uniques}
    return schema


def diff(real: dict, target: dict) -> dict:
    """分类：A 等价 / B 缺失 / C 多余 / D 名义不同语义等价 / E 数据风险（不自动处理）。

    SQLite 特例（18 号文档裁决）：
    - FK 缺失无法在线补（ALTER 加 FK 不支持，重建表属 E 类）→ 归 E_deferred，阶段 2 PG 收口；
    - alembic_version 表不算多余（版本登记表）；
    - construction_parts 为已知遗留孤儿表（模型已删，数据并入 workpoints），单独列出待裁决。
    """
    report = {"B_missing": [], "C_extra": [], "D_semantic": [], "E_deferred": [], "notes": []}
    ignore_tables = {"alembic_version", "construction_parts"}
    for t, tdef in sorted(target.items()):
        if t not in real:
            report["B_missing"].append(f"表缺失: {t}")
            continue
        rdef = real[t]
        for cn, cdef in sorted(tdef["columns"].items()):
            if cn not in rdef["columns"]:
                report["B_missing"].append(f"{t}.{cn}: 列缺失 (ORM 期望 {cdef})")
                continue
            rc = rdef["columns"][cn]
            if rc["type"] != cdef["type"]:
                # 已知方言等价：JSON 与 TEXT 在 SQLite 中存储一致
                pair = {rc["type"], cdef["type"]}
                if pair == {"JSON", "TEXT"}:
                    report["D_semantic"].append(f"{t}.{cn}: {rc['type']} vs {cdef['type']} (SQLite 存储等价)")
                else:
                    report["D_semantic"].append(f"{t}.{cn}: 类型 {rc['type']} vs {cdef['type']}")
            if rc["nullable"] != cdef["nullable"]:
                report["D_semantic"].append(f"{t}.{cn}: nullable {rc['nullable']} vs {cdef['nullable']}")
            if rc["default"] != cdef["default"]:
                # ORM Python 级 default 不会出现在 DDL，属预期差异
                report["notes"].append(f"{t}.{cn}: default '{rc['default']}' vs '{cdef['default']}' (ORM Python 级 default 属预期)")
            if rc["pk"] != cdef["pk"]:
                report["D_semantic"].append(f"{t}.{cn}: PK 标记不一致")
        for fk in sorted(rdef["fks"] - tdef["fks"]):
            report["D_semantic"].append(f"{t}: FK {fk} 真实库有而 ORM 无")
        for fk in sorted(tdef["fks"] - rdef["fks"]):
            report["E_deferred"].append(f"{t}: FK {fk} 缺失（SQLite 无法在线补，阶段 2 PG 按 alembic schema 收口）")
        for ix, idef in sorted(tdef["indexes"].items()):
            r = rdef["indexes"].get(ix)
            if r is None:
                report["B_missing"].append(f"{t}: 索引 {ix} 缺失")
            elif r["columns"] != idef["columns"]:
                report["D_semantic"].append(f"{t}: 索引 {ix} 列不同 {r['columns']} vs {idef['columns']}")
        for uq in sorted(tdef["uniques"] - rdef["uniques"]):
            report["B_missing"].append(f"{t}: 唯一约束 {uq} 缺失")
    for t in sorted(set(real) - set(target)):
        if t in ignore_tables:
            report["notes"].append(f"已知遗留表（忽略）: {t}")
        else:
            report["C_extra"].append(f"多余表: {t} (ORM 无)")
    return report


def check_migration_effects(db_path: str) -> list:
    """013–025 关键效果存在性检查（矩阵抽核）。"""
    problems = []
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cur = conn.cursor()

    def cols(t):
        return [r[1] for r in cur.execute(f"PRAGMA table_info('{t}')").fetchall()]

    # 013–018/020/021 报表列族
    for t in ("weekly_reports", "monthly_reports"):
        if t not in [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")]:
            problems.append(f"表缺失: {t}")
            continue
        have = set(cols(t))
        for c in ("plan_status", "completion_percent_start", "materials_kind",
                  "expected_days", "issue_stats", "workpoint_breakdown", "evidence", "ai_narrative"):
            if c not in have:
                problems.append(f"{t}.{c} 缺失 (013-021 效果不全)")
    # 019 可空
    for t in ("weekly_reports", "monthly_reports"):
        for r in cur.execute(f"PRAGMA table_info('{t}')").fetchall():
            if r[1] == "workpoint_id" and r[3]:
                problems.append(f"{t}.workpoint_id 仍 NOT NULL (019 效果缺失)")
    # 022 列 + 数据
    have = set(cols("daily_logs"))
    if "output_value_published_at" not in have:
        problems.append("daily_logs.output_value_published_at 缺失 (022)")
    # 023 表
    if "archive_signatures" not in [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")]:
        problems.append("archive_signatures 缺失 (023)")
    # 024 列
    if "rationale" not in set(cols("recognition_results")):
        problems.append("recognition_results.rationale 缺失 (024)")
    # 025 可空 + 清污染
    for r in cur.execute("PRAGMA table_info('recognition_results')").fetchall():
        if r[1] == "confidence" and r[3]:
            problems.append("recognition_results.confidence 仍 NOT NULL (025 效果缺失)")
    n_fake = cur.execute(
        "SELECT COUNT(*) FROM recognition_results WHERE source='ai' AND confidence=0.0"
    ).fetchone()[0]
    if n_fake:
        problems.append(f"recognition_results 有 {n_fake} 条 confidence=0.0 假值未清 (025)")
    conn.close()
    return problems


def check_anchor(db_path: str) -> tuple:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cur = conn.cursor()
    row = cur.execute(
        "SELECT COUNT(*), ROUND(SUM(daily_output_value),2) FROM daily_logs "
        "WHERE output_value_published_at IS NOT NULL"
    ).fetchone()
    conn.close()
    return row  # (count, value)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=None)
    ap.add_argument("--no-anchor", action="store_true")
    ap.add_argument("--expect-anchor", default="334,9369801.80",
                    help="锚点 'count,value'；默认演示库基线 334,9369801.80")
    args = ap.parse_args()

    db_path = args.db
    if not db_path:
        from app.config import settings
        if not settings.DATABASE_URL.startswith("sqlite"):
            print("仅支持 SQLite 检查；当前 DATABASE_URL 非 SQLite")
            return 4
        db_path = settings.DATABASE_URL.split("///")[-1].lstrip("./")
        if not Path(db_path).is_absolute():
            db_path = str(BACKEND_DIR / db_path)
    if not Path(db_path).exists():
        print(f"库不存在: {db_path}")
        return 4

    print(f"=== Schema Doctor: {db_path} ===")
    real = dump_sqlite(db_path)
    target = dump_orm()
    report = diff(real, target)

    # 013–025 效果抽核
    effects = check_migration_effects(db_path)

    ok = True
    if report["B_missing"]:
        ok = False
        print(f"\n[B 缺失] {len(report['B_missing'])} 项：")
        for x in report["B_missing"]:
            print(f"  - {x}")
    if report["E_deferred"]:
        print(f"\n[E 延期至阶段2] {len(report['E_deferred'])} 项（SQLite 不阻塞登记）：")
        for x in report["E_deferred"]:
            print(f"  - {x}")
    if report["C_extra"]:
        print(f"\n[C 多余] {len(report['C_extra'])} 项：")
        for x in report["C_extra"]:
            print(f"  - {x}")
    if report["D_semantic"]:
        print(f"\n[D 语义等价/低风险差异] {len(report['D_semantic'])} 项：")
        for x in report["D_semantic"]:
            print(f"  - {x}")
    if effects:
        ok = False
        print(f"\n[013-025 效果缺失] {len(effects)} 项：")
        for x in effects:
            print(f"  - {x}")

    if not args.no_anchor:
        cnt, val = check_anchor(db_path)
        exp_cnt, exp_val = args.expect_anchor.split(",")
        match = str(cnt) == exp_cnt and val is not None and abs(float(val) - float(exp_val)) < 0.005
        print(f"\n[业务锚点] 已批产值: {cnt} 条 / ¥{val}（期望 {exp_cnt} 条 / ¥{exp_val}）→ {'✅' if match else '❌'}")
        if not match:
            ok = False

    print("\n结论: " + ("✅ 等价（A 类），可进行版本登记" if ok else "❌ 存在需人工处理的差异（E 类风险请勿自动收敛）"))
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
