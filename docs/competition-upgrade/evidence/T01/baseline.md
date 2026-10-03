# T01 基线与文件归属

2026-09-24。原工作区：`D:/桌面/CHEC/竞赛/人工智能+竞赛/作品开发/智眸工笔_产品开发_WB`，分支 `main`，HEAD `f33b70dcf09861dcd79fc50ceb9648c314fd088d`。原目录原有 `更新记录.md` 修改、`_c23.txt`、`_staged.txt`、`更新记录.md.tmp2` 及两组未跟踪 deliverables；均保持原状。交接新增 `AGENTS.md` 和 `docs/competition-upgrade/`。

隔离施工目录：原工作区下 `.runtime/competition-upgrade-src/`。此目录受 `.gitignore` 的 `.runtime/` 规则忽略，**不是 Git worktree，也没有独立 Git 历史**。尝试本地克隆因源仓库部分 loose object 读取权限拒绝而失败，Git 自动清除了不完整目标；采用受控源码副本。没有重建或修改原仓库 Git 元数据。

副本以 `git ls-files -z` 为清单复制 412 个已跟踪文件，排除有用户未提交修改的 `更新记录.md`；额外复制根 `AGENTS.md` 与四份交接设计/规程/清单。共 417 个文件，逐个 SHA-256 核对源与副本一致。完整映射见 `source-manifest.json`，该清单 SHA-256 为 `052606d11cc9b27edaba90a6cf0e6ef1c01e31b57432af6b766e97b04056a80f`。副本没有原始 `.env`、业务 `.db`、`uploads`、`venv`、`node_modules`；包含可公开的 `.env.example` 模板。

文件归属：WorkBuddy 每单仅修改副本里派单列出的路径；Sol 只读检查副本，任务结束后独立验收并按白名单把通过的文件精确复制到原工作区。Sol 独占原工作区的 `STATUS.json`、证据和集成动作。单写入者靠约定和比对执行，非操作系统强制锁。原工作区未提交成果不自动复制或覆盖。

测试环境：副本后端用原工作区已安装的 `venv/Scripts/python.exe` 执行，但 cwd 是副本 `zhimou_gongbi/backend`。`tests/conftest.py` 在未设置 `ZHIMOU_TEST_PG_DSN` 时给每个 pytest 进程指定副本 `.pytest_tmp` 内的 SQLite；测试调用临时生成的 JWT/加密密钥，不读原工作区 `.env`。`tests/test_p6_variance.py::test_full_p6_variance_chain` 在副本运行，结果 `1 passed, 1 warning`，警告为现有 Starlette/httpx 弃用提示。首次未注入测试密钥而收集失败、一次误选默认排除的 live_api 用例，均已纠正，不算通过证据。

副本无 Git 元数据，因此后续范围审查依据 `source-manifest.json`、每单前后的文件清单和哈希、原工作区 Git 状态以及人工 diff；不能把副本 Git 命令当成有效审查。隔离副本是施工区，原工作区仍是最终集成与验收区。
