# 执行证据目录

权威状态以 `../STATUS.json` 为准（本文件只是索引，不重复状态机）。
当前索引（2026-09-25）：T00–T13、T15 已 accepted；T14/T16/T18 partial；T17/T19 仅交付可独立完成部分（pending）。

| 任务 | 证据入口 | 状态 |
|---|---|---|
| T00/T01 | `T00/`、`T01/` | accepted |
| T02–T13 | 各自 `Txx/acceptance.md` | accepted |
| T14 岗位工作页 | `T14/acceptance.md`、`T14/walkthrough-report.json`、`T14/screens/`（19 张） | partial（资料员报表权限待业务裁决） |
| T15 持续验收 | `T15/acceptance.md` | accepted（PG 全量套件受测试夹具限制，已登记） |
| T16 部署与可运维 | `T16/acceptance.md`、`T16/resource-cost-record.md` | partial（容器化部署实跑待授权） |
| T17 真实试点 | `T17/pilot-protocol.md`（协议与模板；试点未开始） | pending |
| T18 第二配置 | `T18/acceptance.md`、`T18/second-config-check.json`（10/10） | partial（第二真实项目未推广） |
| T19 竞赛材料 | `T19/evidence-matrix.md`（S01–S12 矩阵 + 已知限制） | pending（未对外提交） |

每任务使用独立目录 T00、T01 等。至少保留 assignment.md、delivery.md、acceptance.md；返工按 attempt-01、attempt-02 区分，不能覆盖早期失败证据。测试日志、截图、结果文件只在对结论有帮助时保留，不复制业务库和密钥。

## 验收记录模板

```text
任务/attempt/日期：
对应设计版本、规则编号、评分证据编号：
施工通道、实际模型验证方式、会话标识：
起始 HEAD/相关文件摘要：
结束 HEAD/相关文件摘要：
允许范围与实际修改清单：
旧问题复现：
独立验证环境（数据库类型、测试服务、软件版本）：
案例 | 输入与操作 | 预期 | 实际 | 证据路径
执行命令、退出码、通过/失败/跳过/未运行项：
原成果、业务数据与修改范围检查：
用量/耗时/返工次数（获取不到则记未知）：
结论：accepted / rework / blocked
未解决项及其影响：
下一步：
验收人：Sol
```

代码 SHA、哈希与测试日志证明某个软件状态经过检查；不能单独证明现场业务真实。对外材料只能引用完成来源核对的结果。不要公开原始凭据、完整 DSN 或个人敏感信息。
