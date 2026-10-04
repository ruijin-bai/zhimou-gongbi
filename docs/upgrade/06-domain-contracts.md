# 数据、接口、计量与进度契约

> 用户新增方向以[产值主报与期初接入补充](08-value-report-and-opening-import.md)为准：G1接入历史月/周产值及工程量开累，后续累加实际填报，无照片不阻断；领导周月报以产值为主。原有综合章节为可选扩展，历史真实记录接入不属于演示仿真。补充任务归U05/U08，验收增加A19—A21。


返回 [02](02-product-and-design.md)。版本 `capture-policy-v2 / progress-v1 / valuation-v1` 均为拟新增版本。按用户最新指令，capture-policy-v2表示低负担填报规则，不是现场举证政策。追溯字段全部由系统自动生成，不增加人工举证、声明或补签；本轮只修设计，实施仍待批准。

## 1 数据权威与时间

| 口径 | 权威对象/状态 | 时间与禁止混同 |
|---|---|---|
| 现场自报量 | 人工结构化填报或原话提取，草稿 | 发生日不等于录入日；未确认不能进入实绩 |
| 确认完成量 | DailyLog一次提交自动记录确认及修订，pending_review | 与已批准分开，不能直接发布产值 |
| 批准完成量 | ActualEntry净账本，独立批准同事务发布 | occurrence_date≤as_of，released_at≤fact_cutoff；冲正/替代追加 |
| 计划量/比例 | 已确认的计划快照与分期计划量 | 目标总量≠截止日计划量；P6 physical complete不是计划比例 |
| 实物完成比例 | 净批准量/已确认目标量，同任务单位和范围 | 无目标或目标≤0未知；跨单位不相加 |
| 内部产值 | 批准量×冻结价格/币种/计价规则 | 只称内部计价，不等于实际成本、结算、支付或业主认证 |
| 实际成本/支付额 | 未来财务/支付原始记录 | 当前不从BOQ金额推导，不填0，不列虚假成本绩效 |

LOT1/LOT2不同project_id，价格、任务、导入、报告、AI上下文和队列全隔离。新增Project.timezone为IANA名称：新莱基项目明确 `Africa/Lagos`；历史项目先空/待配置，不全库猜填。数据库现有naive-UTC继续；API新增带Z的时间，旧无Z按契约明确解释为UTC。

发生日用项目本地日，时间区间为本地起点含、次日起点不含，再转UTC；项目切换重算默认日期。`as_of`是发生日截点，`fact_cutoff`是系统知悉截点，均保留，不能用后来批准值重写历史视图。项目时区变更不得改已有业务发生日，需新政策版本与影响对账。

周固定ISO周一至周日，标签使用ISO year+week，如2026-01-01归2026-W01，范围2025-12-29~2026-01-04；月为自然月，不叠加整周报告。新weekly API对非周一week_start返回422及canonical_week_start，UI继续允许任选日但先归周一。旧非标准周报告保留原范围且标legacy_period；只生成新版本重算，不改原报告主键/来源。对账按底层发生日切片解释差异，不以总额相近判对账通过。

## 2 现有实体与拟新增模型

路径前缀B=`zhimou_gongbi/backend/app`，F=`zhimou_gongbi/frontend/src`。新增名称是实施契约，不是已存在文件。

