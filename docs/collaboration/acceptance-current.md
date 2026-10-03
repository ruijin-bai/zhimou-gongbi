# 首次协作基线验收（969a6a1）

本页为首次基线的原始验收范围；本次清理及最新集成结果见[最新验收](acceptance-latest.md)。

2026-10-03。本轮外部授权来自用户“将今天的最新版传上去，原来的就直接不要了”。

## 固定范围

- 软件/证据起点 bb237d4（R27 最终验收与独立3100回读，产品源提交 b856960）。
- 新加两人协作工具、文档、PR/Issue 模板与 CI：Node24、私有路径门禁、校验发行文件的 Gitleaks；按真实CI失败补齐046守卫、搬运工具表清单和Python3.11语法兼容。
- 发布准备目录 `.runtime/collab-setup`，新历史独立于旧本地和远端 main；不合并旧远端独有提交。
- 原目录继续保留原分支与用户更新记录未提交修改；app、alembic、frontend/src 相对 bb237d4 零差异。未运行旧搬运工具，清单/语法修复不代表其业务搬运已验收。
- 旧远端10条分支归档：`.runtime/github-before-clean-20261003.bundle`，bundle verify 确认完整历史可恢复。
- 归档 SHA256：D8CA541EC9D74E520104740D71100983001852110A6FD798185857E80A7EBF64。
- 上传工作树排除 `.env`、业务库、私有上传/费用附件、备份、依赖和运行目录；只上传 Git 源快照。

## 已执行的本机验证

- Init 生成随机独立本地配置；再次 Init 保留现有值。
- Install：新 Python3.12 venv 与 npm ci 完成，不复制原环境。
- Doctor：Node24.14、Docker29.7.2、隔离依赖与 Git 私有路径边界通过。
- 最新 R27 源码的前端 build：133单元、双入口187可达模块、47产物chunk无循环；TypeScript检查通过。
- 新独立 PG 首次 Alembic 迁移到046；仅1个admin，0项目/0影像/0日报。
- 实际3111前端 → 8111后台：readiness200、未认证401、随机管理员登录200、auth/me200。
- Playwright CLI 实际登录页：无控制台错误；截图在准备目录 output/playwright/collaboration-login.png。
- Gitleaks8.30.1 官方工具下载并比对发布SHA256；全部362条旧可见提交扫描无泄漏。只对精确合成 release label synthetic-legacy036 修正误报，不扩大全局忽略。
- 源快照私有路径 guard.py 通过。路径门禁不能代替密钥内容扫描。

## 原始失败与修正

- 首次后台：空 UPLOAD_REFERENCE_ROOT 被当成配置值；改为移除环境变量。
- 第二次后台：Windows GBK 无法输出初始化emoji；脚本设置 UTF-8，不改产品代码。
- 首次全量：90失败/1568通过/64跳过/9排除/171错误。开发管理员密码污染测试身份，另有长Windows文件路径；原始日志保留在本地 .runtime/team/check-final.log，不伪造为通过。
- Check 清除 INITIAL_ADMIN_PASSWORD，显式合成测试账号；为本轮分配短系统临时路径。失败的附件HTTP8项重新独立通过，保持原产品与断言。
- 本机配置修正后完整Check：1823通过/6失败/64跳过/9排除，失败均为遗留守卫（042版本、UUID/表清单、内置BaseException误报）；针对性修复15通过，独立046 PG8通过，保留原失败日志。
- 首轮GitHub CI：PG缺少测试加密配置；SQLite遗留守卫失败。第二轮：真实PG/前端/安全门禁通过；SQLite暴露无旧Git历史、Python3.11 f-string语法及Path.is_junction兼容问题。
- 将旧纯JSON评测协议从精确34a191d历史字节固定为测试fixture，SHA256 c976f89a910f6510937e8be7985f9fdc190b67be2e3759ec5a34feda1f4566ba；原字节等价断言保持且增加摘要校验，不要求干净clone带回旧Git历史。
- Python3.11兼容改为预先拼SQL标识符（查询含义保持），junction反例在无原生方法的平台注入同样检查；93项相关测试通过，3.11语法解析通过。
- main本地防误推：shell反例2/2；用户独立clone实际git hook run反例2/2，main拒绝/个人分支允许。
- npm ci报告15项依赖漏洞（5 moderate/10 high），本轮不擅自升级业务依赖；具体版本风险后续另立受限任务。

## 实际远端与本人开发目录

- main已从旧fbb1dc1替换为全新根0978489；后续仅追加本轮兼容/门禁修正，不含旧远端历史。9旧分支按各自精确SHA租约原子删除；PR#8随旧分支关闭，再查确认已关闭。GitHub默认main且保持private。
- GitHub仓库只剩main；未来PR合入后自动删除任务分支，保留merge commit，关闭rebase merge。
- 分支保护API实测HTTP403：当前私有仓库方案需Pro或公开才能使用该功能。本轮保持私有，不购买服务；采用Init安装本地防误推和互审PR约定，不宣称远端强制保护已生效。
- 本人新clone：`.runtime/team-owner`，个人分支`codex/owner-first-task`，安装/配置/Doctor与已安装hook均通过，工作区干净。开发PG尚未启动；可在两个终端执行Backend/Frontend。
- 发布准备目录的测试3111/8111服务已按路径、PID、创建时间及父子身份核对后精确停止，监听剩余0；只停止本次PG容器并保留卷。独立浏览器已关闭，原3100/8101没有操作。
- 最终代码快照dadbbeb的完整云端CI回读在下文记录；后续仅验收文档更新可不重复产品测试。
- 队友须提供用户名、接受邀请并在本人电脑运行脚本；这两项尚未完成。
- 本轮没有真实项目验收、生产部署、原库迁移、原上传资料复制、模型调用或实绩重算。

## 最终云端独立验收

代码提交：`dadbbeb7c509ceb88854229d36d0600dfe68fc90`。
[GitHub Actions完整运行](https://github.com/ruijin-bai/zhimou-gongbi/actions/runs/37124464621)已completed/success，5/5作业通过；结构化回读见ci-final.json。

- SQLite：1832通过、62跳过、9排除；跳过专项不算通过。
- 真实PostgreSQL：8通过，含043–046九张新增表原生UUID完整精确集合。
- 前端：类型、133单元、2入口187可达模块、完整构建、47产物chunk无循环通过。
- 密钥扫描：已校验官方发行文件，完整新历史无泄漏。
- 协作边界：私有路径门禁及main拒绝/任务分支允许的本地hook反例通过。

随后只更新本验收说明、CI收据与协作入口文字，commit标记skip ci；这些文档提交不改已通过的代码、CI或hooks，未重复运行产品测试。远端最终文档SHA与本人clone同步由实际Git回读确认。
