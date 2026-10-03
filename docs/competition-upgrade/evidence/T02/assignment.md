# T02 权限默认拒绝（Sol 亲自实施）

- 设计版本：2026-09-24/1.0；规则 R01、R02；评分证据 S06。
- 施工目录：`.runtime/competition-upgrade-src/`；起始 HEAD 对应原仓库 `f33b70dcf09861dcd79fc50ceb9648c314fd088d`，逐文件来源 SHA 见 T01 `source-manifest.json`。
- 触发：无项目资料员的周/月报列表将 `None` 交给服务并返回全项目；P6 对齐批量项只校验角色与分项同项目，没有逐作业资源授权，混入他项目作业可写入。
- 允许修改：`zhimou_gongbi/backend/app/core/permissions.py`、`app/api/reports.py`、`app/api/p6.py`、`app/services/report_service.py`、`app/services/p6_service.py`（均以 backend 为根），新增 `tests/test_t02_project_permissions.py`。
- 实现：普通用户无授权项目或显式请求他项目返回 403；管理员无项目参数可明确全局查询；报告服务缺范围时默认拒绝；P6 批量对齐先对全部作业和指定分项做授权预检，任一越权整批拒绝且无部分写入。
- 验收：HTTP 测试覆盖无项目资料员、A/B 跨项目、管理员全局、P6 混合批次和合法成员；旧代码上复现失败，新代码定向与非 live API 全量回归通过；集成只复制上述六个文件。
- 禁止：修改业务库、密钥、历史报告、比赛评分规则；提交、推送、部署。
