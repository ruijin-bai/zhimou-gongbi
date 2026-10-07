"""SQLite → PostgreSQL 数据搬运（阶段 2A 正式迁移工具，白总裁决 2026-09-19）

定位：正式迁移脚本（非一次性临时代码）。阶段 2B 在线硬门通过后由
tools/stage2b_acceptance.py 调用，也可单独运行。

行为约定（裁决）：
- construction_parts 明确 skip（legacy 孤儿表，数据已并入 workpoints）；
- alembic_version 不搬运（目标库由 alembic 自管，须已 upgrade head）；
- UUID 转换：32-hex → uuid.UUID(hex=...)；带连字符 → uuid.UUID(str)；
  **非法 UUID 阻断迁移并输出 表/列/主键/值，绝不生成新 UUID 替代**；
- Decimal 精度：SQLite 数值经 Decimal(str(v)) 保持精度；
- datetime：统一转 UTC 后去时区（PG 列为 TIMESTAMP WITHOUT TIME ZONE，与 ORM 一致）；
- JSON：text → json.loads 成对象写入（asyncpg json codec）；解析失败=阻断；
- 原子性：全部写入 + 校验在**单个 PG 事务**内完成，任何失败整体回滚，
  不留下"看起来部分成功"的目标库；
- 校验：逐表行数、FK 引用完整性（按 ORM metadata 逐条验证）、日报状态分布、
  影像数、用户/项目/分项关系、P6 数据、产值锚点 ¥9,369,801.80/334、业务聚合。

用法：
    python tools/migrate_sqlite_to_pg.py --pg-dsn postgresql://user:pass@host:5432/zhimou [--dry-run]
退出码：0 成功 2 校验失败（已回滚） 3 前置条件不满足
"""
import argparse
import asyncio
import json
import heapq
import os
import sqlite3
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

# 搬运顺序：FK 被依赖方在前（人工确认的拓扑序；脚本会断言覆盖完整）
TABLE_ORDER = [
    "projects",
    "users",
    "system_config",
    "user_project_links",
    "project_dictionaries",
    "workpoints",
    "daily_log_templates",
    "site_images",
    "image_likes",
    "image_comments",
    "recognition_results",
    "recognition_jobs",
    "work_tasks",
    "task_config_changes",
    "collection_report_rules",
    "ai_automation_policies",
    "automation_jobs",
    "project_configurations",
    "mobile_memberships",
    "mobile_preferences",
    "daily_logs",
    "daily_log_images",
    "daily_log_field_values",
    "daily_log_versions",
    "issues",
    "scene_records",
    "scene_record_images",
    "scene_record_links",
    "weekly_reports",
    "weekly_plan_tasks",
    "monthly_reports",
    "archive_signatures",
    "p6_imports",
    "p6_tasks",
    "p6_source_relations",
    "p6_source_calendars",
    "task_plan_mappings",
    "actual_entries",
    "project_source_mappings",
    "warnings",
    "warning_events",
    "outbox_deliveries",
    "ai_observations",
    "observation_field_confirmations",
    "report_sources",
    "evidence_reviews",
    "effect_studies",
    "effect_measurements",
    "effect_reviews",
    "effect_attachments",
    "effect_cost_reviews",
    "task_spatial_bindings",
    "measure_decisions",
    "measure_decision_reviews",
    "operation_logs",
]
SKIP_TABLES = {"construction_parts", "alembic_version"}  # 裁决：skip legacy；版本号目标库自管

# 整行孤儿可跳过的表（行引用的父实体已被物理删除 → 行业务不可达；
# 搬运时跳过并出明细，源库不动）。字段级悬空（行合法但 FK 字段指向已删实体，
# 如 daily_logs）不在白名单，出现即阻断上报裁决。
ORPHAN_SKIP_TABLES = {"daily_log_images", "recognition_results", "recognition_jobs", "issues"}

EXPECTED_ANCHOR = (334, 9369801.80)  # 产值锚点（白总基线，裁决固化）

_blockers: list[str] = []


def _order_source_mapping_revisions(cols: list[str], rows: list):
    return _order_revision_rows("project_source_mappings", "supersedes_id", cols, rows)


