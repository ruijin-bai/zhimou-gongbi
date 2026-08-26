# QA 测试与体检报告 — 智眸·工笔

| 报告信息 | 内容 |
|---|---|
| 状态日期 | 2026-08-26 |
| 代码基线 | `main@d2f3c7ae48e9cdac27df7fc815d809a14b15b433` |
| 最新主分支 CI | GitHub Actions run `33012610791` |
| CI 结论 | `success` |
| Alembic head | `014_recognition_review_gate` |
| 当前阶段 | P0 证据完整性、问题动作级 RBAC、闭环审计与 Trusted AI 人工准入门禁均完成第一轮收口；下一阶段进入真实浏览器/弱网验收与异步治理 |

> 本报告以当前代码和自动化结果为事实基线。历史 QA、PRD 或阶段评估与本报告冲突时，以当前代码、`docs/CURRENT_STATE.md` 和本报告为准。

## 1. 最新自动化门禁

### 后端

主分支 CI 在 PostgreSQL 15 空库上依次执行：

```text
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m pytest -m "not live_api" -p no:cacheprovider
```

全部成功。当前迁移链已顺序执行至 `014_recognition_review_gate`；证据删除保护、问题 RBAC/全过程审计和 Trusted AI Gate 回归均进入测试集。

### 前端

```text
npm ci
npm run lint
npm run build
```

全部成功。当前 `npm run lint` 实际执行 TypeScript `tsc --noEmit`，即类型检查；生产构建同步通过。

## 2. 已完成的关键质量收口

| 项目 | 结果 | 当前规则 |
|---|---|---|
| 日报物理删除 | 通过 | 仅从未进入复核链路的 `draft` 可删除；`pending_review`、`submitted`、`returned` 均不可物理抹除 |
| 日报证据冻结 | 通过 | `pending_review/submitted` 禁止增删绑定影像；`returned` 可纠正证据后重新提交 |
| 引用影像删除保护 | 通过 | 影像一旦被日报或问题发现/整改/复查引用，即禁止物理删除 |
| 问题物理删除 | 通过 | 正常业务不再物理删除问题；登记错误使用 `voided` 作废并保留记录 |
| 问题动作级 RBAC | 通过 | 发现、派发、整改、复查、销项分别按 `discover/dispatch/rectify/review/close` 授权；销项同时要求 review + close |
| 问题全过程审计 | 通过 | 派发、整改启动、整改提交、复查、销项、作废均独立记录操作人和时间 |
| Trusted AI 状态 | 通过 | 识别结果持久化 `pending_review / confirmed / rejected`，并保存复核人、时间、说明 |
| Trusted AI 历史留痕 | 通过 | 确认、驳回、重新识别/编辑导致的旧确认撤销均写入操作日志 |
| AI 正式数据准入 | 通过 | AI 日报可先形成草稿；提交和批准均在后端硬检查关联 AI 结果已明确人工确认；待确认或驳回均阻断 |
| 人工编辑后撤销确认 | 通过 | 重新识别、重试、编辑识别文本均强制恢复 `pending_review`，不能沿用旧人工签名 |
| 手工日报不误伤 | 通过 | 手工日报不会仅因绑定一张待确认/已驳回识别影像而被 Trusted AI Gate 阻断 |
| PostgreSQL 迁移 | 通过 | `014_recognition_review_gate` 在 PostgreSQL 15 空库全量升级成功 |
| 前端可信状态 | 通过主体 | 识别工作台不再维护本地假确认布尔值，确认/驳回直接调用服务器并显示服务器状态 |

## 3. Trusted AI Gate 回归覆盖

新增测试明确验证：

1. AI 草稿即使普通 readiness 字段完整，只要识别结果尚未人工确认，正式门禁仍失败；
2. 人工确认后记录 `reviewed_by / reviewed_at / review_note`，门禁放行；
3. 重新识别/编辑结果后旧确认失效，再次阻断；
4. 驳回必须填写原因并持续阻断；
5. `confirm → review_reset → reject` 历史动作可从 `OperationLog` 还原；
6. 纯手工日报不因关联影像具有待确认 AI 结果而被误阻断。

PR #4 功能分支 CI 全绿后以 squash 进入主分支；合并后的 `main@d2f3c7ae` 又重新运行 CI，后端 PostgreSQL 迁移/测试与前端类型检查/build 均再次成功。

