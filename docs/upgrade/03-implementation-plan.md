# GPT 6.1 Sol 分批实施计划

> 用户新增方向以[产值主报与期初接入补充](08-value-report-and-opening-import.md)为准：G1接入历史月/周产值及工程量开累，后续累加实际填报，无照片不阻断；领导周月报以产值为主。原有综合章节为可选扩展，历史真实记录接入不属于演示仿真。补充任务归U05/U08，验收增加A19—A21。


**待审批，不得据本文件自行启动升级。** [审批摘要](00-review.md) / [产品](02-product-and-design.md) / [契约](06-domain-contracts.md) / [AI报告](07-ai-and-reports.md) / [验收](04-acceptance.md)。

## 1 依赖与门槛

```text
用户批准 → U01基线复现 → U02权限/时间/来源
                         ├→ U03采集与政策 → U04a手机人工闭环 → U04b AI提取
                         ├→ U05任务/P6/价格 → U06进度 → U07a工作台 → U07b解释
                         └→ U09a人工线索适配 → U09b AI线索/自动预警
U03+U05+U06 → U08固定报告
U04a+U07a+U08+U09a → U10a首个可用版本验收（G1）
U04b+U07b+U09b → U10b AI增强联验（G2）
U11真实锚点/仿真仅设计，另批后才进入编码
```

逻辑上可独立推进的项不表示授权多Agent或同副本并写。当前由Codex一个写入者执行，模型/迁移/接口/依赖串行。用户另行批准两人分工时按协作规范限定文件。

相对工作量S=局部规则/组件，M=跨一条前后端链，L=跨数据迁移和多角色链，均非日数。风险：H=权限/迁移/关键数值，M=交互/集成。U01 S/M；U02 L/H；U03 L/H；U04a M/M；U04b M/H；U05 L/H；U06 M/H；U07a M/M；U07b S/M；U08 L/H；U09a S/M；U09b M/H；U10 M/H。复用程度高，但源口径与兼容检查不能省。

## 2 每批共同交付契约

各任务下面列专用边界；均须遵守：先核对HEAD/未提交/文件占用，准确暂存任务文件，本地commit并回读hash/status；默认不push/merge/部署/生产迁移。只用合成隔离数据，不能读取实际密钥/业务原件来让测试“通过”。兼容旧端点由共享领域服务写，不能双算。

每批提交：任务ID与R覆盖、实际diff/允许文件、输入输出和失败样例、所跑命令/结果/初始失败、迁移前后对账/回退方法、截图与请求回执、剩余问题、本地commit。验收通过才更新CURRENT/STATUS完成项；未通过也要保存明确WIP/checkpoint，不能自报替代实际审查。

Sol可自定函数名、组件拆分、索引实现、显示间距及测试夹具组织；不得改本包的项目隔离、业务权威、场景政策、数值公式/时间/精度、编审分离、来源和阶段范围。新文件路径在下文标“新增”，现有文件用F/B前缀（F=zhimou_gongbi/frontend，B=zhimou_gongbi/backend）。

## 3 执行工作单元

### U01 基线和失败复现（R01/R07/R08，所有任务前置）

- 目标：以本包64b12b9基准与当前差异为依据建立可复现检查；优先核实影像绑定失败是测试接收器契约漂移还是应用缺陷。
- 文件：现有F/package.json、package-lock.json、tests/p6TaskContract.test.ts、tools/e2e/product-mainline-workflow.mjs、p6-triage-ui.mjs、对应影像绑定组件（先由调用定位）；仅必要时修依赖或测试。不可整树升级依赖。
- I/O/失败：复现2个主线超时及quick-lru缺依赖，记录实际请求/响应/控件状态；不能放宽断言、跳过失败来变绿；网络不足保留blocked check。
- 决策：先只做差异复现；若是契约过期修合成接收器，若应用问题单列最小修复；普通安装方式自主，但不删已有运行资产。
- 数据/兼容/回退：不接真实API，保留依赖锁；任何依赖改动单独commit、可按文件恢复，不reset仓库。
- 验收：A00，同两尺寸主线重跑并解释初始失败，前端类型/相关测试/构建能运行；若仍不通过，禁止把G1宣称完成，独立设计编码可继续但携带门槛。

### U02 项目时区、来源、只读角色及公共契约（R03/R08/R09，依赖U01）