def _order_revision_rows(table: str, parent_column: str, cols: list[str], rows: list):
    """即时自引用FK：父修订先插入，保持原值和可用行的原始顺序。

    来源治理与配置基线历史共用；缺父或循环在Pass 1阻断，不造父行。
    旧来源库没有父引用列时保持原读取顺序。
    """
    if not rows or parent_column not in cols:
        return rows
    if "id" not in cols:
        _blockers.append(f"{table}缺少id，无法核对自引用顺序")
        return rows
    id_index, parent_index = cols.index("id"), cols.index(parent_column)
    positions = {row[id_index]: index for index, row in enumerate(rows)}
    if len(positions) != len(rows):
        _blockers.append(f"{table}存在重复主键，不能保持修订历史")
        return rows
    children = {index: [] for index in range(len(rows))}
    dependencies = [0] * len(rows)
    missing = False
    for index, row in enumerate(rows):
        parent = row[parent_index]
        if parent is None:
            continue
        if parent not in positions:
            _blockers.append(f"修订缺父: {table}.{parent_column} (pk={row[id_index]}) → {parent}")
            missing = True
            continue
        children[positions[parent]].append(index)
        dependencies[index] += 1
    if missing:
        return rows
    ready = [index for index, degree in enumerate(dependencies) if not degree]
    heapq.heapify(ready)
    ordered = []
    while ready:
        index = heapq.heappop(ready)
        ordered.append(rows[index])
        for child in children[index]:
            dependencies[child] -= 1
            if not dependencies[child]:
                heapq.heappush(ready, child)
    if len(ordered) != len(rows):
        remaining = [str(rows[index][id_index]) for index, degree in enumerate(dependencies) if degree]
        _blockers.append(f"修订自引用循环: {table}.{parent_column}，涉及PK={remaining[:5]}")
        return rows
    return ordered


def _target_revision_is_current(revision):
    """只接受与本工具源码一致的唯一迁移head，不修改目标库。"""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    heads = ScriptDirectory.from_config(cfg).get_heads()
    return len(heads) == 1 and revision == heads[0]


def _convert_uuid(table: str, col: str, pk: str, value):
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        if len(s) == 32 and "-" not in s:
            return UUID(hex=s)
        return UUID(s)
    except ValueError:
        _blockers.append(f"非法 UUID: {table}.{col} (pk={pk}) = {value!r}")
        return None


def _convert_json(table: str, col: str, pk: str, value):
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        _blockers.append(f"非法 JSON: {table}.{col} (pk={pk}) = {str(value)[:120]!r}")
        return None


def _convert_dt(value):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        s = str(value).replace("T", " ")
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            dt = datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _convert_date(value):
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _convert_decimal(value):
    if value is None or value == "":
        return None
    return Decimal(str(value))


def load_column_kinds():
    """从 ORM metadata 取每表列分类：uuid/json/numeric/datetime/date/boolean + 主键。"""
    import app.models  # noqa: F401
    from app.core.db_types import StrSafeUUID
    from app.database import Base
    from sqlalchemy import Boolean, Date, DateTime, JSON, Numeric

    kinds = {}
    pks = {}
    for tname, t in Base.metadata.tables.items():
        info = {"uuid": set(), "json": set(), "numeric": set(), "datetime": set(),
                "date": set(), "bool": set()}
        pk_cols = []
        for c in t.columns:
            ttype = c.type
            if isinstance(ttype, StrSafeUUID) or (hasattr(ttype, "impl") and isinstance(ttype.impl, StrSafeUUID)):
                info["uuid"].add(c.name)
            elif isinstance(ttype, JSON):
                info["json"].add(c.name)
            elif isinstance(ttype, Numeric):
                info["numeric"].add(c.name)
            elif isinstance(ttype, DateTime):
                info["datetime"].add(c.name)
            elif isinstance(ttype, Date):
                info["date"].add(c.name)
            elif isinstance(ttype, Boolean):
                info["bool"].add(c.name)
            if c.primary_key:
                pk_cols.append(c.name)
        kinds[tname] = info
        pks[tname] = pk_cols
    return kinds, pks


