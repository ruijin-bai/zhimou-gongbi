"""测试共享夹具

- 统一开启 SEED_TEST_ACCOUNTS，使种子数据创建固定凭据的演示账号
  （admin/admin123 等），供隔离 TestClient 测试登录使用。
- 注意：测试自身在导入 app 前仍需单独设置 DATABASE_URL 指向临时 SQLite，
  避免污染开发库 zhimou.db（见 test_workpoint_tree.py 顶部）。
"""
import os
import tempfile

os.environ.setdefault("SEED_TEST_ACCOUNTS", "true")

# 必须在 pytest 收集任何测试模块之前锁定隔离库；否则先被导入的
# app.database 会把后续 TestClient 测试错误地绑定到开发库。
_PYTEST_DB = os.path.join(tempfile.gettempdir(), f"zhimou_pytest_{os.getpid()}.db")
if os.path.exists(_PYTEST_DB):
    os.remove(_PYTEST_DB)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_PYTEST_DB}"