- 目标：新能力共享project/time/source/schema/权限语义；加入viewer真正只读角色。
- 文件：B/app/models/project.py、user.py、core/permissions.py、permission_codes.py、schemas/project.py（实际定义先核对）、F/src/types/index.ts、App.tsx、项目配置表单；新增06规定模型基础与线性迁移。迁移、公共类型仅此批负责人串行占用。
- I/O/失败：新项目显式timezone/source环境，旧项目unknown；跨LOT403、无项目403；非周一新报告参数422（接口执行可随U08落地）。viewer API写操作均403。
- 固定：naive-UTC库兼容、IANA项目日、既有管理员/编审约束保留；不得把已有manager降成只读或给documenter写权。
- 迁移/回退：扩展列/枚举，旧数据不回填真实；隔离PG旧结构升级、行数/角色/权限差异清单。新角色存在后回退须关闭分配并保持可识别，不能直接降枚举丢账号。
- 验收：A03/A09/A11/A18；项目ID篡改、旧客户端、viewer直调写API、多时区边界。

### U03 低负担采集、多项草稿与现有复核（R01/R06/R08/R10，依赖U02）

- 目标：允许无图数量上报、有缺数的情况记录；多项上报转现有日报，唯一账本不变。
- 文件：新增B/app/models/capture_record.py、schemas/capture_record.py、services/capture_service.py、api/capture_records.py；现有daily_log.py/schema/service/API、daily_fact_service.py、fact_ledger_service.py、ledger_statistics_service.py、异常/来源消费者、路由注册、F类型/API及TaskEvidenceChain适配；新增政策配置及迁移。
- I/O：按06§3契约；同键重试返回原记录，异内容409；越权/冲突批量失败不写；直接填字段无需原话。一次提交自动留存当前值，已关联quantity→pending_review，未关联→pending_mapping交后台，情况记录不发量。
- 固定：不强制照片、证明附件、人工声明、逐字段确认或纠错原因；不生成缺图/待补证任务。沿现有复核/批准，计算必要字段缺失不阻止先受理情况。Sol不得借“可信数据”重建证据关卡。
- 数据/兼容/回退：新旧可写入口和未定稿草稿均接同一低负担服务，不能让旧接口继续强制照片；旧capture_item_id可空，已批准记录/更正/报告历史保持。关新入口也不能以补证为办理条件；保留新记录。
- 验收：A01/A02/A03/A04/A06/A09/A18；并发双submit、响应丢失、跨项目附件、缺量0区别、无图批准来源回查。

### U04a 手机低负担人工入口（R01/R07/R08，依赖U03；G1）

- 文件：F/src/mobile/MobileApp.tsx、MobileDailyLog.tsx、offlineQueue.ts、queuePolicy.ts、api.ts、types.ts、mobile.css；新增CaptureComposer/CaptureReview（F/src/mobile下）。桌面DailyLogCreatePage复用逻辑，不强制共享UI外壳。
- I/O：文字/手机输入法文字+可选照片、最多3候选；无AI用人工精简卡片录一次量；IndexedDB用户项目隔离；离线local_draft、服务器回执后才显示成功。
- 固定：不再先选BOQ；已派任务可改，无歧义直接提交，无额外确认页；未匹配交后台。原话有则保留，直接字段输入同样可用。原影像队列和已知schema草稿自动兼容，不让用户再办迁移手续。
- 数据/权限/回退：不保存真实凭据到新草稿结构；不续传其他账号队列；新旧入口功能开关，旧草稿保留到受理，不能清浏览器数据作升级手段。
- 验收：A01/A02/A03/A04/A05/A14/A17；390/桌面、弱网与页面刷新、显式未同步、无图、返回保护；手动选择≤1目标由岗位计时后评价。

### U04b 共享AI提取/关联/质量提示（R01/R02/R08，依赖U04a；G2）

- 文件：新增B/app/models/ai_run.py、schemas/ai_run.py、services/capture_ai_service.py；复用app/ai/factory.py，不重写图像provider；F采集确认组件与已有类型。
- I/O：07的AIC1/2/3及capture-v1；词典+≤20候选→最多3；系统核验AI提取与输入是否对应，不匹配只退候选，不要求用户填引用。原话或直接人工字段均可形成上报；provider失败仍可人工继续。
- 固定：提取为建议，不自动提交/批准；model/prompt/schema/usage可追踪，同输入复用；不假定ASR可用。
- 数据/权限/回退：run只追加且项目隔离；观察改动不覆盖手改；关闭AI继续U04a；应用内ASR本批不实现。
- 验收：A05/A15，模型mock失败/恶意ID/错单位，中英混合独立标签小集；真实provider业务验收单列获授权后执行。

### U05 后台任务、P6与价格映射（R08/R09，依赖U02）