def row_converter(kinds: dict, pks: dict, table: str, cols: list[str]):
    """生成该表的行转换函数（闭包捕获列索引，避免逐行查表）。"""
    kind = kinds.get(table, {"uuid": set(), "json": set(), "numeric": set(),
                             "datetime": set(), "date": set(), "bool": set()})
    uuid_idx = [i for i, c in enumerate(cols) if c in kind["uuid"]]
    json_idx = [i for i, c in enumerate(cols) if c in kind["json"]]
    num_idx = [i for i, c in enumerate(cols) if c in kind["numeric"]]
    dt_idx = [i for i, c in enumerate(cols) if c in kind["datetime"]]
    date_idx = [i for i, c in enumerate(cols) if c in kind["date"]]
    bool_idx = [i for i, c in enumerate(cols) if c in kind["bool"]]
    pk_cols = pks.get(table, [])
    pk_idx = [i for i, c in enumerate(cols) if c in pk_cols]

    def convert(row):
        row = list(row)
        for i in uuid_idx:
            pk_repr = "|".join(str(row[j]) for j in pk_idx) if pk_idx else "?"
            row[i] = _convert_uuid(table, cols[i], pk_repr, row[i])
        for i in json_idx:
            pk_repr = "|".join(str(row[j]) for j in pk_idx) if pk_idx else "?"
            row[i] = _convert_json(table, cols[i], pk_repr, row[i])
        for i in num_idx:
            row[i] = _convert_decimal(row[i])
        for i in dt_idx:
            row[i] = _convert_dt(row[i])
        for i in date_idx:
            row[i] = _convert_date(row[i])
        for i in bool_idx:
            row[i] = None if row[i] is None else bool(row[i])
        return row

    return convert


async def verify_fk_integrity(conn) -> list[str]:
    """按 ORM metadata 逐条 FK 验证引用完整性（在事务内，读得到未提交数据）。"""
    import app.models  # noqa: F401
    from app.database import Base

    problems = []
    for tname, t in Base.metadata.tables.items():
        for c in t.columns:
            for fk in c.foreign_keys:
                ref_table = fk.column.table.name
                ref_col = fk.column.name
                # asyncpg 参数化 join 表名列名需拼 SQL（均为受控元数据，无注入面）
                sql = (
                    f'SELECT COUNT(*) FROM "{tname}" child LEFT JOIN "{ref_table}" parent '
                    f'ON child."{c.name}" = parent."{ref_col}" '
                    f'WHERE child."{c.name}" IS NOT NULL AND parent."{ref_col}" IS NULL'
                )
                n = await conn.fetchval(sql)
                if n:
                    problems.append(f"FK 悬空: {tname}.{c.name} → {ref_table}.{ref_col} 有 {n} 行无引用目标")
    return problems


