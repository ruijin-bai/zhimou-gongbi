# 当前架构

版本范围见[当前基线](CURRENT.md)，安装与测试命令见[协作指南](collaboration/README.md)。

| 路径 | 职责 |
|---|---|
| `zhimou_gongbi/frontend/src/` | React/TypeScript管理端、按路由加载的业务页面 |
| `zhimou_gongbi/frontend/mobile/` | 独立手机采集入口；具体目录以源码为准 |
| `zhimou_gongbi/backend/app/` | FastAPI路由、权限、服务、异步SQLAlchemy模型与AI适配 |
| `zhimou_gongbi/backend/alembic/` | PostgreSQL结构迁移；当前单一头046 |
| `zhimou_gongbi/backend/tests/` | 隔离数据库、权限/并发/来源及业务契约测试 |
| `tools/team/` | 两人独立开发环境、端口/数据库隔离与私有文件门禁（共享协作副本） |
| `.github/workflows/ci.yml` | 共享代码的5项CI门禁（共享协作副本） |

浏览器经同域 `/api/v1` 调用后端；开发代理地址由启动工具设置。数据库保存业务事实、版本、权限和来源引用；原图与附件保存在独立文件根；JWT与配置加密使用独立密钥。手机离线队列保存在IndexedDB，恢复时仍需账号/项目及原件幂等校验。

AI适配的输出是观察/建议，必须经过引用验证和人工确认；失败保留失败状态。交融多图适配复用已有兼容请求协议并保留交融自身端点、模型和UA，兼容协议不能证明真实平台授权或模型能力。

业务服务按固定事实版本、审批CAS、只追加实绩、P6快照、通知事务队列和报告来源冻结保持可追溯。完整不变量见[领域契约](competition-upgrade/domain-contracts.md)。当前单一迁移头的名称是结构版本，不能据此推断任何现有数据库已升级。

协作最低环境：PowerShell7、Node24、Python3.11/3.12、Docker与PostgreSQL15。运行服务、生产部署、共享代码与本机快照副本使用各自配置和数据根，参见[运行入口](RUNTIME.md)和[部署手册](部署手册.md)。
