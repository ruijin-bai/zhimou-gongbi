# 智眸·工笔 项目全检报告（产品设计评价 + 代码审查 + 安全审计）

**日期**：2026-07-18
**场景**：产品设计评价 + 代码审查 + 安全审计（多成员协作全检）
**参与成员**：产品评审员（gstack-product-reviewer） · 安全官（gstack-security-officer）

---

## 📌 TL;DR（执行摘要）

- 整体结论：🟡 有条件通过（"参赛演示级"，距生产级有明显差距，但核心闭环完整、基础脚手架扎实）
- 阻塞项数量：**3 个高危项**（默认 JWT 密钥可伪造、种子弱口令、跨项目/导出越权）构成"管理员沦陷 + 跨项目数据泄露"高危链，须优先闭环
- 产品设计层面另有 **2 处"伪真实"硬伤**（AI 静默降级伪造高置信度、看板 KPI 是日志条数×常数）直接违背 PRD"真实 AI 识别/真实聚合"主张，评委一问便穿
- 下一步：先闭环 P0 安全三项 + 修"伪真实"两项；再做文档对齐与隔离补全，最后硬化生产配置与 LLM 输出治理

---

## 🎯 核心结论卡片

| 项目 | 内容 |
|------|------|
| Go / No-Go | 🟡 条件 Go（修完 P0 三项与安全高危链后可参赛演示；生产级上线需补 P1/P2） |
| 严重度分布 | 🔴 5（含设计 2 + 安全 2 + 隔离 1） / 🟠 10 / 🟡 9 / 🟢 4 |
| 关键行动项 | 9 条（P0×3 / P1×4 / P2×2） |
| 建议负责人 | 后端工程师（安全+隔离）、前端工程师（token/路由守卫）、产品+文档（对齐与 BOQ 取舍） |

---

## 1. 各成员核心结论

### 🔍 产品评审员（产品设计评价 + 代码审查）
- **核心判断**：核心闭环（影像→AI 识别→日报→复核→周月报→看板→溯源）完整，生产级脚手架（Docker/JWT/RBAC/多项目隔离/审计/可配置模型）扎实，差异化亮点清晰，具备争一等奖基础。但存在三处硬伤拉低"生产级/真实 AI"可信度：①AI 识别在调用失败/无 Key 时**静默降级规则引擎并赋 0.75–0.92 置信度**，违反 PRD P0-09"不自动降级"且伪造高仿真数据；②看板"人员/机械/进度"KPI 是日志条数×常数（×8/×2/×10）的**伪造值**；③文档集严重滞后且自相矛盾。建议"做深不做宽"。
- **关键建议**：修 AI 信任边界（去静默降级，demo 模式显式开关）；看板指标去伪造（解析真实文本或显式标"估算"）；文档与代码对齐 + BOQ 模块取舍；补齐多项目隔离缺口；生产配置硬化；统一项目归属数据源 + 前端路由级角色守卫。
- **代码审查严重度分布**：🔴 3 / 🟠 8 / 🟡 7。正面项：文件路径穿越已缓解、images/daily-logs/dashboard 隔离已后端强制、前端全仓无 dangerouslySetInnerHTML、system_config 读取已脱敏、alembic 增量迁移齐全。

### 🛡️ 安全官（OWASP Top 10 + STRIDE 审计）
- **核心判断**：当前为"参赛演示级"，距生产级在安全配置、密钥管理、访问控制一致性、LLM 输出治理上有明显差距。F-01/F-02/F-03 构成可直接导致管理员沦陷/跨项目数据泄露的高危链。已通过 `git check-ignore` 主动验证：`.env`/`.db`/`uploads` 实际被上层 `.gitignore` 排除未入库（纠正了一处初始误报），但**仓库根/backend/frontend 均无 `.dockerignore`**，镜像构建仍会把 `.env`/`zhimou.db` 烤进层。
- **关键建议**：P0 立即改默认 JWT 密钥为强随机且强制注入、下线/强改种子默认口令、补 export 与跨项目端点 `assert_project_access`、加 `.dockerignore` 改密钥挂载；P1 移除 JWT 入 URL、AI_API_BASE_URL 白名单+禁重定向、AI Key 加密存储、reportlab 转义、登录限流锁号、关 DEBUG 与 /docs；P2 JWT 撤销/刷新、上传魔数+流式+扫描、安全头+CSP、依赖锁定、容器降权、AI 输出校验。

---

## 2. 综合审查发现（去重合并后按严重度排序）