- 文件：B/app/services/task_configuration_service.py、boq_service.py、fact_ledger_service.py、models/fact_ledger.py；新增task_pricing.py/schema/service；F/src/components/ledger/TaskConfigDialog.tsx、TaskCenterPanel.tsx、P6AlignmentPage及配置缺口队列。
- I/O：BOQ原号/版本、同单位互斥份额与价格，P6显式比例；80×0.6/0.4=48/32，80×(10×.75+12×.25)=840USD；未配任务保数量、缺价金额null。
- 固定：计量岗配置并记录确认人/有效期；单任务单期单币种；未知不补零，不用名称匹配直接生效，BOQ原层级不强猜。
- 数据/兼容/迁移：价格精度18,6扩列，旧价格/账本保持旧快照；新版本追加；不重认价已批准行。按项目/币种逐项对账，关新配置入口回退，新价格记录只读保留。
- 验收：A06/A07/A18；比例>1、缺份额、多币种、t/m3、价格跨期、历史更正与重复发布。

### U06 分层确定性进度（R09，依赖U05）

- 文件：新增B/app/models/progress_basis.py、services/progress_metrics_service.py及schema/API；现有p6_ledger_service.py、p6_risk_service.py、p6_network_service.py复用来源/风险；F计划指标组件。
- I/O：目标/权重/分期计划/净账本→64%/78%/-14pp；缺一任务全项目null并给60%覆盖；无曲线仅日期参考；里程碑+2日历日。
- 固定：06公式、数据日期与双截点、物理权重独立于价格；浮时≤8h只是来源规则；不做完整排程/EVM/预测。
- 数据/兼容/迁移：新增基准版本，旧percent_gap仍仅在新依据足够时出正式值；数值API带basis/coverage；旧快照历史重演不变，关新规则回到unknown。
- 验收：A07/A08/A18，手算、负量/超量、异单位、跨期迟报与权重缺口，PG版本不可删除门槛。

### U07a 角色工作台与导航归集（R01/R03/R07/R11，依赖U02/U06）

- 文件：F/src/App.tsx、components/layout（由实际菜单配置定位）、pages/DashboardPage.tsx、components/home四角色页、新viewer页；新增B/app/api/workbench.py与读聚合service，复用既有账本/问题/预警。
- I/O：按角色返回metrics/attention_items/todos，部分失败独立提示，缺数据非零；事项两跳内查源并回原筛选，旧深链保持。
- 固定：02导航/线框/五种状态，领导只读且权限服务端有效；不新增“准确率”“节省率”无依据KPI。
- 兼容/回退：URL先不删，sources/as_of/fact_cutoff不能丢；菜单开关回退。无业务迁移。
- 验收：A09/A14/A17；角色/空态/失败/数据过期、390布局、明細可达与岗位理解测量。

### U07b 进度解释与行动草案（R02/R09，依赖U07a/U04b；G2）

- 文件：新增B/app/services/progress_explanation_service.py；复用ai_run与p6风险上下文、现有measure_decisions接口；F已有P6RiskPanel/措施决定组件适配。
- I/O：冻结metrics/事实id→07 AIC5建议；无引用/虚构影响天数拒收，确定性界面不受影响。
- 固定：模型不能调用派发、批准或写P6；用户采纳形成现有草案，保存/责任/独立复查不变。
- 权限/兼容/回退：管理调用、viewer读，按上下文哈希缓存；关闭解释不删除原决定；无新增数量表。
- 验收：A05/A08/A15，-14pp不转14天，来源变化旧建议标过期，不修改原量/价格。

### U08 固定报告及口径修复（R04/R06/R09，依赖U03/U05/U06）

- 文件：B/app/services/report_service.py、report_ledger_service.py、report_source_service.py、ai_narrative_service.py、export_service.py、utils/resource_aggregate.py、schemas/report.py、报告模型/API；F/src/pages/ReportPage.tsx和components/report。来源目录接入capture_record/capture_item的已受理修订，未确认线索与确认事项分栏。
- I/O：07模板固定章节、1200USD样例；周一规则422；机械只报告观察，不把台数累加称台班；0与缺失分开；沿现有权限提交定稿，系统自动留底，重生成出新修订。
- 固定：唯一定量来源净账本；AI不改数字；月份按发生日切，PDF/Excel/ZIP与冻结模型一致；无Word扩项。
- 迁移/兼容/回退：新模板适用新报告；旧submitted/legacy模板可查可导，不补签、不改旧金额。取消v1计划中的新增独立报告复核记录；无需相应迁移，新写后回退仅关生成功能。
- 验收：A10/A11/A12/A18；已定稿防改、人工段落保护、更正前后双截点、缺源、导出解析与实际渲染检查。

### U09a 人工安全/质量线索贯通（R10，依赖U03；G1）

