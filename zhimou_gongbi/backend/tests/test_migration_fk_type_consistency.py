"""FK 类型一致性守卫（阶段 2B 事故固化，白总裁决 2026-09-19 §3）

背景：001 用方言感知 UUID 建表，002–026 十一个迁移把逻辑 UUID 列写死
sa.String(36)——SQLite 无害，PG 上 CREATE TABLE 内联 FK 与被引用 PK（uuid）
类型不匹配，001→head 在全新 PG 直接失败。

本守卫静态解析全部迁移文件的 create_table/add_column，建立 表→列→类型 分类
（dialect_uuid / varchar36 / other）与 FK 引用图，断言：
1. 每个 FK 的 source 列类型分类 == 被引用表目标列类型分类（uuid 对 uuid、
   varchar36 对 varchar36）；
2. 不允许出现新的写死 sa.String(36)（新迁移必须用方言感知写法）。
"""
import ast
import re
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
VERSIONS = BACKEND_DIR / "alembic" / "versions"


def _classify_type(node: ast.AST) -> str:
    """把类型表达式节点分类：uuid / varchar36 / other。"""
    src = ast.unparse(node) if hasattr(ast, "unparse") else ""
    # 覆盖：_uuid_type() 直呼 / 局部变量 uuid_type = _uuid_type() / sa.Uuid / postgresql.UUID
    if "_uuid_type" in src or "Uuid(" in src or "sa.UUID(" in src or "postgresql.UUID" in src or src == "uuid_type":
        return "uuid"
    m = re.search(r"String\(36\)", src)
    if m:
        return "varchar36"
    return "other"


def _extract_tables(tree) -> dict:
    """从迁移 AST 提取：tables[table][col] = type 分类；fks[(table, col)] = (ref_table, ref_col)。"""
    tables: dict = {}
    fks: dict = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        fname = getattr(func, "attr", getattr(func, "id", ""))
        if fname not in ("create_table", "add_column"):
            continue
        table_name = None
        column_nodes = []
        if fname == "create_table":
            if node.args and isinstance(node.args[0], ast.Constant):
                table_name = node.args[0].value
            column_nodes = [a for a in node.args[1:]]
        else:  # add_column(table, sa.Column(...))
            if len(node.args) >= 2:
                if isinstance(node.args[0], ast.Constant):
                    table_name = node.args[0].value
                if isinstance(node.args[1], ast.Call):
                    column_nodes = [node.args[1]]
        if not table_name:
            continue
        tables.setdefault(table_name, {})
        for cn in column_nodes:
            if not (isinstance(cn, ast.Call)
                    and getattr(cn.func, "attr", getattr(cn.func, "id", "")) == "Column"):
                continue
            col_name = None
            type_node = None
            fk_target = None
            is_pk = False
            for a in cn.args:
                if isinstance(a, ast.Constant) and col_name is None:
                    col_name = a.value
                elif isinstance(a, ast.Call):
                    callee = getattr(a.func, "attr", getattr(a.func, "id", ""))
                    if callee == "ForeignKey":
                        fk_target = a.args[0].value if a.args else None
                    elif col_name is not None and type_node is None:
                        type_node = a
                elif col_name is not None and type_node is None:
                    type_node = a
            for kw in cn.keywords:
                if kw.arg == "primary_key" and isinstance(kw.value, ast.Constant) and kw.value.value:
                    is_pk = True
            if col_name is None:
                continue
            tables[table_name][col_name] = _classify_type(type_node) if type_node is not None else "other"
            if fk_target and "." in fk_target:
                rt, rc = fk_target.split(".", 1)
                fks[(table_name, col_name)] = (rt, rc)
            if is_pk:
                tables[table_name].setdefault("__pk_cols__", set()).add(col_name)
    return tables, fks


def test_fk_types_consistent_across_migrations():
    import glob

    migrations = sorted(glob.glob(str(VERSIONS / "0*.py")))
    # Check the complete revision graph instead of a stale file count. Every
    # existing revision must remain reachable from the explicit current head.
    revisions = {}
    for migration in migrations:
        tree = ast.parse(Path(migration).read_text(encoding="utf-8"))
        values = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                target = node.targets[0]
            elif isinstance(node, ast.AnnAssign):
                target = node.target
            else:
                continue
            if isinstance(target, ast.Name) and target.id in {"revision", "down_revision"}:
                assert isinstance(node.value, ast.Constant), migration
                values[target.id] = node.value.value
        assert isinstance(values.get("revision"), str), migration
        assert values["revision"] not in revisions, "duplicate migration revision"
        revisions[values["revision"]] = values.get("down_revision")
    parents = {parent for parent in revisions.values() if parent is not None}
    assert set(revisions) - parents == {"056_report_calendar"}
    visited = set()
    current = "056_report_calendar"
    while current is not None:
        assert current in revisions and current not in visited, "broken or cyclic migration chain"
        visited.add(current)
        current = revisions[current]
    assert visited == set(revisions), "migration chain has an unreachable revision"
    for m in migrations:
        # 只做语法校验，不落 __pycache__：py_compile.compile 会在源码目录旁边写 .pyc，
        # 在受限文件环境里会因写入被拒绝而误报为迁移缺陷。compile() 语义等价。
        source = Path(m).read_text(encoding="utf-8")
        compile(source, m, "exec")

    tables = {}
    fks = {}
    for m in migrations:
        tree = ast.parse(Path(m).read_text(encoding="utf-8"))
        t, f = _extract_tables(tree)
        for tbl, cols in t.items():
            if tbl == "__pk__":
                continue
            tables.setdefault(tbl, {}).update(
                {k: v for k, v in cols.items() if k != "__pk_cols__"})
            pkc = cols.get("__pk_cols__")
            if pkc:
                tables[tbl].setdefault("__pk_cols__", set()).update(pkc)
        fks.update(f)

    problems = []
    for (table, col), (rt, rc) in sorted(fks.items()):
        stype = tables.get(table, {}).get(col)
        rtype = tables.get(rt, {}).get(rc)
        if stype is None or rtype is None:
            continue  # 类型不在静态可解析范围（alter 后表等），027/diff 兜底
        if stype != rtype:
            problems.append(f"{table}.{col}({stype}) → {rt}.{rc}({rtype})")
    assert not problems, "迁移链 FK 两端类型分类不一致（PG 会建表失败）：\n" + "\n".join(problems)