async def run(args) -> int:
    kinds, pks = load_column_kinds()

    sqlite_path = args.sqlite
    if not sqlite_path:
        from app.config import settings
        sqlite_path = settings.DATABASE_URL.split("///")[-1].lstrip("./")
        if not Path(sqlite_path).is_absolute():
            sqlite_path = str(BACKEND_DIR / sqlite_path)
    if not Path(sqlite_path).exists():
        print(f"❌ SQLite 库不存在: {sqlite_path}")
        return 3

    src = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
    src.row_factory = None
    src_tables = {r[0] for r in src.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    expected = (src_tables - SKIP_TABLES)
    missing = expected - set(TABLE_ORDER)
    if missing:
        print(f"❌ 以下源表未在搬运顺序清单中登记，拒绝继续（防止漏表）：{sorted(missing)}")
        return 3

    # 目标库前置校验：alembic_version 必须存在且为 head
    import asyncpg
    dsn = args.pg_dsn.replace("postgresql+asyncpg://", "postgresql://")
    try:
        pre = await asyncpg.connect(dsn, timeout=10)
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 无法连接目标 PG（{dsn.split('@')[-1]}）：{exc}")
        return 3
    try:
        ver = await pre.fetchval("SELECT version_num FROM alembic_version")
        if not ver:
            print("❌ 目标 PG 库缺少 alembic_version；请先执行 alembic upgrade head（阶段 2B 硬门）")
            return 3
        if not _target_revision_is_current(ver):
            print(f"❌ 目标 PG 版本 {ver} 与当前唯一迁移head不一致，拒绝搬运；请先验收升级")
            return 3
        print(f"目标库 alembic_version = {ver}")
    finally:
        await pre.close()

    # ---- Pass 1：全量读取 + 转换（无写入；blocker 在此全部暴露）----
    # 源库悬空 FK 扫描（不动点迭代）：白名单表整行孤儿跳过出明细；
    # 被跳过行的下游引用链一并跳过；非白名单表悬空 → 阻断上报裁决。
    skip_pks: dict = {}
    orphan_report: list = []
    fk_checks = []
    import app.models  # noqa: F401
    from app.database import Base
    for tname, t in Base.metadata.tables.items():
        if tname not in src_tables:
            continue
        pk_cols = pks.get(tname) or []
        for c in t.columns:
            for fk in c.foreign_keys:
                fk_checks.append((tname, c.name, fk.column.table.name, fk.column.name, pk_cols))
    MAX_ROUNDS = 6
    for _round in range(MAX_ROUNDS):
        new_skips = 0
        for ct, cc, pt, pc, pk_cols in fk_checks:
            if pt not in src_tables:
                continue
            skip_children = skip_pks.get(pt, set())
            skip_clause = ""
            params: list = []
            if skip_children:
                pk0 = pk_cols[0] if pk_cols else "id"
                ph = ",".join("?" for _ in skip_children)
                skip_clause = f' AND _t."{pk0}" NOT IN ({ph})'
                params = [r[0] if len(r) == 1 else tuple(r) for r in skip_children]
            try:
                # ⚠️ 外层必须用别名：内层同名表会屏蔽外层，把"parent_id==id"误判成悬空（阶段 2B 实测）
                select_pk = ", ".join('_t."' + k + '"' for k in pk_cols) or "NULL"
                dangling = src.execute(
                    f'SELECT {select_pk} FROM "{ct}" AS _t '
                    f'WHERE _t."{cc}" IS NOT NULL AND NOT EXISTS '
                    f'(SELECT 1 FROM "{pt}" WHERE "{pt}"."{pc}" = _t."{cc}")'
                    + skip_clause,
                    params,
                ).fetchall()
            except sqlite3.OperationalError:
                continue  # 源库无该列（历史列缺失），diff/027 已兜底
            if not dangling:
                continue
            orphan_pks = {tuple(r) for r in dangling}
            if ct in ORPHAN_SKIP_TABLES:
                before = len(skip_pks.get(ct, set()))
                skip_pks.setdefault(ct, set()).update(orphan_pks)
                added = len(skip_pks.get(ct, set())) - before
                if added:
                    new_skips += added
                    if _round == 0:
                        orphan_report.append(f"{ct}: {added} 行引用不存在的 {pt}（跳过，源库不动）")
            else:
                _blockers.append(
                    f"字段级悬空（需裁决）: {ct}.{cc} → {pt}.{pc} 共 {len(orphan_pks)} 行，"
                    f"样例 PK={[str(r[0])[:8] for r in dangling[:3]]}"
                )
        if new_skips == 0:
            break

    plan = []  # (table, cols, rows)
    src_counts = {}
    for table in TABLE_ORDER:
        if table not in src_tables:
            print(f"⚠️ 源库无表 {table}（跳过）")
            continue
        cols = [r[1] for r in src.execute(f"PRAGMA table_info('{table}')").fetchall()]
        rows = src.execute(f"SELECT {', '.join(chr(34) + c + chr(34) for c in cols)} FROM \"{table}\"").fetchall()
        skip_set = skip_pks.get(table)
        if skip_set:
            pk_idx = [i for i, c in enumerate(cols) if c in (pks.get(table) or [])]
            before = len(rows)
            rows = [r for r in rows if tuple(r[i] for i in pk_idx) not in skip_set]
            print(f"  孤儿跳过 {table}: {before} → {len(rows)} 行")
        src_counts[table] = len(rows)
        convert = row_converter(kinds, pks, table, cols)
        converted = [convert(r) for r in rows]
        if table == "project_source_mappings":
            converted = _order_source_mapping_revisions(cols, converted)
        elif table in {"collection_report_rules", "ai_automation_policies", "project_configurations"}:
            converted = _order_revision_rows(table, "base_id", cols, converted)
        elif table == "image_comments":
            converted = _order_revision_rows(table, "parent_id", cols, converted)
        plan.append((table, cols, converted))

    for line in orphan_report:
        print(f"  {line}")

    if _blockers:
        print(f"❌ 数据校验失败，共 {len(_blockers)} 项（按裁决阻断迁移，未写入任何数据）：")
        for b in _blockers[:50]:
            print(f"  - {b}")
        if len(_blockers) > 50:
            print(f"  ... 另有 {len(_blockers) - 50} 项")
        return 2
    print(f"Pass 1 通过：{sum(src_counts.values())} 行待搬运，UUID/JSON 全部合法")

    if args.dry_run:
        print("（--dry-run：未写目标库）")
        return 0

    # ---- Pass 2：单事务写入 + 事务内校验 ----
    conn = await asyncpg.connect(dsn)
    # JSON 列以 dict 传入（asyncpg 默认 json codec 只收 str）
    await conn.set_type_codec("json", schema="pg_catalog",
                              encoder=json.dumps, decoder=json.loads)
    try:
        async with conn.transaction():
            await conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
            for table, cols, rows in plan:
                if not rows:
                    continue
                placeholders = ", ".join(f"${i + 1}" for i in range(len(cols)))
                col_list = ", ".join(f'"{c}"' for c in cols)
                sql = f'INSERT INTO "{table}" ({col_list}) VALUES ({placeholders})'
                await conn.executemany(sql, rows)
                print(f"  ✓ {table}: {len(rows)} 行")

            # ---- 事务内校验（失败即整体回滚）----
            tgt_counts = {}
            for table, _, _ in plan:
                tgt_counts[table] = await conn.fetchval(f'SELECT COUNT(*) FROM "{table}"')
            mismatch = {t: (src_counts[t], tgt_counts[t]) for t in src_counts
                        if tgt_counts.get(t) != src_counts[t]}
            if mismatch:
                print(f"❌ 行数不一致（将回滚）：{mismatch}")
                raise RuntimeError("row count mismatch")

            fk_problems = await verify_fk_integrity(conn)
            if fk_problems:
                print("❌ FK 引用完整性失败（将回滚）：")
                for p in fk_problems:
                    print(f"  - {p}")
                raise RuntimeError("fk integrity failure")

            # 日报状态分布
            src_status = dict(src.execute(
                "SELECT status, COUNT(*) FROM daily_logs GROUP BY status").fetchall())
            tgt_status = {r["status"]: r["n"] for r in await conn.fetch(
                "SELECT status, COUNT(*) AS n FROM daily_logs GROUP BY status")}
            if src_status != tgt_status:
                print(f"❌ 日报状态分布不一致（将回滚）: {src_status} vs {tgt_status}")
                raise RuntimeError("status distribution mismatch")

            # 产值锚点
            row = await conn.fetchrow(
                "SELECT COUNT(*) AS n, COALESCE(SUM(daily_output_value), 0) AS v "
                "FROM daily_logs WHERE output_value_published_at IS NOT NULL")
            if row["n"] != EXPECTED_ANCHOR[0] or abs(float(row["v"]) - EXPECTED_ANCHOR[1]) > 0.005:
                print(f"❌ 产值锚点不符（将回滚）: {row['n']} 条 / ¥{row['v']}（期望 {EXPECTED_ANCHOR[0]} / ¥{EXPECTED_ANCHOR[1]}）")
                raise RuntimeError("anchor mismatch")

            print(f"锚点 ✅ 已批产值 {row['n']} 条 / ¥{row['v']}")
            print(f"状态分布 ✅ {tgt_status}")
    except RuntimeError as e:
        print(f"\n❌ 迁移失败已整体回滚（目标库保持空 schema 状态）：{e}")
        return 2
    finally:
        await conn.close()
        src.close()

    print("\n✅ 搬运完成且全部校验通过（事务已提交）")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sqlite", default=None, help="源 SQLite 路径（默认取 .env 的 DATABASE_URL）")
    ap.add_argument("--pg-dsn", required=True, help="目标 PG DSN（postgresql://...）")
    ap.add_argument("--dry-run", action="store_true", help="只做转换校验，不写目标库")
    args = ap.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main())