| 实体/文件 | 处理与必需字段/约束 |
|---|---|
| 现有 B/models/fact_ledger.py、daily_log.py、p6.py、report.py | 继续作为唯一事实/计划/报告数据链；不重建账本 |
| 新 B/models/capture_record.py：capture_records | id、project_id、created_by、client_record_id、version、status、schema_version、raw_text可空、input_channel（含structured_form）、input_sha256、occurred_at/date、timezone、source_kind、policy_version、parse_run_id、created_at；UNIQUE(project_id,created_by,client_record_id)。直接填字段无需附原话；自动记录字段快照，更改追加修订，已committed不可原地改 |
| 同文件 capture_items | id、record_id、item_index、kind(quantity_report/activity_note/safety_clue/quality_clue)、state(draft/confirmed/submitted_note/pending_mapping/pending_clue/linked)、work_task_id可空、location_text、quantity Numeric(18,3)可空、unit、source_spans可空、confirmation_snapshot（提交时自动记录）、daily_log_id/issue_id可空。UNIQUE(record_id,item_index)；跨项目FK对象服务层严格验证 |
| 新 B/models/ai_run.py：ai_runs | project_id、capability、input_ref+sha、schema/prompt/model/provider版本、status、output_json、field_sources、latency_ms、usage、failure_code、actor、created_at；只追加。文本作业不伪造现有recognition_jobs；图像仍用现有AIObservation并引用对应id |
| 扩展 B/models/daily_log.py | capture_item_id可空且唯一、record_kind、capture_policy_version、field_origin_snapshot（系统字段）；不新增human_attestation；quantity缺失的activity_note不发数量账本。未定稿草稿在服务端自动适用新填报规则，无用户升级动作 |
| 扩展 B/models/project.py | timezone、data_environment(production/demo/legacy_unknown)；新演示项目只允许独立演示运行；旧值不自动宣称真实 |
| 新 B/models/task_pricing.py | task_pricing_versions与components：project/task、revision、effective_from/to、source_mapping_id+version、currency、component_fraction、conversion_factor、unit_from/to、unit_price、basis、confirmed_by/at、supersedes_id；同任务生效区间不重叠，确认后不可原地改 |
| 新 B/models/progress_basis.py | progress_basis_versions、task_progress_weights、plan_quantity_points：project、plan_import_id、baseline_id、data_date、task、target、unit、weight、weight_method、period_start/end、cumulative_planned_quantity、source_ref、confirmed_by/at、version。已引用版本不可删除；唯一(project,basis,task,date) |
| 报告/政策 | 现有报告template_snapshot/source_snapshot/source_cutoff等扩充JSON版本；新增ready policy与模板枚举配置，不复制报告表。是否新增专用配置表可由Sol选择，但语义/版本不可省 |

migration从实施时实际Alembic head线性追加，不预写会冲突的047编号。一个写入者串行集成模型/路由/迁移/公共类型。新增文件应有对应schemas/services/api，领域服务复用既有发布与权限助手，前端types集中维护。

## 3 采集与读模型接口

前缀 `/api/v1`，沿用ApiResponse `{code,message,data}`。Decimal用字符串传输；日期ISO，时间带时区。新增/变更接口同项目先授权后对象查找；403/404/409/422/503遵循现有契约，不扩项目枚举。

| 接口（拟新增） | 输入、输出及写入边界 |
|---|---|
| POST /capture-records | `{project_id,client_record_id,raw_text?,items?,input_channel,occurrence_date,timezone,image_ids?}`；原话或直接字段至少一种，来源由服务端按环境/账号自动记录。返回record_id/version/status/items；人工输入属于当前项目，图片可空。身份由认证获取，不信created_by字段。重复同键同内容返回同一结果；不同内容409 |
| PATCH /capture-records/{id} | expected_version + 新原话或结构化字段/日期/附件；CAS写新版本，AI不覆盖手改；无需纠错原因、声明或重新勾选确认 |
| POST /capture-records/{id}/parse | expected_version、request_id；202返回run_id；只运行提取/候选，不创建日报/账本。未配置503保留原文，已有成功相同输入可返回缓存 |
| GET /capture-records/{id} 与 GET /ai-runs/{id} | 仅本人及有本项目复核权限者可读原话；viewer只读已发布来源摘要，无权读他人未提交草稿 |
| GET /capture-records/by-client-id | 当前账号+project_id+client_record_id查回执；先查再重试，404才重新提交同键 |
| POST /capture-records/{id}/commit | expected_version、request_id、items（可见字段的当前值）及selected_item_ids；转现有DailyLog草稿或采集项，不收attestation/证明材料。quantity任务已定才转日报，未定转pending_mapping交后台，不拒绝上报。选中批次全成或全败；未选项保留草稿 |
| POST /capture-records/{id}/submit | expected_version、items（当前可见值）、selected_item_ids、request_id；一次提交自动保存确认快照，已关联quantity进入既有pending_review，不批准；未关联项受理为pending_mapping。返回各项去向；跨项目/无权/状态冲突整批回滚，无照片/原文/附件不构成失败 |
| GET /workbench | project_id/as_of/fact_cutoff/source_mode、分页；返回metrics（value/unit/basis/coverage）、attention_items、todos、errors/stale字段；复用账本/预警读服务，不另算第二套量 |
| POST /ledger/tasks/{id}/pricing-versions、/progress-bases | manager配置；expected_version、basis/source_refs与有效期；确认者固定。计划价格跨项目、区间重叠、分配>1→422/409；已有p6.manage和工点管理限制不放宽 |
| POST /capture-items/{id}/convert-issue | expected_record_version、request_id、confirmed_category、位置核对、人工描述；有issues:discover权限且属于本项目者确认线索，已有issue_id同请求直接回读；不同内容409，跨项目403。只建open事项，不自动派发 |