def test_no_new_hardcoded_string36():
    """禁止新增写死 sa.String(36) 的逻辑 UUID 列（已有 11 个文件已修复为方言感知）。"""
    offenders = []
    for f in sorted(VERSIONS.glob("0*.py")):
        src = f.read_text(encoding="utf-8")
        for i, line in enumerate(src.splitlines(), 1):
            if "sa.String(36)" in line and "return sa.String(36)" not in line \
                    and "写死 sa.String(36)" not in line:
                offenders.append(f"{f.name}:{i}: {line.strip()}")
    assert not offenders, "迁移中出现写死 String(36)（PG 会与 native UUID PK 冲突）：\n" + "\n".join(offenders)


def test_enum_labels_match_orm():
    """迁移链的 PG 枚举值集合必须与 ORM SAEnum 一致（阶段 2B 事故：nodetype 缺
    single_item、recognitionsource 缺 unknown，搬运时 PG 原生 ENUM 拒绝合法历史值）。
    值来源 = sa.Enum(...) 字面量 ∪ ALTER TYPE <name> ADD VALUE 语句。"""
    import os

    os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///.pytest_tmp/_enum_guard.db")
    sys.path.insert(0, str(BACKEND_DIR))
    import app.models  # noqa: F401
    from app.database import Base
    from sqlalchemy import Enum as SAEnum

    orm_enums: dict = {}
    for t in Base.metadata.tables.values():
        for c in t.columns:
            if isinstance(c.type, SAEnum):
                orm_enums.setdefault(c.type.name, set()).update(c.type.enums)

    mig_enums: dict = {}
    # 值集合 -> 标签集合，供"未显式命名的 sa.Enum"按值匹配（见下方 declared_by_value）
    unnamed_enum_sets: list = []
    add_value_re = re.compile(r"ALTER TYPE (\w+) ADD VALUE (?:IF NOT EXISTS )?'([\w-]+)'")
    for f in sorted(VERSIONS.glob("0*.py")):
        src = f.read_text(encoding="utf-8")
        for m in add_value_re.finditer(src):
            mig_enums.setdefault(m.group(1), set()).add(m.group(2))
        # 用 AST 找所有 sa.Enum(...) 调用：标签取位置参数字符串，名字取 name= 关键字。
        # 这样 sa.Enum("a","b", name="x") 与 _status_type 里 sa.Enum(*values, name=name,
        # native_enum=False) 两种写法一致处理（后者 PG 建 VARCHAR+CHECK，不建原生 ENUM）。
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            callee = getattr(func, "attr", getattr(func, "id", ""))
            if callee != "Enum":
                continue
            labels = {
                arg.value for arg in node.args
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value.isidentifier()
            }
            if not labels:
                continue
            name = None
            for kw in node.keywords:
                if kw.arg == "name" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                    name = kw.value.value
            if name:
                mig_enums.setdefault(name, set()).update(labels)
            else:
                unnamed_enum_sets.append(labels)

    def declared_by_value(label_set) -> bool:
        """未显式命名的迁移枚举：按标签集合完全一致认定已声明。"""
        return any(label_set == labels for labels in unnamed_enum_sets)

    problems = []
    for name, vals in sorted(orm_enums.items()):
        mig_vals = mig_enums.get(name)
        if mig_vals is None:
            # 兼容历史上的 snake_case 命名（如 recognition_source vs recognitionsource）
            normalized = name.replace("_", "").lower()
            matching = [key for key in mig_enums if key.replace("_", "").lower() == normalized]
            if matching:
                mig_vals = set().union(*(mig_enums[key] for key in matching))
        if mig_vals is None:
            if declared_by_value(vals):
                continue
            problems.append(f"枚举 {name}: 迁移链完全未定义")
            continue
        missing = vals - mig_vals
        if missing:
            problems.append(f"枚举 {name}: 迁移缺标签 {sorted(missing)}")
    assert not problems, "迁移链枚举与 ORM 漂移（PG 原生 ENUM 会拒绝合法历史值）：\n" + "\n".join(problems)
