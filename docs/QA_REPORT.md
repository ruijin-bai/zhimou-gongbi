# QA 测试与体检报告 — 智眸·工笔

| 报告信息 | 内容 |
|---|---|
| 状态日期 | 2026-08-26 |
| 代码基线 | `main@d7a2793b6ae5bc2c3d8af2c0fe726079cd520f48` |
| 主分支普通 CI | GitHub Actions run `33014972473` — `success` |
| 主分支 Browser E2E | GitHub Actions run `33014972517` — `success` |
| Alembic head | `014_recognition_review_gate` |
| 当前阶段 | P0 证据完整性、问题动作级 RBAC、Trusted AI 人工准入与第一层 production-like 浏览器发布门禁均完成；下一阶段进入移动弱网、灾备、异步与多实例治理 |

> 本报告以当前代码和自动化结果为事实基线。历史 QA、PRD 或阶段评估与本报告冲突时，以当前代码、`docs/CURRENT_STATE.md` 和本报告为准。

## 1. 当前自动化发布门禁

### 1.1 普通 CI

后端在 PostgreSQL 15 上执行：

```text
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m pytest -m "not live_api" -p no:cacheprovider
```

前端执行：

```text
npm ci
npm run lint
npm run build
```

`main@d7a2793b` 合并后的 run `33014972473` 中，PostgreSQL 全量迁移、后端隔离/业务回归、前端 TypeScript 检查和生产 build 均再次通过。

### 1.2 Production-like Browser E2E

新增独立 `Browser E2E` 工作流，不复用单元测试数据库，真实执行：

1. Docker Compose build frontend + backend；
2. 启动 PostgreSQL 15；
3. 空库执行 Alembic `001_full → 014_recognition_review_gate`；
4. CI 显式 seed 固定测试账号；
5. backend/frontend health check；
6. 安装 Chromium；
7. Playwright 从真实页面执行发布级浏览器测试；
8. 失败打印 Compose 日志；
9. 无论成败清理容器和 volume。

`main@d7a2793b` 的 run `33014972517` 已完整 `success`，不是仅在 PR 分支通过。

## 2. Browser E2E 当前覆盖

| 场景 | 结果 | 验证点 |
|---|---|---|
| 管理员登录 | 通过 | 从 `/login` 登录并进入 `/dashboard` |
| 管理员项目切换 | 通过 | 项目选择器可用且存在多个可选项目 |
| 核心页面烟测 | 通过 | `/images`、`/records`、`/issues`、`/data-assets`、`/project-config`、`/settings/users` 可加载，`main` 非空且无捕获到的 page error |
| 管理员退出 | 通过 | 用户菜单退出后回到 `/login` |
| 技术员项目锁定 | 通过 | technician 的项目选择器不可切换 |
| 技术员管理员路由守卫 | 通过 | 直接访问 `/settings/users` 被重定向至 `/dashboard` |
| 错误密码 | 通过 | 登录接口必须返回 HTTP 401、页面仍停留 `/login`、错误 alert 可见 |
| 生产形态启动 | 通过 | PostgreSQL + backend + frontend 从空环境 build/start/seed/health 全部成功 |

当前 E2E **不调用真实 AI Key**，用于验证发布代码和生产形态栈本身，不把供应商网络/额度波动混入发布门禁。

## 3. 本轮 E2E 实际发现并修复的生产缺陷

第一次真实 Compose 启动并没有进入浏览器测试，而是在 PostgreSQL seed 阶段失败：

```text
can't subtract offset-naive and offset-aware datetimes
```

根因：历史数据库 schema 的普通 `DateTime` 对应 `TIMESTAMP WITHOUT TIME ZONE`，但部分 ORM 默认值/API 输入可能产生 timezone-aware datetime。SQLite 和原有服务级测试未把这一生产启动路径暴露出来。

修复后数据库时间口径为：

- 普通数据库 DateTime：**UTC 语义、naive 持久化**；
- ORM 默认值使用统一 `utcnow_naive`；
- `before_flush` 对写入 `DateTime(timezone=False)` 的 aware datetime 自动转换为 UTC-naive；
- flush 仅检查已载入属性，不主动触发懒加载；
- JWT/安全过期时间继续使用 timezone-aware datetime；
- **没有新增 Alembic migration**，head 仍为 014。

真实 production-like Compose 后续从空库成功完成 001→014、seed、健康检查和浏览器测试，证明该启动缺陷已经进入自动化回归门禁。

## 4. 已完成的关键质量收口

| 项目 | 结果 | 当前规则 |
|---|---|---|
| 日报物理删除 | 通过 | 仅从未进入复核链路的 `draft` 可删除；`pending_review`、`submitted`、`returned` 均不可物理抹除 |
| 日报证据冻结 | 通过 | `pending_review/submitted` 禁止增删绑定影像；`returned` 可纠正证据后重新提交 |
| 引用影像删除保护 | 通过 | 被日报或问题发现/整改/复查引用后禁止物理删除 |
| 问题物理删除 | 通过 | 登记错误使用 `voided` 作废并保留记录 |
| 问题动作级 RBAC | 通过 | 发现、派发、整改、复查、销项按 `discover/dispatch/rectify/review/close` 授权 |
| 问题全过程审计 | 通过 | 派发、整改启动、整改提交、复查、销项、作废独立记录操作人和时间 |
| Trusted AI 状态 | 通过 | `pending_review / confirmed / rejected` 持久化并保存复核人、时间、说明 |
| Trusted AI 历史留痕 | 通过 | 确认、驳回、重新识别/编辑导致的旧确认撤销均写入操作日志 |
| AI 正式数据准入 | 通过 | AI 日报可先形成草稿；提交和批准均在后端硬检查已人工确认 |
| 人工编辑后撤销确认 | 通过 | 重新识别、重试、编辑识别文本均恢复 `pending_review` |
| PostgreSQL 全量迁移 | 通过 | 普通 CI 与 production-like Compose 均从空库升级至 014 |
| PostgreSQL 真实启动/seed | 通过 | 已进入 Browser E2E 自动门禁 |
| 前端类型/构建 | 通过 | `tsc --noEmit` + Vite production build |
| Chromium 发布烟测 | 通过 | 登录、权限、项目上下文、核心页面、退出、错误登录均已自动验证 |

