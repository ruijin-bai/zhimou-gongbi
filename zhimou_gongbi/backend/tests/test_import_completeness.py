"""导入完整性守卫（阶段 6 演练教训，2026-09-23）。

事故：`app/api/issues.py` 的 my-todo 端点在"无 project_id"分支 `raise ValidationException(...)`，
但该文件只导入了 ForbiddenException → 运行时 NameError → 500。
**正式库因 admin 有默认项目而未暴露，只在"空库 + 无项目"的干净部署里炸**。

本守卫静态扫描 app/ 下所有 Python 文件：凡 `raise XxxError/Exception` 或
`except XxxError/Exception` 用到的自定义异常类，必须在本文件可见（import 过或本地定义）。

运行：pytest tests/test_import_completeness.py
"""
import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
APP = BACKEND / "app"

# 需要检查的项目自定义异常（内置异常不在范围内）
WATCHED_SUFFIXES = ("Exception", "Error")


def _defined_or_imported(tree: ast.AST) -> set:
    """收集本文件可见的名字：import / from-import / 类定义 / 赋值。"""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
    return names


def test_no_undefined_custom_exception_used():
    """所有 raise/except 的自定义异常必须在文件内可见（import 或定义）。"""
    missing = []
    for py in APP.rglob("*.py"):
        src = py.read_text(encoding="utf-8")
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        visible = _defined_or_imported(tree)
        for node in ast.walk(tree):
            target = None
            if isinstance(node, ast.Raise) and node.exc is not None:
                target = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
            elif isinstance(node, ast.ExceptHandler) and node.type is not None:
                target = node.type
            if isinstance(target, ast.Name) and target.id.endswith(WATCHED_SUFFIXES):
                # 只关心项目自定义异常（大驼峰 + Exception/Error 结尾，且非内置）
                builtin = {
                    "BaseException", "Exception", "ValueError", "TypeError", "KeyError", "IndexError",
                    "AttributeError", "RuntimeError", "OSError", "IOError", "FileNotFoundError",
                    "PermissionError", "TimeoutError", "ConnectionError", "NotImplementedError",
                    "ZeroDivisionError", "ArithmeticError", "StopIteration", "AssertionError",
                    "UnicodeDecodeError", "UnicodeEncodeError", "UnicodeError", "LookupError",
                    "ImportError", "ModuleNotFoundError", "OverflowError", "RecursionError",
                    "json.JSONDecodeError", "JSONDecodeError", "asyncio.TimeoutError",
                }
                if target.id in builtin:
                    continue
                if target.id not in visible:
                    line = target.lineno
                    missing.append(f"{py.relative_to(BACKEND)}:{line}: 使用未导入的 {target.id}")
    assert not missing, "以下位置使用了未导入的自定义异常（运行时会 NameError → 500）：\n" + "\n".join(missing)
