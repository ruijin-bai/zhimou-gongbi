"""PG 实际 Schema ↔ ORM metadata 完整 diff（阶段 2A 准备，阶段 2B 在线硬门工具）

覆盖：tables / columns(types,nullable,defaults) / PK / FK / unique / indexes。
类型规范化：ORM 侧用 postgresql 方言编译，PG 侧用 information_schema 归一。
判定：0 个实质漂移才允许进入数据搬运（白总裁决 2026-09-19）。

用法：
    python tools/pg_schema_diff.py --pg-dsn postgresql://user:pass@host:5432/zhimou
退出码：0 无实质漂移 2 有漂移 3 连接/前置失败
"""
import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))


def _orm_schema() -> dict:
    import app.models  # noqa: F401
    from app.database import Base
    from sqlalchemy.dialects import postgresql

    dialect = postgresql.dialect()
    schema = {}
    for tname, t in Base.metadata.tables.items():
        cols = {}
        for c in t.columns:
            default = None
            sd = c.server_default
            if sd is not None:
                default = str(sd.arg) if hasattr(sd, "arg") else str(sd)
            cols[c.name] = {
                "type": str(c.type.compile(dialect)).strip().lower().replace(" ", ""),
                "nullable": bool(c.nullable),
                "default": default,
                "pk": bool(c.primary_key),
            }
        fks = set()
        for c in t.columns:
            for fk in c.foreign_keys:
                fks.add((c.name, fk.column.table.name, fk.column.name, fk.ondelete or "NO ACTION"))
        pks = {c.name for c in t.columns if c.primary_key}
        uniques = set()
        for con in t.constraints:
            if con.__class__.__name__ == "UniqueConstraint":
                uniques.add(tuple(col.name for col in con.columns))
        for ix in t.indexes:
            if ix.unique:
                uniques.add(tuple(col.name for col in ix.columns))
        indexes = {}
        for ix in t.indexes:
            if not ix.unique:
                indexes[ix.name] = tuple(col.name for col in ix.columns)
        schema[tname] = {"cols": cols, "fks": fks, "pks": pks, "uniques": uniques, "indexes": indexes}
    return schema


async def _pg_schema(conn) -> dict:
    tables = {
        r["table_name"]
        for r in await conn.fetch(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema='public' AND table_type='BASE TABLE'"
        )
    }
    schema = {}
    for t in tables:
        cols = {}
        for r in await conn.fetch(
            "SELECT column_name, data_type, udt_name, character_maximum_length AS clen, "
            "numeric_precision AS prec, numeric_scale AS scale, is_nullable, column_default "
            "FROM information_schema.columns WHERE table_schema='public' AND table_name=$1", t):
            dtype = r["data_type"]
            if dtype == "character varying":
                ctype = f"varchar({r['clen']})"
            elif dtype == "numeric":
                ctype = f"numeric({r['prec']},{r['scale']})" if r["prec"] else "numeric"
            elif dtype == "USER-DEFINED":
                # 原生 ENUM（SAEnum）：用类型名对比（ORM 编译侧即 enum 名）
                ctype = r["udt_name"]
            else:
                ctype = dtype  # uuid/json/timestamp without time zone/boolean/date/integer/bigint/text
            ctype = ctype.replace(" ", "")  # 与 ORM 编译侧归一对称（timestampwithouttimezone）
            # 同义归一：PG FLOAT(无精度) 落为 double precision，ORM Float 编译为 float
            if ctype == "doubleprecision":
                ctype = "float"
            default = r["column_default"]
            if default is not None:
                # 去掉 PG 类型转换尾巴与引号，与 ORM server_default 可比
                d = str(default)
                if "::" in d:
                    d = d.split("::")[0]
                default = d.strip("'")
            cols[r["column_name"]] = {
                "type": ctype,
                "nullable": r["is_nullable"] == "YES",
                "default": default,
            }
        pks = set()
        for r in await conn.fetch(
            "SELECT a.attname AS col FROM pg_constraint c "
            "JOIN pg_class rel ON rel.oid = c.conrelid JOIN unnest(c.conkey) k ON true "
            "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k "
            "WHERE c.contype='p' AND rel.relname=$1", t):
            pks.add(r["col"])
        fks = set()
        for r in await conn.fetch(
            "SELECT c.conname, "
            " (SELECT string_agg(a.attname, ',' ORDER BY k.ordinality) FROM unnest(c.conkey) WITH ORDINALITY k(attnum, ordinality) "
            "  JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=k.attnum) AS cols, "
            " rel2.relname AS ref_table, "
            " (SELECT string_agg(a2.attname, ',' ORDER BY k.ordinality) FROM unnest(c.confkey) WITH ORDINALITY k(attnum, ordinality) "
            "  JOIN pg_attribute a2 ON a2.attrelid=c.confrelid AND a2.attnum=k.attnum) AS ref_cols, "
            " CASE c.confdeltype WHEN 'c' THEN 'CASCADE' WHEN 'n' THEN 'SET NULL' "
            "  WHEN 'r' THEN 'RESTRICT' ELSE 'NO ACTION' END AS ondelete "
            "FROM pg_constraint c JOIN pg_class rel ON rel.oid=c.conrelid "
            "JOIN pg_class rel2 ON rel2.oid=c.confrelid "
            "WHERE c.contype='f' AND rel.relname=$1", t):
            fks.add((r["cols"], r["ref_table"], r["ref_cols"], r["ondelete"]))
        uniques = set()
        for r in await conn.fetch(
            "SELECT i.relname AS idx, "
            " (SELECT string_agg(a.attname, ',' ORDER BY k.ordinality) FROM unnest(c.conkey) WITH ORDINALITY k(attnum, ordinality) "
            "  JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=k.attnum) AS cols "
            "FROM pg_constraint c JOIN pg_class i ON i.oid=c.conindid "
            "JOIN pg_class rel ON rel.oid=c.conrelid "
            "WHERE c.contype='u' AND rel.relname=$1", t):
            uniques.add(tuple(r["cols"].split(",")))
        # 唯一索引（非约束）
        for r in await conn.fetch(
            "SELECT i.relname AS idx, pg_get_indexdef(i.oid) AS def, indpred IS NULL AS nopred "
            "FROM pg_index x JOIN pg_class i ON i.oid=x.indexrelid "
            "JOIN pg_class rel ON rel.oid=x.indrelid "
            "WHERE x.indisunique AND NOT x.indisprimary AND rel.relname=$1", t):
            # 从定义里取列名过于脆弱——改用 pg_index 的 key 列
            colrows = await conn.fetch(
                "SELECT a.attname FROM pg_index x JOIN unnest(x.indkey) WITH ORDINALITY k(attnum, ordinality) ON true "
                "JOIN pg_attribute a ON a.attrelid=x.indrelid AND a.attnum=k.attnum "
                "WHERE x.indexrelid = (SELECT oid FROM pg_class WHERE relname=$1) "
                "ORDER BY k.ordinality", r["idx"])
            uniques.add(tuple(r2["attname"] for r2 in colrows))
        indexes = {}
        for r in await conn.fetch(
            "SELECT c.relname AS idx, x.indisunique FROM pg_index x "
            "JOIN pg_class c ON c.oid=x.indexrelid JOIN pg_class rel ON rel.oid=x.indrelid "
            "WHERE rel.relname=$1 AND NOT x.indisunique AND NOT x.indisprimary", t):
            colrows = await conn.fetch(
                "SELECT a.attname FROM pg_index x JOIN unnest(x.indkey) WITH ORDINALITY k(attnum, ordinality) ON true "
                "JOIN pg_attribute a ON a.attrelid=x.indrelid AND a.attnum=k.attnum "
                "WHERE x.indexrelid = (SELECT oid FROM pg_class WHERE relname=$1) "
                "ORDER BY k.ordinality", r["idx"])
            indexes[r["idx"]] = tuple(r2["attname"] for r2 in colrows)
        schema[t] = {"cols": cols, "fks": fks, "pks": pks, "uniques": uniques, "indexes": indexes}
    return schema