典型提取结果：

```json
{
  "schema_version":"capture-v1",
  "record_id":"C1", "version":2, "status":"ready_to_submit",
  "project_id":"LOT1-id", "timezone":"Africa/Lagos",
  "raw_text":"10月1日 LOT1 K1+200 fill 80 cubic meters，边坡有裂缝。",
  "items":[{
    "item_id":"C1-1", "kind":"quantity_report",
    "occurrence_date":"2026-10-01", "location_text":"K1+200",
    "task_candidates":[{"task_id":"T1","reason_codes":["assigned","location_match","process_match"]}],
    "fields":{"process":"填筑","quantity":"80.000","unit":"m3"},
    "sources":{"quantity":{"type":"text_span","text":"80 cubic meters","start":23,"end":38}},
    "missing":[], "clarifications":[], "submit_confirms_displayed_values":true,
    "image_ids":[]
  }]
}
```

span下标以Unicode码点、左含右不含切片校验，本例raw_text[23:38]为80 cubic meters。该JSON展示第一条数量项，完整提取还应包含同一句的安全线索项。span仅用于系统核验AI提取；无法对应则提示改正候选，不让用户补引用。直接填数或人工改值不需要span，后台记录field_origin=human及版本即可；没有原话不阻断提交或复核。

新commit/submit幂等键UNIQUE(record_id,request_id)，存请求摘要、选中项、结果；事务失败不留成功回执。CAS先占用包版本、锁定选中项，再验证、写日报/提交并保存回执；同时提交产生一个成功一个409。DailyLog唯一capture_item_id确保不同request_id重试也不会生成第二份。既有批准/账本release_key保持，不将同任务同日作为去重键。只提交部分项时包状态为partially_committed，已转项只读，剩余项仍可补正；全项已转才committed。对已有日报的再次submit调用既有状态机，不再次创建。

activity_note若仍未关联任务，留在采集包作为已受理情况记录（submitted_note，自动保留内容/作者/项目/时间），不强造workpoint/WorkTask或DailyLog；quantity_report未关联则pending_mapping保留填报量，待后台关联后进入原复核流程。已关联但无数量的日报批准不发ActualEntry，返回actual_state=not_applicable，不能被approved_logs_without_ledger误报漏发布。同步DailyFactService.publish、异常中心、TaskEvidenceChain与报表的规则；无图无附件不显示缺证、降级、待补证或禁止复核，不能只改_readiness_missing。

