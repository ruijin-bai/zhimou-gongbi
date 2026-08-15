"""测试共享夹具

- 统一开启 SEED_TEST_ACCOUNTS，使种子数据创建固定凭据的演示账号
  （admin/admin123 等），供隔离 TestClient 测试登录使用。
- 注意：测试自身在导入 app 前仍需单独设置 DATABASE_URL 指向临时 SQLite，
  避免污染开发库 zhimou.db（见 test_workpoint_tree.py 顶部）。
"""
import os

os.environ.setdefault("SEED_TEST_ACCOUNTS", "true")