async def run(dsn: str) -> int:
    import asyncpg
    try:
        conn = await asyncpg.connect(dsn.replace("postgresql+asyncpg://", "postgresql://"), timeout=10)
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 无法连接目标 PG：{exc}")
        return 3
    try:
        pg = await _pg_schema(conn)
    finally:
        await conn.close()
    orm = _orm_schema()

    drift = []
    notes = []
    for tname, tdef in sorted(orm.items()):
        if tname not in pg:
            drift.append(f"表缺失: {tname}")
            continue
        p = pg[tname]
        for cn, cdef in sorted(tdef["cols"].items()):
            if cn not in p["cols"]:
                drift.append(f"{tname}.{cn}: 列缺失")
                continue
            pc = p["cols"][cn]
            if pc["type"] != cdef["type"]:
                drift.append(f"{tname}.{cn}: 类型 {pc['type']} vs ORM {cdef['type']}")
            if pc["nullable"] != cdef["nullable"]:
                drift.append(f"{tname}.{cn}: nullable {pc['nullable']} vs {cdef['nullable']}")
            if (pc["default"] or None) != (cdef["default"] or None):
                notes.append(f"{tname}.{cn}: default {pc['default']!r} vs ORM {cdef['default']!r}")
            if (cn in tdef["pks"]) != (cn in p["pks"]):
                drift.append(f"{tname}.{cn}: PK 标记不一致")
        for fk in sorted(tdef["fks"] - p["fks"]):
            drift.append(f"{tname}: FK {fk} 缺失")
        for fk in sorted(p["fks"] - tdef["fks"]):
            drift.append(f"{tname}: 多余 FK {fk}")
        for uq in sorted(tdef["uniques"] - p["uniques"]):
            drift.append(f"{tname}: 唯一约束 {uq} 缺失")
        for uq in sorted(p["uniques"] - tdef["uniques"]):
            drift.append(f"{tname}: 多余唯一 {uq}")
        for ix, cols in sorted(tdef["indexes"].items()):
            if ix not in p["indexes"]:
                drift.append(f"{tname}: 索引 {ix} 缺失")
            elif p["indexes"][ix] != cols:
                drift.append(f"{tname}: 索引 {ix} 列不同 {p['indexes'][ix]} vs {cols}")
    for t in sorted(set(pg) - set(orm) - {"alembic_version"}):
        drift.append(f"多余表: {t}")

    if notes:
        print(f"[说明性差异 {len(notes)} 项]")
        for n in notes:
            print(f"  - {n}")
    if drift:
        print(f"\n❌ 实质漂移 {len(drift)} 项：")
        for d in drift:
            print(f"  - {d}")
        return 2
    print("\n✅ PG 实际 schema 与 ORM metadata 无实质漂移（0 drift）")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pg-dsn", required=True)
    args = ap.parse_args()
    return asyncio.run(run(args.pg_dsn))


if __name__ == "__main__":
    sys.exit(main())