## 5. Trusted AI Gate 回归覆盖

后端自动化明确验证：

1. AI 草稿即使普通 readiness 字段完整，只要识别结果尚未人工确认，正式门禁仍失败；
2. 人工确认后记录 `reviewed_by / reviewed_at / review_note`，门禁放行；
3. 重新识别/编辑结果后旧确认失效，再次阻断；
4. 驳回必须填写原因并持续阻断；
5. `confirm → review_reset → reject` 历史动作可从 `OperationLog` 还原；
6. 纯手工日报不因关联影像具有待确认 AI 结果而被误阻断。

## 6. 剩余 P1 质量缺口

| 缺口 | 当前事实 | 下一步验收 |
|---|---|---|
| 移动弱网/上传幂等 | IndexedDB 前台续传已实现，但真实断网恢复和服务端重复请求防重未自动验证 | 离线保存→恢复联网→只入库一次；失败可恢复、队列状态可追踪 |
| 浏览器完整黄金链 | 当前 Playwright 是发布级登录/权限/核心页烟测 | 真实影像上传→识别→确认→日报提交/审批→问题整改/销项 |
| AI 异步任务 | `RecognitionJob` 仍是同步调用审计台账 | Worker + Redis、幂等、并发限制、超时与跨实例恢复 |
| Token 吊销/登录限流 | 当前为单进程内存状态 | Redis 或其他共享存储，多 worker/多实例一致 |
| 备份/恢复与升级 | Compose 从空库启动已验证，但灾备尚未验证 | 数据库备份→恢复→启动→关键数据一致；升级/回退演练 |
| 安全依赖 | 本轮 `npm ci` 报告 7 个漏洞：4 moderate、3 high | 逐项审计影响、升级依赖并加入依赖扫描门禁；禁止盲目 `npm audit fix --force` |
| 前端性能 | Vite 主 bundle 约 1.85 MB minified / 605 KB gzip | 路由 lazy split、依赖拆分、首屏性能基线 |
| 移动存储治理 | IndexedDB 原始 Blob 尚无显式容量/过期策略 | 配额、清理、存储不足场景 |
| 更强不可篡改 | 普通业务接口已不能删除正式证据，关键流程有留痕 | 归档哈希/签名、数据库审计策略 |

## 7. 当前自动化仍没有证明的事项

当前 `main` 的普通 CI + Browser E2E 双绿，但仍不等同完整生产验收，尚未自动证明：

1. 真实 AI Key、供应商稳定性、限流和模型质量；
2. 完整影像→AI→日报→审批→问题销项浏览器黄金链；
3. Android/iOS/Safari 弱网和页面被系统回收后的恢复行为；
4. 上传请求在网络不确定情况下的服务端幂等；
5. 生产数据库备份、恢复与升级回退；
6. 多 worker/多实例共享状态；
7. 生产 TLS、真实域名、反向代理和最终 CORS 配置；
8. SAST、完整依赖漏洞门禁、容量和压力测试。

因此当前对外准确表述应为：**核心业务代码、PostgreSQL 全量迁移、Trusted AI 人工准入、证据/RBAC 回归、前端生产构建，以及 production-like Docker Compose + Chromium 发布级烟测均已通过自动化门禁；移动弱网、灾备、异步、多实例和完整业务黄金链仍在继续收口。**

## 8. 回退保障

安全锚点继续保留：

- `backup/2026-08-26-before-p0` → `6d4fb956161406c17a1491436df4451696664dce`；
- P0 squash → `c747d3594e78d83160731fd629fefb9d6c661dba`；
- Trusted AI Gate squash → `d2f3c7ae48e9cdac27df7fc815d809a14b15b433`；
- Production-like Browser Release Gate squash → `d7a2793b6ae5bc2c3d8af2c0fe726079cd520f48`。

PR #6 没有新增数据库迁移，因此若该轮时间归一化或 E2E 基础设施引入应用问题，可优先 revert `d7a2793b...`；Alembic 仍保持 `014_recognition_review_gate`，不需要为该轮执行数据库 downgrade。

## 9. 下一轮 QA 顺序

1. **移动弱网/续传 E2E + 上传幂等**；
2. **备份恢复 + 升级/回退演练**；
3. **Redis + AI Worker** 的任务幂等、并发、超时、重试测试；
4. 依赖漏洞/SAST、容量和性能门禁；
5. Chromium 完整业务黄金链 + 两项目 × 五角色反向授权扩展。

当前实现事实与完整缺口清单见 `docs/CURRENT_STATE.md`。
