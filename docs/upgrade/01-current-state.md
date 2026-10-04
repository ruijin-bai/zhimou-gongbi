# 现状审计与需求追踪

返回 [审批入口](00-review.md)。本审计于2026-10-04启动、2026-10-05完成，是本轮证据快照，不作为后续滚动状态表。

设计方向已按用户后续纠正更新：强制现场举证是待消除的负担，人员填报和现有复核才是日常基础。下文对旧代码照片门槛的描述是审计事实，不是要求未来保留；R表中的后台追溯不增加用户填写步骤。

## 1 核查基准与边界

- 仓库：`D:\桌面\CHEC\竞赛\人工智能+竞赛\作品开发\智眸工笔_Codex`。
- 基准 HEAD：`64b12b99573c1736c79d2ca6876bc800e77a001f`；开始分支 `codex/owner-task-evidence-story`；工作区干净。文档分支 `codex/astra-upgrade-design-20261004` 从该 HEAD 创建。
- 本机 `origin/main`：`f76147896c288d2a386c4ce3c10b8ce87a9b5ea6`；本地领先2提交，含 `d29702d` 源码保存和 `64b12b9` 规则更新。首次 `git ls-remote origin refs/heads/main` 受限网络连接失败，随后获工具许可只读复核远端main仍为上述f761478，与本机缓存一致；源码基准比远端领先2提交。未 fetch/push/merge。
- 附件 SHA256：`51C99AF118201C07EEBB20B23FE750C008FC978B16A16936AE39E6C0C6E16CE5`。完整阅读任务书和末尾11项原始讨论；执行授权来自本轮用户请求，截止规划。
- 先读 docs/README、CURRENT、STATUS、PRD、ARCHITECTURE、协作规范、手机采集、领域契约、P6计量决策和走查安全规则；旧契约有历史“待建”和旧迁移头，不据此重复建设。
- 3111前端、8111 `/api/v1/health/readiness` 本轮 HTTP200，后端回包 ready/app ok/db ok。只探健康，未登录真实业务账号，未读 .env、业务库或原上传资料。数据库业务内容和当前真实模型配置未核查。
- 源码迁移到046系列；当前实际库版本仅有历史CURRENT记录，本轮健康接口不证明迁移版本。服务在线不等于运行代码逐字节匹配HEAD；前端页面是3111当前服务。

## 2 本轮运行证据

| 核查 | 实际结果与限制 |
|---|---|
| 后端定向隔离测试 | `test_resource_aggregate.py`、`test_daily_log_readiness.py`、`test_report_mainline_ledger.py`、`test_p6_snapshot_protection.py` 合计44 passed（10.65秒）。内存库/临时夹具，禁demo与outbox；首次缺测试JWT导致收集失败，第二次只生成进程内测试随机值后通过。未读实际密钥。 |
| 390px独立手机入口 | 原 `frontend/tests/mobileDailyLog.e2e.mjs` 复制到忽略的 `output/playwright/astra-plan-20261004/mobile-replay.mjs`，仅改3111地址、playwright本地导入与截图；选择首条用例。1 passed：草稿→提交→退回→更正→批准只读。所有API合成拦截，service worker关闭，不证明后台集成、真机或弱网。截图已查看。 |
| 桌面/390px全岗位主线 | `node tools/e2e/product-mainline-workflow.mjs`：0/2 passed；两条均等待“从影像库选择”隐藏超时。已保存失败页面文本、截图与逐请求结果。至少前一份日报→独立批准→管理决定已执行到合成接收器；第二份日报绑定处停止。不能将历史通过复述为本次通过。 |
| 前端定向单测 | `dailyLogDraft`、`p6TaskContract`、`queuePolicy`、`reportSources`：41通过，1测试文件失败。P6文件6个断言通过后，Vite异步PostCSS加载缺 `@alloc/quick-lru` 导致文件失败；不能记为全绿。 |
| 周工具 | `node src/utils/_week_range_test.mjs` 7例及ReportPage守卫通过；周日、跨月、跨年均周一至周日。后端helper同样返回2026-09-28~10-04。 |
| 类型/构建 | npx调用未能解析本地bin并尝试访问registry被拒；改用 `node node_modules/typescript/bin/tsc --noEmit`，退出0通过。完整构建本轮未运行，保留基线依赖缺失。不能用组合命令最终退出0掩盖前项失败。 |
| 机械与零值反例 | 直接调用现有纯函数：同日同设备两日报→total_shifts=2、days=2；一条文字台数1加另一日数值台数2→total_shifts=1、fallback_days=1；人数0→None。复现的是代码语义缺陷，不是真实设备统计。 |

本机详细回执在 `output/playwright/product-mainline/2026-10-04T22-44-30-074Z/` 与 `output/playwright/astra-plan-20261004/`（忽略目录）；交接所需摘要已写在本包，Sol不得依赖这些本机文件必然存在。无真实项目完整用户耗时实测。