- 文件：采集服务、安全线索适配；复用B/app/api/issues.py及issue服务、F/src/pages/IssueManagePage.tsx与IssueClosureDialog。
- I/O：原话/可选图→待核线索；岗位确认→Issue→dispatch/start/submit_review→独立review/close或退回，保留版本/轮次。
- 固定：没有照片也可报问题；没有识别结果不是安全；整改人填简短处理说明，沿现有岗位复查/关闭，不新增附件、证明、签名等条件。质量判断归岗位，不让AI代作确认。
- 数据/权限/回退：线索一键转Issue幂等且项目一致，无法定位不自动指派；旧Issue状态不变；关闭入口留历史。
- 验收：A09/A13，同人复查403/409、退回重开不丢史、跨LOT证据拒绝。

### U09b 图像线索与版本化自动扫描（R02/R09/R10，依赖U09a/U06/U04b；G2）

- 文件：复用AIObservation/recognition服务及issue候选适配；新增扫描调度服务，接既有warning规则/outbox，管理配置与运维状态。
- I/O：图像→07 AIC4候选；项目本地日终一次+计划确认/批准发布后合并触发扫描，冻结rule/plan/as_of/fact_cutoff；重复事件不重复通知，失败有状态/重试。
- 固定：仅已批准规则、现有明确责任人站内通知；无人负责进管理配置队列，不猜收件人。自动触发与outbox投递分开监测；外部webhook继续默认关。
- 调度契约：拟新增scan_runs记录project/rule版本/trigger_event_id/状态/次数/开始结束/输入截点，唯一键(project,rule_version,trigger_event_id)。日终在项目次日00:05扫描前一发生日，自动流程不得采用include_late；同项目批准/计划确认事件60秒内合并，原事件ID均保留。任务失败最多3次指数退避，之后管理员可见且手动重排；重启从未完成run恢复。
- 预警幂等：scan_run去重还不够。同(project,rule_version,plan_version,subject)的持续违规是一个活跃episode；新扫描只追加WarningEvent及其新输入快照，不覆盖最初冻结依据，不重复发首条通知。已关闭事件只有判定条件曾明确恢复正常、其后再次违规才新开轮次；unknown不作为恢复。规则/计划版本变更另列新依据并关联前事件，不能静默替换旧判断。首期不加每日催办轰炸。
- 数据/兼容/回退：事件事务记录+可恢复扫描游标；rule version变更不覆盖旧预警；调度独立开关，初始关闭、隔离验收后由负责人启用，真实外发另授权。
- 验收：A05/A08/A13/A15；双触发幂等、失败重启、无责任、源过期、误报反馈与独立留出验证。≥75%公司指标另需官方分母和真实标签，不能拿本批合成结果代替。

### U10a/U10b 贯通验收与岗位减负复核（全部R，依赖对应阶段）

- 文件：新增隔离主线/岗位测量执行器与必要fixture；CURRENT/STATUS及本包偏差记录。应用改动只修本批证据指向的问题，不重新做全仓规划。
- I/O：04全部相关用例→请求/数字/状态/来源/权限/截图回执，G1与G2分别验；桌面和手机同时验。
- 固定：软件验证、模型真实联验、工程业务验收、岗位效果分别报告；0TODO占位作为交付，不能以用例数量代替业务成立。
- 数据/权限/回退：仅隔离测试；真实岗位计时先提供任务包与收集口径，由授权参与者执行；实际库操作另请求具体授权。
- 验收：A00—A18覆盖表、失败清单、迁移对账、完整构建与有关PG检查。G1可先称“人工闭环可用”，G2实测前不能称AI升级完成。

### U11 后续接入与仿真（R05，当前只有方案）

06§8就是当前交付。未来收到周产值再申请明确范围：锚点只读解析预览→口径确认→独立演示库生成→对账。不提前实现灌数、生成图片或动真实库；A16样例仅手算契约。所需原件/口径/价格不足时保存缺口，不把任务转交Sol自由猜日工程量。

## 4 Astra/负责人复核节点

| 门槛 | 复核材料 | 不通过的处理 |
|---|---|---|
| G0 U02/U03/U05契约前 | 基准差异、字段/接口/权限矩阵、场景政策、迁移前后及回退演练、价格手算 | 暂停受影响数值/权限开发，提出证据和推荐补丁；独立UI工作可继续 |
| G1 数量→报告闭环 | 双LOT越权/并发幂等、两截点更正、无图、有缺数、数值手算、旧报告不变、桌面/手机视频或截图 | 任一重复累计/泄漏/伪造未知即阻断版本可用结论 |
| G2 AI增强 | 输入/输出/字段出处、失败降级、usage、独立标签混淆矩阵、岗位减负对比 | 无真实证据仅标软件已联通，不包装准确率/收益；模型交接提示词不保证效果等效 |

复核角色是用户或其明确指定负责人/Astra；不能让Sol自己声明“独立复核通过”。新增需求或已批准关键决策冲突须回写02/06/07、对应任务与04，再继续受影响批次。