安全/质量项提交成为capture_item.pending_clue，含原话/图像出处，只有岗位确认转换后state=linked并存issue_id。用户可明确驳回候选，保存带原因的审查事件，不物理删原线索。采集包committed只表示各项已受理到上述目的状态，不表示量已批准或线索已确认。无任务情况记录后续关联时追加关联事件和日报ID，原文本快照不改。ReportSource与冻结目录新增capture_record/capture_item引用类型，收录已提交情况/已确认线索的受理修订；未提交包不得进入正式报告，pending_clue只在“待核线索”分栏，不计确认隐患数。

## 4 BOQ下沉与映射责任

关系：现场一项事实→一个稳定WorkTask→该快照下多个P6作业（显式比例）；一个P6作业可含多个任务。WorkTask→多个BOQ价格构成行；同一BOQ可用于多个任务。两种分配是不同用途，不能拿P6比例当产值重复计价。

计划负责人导入P6并确认同一LOT基线/更新版本、数据日期、任务范围；计量负责人提供BOQ原号、单位、数量和价格版本；manager录入确认，project_manager处理现场待关联与配置复核。首期后台显示待配任务数、已配/需配分母、缺单位/缺价/缺期间曲线列表、责任人与期限。候选批量预览可用，但每个冲突须明确确认，不以名称相似自动入正式配置。开工前配置活跃任务，周度更新确认新增/变更，关闭任务不接受新数量但允许查历史。

P6分配对同一任务同一导入快照有效比例之和≤1；Q=80，A1 0.6、A2 0.4→48、32，总80。比例不足1时剩余未分配明示；不得把48/32与原80在项目累计再相加。不同单位/计量项不能聚合出作业数量百分比。更新快照只提供关联候选，确认后新版本生效，旧账本不搬家。

价格首期边界：每任务每有效期一个币种，BOQ构成按同一计量口径的互斥份额 `s_j`（0~1、合计必须=1才能完整计价）及经确认同维度换算 `c_j`（BOQ单位/任务单位）。有效单价 `p=Σ(s_j*c_j*rate_j)`；如80m³分到两同单位价格10/12、份额0.75/0.25→p=10.5、金额840。缺份额/价格/币种则正式完整金额null，保留缺口，不默补。需要同一实物重复计取不同费用的复合合同规则首期不支持，不能假扮互斥份额；交计量负责人核定独立规则后另批。

规范化m³/m3不是单位换算。cm³→m³可按字典精确常数；t→m³需要材料/密度/含水率/适用日期等证据，首期拒绝自动换算。不同币种构成拒绝，分别显示待配，不能汇率换算。价格版本用发生日选择，在批准时冻结版本、构成、换算与确认人到ActualEntry.pricing_basis；按当前批准时截点可见版本选择，禁止事后静默追溯改价。未来追溯改价必须正式更正并重生成报告修订。

现有unit_price Numeric(18,2)不足以无损承接复合单价：拟扩至Numeric(18,6)，计算内部Decimal，数量仍18,3、金额18,2。p先ROUND_HALF_UP到6位（构成原值和舍入记录保留），金额逐批准账本行 `ROUND_HALF_UP(q*p,2)` 后按币种求和；冲正直接抵消原行金额口径，替代行按明确的新价格依据计算。极小量舍入差异单列，不把尾差改进工程量。账本快照单价是派生快照，不替代版本化价格构成权威。原行继续原精度解释，旧价格未知不回填。

P6→系统单向导入；系统只提供有版本的实绩导出供计划员核对，首期不写回P6、更不自动改基线。BOQ只提供内部价格依据，不能被当财务成本。

## 5 确定性进度算法

### 5.1 分层启用条件

L0仅有事实：显示净量/问题/未知计划。L1有目标量与单位：任务批准物理进度。L2有批准权重+同截点分期计划：范围加权物理进度、计划偏差。L3有P6浮时/关系/里程碑来源：来源节点风险；仍不重算关键路径。每项指标返回level、basis版本、data_date、as_of、fact_cutoff、coverage及缺口。

### 5.2 任务与项目物理进度