可携带材料：[本轮回执摘要](evidence/audit-summary.json)、[390px人工日报实际截图](evidence/mobile-filled.png)。截图为合成数据，展示当前表单负担，不是新设计原型或真实现场。

失败回执进一步核对：第二份10/02日报绑定请求实际发送 `synthetic-evidence-image`，接收器期望 `synthetic-evidence-image-2`，触发fixture_assertion后请求被阻断，对话框未关闭。脚本 `product-mainline-workflow.mjs:141` 使用图片列表 `.first()` 点击，GET /images合成接收器也未完整按日期过滤。此证据把故障限定到“选图/筛选/合成列表与断言契约”，还不能直接归罪生产后端；U01须核对脚本选择器与页面候选是否符合日期/部位范围，不能删除该断言放行。

## 3 核心链路状态与代码证据

下表路径均以仓库根为起点；F=`zhimou_gongbi/frontend`，B=`zhimou_gongbi/backend`。现有路径可搜索定位，设计新增另见06。

| 能力 | 判定 | 实际依据、可复用部分与缺口 |
|---|---|---|
| 手机人工日报/离线影像 | 已实现且局部可用；目标部分实现 | F/src/mobile/MobileApp.tsx、MobileDailyLog.tsx、offlineQueue.ts、queuePolicy.ts：默认采集页先项目/分项/文件，人工日报需分项与任务；影像IndexedDB，日报localStorage；1条合成UI通过。没有已接通的文本语义/ASR上报链。 |
| 日报提交与审批 | 已实现且隔离测试可用，但与新定位冲突 | B/app/services/daily_log_service.py `_readiness_missing`（约246行）要求工序、完成情况、人数、机械台数、数量或比例、单位、至少1张图；MobileDailyLog提交按钮也禁无图。需版本化场景政策，不能仅改UI。 |
| 稳定任务/账本 | 已实现；可复用 | B/app/models/fact_ledger.py WorkTask/ActualEntry/TaskPlanMapping；services/fact_ledger_service.py、ledger_statistics_service.py：release_key、来源修订、冲正替代、单价/币种快照、按来源分组。非第二套日报自由加总。 |
| P6接入和关联 | 已实现；算法部分实现 | B/app/utils/xer_parser.py、services/p6_service.py、p6_ledger_service.py、p6_network_service.py；models/p6.py：XER批次/关系/日历原始出处、浮时与数据日期；任务分配显式版本。p6_ledger_service让正式percent_gap/forecast_finish保持空，线性值单列参考。无权威过程曲线与解码工作日历。 |
| BOQ与计价 | 部分实现 | B/app/services/boq_service.py：Excel→workpoints，含编码层级推断，不能保证任意莱基BOQ原格式可直接导入；WorkTask单价/币种/price_basis与TaskConfigurationService配置历史可复用。没有本方案的有效期价格构成与多对多单位规则。 |
| 项目/角色 | 已实现；本轮源码核查 | B/app/core/permissions.py ROLE_PERMISSIONS/项目范围助手、api/fact_ledger.py；F/src/App.tsx角色路由。LOT1/LOT2须两个project_id；现有manager有写权，“领导首页”不是只读领导角色。Project无项目时区字段。新接口也必须服务端鉴权。 |
| 角色工作台/导航 | 已实现；需减负整合 | F/src/pages/DashboardPage.tsx按technician/project_manager/manager/documenter分配field/review/exec/delivery，admin可切；components/home已有四首页。App.tsx已归集/project-control且保留旧别名，不能说工作台或导航从未做过。跨页事实证据已有返回上下文。 |
| AI观察与报告叙述 | 部分实现；真实效果无法核实 | B/app/models/ai_observation.py job_id固定依赖recognition_jobs；services/ai_observation_service.py字段确认/引用；ai_narrative_service.py仅用冻结fact_id/measurement_id，失败保留人工稿；app/ai/factory.py已有provider。需新增文本作业形状，不能伪造image job。真实模型未调用。 |
| 安全/质量闭环 | 人工流程已实现；自动识别效果无法核实 | B/app/models/issue.py及api/issues.py、F/src/pages/IssueManagePage.tsx、components/issue-warning/IssueClosureDialog.tsx；派发、实施、独立复查、退回/重开可复用。图像只提供候选线索，不能判断“现场安全”。 |
| 固定周月报与导出 | 已实现，但存在口径缺陷 | B/app/services/report_service.py/ report_ledger_service.py/ report_source_service.py/ ai_narrative_service.py、api/export.py（PDF/Excel/ZIP）；F/src/pages/ReportPage.tsx、components/report。数值账本及冻结来源可复用；资源栏仍用resource_aggregate，需改口径；模板版本与必填责任标准尚需固定。 |
| 机械/人员汇总 | 已实现但有缺陷 | B/app/utils/resource_aggregate.py machinery_stats/aggregate_personnel：无设备身份，逐日报当日数；`days = daily_totals or fallback_days`漏掉混合fallback，0被truthiness略去。report_service周/月实际调用，不是孤立死代码。 |
| 周口径 | 前端/工具已修正；后端入口有缺口 | F/src/utils/weekRange.ts保留旧周日口径修复说明；B/app/utils/date_utils.py正确。B/app/services/report_service.py generate_weekly_report：start_date原样parse，end_date取该周周日；schemas/report.py未强制周一。直接传周四会形成周四~周日。历史报告是否已有这种数据未查库。 |
| 自动预警、高级排程、ASR、真实数据锚点仿真 | 尚未实现本方案链路或无法核实 | CURRENT已有自动扫描缺接线；现有outbox仅投递。专项音频服务/真实周产值未提供；无条件宣称真实演示或准确率。 |