### 威胁建模 (STRIDE) 速览
- **Spoofing**：默认 JWT 密钥公开 → 可伪造任意用户令牌；种子默认口令直取管理员；JWT 经 URL 泄露后被冒用
- **Tampering**：reportlab 文本未转义（XML 注入）；LLM 输出未净化即落库/导出；上传无内容签名
- **Repudiation**：审计仅覆盖日报操作，登录/越权/配置变更无审计；JWT 无 jti/撤销难追溯
- **InfoDisclosure**：导出越权读任意项目；JWT 入 URL；AI Key 明文入库；DEBUG 把 SQL 写日志；/health 暴露配置；镜像含 .env/.db
- **DoS**：登录无限流；上传全量读内存；reportlab 非法 XML→500；批量识别无上限
- **EoP**：默认密钥伪 admin；跨项目端点写操作无项目校验；admin 设 AI_API_BASE_URL→SSRF

### OWASP Top 10 (2021) 命中：A01 访问控制✅ / A02 加密失效✅ / A05 安全配置✅ / A07 身份鉴别✅ / A10 SSRF✅；A03 注入(部分) / A04 不安全设计(部分) / A06 组件(部分) / A08 完整性(部分) / A09 日志监控(部分)

| # | 严重度 | 类别 | 位置 | 问题描述 | 建议 | 来源成员 |
|---|--------|------|------|---------|------|---------|
| 1 | 🔴 | 安全/设计 | config.py:36 · .env.example:21 · docker-compose.yml:21 | 默认 JWT 密钥 `zhimou_gongbi_secret_key_2026` 可伪造，部署不改即任何人可签发 admin 令牌 | 强随机密钥从环境变量强制注入、缺失即启动失败、代码与示例移除默认值 | 安全官 |
| 2 | 🔴 | 安全 | seed.py:27-33 + Docker CMD | 种子默认弱口令（admin/admin123 等）自动入库，直取管理员 | 首次启动强制改密/随机化；生产禁用 seed 自动建演示账号；提供一次性初始化管理员流程 | 安全官 |
| 3 | 🔴 | 设计/LLM信任 | recognition_service.py:56-63 · ai/factory.py:22-29 | AI 调用失败/无 Key 时**静默降级规则引擎并赋 0.75–0.92 置信度**，伪造高仿真数据，违反 PRD P0-09"不自动降级" | 无 Key/失败明错提示；规则引擎仅作显式 demo 开关且 source 清晰标注 | 产品评审员 |
| 4 | 🔴 | 正确性/数据 | dashboard_service.py:76,144,167-168 | 看板人员/机械/进度 KPI = 日志条数×常数(8/2/10)，非真实聚合，与"真实聚合"主张矛盾 | 解析 daily_logs 真实字段或明确标"估算" | 产品评审员 |
| 5 | 🔴 | 安全/访问控制 | api/export.py · export_service.py | 导出端点仅 `get_current_user`，按 id 直取无 `assert_project_access`（IDOR），任意用户可读任意项目数据 | 导出前按 project_id 调 `assert_project_access` | 安全官（产品评审员协同标注） |
| 6 | 🟠 | 安全/配置 | backend/frontend 无 .dockerignore | Dockerfile `COPY . .` 把 `.env`(真密钥)/`zhimou.db`(全库)/`uploads`/`uvicorn.log` 烤进镜像层 | 加 .dockerignore；改密钥挂载/Secret；DB 用独立卷不进构建上下文 | 安全官 |
| 7 | 🟠 | 安全/访问控制 | api/reports.py:36-44,99-107 · api/daily_logs.py:125-145 · api/recognition.py:54-63 | 跨项目写操作缺项目校验：周月报 generate/submit、日报 approve/return、识别结果 PATCH 均无 `assert_project_access` | 统一在 service/route 调 `assert_project_access` 或 require_permission+项目归属双重校验 | 安全官（产品评审员协同标注） |
| 8 | 🟠 | 安全/泄露 | dependencies.py:63-76 · frontend images.ts:43-50 · ImageDrawer.tsx | JWT 经 `?t=` 进入 URL（图片 src/window.open），泄露到日志/历史/Referer；前端存 localStorage | 图片改 fetch+Blob URL 带 Authorization；移除 query 回退或仅限内部调用 | 安全官（产品评审员协同标注） |
| 9 | 🟠 | 安全/SSRF | api/system_config.py · jiaorong_provider.py:67-93 | admin 可设任意 `AI_API_BASE_URL`，未做协议/主机白名单，provider 服务端 POST 且跟随重定向 → SSRF（含内网/元数据） | 协议(https)+主机白名单（仅官方域名）；禁用重定向或限制 | 安全官 |
| 10 | 🟠 | 安全/密钥 | models/system_config.py:18 · system_config_service.py | AI API Key 明文存 DB 文本列、运行时载入 settings，库被拖即泄露 | 加密落库(Fernet)或仅存引用；GET 已脱敏(好)，存与读需加密 | 安全官（产品评审员协同标注） |
| 11 | 🟠 | 安全/注入 | export_service.py:131 | PDF 导出把 AI/人工文本直接拼 reportlab Paragraph XML 未转义（含 `<`、`&` 崩溃或注入） | 用 xml.sax.saxutils.escape 包裹 value | 产品评审员 / 安全官 |
| 12 | 🟠 | 安全/ZipSlip | export_service.py:233 | ZIP 用原始 original_filename 作条目名，含 `../` 可写出预期目录 | 净化条目名（basename + 禁 `../`） | 产品评审员 |
| 13 | 🟠 | 正确性/隔离 | api/images.py:71 | 上传用废弃 user.project_id(标量)，RBAC 用 user_project_link，标量常 NULL 致技术员上传报错/漂移 | 统一以 user_project_link 为准 | 产品评审员 |
| 14 | 🟡 | 安全/DoS | images.py:79 · image_service.py:75-77 | 上传先全量读内存再校验大小；仅按扩展名校验无 MIME/魔数/扫描 | 校验 MIME+魔数、流式写入边读边限大小、可选 ClamAV | 安全官 |
| 15 | 🟡 | 安全/配置 | .env:4 DEBUG=true → database.echo=True | 生产 DEBUG 把全量 SQL（含数据）写入 uvicorn.log | 生产 DEBUG=false；日志脱敏 | 安全官 |
| 16 | 🟡 | 安全/身份 | security.py · auth.py | JWT 无 jti/撤销、24h 有效期、无刷新轮换、退出不失效 | 短时效 access+refresh 轮换；服务端黑名单/版本号 | 安全官 |
| 17 | 🟡 | 安全/头 | nginx.conf · main.py | 缺 CSP/X-Frame-Options/X-Content-Type-Options/Referrer-Policy/HSTS | nginx 加上述头；SPA nonce-CSP；HSTS 配 TLS | 安全官 |
| 18 | 🟡 | 供应链 | requirements.txt 全 `>=` | 依赖未锁版本/hash，不可复现、CVE 难查 | 固定精确版本+hash；pip-audit/pip-compile；CI 扫描 | 安全官 |
| 19 | 🟡 | 安全/容器 | Dockerfile/compose 无 USER | 容器 root 运行、Postgres 5432 暴露宿主机、默认口令 zhimou123 | 非 root 用户降权、DB 不暴露宿主机端口、强口令/Secret | 安全官 |
| 20 | 🟡 | 设计/正确性 | 多文件 datetime.utcnow() 与 tz-aware 混用 | TZ 一致性隐患（main.py:87、image_service:87、models、daily_log_service:231） | 统一 timezone-aware | 产品评审员 |
| 21 | 🟡 | 一致性 | 后端无 RequestValidationError 处理器 · frontend client.ts | Pydantic 422 用原生 {detail} 破坏 {code,message,data} 统一契约 | 注册统一异常处理器 | 产品评审员 |
| 22 | 🟡 | 安全/前端 | App.tsx 无路由级角色守卫 | 技术员可直访 /settings/*（仅后端 403 兜底） | 加路由守卫纵深防御 | 产品评审员 / 安全官 |
| 23 | 🟡 | 设计/数据 | image_service._image_to_dict | API 响应泄露服务器文件系统路径 file_path/thumbnail_path | 仅返回 id，前端用 /getFileUrl | 产品评审员 |
| 24 | 🟡 | 设计/聚合 | report_service.py:81,93,77-79 | 周月报聚合弱：next_week_plan 仅取最后一天、set() 去重丢序 | 语义化聚合 | 产品评审员 |
| 25 | 🟡 | 性能 | list_daily_logs/report/dashboard | N+1、无分页、dashboard 逐工点循环查 | 批量聚合/分页 | 产品评审员 |
| 26 | 🟡 | 文档 | docs/ARCHITECTURE.md · PRD*.md · QA_REPORT.md | 文档严重滞后且自相矛盾（ARCHITECTURE 写 10 表/单项目，代码已 13+表/多项目/规则引擎/系统配置；QA 报告称 45/45 通过却只认 10 表） | 文档与代码对齐；明确 BOQ 模块取舍（二期或砍） | 产品评审员 |
| 27 | 🟢 | 安全/信息 | api/health.py | /health 公开返回 api_key_configured/provider 等配置状态 | 改为仅内部/鉴权或仅返回 status | 安全官 |
| 28 | 🟢 | 安全/枚举 | auth_service.login:24 | 用户不存在短路 → 登录时序用户枚举 | 统一"用户名或密码错误"延时 | 安全官 |
| 29 | 🟢 | 安全/前端 | store/AuthContext.tsx:31 | JSON.parse(storedUser) 未包 try/catch | 降级处理 | 安全官 |
| 30 | 🟢 | 安全/CORS | main.py:69-75 | allow_credentials=True + methods/headers=["*"]，当前 origins 固定可接受，若未来含 * 将失效 | 显式列举 origins | 安全官 |

---

## ✅ 行动清单（优化方向，按优先级）

| # | 行动 | 负责方 | 紧急度 | 期望完成 |
|---|------|--------|--------|---------|
| 1 | 修 AI 信任边界：去掉静默降级，无 Key/失败明错；规则引擎仅作显式 demo 开关且 source 标注清晰 | 后端 | P0 | 评审前必改 |
| 2 | 看板 KPI 去伪造：解析 daily_logs 真实人员/机械文本或显式标"估算" | 后端 | P0 | 评审前必改 |
| 3 | 改默认 JWT 密钥为强随机并强制环境变量注入（缺失即启动失败），代码/示例移除默认值；下线种子弱口令（强制改密/随机化、生产禁自动建演示账号） | 后端/运维 | P0 | 立即 |
| 4 | 补访问控制：export/reports generate+submit/daily_logs approve+return/recognition PATCH 统一加 `assert_project_access` | 后端 | P0 | 立即 |
| 5 | 加 `.dockerignore`（.env/*.db/uploads/uvicorn.log/venv），改用密钥挂载/Secret，DB 独立卷 | 运维 | P1 | 本周 |
| 6 | 移除 JWT 入 URL（图片改 fetch+Blob+Authorization）；AI_API_BASE_URL 加协议/主机白名单并禁重定向；AI Key 加密落库 | 前后端 | P1 | 本周 |
| 7 | reportlab 文本 escape 转义；登录限流+锁号；生产关 DEBUG 与 /docs、/redoc | 后端 | P1 | 本周 |
| 8 | 文档与代码对齐（ARCHITECTURE/PRD/QA 同步到当前 13+表/多项目/规则引擎/系统配置）；明确 BOQ 模块取舍 | 产品+文档 | P1 | 本周 |
| 9 | JWT 撤销/刷新轮换、上传 MIME+魔数+流式+扫描、安全响应头+CSP、依赖锁定+pip-audit、容器降权+DB 不暴露、AI 输出字段校验、前端路由守卫 | 前后端/运维 | P2 | 迭代 |

---

## ⚠️ 待完善 / 已知局限

- 代码审查采用"代表性抽样 + 关键路径精读"，未对 40k+ 文件（含依赖）逐行全扫；后端精读 29 个核心文件、前端抽样关键组件。
- 安全审计为源码静态 + 主动验证（git 核查），**未运行外部 LLM、未做渗透/破坏性行为**；SSRF、注入等为理论+代码证据判定。
- 依赖 CVE（A06）因无 lock 文件无法静态确认，需 `pip-audit` 实测。
- 性能项（N+1/无分页）未做压测，依据代码路径判断。
- BOQ 产值模块（新增 4 表 + xlsx 解析）代码尚未实现，本次未评其完整度，建议产品层面明确取舍。

---

## 📚 成员产出索引

- gstack-product-reviewer（产品评审员）原始产出：产品设计评价（核心判断 + 6 条优化方向）+ 代码审查（🔴3/🟠8/🟡7，含 review skill 7 子审查员框架，Top 发现覆盖降级伪造、KPI 伪造、ZipSlip、PDF 注入、隔离缺口、明文 Key、JWT 入 URL、废弃 project_id、PATCH 越权、TZ/契约/守卫/路径泄露/聚合弱/性能/文档滞后）
- gstack-security-officer（安全官）原始产出：STRIDE 六类威胁建模 + OWASP Top 10(2021) 检查表 + 综合发现 F-01~F-22（含 git 主动验证纠正误报：.env/.db 已被 .gitignore 排除未入库，但缺 .dockerignore 仍烤入镜像）+ P0/P1/P2 修复路线图

---

> 本报告由软件工坊 AI 协作生成，关键决策请由工程负责人（白总/后端负责人）复核。
