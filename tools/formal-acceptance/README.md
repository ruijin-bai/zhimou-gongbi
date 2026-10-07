# 正式业务验收

隔离合成账号通过正式登录和权限接口，不使用业务库、原始资料或真实模型密钥。
软件测试通过不等于现场试点通过；真机及真实模型结果必须独立记录。

## 已可执行的软件闭环

仓库根目录执行：

```powershell
.venv/Scripts/python.exe tools/regression/gate.py --scope backend
.venv/Scripts/python.exe tools/mobile-p1/run.py
```

固定门禁中的周/月报多角色测试与AI策略测试，通过真实登录接口取得隔离账号JWT，保留权限校验。手机HTTP入口新建临时库和账号、使用正式界面及实际后端，验证上传、日报人工提交、整改独立复查、跨项目拒绝及丢失回包后的幂等重试。只对丢失回包场景拦截网络，不替换后端业务响应；模型不可用与成功重试仍为受控provider。

## PostgreSQL在线验收

需要Docker可用。下列执行器只创建自有临时PG容器，不连接既有数据库；迁移、备份恢复和所有结果保存在新`.runtime/mainline-pg-*`中。

```powershell
.venv/Scripts/python.exe tools/formal-acceptance/test_pg_gate.py
.venv/Scripts/python.exe zhimou_gongbi/backend/tools/mainline_pg_acceptance.py --execute --restore-check --pytest-targets tests/test_mainline_pg_transactions.py tests/test_config_workflow_pg.py
```

配置并发共12个场景：任务量、采集规则、AI策略、进度规则、审批规则、模板，各验同草稿重复批准与同基线不同草稿竞争。要求两个物理连接/两个事务，一方成功、一方业务冲突，生效记录与事件一致；模板只生成一条对应版本，数据库错误不能当成合法冲突。验收执行器拒绝跳过、空报告、损坏报告或遗漏所选测试模块；7项报告门禁自测已通过。CI新增自有临时PG迁移/事务/严格恢复步骤，只上传脱敏摘要/JUnit/日志，不上传数据库备份或凭据。没有PG时模块跳过，不能算通过；本机及新增云端步骤尚未在线验收。

## 必须现场补验的条件

| 范围 | 验收条件 |
|---|---|
| 真机 | Android/iOS实际拍摄、相册、麦克风、GPS允许/拒绝/撤销；每次确认权限与来源记录，不能由浏览器模拟授权代替 |
| 弱网 | 断网、后台/锁屏、切换项目、上传已提交而回包丢失；确认草稿不串项目、文件不重复，后台能力按设备实测声明 |
| 真实模型 | 获授权的脱敏或合成资料，既有私有凭据由运行服务使用；记录超时/限流/失败重试与成功任务链，人工稿与历史结果不被覆盖，不伪造费用或准确率 |
| 真实岗位 | 编制人、审批人、责任人、独立复查人分别办理一个真实授权周期；核对报告、证据和预警同一来源，不以合成身份替代试点验收 |

真实凭据不写入报告或聊天。没有上述环境或授权资料时记录“未验收”，不补零、不标全绿。