主要瓶颈按业务价值排序：无图/无资源被挡→现场仍多次填写和找任务→配置缺口无人显性承担→资源与时间口径→管理信息分散→AI真实联验与效果证据。局部改造优于重写；权限、账本、P6快照、报告冻结和独立复查必须保留。

## 4 一次上报的实际负担

本轮手机合成样例从“已上传”进入：选择一条影像→填写日报→选施工任务→输入数量6、单位m³、人数4、机械1、工序、完成情况、问题“无”七字段→保存→提交。现有图片带入项目/部位/日期，已是理想路径，未包含首次登录、分项树搜索、拍照与上传成本。日期/部位/任务三控件加七字段仍在长表单显示；截图高约1379px，390×844需滚动。数量后又填工序/完成情况，语义有重复。脚本运行时间不作为人类耗时。

七字段是脚本操作数，不等于全是后端必填；后端确实要求人数与机械，问题描述可空。本轮未把“减少字段”当成“取消数量复核”。管理首页没有岗位参与者计时，定位/查证目标仅为建议，测试协议见04。

## 5 R01—R11 需求追踪

类型：要求=明确诉求；假设=须业务/评测验证；未决=讨论问题；建议=本轮补充。U是未来实施任务，A是未来验收。

| ID/原意 | 类型/真实问题 | 推荐决策、采纳方式 | 模块 / 任务 / 验收 |
|---|---|---|---|
| R01 手机语音拍照减负、电脑降理解负担 | 要求；具体操作目标是假设 | 一句或直接字段上报，正确就提交，沿现有复核；取消强制举证/声明/补图；电脑现状→偏差→行动 | 采集/首页；U03/04/07；A01/02/14 |
| R02 AI覆盖业务、可不同Agent | 要求+Agent举例假设 | 共享提取/关联/线索/解释/报告能力，统一受控工具；暂缓多Agent与成本Agent | provider/业务编排；U04/07/08/09；A05/13/15 |
| R03 各角色工作台 | 要求；“领导只看”是权限待落实问题 | 复用四首页；新增只读viewer角色；执行者有待办，领导默认无写按钮且API拒写 | 权限/首页；U02/07；A09/14 |
| R04 固定周月报 | 要求 | 固定章节/数值字段/负责人/版本，AI仅指定段落；定稿冻结 | 报告；U08；A10/11 |
| R05 周产值锚点仿真和图片 | 要求为后续方案；资料未给，非本轮灌数授权 | 独立演示库，真实汇总与仿真明细分源；暂不生成，价格/分配不可识别时保留残差 | 06§8；U11设计边界；A16 |
| R06 机械重复/照片主地位存疑 | 未决 | 首期仅辅助观察；撤下唯一设备/台班总数；历史保留，设备身份后期另批 | 资源/照片/报告；U03/08；A12 |
| R07 标签导航凌乱 | 要求 | 5组主导航，保留旧URL与来源返回；统计/评测下沉 | App/导航/首页；U07；A14/17 |
| R08 面向现场取消清单选择 | 要求+可行性问题 | 可行：任务为事实锚，BOQ后台映射；最多3候选，不用P6长列表替代 | 任务配置/采集/计价；U02/03/05；A02/06/07 |
| R09 成熟进度算法+AI | 要求；算法待选 | 批准物理进度、独立权重、期间计划、里程碑/浮时；AI解释。EVM/全网预测缺前提暂缓 | 06§5；U06/09；A07/08/15 |
| R10 照片主要用于安全线索 | 要求+效果假设 | 安全/质量候选→岗位确认→派发→独立复查，缺图仍可报；不是自动判罚/安全认证 | 问题/AI；U09；A13 |
| R11 允许超越名字含义 | 要求+更名未决 | 定位为施工事实与行动工作台；名称暂留，不保低价值功能迁就名字 | 00/02；U07/10；A01/14 |

补充建议：项目时区与ISO周、只读领导角色、配置责任覆盖率、真实/仿真分层、发布幂等、字段出处、失败可降级、风险门槛与小样本岗位计时。它们服务上述需求，不是已批准的扩展开发。