对任务i，`Q_i = Σ符合项目/来源/发生日/已知截点的账本quantity`；`p_raw_i=Q_i/T_i`。目标T>0且单位一致才算。`p_i=min(1,max(0,p_raw_i))`用于聚合；同时显示原始值与超量/负净量异常。负净量先阻断该范围正常进度结论，不以截到0掩盖账本异常。

范围权重`w_i`由计划负责人确认的基准工作量（优先预算工时/管理约定的工作量点）归一化；不默认价格权重、不把m³与m相加。没有可用工时可在明确范围内人工给工作量点，但须版本/依据/批准人；禁止执行模型自行配权。所有正权重任务满足条件时 `P_actual=Σw_i*p_i/Σw_i`。缺任一任务目标/数量，则全量P_actual=null；可显示“已知子范围进度”及覆盖权重比例，绝不能用子范围值替代全项目值。

手算：填筑T1目标100m³，批准80，权重60点；排水T2目标50m，批准20，权重40点。实际=0.6×0.8+0.4×0.4=64%。当日批准计划累积90m³与30m，计划=0.6×0.9+0.4×0.6=78%，偏差=-14个百分点。不能用(80+20)/(100+50)聚合异单位。若T2未知，项目值null，已知子范围80%、覆盖60%。若T1实际120，原始120%、聚合用100%，超目标20m³另列，不改实绩量。

### 5.3 计划曲线与偏差

首期接受已审批的任务分期累计计划量（日期点），来自P6可核对导出或计划员批准计划。字段见§2；不得把P6 labor/nonlabor units转换成工程量。分期点须同一基线、单位、任务目标与数据日期，累计非递减且不得超过目标（经批准目标变更新版本处理）。

只有截止日有权威计划点/明确结束的期间时才算 `p_plan_i=Q_plan_i/T_i`，`gap_pp=100*(P_actual-P_plan)`。周中没有细到当天的曲线，展示最近完整计划期间及同日实绩，不能线性补足后称正式偏差。原日期线性参考继续作为次级参考，标签明确。正式过程风险候选阈值初始 `gap_pp <= -10`，这是待现场校准的产品规则，不宣称成熟阈值或75%准确。

### 5.4 节点与浮时

到期未完成：计划截止日D已过且可靠批准比例<100%，显示“截至as_of逾期未完成”；没有量且没有可核验完成事件→状态未知/缺确认，不自动判完成。里程碑用有来源的实际完成日期/验收事件，不用虚构“1项工程量”；有实际完成日A时日历日偏差 `(A-D).days`；未完成仅显示截至as_of已过日历日数，不称预计延期。例D=10/02、A=10/04→+2日历日；项目时区决定日期边界。

读取P6来源total_float_hours≤8h作为关注标记、<0为负浮时；标明导入数据日期和P6排程假设，未更新快照可能过时。没有日历不把8小时换算1工作日；只有导出critical flag/float不足以证明最长路径。关系遍历只列可能受关联节点，不计算全网损失天数。循环关系/缺节点标数据问题。

### 5.5 暂缓方法

完整CPM/最长路径需要关系类型/lag、完整网络、日历工作段/例外、约束、实际起止与排程设置；现库只有部分原始出处，首期不自造排程器。EVM需要同范围分期预算PV、确定挣值规则EV和实际成本AC；当前BOQ产值不是AC，因此不出CPI/EAC。Earned Schedule需要可用时序PV/EV曲线，当前缺口同样暂缓。产率完工预测需要稳定产率区间、工作日历、剩余范围与不确定性，当前只给输入缺口，不用零星日报外推竣工日期。

Oracle关于Physical/Duration/Units完成率及critical float/longest path区别已查官方文档，支持上述边界；**本方案加权法与阈值是管理设计选择，不是声称复刻P6算法**。来源见07§7。

## 6 迁移、兼容与回退