## 4. 当前已稳定的业务基础

- 多项目后端数据隔离与角色权限矩阵；
- Web / 手机 PWA 现场影像采集、GPS、时间、备注、弱网本地待传；
- 图片及短视频 AI 识别、任务审计、失败重试、服务器端人工确认/驳回；
- AI 建议→人工确认→正式日报的数据准入链；
- 日报模板、结构化数据、版本快照、完整性门禁、提交/退回/审批；
- 正式日报和现场证据的基本不可物理抹除约束；
- 问题发现→派发→整改→复查→销项/作废闭环及角色化审计；
- 周/月报、计划兑现、数据资产、异常看板和证据导出；
- PostgreSQL/Alembic 生产 schema 单一事实源。

## 5. 剩余 P1 质量缺口

| 缺口 | 当前事实 | 下一步验收 |
|---|---|---|
| 浏览器真实 E2E | 当前 CI 仍以 API/服务测试、迁移、类型检查和 build 为主 | Playwright 验证登录、项目切换、业务导航和关键业务黄金链 |
| 移动弱网/上传幂等 | IndexedDB 前台续传已实现，但真实断网恢复和服务端重复请求防重未自动验证 | 离线保存→恢复联网→只入库一次；失败可恢复、队列状态可追踪 |
| AI 异步任务 | `RecognitionJob` 仍是同步调用审计台账；视频/批量识别占用 HTTP 请求 | Worker + Redis、幂等、并发限制、超时与跨实例恢复 |
| Token 吊销/登录限流 | 当前为单进程内存状态 | Redis 或其他共享存储，多 worker/多实例一致 |
| 部署与灾备 | Compose/部署文件已具备，但未进入完整发布门禁 | Compose 冒烟、升级、备份恢复、TLS、容量与故障演练 |
| 安全/性能扫描 | 基础应用安全已做 | SAST、依赖漏洞、压力、上传容量和慢网性能基线 |
| 更强不可篡改 | 普通业务接口已不能删除正式证据，关键流程有留痕 | 可继续增加归档哈希/签名和数据库审计策略 |

## 6. 当前 CI 没有证明的事项

最新主分支 CI 全绿，但仍不能等同于完整生产验收。当前没有自动证明：

1. `live_api` 标记的真实运行态 HTTP 用例；
2. 真实 AI Key、供应商稳定性、限流和模型质量；
3. Chrome/Safari/Android/iOS 全流程 E2E；
4. 浏览器关闭或被系统回收后的移动数据恢复行为；
5. Docker Compose 真实升级、备份与恢复；
6. 多 worker/多实例部署；
7. 生产 TLS、真实域名、反向代理和 CORS 配置；
8. SAST、依赖漏洞、容量、性能和压力测试。

因此对外准确表述应为：**核心代码、PostgreSQL 全量迁移、后端隔离/业务回归、Trusted AI 人工准入、前端类型检查与生产构建均已通过自动化门禁；真实浏览器/移动端 E2E、灾备、异步与多实例能力仍在继续收口。**

## 7. 回退保障

安全锚点继续保留：

- `backup/2026-08-26-before-p0` → `6d4fb956161406c17a1491436df4451696664dce`；
- P0 squash → `c747d3594e78d83160731fd629fefb9d6c661dba`；
- Trusted AI Gate squash → `d2f3c7ae48e9cdac27df7fc815d809a14b15b433`。

`013_issue_audit` 与 `014_recognition_review_gate` 均主要新增列/索引/外键，没有删除或改写已有业务列。出现应用问题时，可以优先 revert 对应功能提交，旧代码忽略新增列；如确需数据库完全恢复，再按 Alembic 顺序 downgrade。

## 8. 下一轮 QA 顺序

1. **Playwright 浏览器关键业务 E2E**；
2. **移动弱网/续传 E2E + 上传幂等**；
3. **Redis + AI Worker** 后补任务幂等、并发、超时、重试测试；
4. Compose 冒烟、备份恢复、安全与性能门禁；
5. 两项目 × 五角色继续扩展页面/API 反向授权场景。

当前实现事实与完整缺口清单见 `docs/CURRENT_STATE.md`。