先扩展可空列/新表→隔离PG迁移/旧用例对账→功能开关启新入口→统一领域写服务→有限试用。不得改旧图来源、回填已批准账本或重算冻结报告。未定稿草稿自动适用新规则，不再继承强制照片/证明；已知schema的旧手机localStorage草稿按账号/项目自动兼容转存并保留原稿到服务器受理，未知schema保留并提示恢复，不要求用户重复填表。

基线检查：各表行数、日报状态计数、按project/unit/source_kind净量、按currency金额、release_key唯一性、原件引用/哈希、报告revision/source_snapshot摘要、P6批次与映射总比例。迁移后旧数据这些值必须逐项一致；非标准周和资源旧口径列单独差异清单。PG约束与并发不能仅用SQLite证明。

回退首选关闭新入口/AI/扫描开关，保留新表和只读回查。新记录一旦产生禁止drop新表或退回不识别这些记录的老应用；需要前向兼容补丁或经授权恢复隔离备份。仅无新写入且经过演练才能downgrade。真实库备份、恢复、部署不是此次或未来普通编码批次的自动授权。

## 7 来源与仿真隔离

沿用source_kind：real_capture/demo/synthetic/legacy_unknown，另记channel（human_text/structured_form/input_method_text/photo等）和AI推断状态。正式项目账号的日常人工填报按真实人员填报记录，用户不做“证明真实”或来源确认；real_capture是兼容枚举名称，不表示必须有照片。作者、项目、时间和字段值由系统自动留存。AI未采纳建议单列，演示运行/历史已知合成资料仍隔离，不能因为有人点击提交就把演示数据改为真实。

正式管理统计使用本项目已按现有流程复核/批准的业务记录，不再叠加“现场证据充分/来源已认证”筛选。明确demo/synthetic分开；历史legacy_unknown不因缺照片一律排除，展示历史来源备注并由既有业务状态决定是否参与，无法确认的历史汇入口径由后台一次处理。历史报告保持当时口径；演示部署仍分数据库/上传根/队列/预算，LOT也不混合。

## 8 未来周产值接入及可复现仿真（只设计）

真实锚点表拟 `weekly_value_anchors`：project、period_start/end、currency、amount Decimal、value_basis(内部批准/业主认证/支付)、source_file_hash、sheet/row、revision、reviewer、source_date。导入先预览/重复检测/口径确认；逐项目币种周期唯一活动版本。累计报表先求相邻累计差，但缺期/更正必须人工核对；不能把支付锚点当施工产值。

只有单价与配置已核定，才可**为演示**构造q：冻结随机seed、生成器版本、锚点版本、场景表、价格版本，先分task/day的非负权重，再在约束内求量；周产值不能唯一反推日工程量。禁止超过目标、同日期同资源无法解释、跨单位强凑。q保留三位小数，金额按§4；不保证任意锚点可精确拆到每条量，残差单列 `unallocated_amount`（演示未分配金额），不伪装工程量。对账=仿真明细金额+残差=真实汇总锚点，同币种精确到分。

例真实汇总锚点1000 USD，演示假设单价10、12，给模拟40m³及50m³→400+600=1000。界面顶部写“真实周汇总1000；以下日任务明细为仿真拆分，非实际日记录”；原锚点不与明细再加一次。若按三位量约束有0.01残差，明示不能消解，不篡改价格。没有BOQ时只保锚点汇总，明细待生成。

场景至少覆盖顺利上报/缺图/缺价/歧义/跨日/补报/更正/风险/关闭/AI失败，生成批次独立data_environment=demo、source_kind=synthetic；不会为真实项目创建已批准实绩。生成图片单独标generated_image，不作安全质量证据；前期资料可缺图，后补真实图记录实际上传时间及真实拍摄时间（未知则空），不得倒装历史AI观察时间。

清理仅允许确认演示部署中的指定generation_batch_id且无真实引用的生成记录，先预览计数/摘要；删演示记录不删真实锚点来源，重建同seed产生相同逻辑ID/内容摘要。上述生成器与导入器属于后续另批，不包含当前实施任务的实际运行授权。
