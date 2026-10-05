# 智眸工笔当前交付状态

更新：2026-10-05T15:03:43.977812+00:00。用户已批准 G0→G1→G2 及08补充；本条取代规划包的旧“待批准”。单写入者、分支 `codex/product-upgrade-20261005`。

**G0与G1人工闭环已完成本地软件验证；G2软件及合成HTTP协议联验完成，真实模型/岗位效果验收条件不足。** 原批准范围的本地实现已核验，Goal因真实模型/独立标签/参与者连续三轮缺失设为 **blocked**。用户补充的美元、开累优先、LOT2仅2025无生产及10/1周四期初/10/2—8报告周已全部落实。新源表另做PG/API/两尺寸浏览器对账与回归，A11/A19/A20恢复本地软件通过；真实模型与岗位条件仍不足，未宣称整体目标完成。

## 可用功能

- 手机/桌面文字、输入法形成文字或直接填数；照片可选、正确草稿一次提交。自动留作者/时间/版本，继续原独立复核；缺图不告警/降级/催补/阻断。任务唯一已派可自动带入，最多3候选，不选BOQ，未匹配先受理后台关联。
- 账号/项目隔离离线草稿、丢回包同键恢复、跨项目/权限服务端拒绝；更正为追加冲正，原批准量/价格/报告不覆盖。后台BOQ互斥构成、六位单价及期间版本，缺价/混币种保持未知。
- 莱基原表只读解析、历史月/周/年原粒度映射预览、期初衔接、年度与开累分列、重叠排除、幂等批次、隔离试导入及对账。最终业务启用关闭。
- 岗位工作台默认产值/重点事项/待办；独立物理权重/计划点、覆盖率、来源节点实际日差与浮时提示；未知不补零、不猜全网预测。旧URL、双截点、焦点/筛选返回、模块失败独立重试保留。
- 产值周/月主报、人工正文保护、原权限一次定稿/新修订；现场文字与待核/登记/不登记线索折叠下钻。同版本Excel/PDF/ZIP与冻结来源、编制配置一致，无照片或物理权重不阻断主报。
- 共享AI运行/额度/超时/一次自动重试/严格原文与ID核验/人工降级；提取、关联、质量提示、管理解释、报告指定段落。模型原输出与人工修值分存，不自动批准/派发。按需选图检查、人工登记或不登记后沿原Issue派单/整改/独立销项。
- 版本化日终/事件合并扫描、逐规则条件快照、持续预警一次通知、三次失败/管理员重排/重启恢复，未知不算恢复。调度与投递分列且默认关闭；真实外发未启用。
- 独立留出评测与岗位配对测量工具、冻结任务/标签格式、字段/阶段/候选及可观察TP/FP/FN口径均已实现。空材料不产生成绩。

## 最终验证与边界

- 后续按用户要求加快执行：普通变更只跑受影响测试及必要主链冒烟；共享业务逻辑、迁移或最终交付需要时才跑全回归，不重复构建或重跑未受影响浏览器矩阵。权限、计量精度、防重复累计及来源完整性检查保留。真实模型配置就绪即可先跑功能链；独立标签、岗位参与者及公司指标分母不阻断该步，缺失项仍如实列为未验收。
- 后端最终全回归：**2136通过、65跳过、9既有live_api排除、543警告**，362.18秒；随后40项相关检查、17项迁移守卫及56项计划衔接相关回归通过。条件PG/环境检查另有专属PG回执；9项旧库数据依赖live测试未擅自指向业务库。当前警告为依赖弃用/序列化；先前SQLite线程清理警告仍保留在旧回执，未屏蔽，不声称零警告。
- 前端：**172单元、类型、完整构建通过**，2入口/224可达模块/51分块/无循环。真实隔离PG+API+浏览器桌面1440/390各条主链通过，截图/导出PDF实际查看；这不代替物理手机/现场输入法或真实模型准确性。
- 047—056迁移仅专属PG55439；旧列旧行、并发、空库回退/使用后拒退通过。056共56修订、63表；此前055合成SQLite→PG回执单独保留：原单元格、UUID、精度、前向父版本、采集双向链接一致，有数据目标拒绝、锚点错误整事务回滚，原源SHA未变。056另核专属UI库63表/3823行逐列保持；空降级通过，配置或冻结周界已用后拒退，即使配置重置也不丢冻结依据。
- 首轮失败日志保留并已定位修复：附件Windows长测试路径、AI跨App事件循环关闭、迁移门禁/完整搬运及两处旧强制照片断言；未删除关键权限/CAS/数量/来源断言。最终A08节点日期缺口已补并加入119相关与最终全回归。

## 历史接入与最终启用审核

用户2026-10-05已明确：**美元（USD）、差异以开累为准、LOT2仅2025年无生产，2026记录保留；希望10月1日开始接入，实际报告周期周四到周四。** 已保存后台映射草稿；只有产值可以先接，不要求现场选BOQ或为历史汇总补建每日记录。

原工作簿发生了源版本变化。旧回执基于SHA `7ae886b97ef0f7db6e938be38a51c546772384866f9578a9d664456912a46da4`；本次只读快照SHA `49af5cb0f90ff73abb4dbbc3f95b8dd5c7f6fd2ad5aed42342080347345d7d6d`，未改原文件。最新LOT1的10/2列本周金额已变为278,138.07，开累仍13,221,832.95；余下源期间与累计差-160,868.75保留，按用户开累口径处理。旧-321,562.50差异及所有旧试验数据/回执保留，不能把旧结果充作新版本验收。

新快照LOT2开累仍2,987,691.49，合计16,209,524.44；原表2025只提供LOT1年汇总，LOT2的2025无生产由用户明确确认，不从空白推断，也不造12个月记录。先前按原10/2截点隔离验证过451期间/2期初/28已知量、年度15,881,986.02、增量/冲正与冻结导出；最新源表已完成新的PG隔离启用与对账、API/UI预览批次及冻结导出验证；真实业务库未迁移或写入。

**周界已由用户明确确认并实施：** 原表10/2标签实际覆盖截至10/1周四；期初10/1，下一周10/2—8，起止日计入。项目配置周报结算日，新报告冻结日历；计划仍沿用原ISO日期，旧报告原周期和来源不修改。最新49af源表PG隔离试导入451期间/2期初、无任务关联、LOT2的2025年度0来自明确确认；开累16,209,524.44USD、年度15,881,986.02。10/1模拟批准重叠排除，10/2测试净增100、冲正净80后开累16,209,604.44，旧报告和导出保留；没有写业务库。54项相关测试、172前端单元/类型/完整构建、056旧列旧行/空降级/配置后拒降级均通过。原表周/月金额保留，明确开累口径的整期间差额可计算；跨月周不均摊。浏览器1440/390原日期/业务日期/采用金额回看、旧ISO深链、管理员结算日保存及一次提交通过；当前版本全回归及增补回归已通过，截图和单页导出PDF实际查看。

“任务/清单对应”仅是后台把原表某行工程量关联到同项目的实际施工任务/BOQ原号及一致单位，供后续数量累计和计价；不是让现场人员逐条选择。只有金额可以先接入，未匹配数量保持待关联，不能使用隔离测试的合成任务ID当真实映射。真实业务迁移/最终写入仍待具体预览、对账、备份和回退审阅。

## 需求与验收对应

“本地通过”仅软件/隔离数据结果；A11/A19/A20新增口径实现与验证已通过，旧源版本结果单独保留；A14/A15条件不足；A16后续。回执编号在下表后链接。

|需求|已实施任务|验收|
|---|---|---|
|R01 现场少填、管理看清|U03/U04/U07|A01、A02、A14|
|R02 受控AI提取/关联/线索/解释/报告|U04b/U07b/U08/U09b|A05、A13、A15|
|R03 岗位工作台与真正只读领导|U02/U07|A09、A14|
|R04 固定产值周月报|U08|A10、A11、A21|
|R05 08优先：真实历史/期初已接；仿真后续|U05/U08；U11后续|A16、A19、A20、A21|
|R06 照片可选、资源观察不推台班|U03/U08|A12、A13、A21|
|R07 五组导航及原焦点返回|U07|A14、A17|
|R08 现场不选BOQ、后台任务/价格|U02/U03/U05|A02、A06、A07|
|R09 确定性进度/节点/浮时/受控解释|U06/U07b/U09|A07、A08、A15|
|R10 候选线索到原问题闭环|U09|A13、A15|
|R11 施工事实与行动工作台|U07/U10|A01、A14、A17|

|验收|结果|实际行为与限制|回执|
|---|---|---|---|
|A00 U01|本地通过|quick-lru本地依赖与影像合成接收器筛选修复；原断言保留，两尺寸基线通过。|E00、E01、E02|
|A01 U03/U04/U08|本地通过|同采集→现有独立复核→80m3/20m→64%/78%/-14pp及1200USD→同源定稿；无照片/声明/新增报告审核。|E04、E11、E13|
|A02 U03/U04/U05|本地通过|多项量与未知分列，歧义不复制80，最多3任务候选/无BOQ；部分受理余项保留。|E00、E04、E20|
|A03 U02/U03/U04|本地通过|项目本地昨天、账号/项目草稿隔离、离线未同步、丢回包同键恢复与异内容409。|E00、E03、E04、E20|
|A04 U03/U05|本地通过|更正追加80/-80/70，净70与1100USD/58%；原截点及原定稿1200USD/64%不变。|E13|
|A05 U04b/U07b|本地通过|503/超时/非法JSON/单位/原文跨度/越权ID拒收；额度/重试有界，原话保留且人工能完成；真实模型行为另见A15。|E00、E18、E19、E20、E22|
|A06 U03/U05|本地通过|0与null区分、单位不符不入数量账、未匹配先受理后台关联、关闭任务/异项目附件拒绝。|E00、E04、E12|
|A07 U05/U06|本地通过|80按.6/.4为48/32，比例1.1拒绝；10*.75+12*.25=10.5，840USD冻结；缺价/混币种未知，改价不改旧账。|E00、E05、E06、E10|
|A08 U06/U09|本地通过|64/78/-14pp，缺量全项目未知且覆盖60%；超量独立；源实际节点+2日历日/浮时4h不猜预测；持续预警一次通知且重启恢复。|E00、E10、E11、E23、E27、E28、E30|
|A09 U02/U03/U07/U09|本地通过|服务端项目/角色/原件/raw-run矩阵拒绝，自批准/自复查拒绝，批量原子回滚，viewer摘要脱敏。|E00、E03、E13、E16、E17、E19、E22、E26|
|A10 U08|本地通过|人工正文自动保存/保留，计算仅批准净账本及明确历史来源；AI仅叙述，定稿冻结，新修订与同版Excel/PDF/ZIP。|E00、E13、E14、E15、E21、E29|
|A11 U02/U08|本地通过|项目周四结算/10/2—8含起止日；错起点422、旧周期/冻结日历与深链保留；批量报告涵盖相交ISO计划周，原计划量/日期不变、计划额不作实绩。|E47—E57|
|A12 U03/U08|本地通过|资源逐条观察/来源，结构化及文字兼容；不推唯一设备/人天/台班，0与未知分开，旧口径可读。|E00、E14、E15、E29|
|A13 U09|本地通过|文字/图像候选人工登记→原派单→无图整改→独立退回/第二轮销项；不登记留原话/理由，空识别不判安全。|E00、E17、E24、E26|
|A14 U04a/U07/U10|条件不足|桌面/390导航/查源/返回软件通过；尚无真实3名现场+3名管理旧新配对，60/120秒、理解率90%、真机IME/HTTPS均未实测。|E04、E12、E13、E33、E35|
|A15 U04b/U07b/U09b|条件不足|真实PG/API/浏览器+合成HTTP协议/离线与耗尽通道通过；当前真实模型无凭据/地址/型号，独立工程标签0，不能报准确率/TPFPFN/等待/费用/公司75%。|E00、E18、E19、E20、E21、E22、E26、E28、E32、E34|
|A16 U11|后续范围|仿真生成器仍属后续，未实现/未生成；真实历史接入已按08归U05/U08，非仿真。|—|
|A17 U07|本地通过|五组导航/旧深链/原筛选与双截点保留；账号项目切换隔离迟到响应，单模块失败可独立重试，空值不绿不零。|E00、E12、E16、E22|
|A18 U02/U03/U05/U06/U08|本地通过|047—055专属PG旧列旧行逐值保持、真实并发、空降级与已用拒降级；055原63表搬运/循环链接/原UUID精度/锚点不变及整事务回滚。真实业务迁移未执行。|E03、E05、E08、E10、E18、E25、E27、E31|
|A19 U05/U08|本地通过|新源49af的451期间/2期初；原10/2标签保留、业务截至10/1；USD/开累、LOT2仅2025零生产来自确认，无历史日报/审批。|E47—E57|
|A20 U05/U08|本地通过|开累16,209,524.44USD与年度15,881,986.02分列；10/1重叠排除、10/2净增/冲正、旧定稿保留；跨月周不拆数。|E47—E57|
|A21 U07a/U08|本地通过|领导默认产值主报，月报类似；无照片/安全/资源/物理权重不阻断；历史仅月汇总则周未知不拆数。|E00、E12、E14、E15、E16|

## 回执索引

下列原始回执/日志保留在本机忽略的output目录；[STATUS](competition-upgrade/STATUS.json)固定SHA、类型、实际通过数。未把业务原件/试库/上传资料加入Git。

- E00 [后端最终回归](../output/upgrade/final-backend-regression-3.log)
- E01 [前端170单元/类型/完整构建](../output/upgrade/p6-node-frontend-build.log)
- E02 [原主线两尺寸基线](../output/playwright/product-mainline/2026-10-04T23-50-59-513Z/results.json)
- E03 [公共权限/时区PG迁移](../output/upgrade/u02-pg.json)
- E04 [无图人工采集/离线/回包丢失/旧草稿](../output/playwright/upgrade-capture-real/2026-10-05T05-52-26-054Z/results.json)
- E05 [量价版本PG及并发](../output/upgrade/u05-pricing-pg.json)
- E06 [840量价实际页面闭环](../output/playwright/upgrade-pricing-real/2026-10-05T01-30-24-518Z/results.json)
- E07 [原表只读预览汇总](../output/upgrade/history-preview-summary.json)
- E08 [原表隔离期初/年度/增量/冲正](../output/upgrade/u05-opening-pg.json)
- E09 [历史预览/映射/最终启用关闭](../output/playwright/upgrade-history-real/2026-10-05T02-22-01-172Z/results.json)
- E10 [物理进度PG版本/手算](../output/upgrade/u06-progress-pg.json)
- E11 [物理进度页面/同源批准](../output/playwright/upgrade-progress-real/2026-10-05T05-17-54-667Z/results.json)
- E12 [岗位工作台/后台关联/慢响应](../output/playwright/upgrade-workbench-real/2026-10-05T03-23-03-004Z/results.json)
- E13 [同采集到冻结报告/双截点冲正/可选原件](../output/playwright/upgrade-g1-mainline-real/2026-10-05T05-18-04-565Z/results.json)
- E14 [原表六月月报/十月月报/跨月周冻结导出](../output/upgrade/u08-value-reports-pg.json)
- E15 [产值主报人工正文/定稿/新修订](../output/playwright/upgrade-reports-real/2026-10-05T04-38-33-865Z/results.json)
- E16 [领导报告来源隐私/只读](../output/playwright/upgrade-report-viewer-real/2026-10-05T04-40-50-809Z/results.json)
- E17 [文字线索到派单/无图退回/独立销项](../output/playwright/upgrade-clues-real/2026-10-05T08-08-10-067Z/results.json)
- E18 [共享AI运行PG并发/额度/回退](../output/upgrade/u04b-ai-runs-pg.json)
- E19 [AI不可用/丢回包/人工继续](../output/playwright/upgrade-capture-ai-real/2026-10-05T06-00-39-168Z/results.json)
- E20 [合成HTTP提取/人工改80到70/一次上报](../output/playwright/upgrade-capture-ai-conformance/2026-10-05T11-50-09-166Z/results.json)
- E21 [合成HTTP报告叙述/人工保护/额度](../output/playwright/upgrade-report-ai-real/2026-10-05T11-50-23-399Z/results.json)
- E22 [管理解释/原措施/权限/零调用复用](../output/playwright/upgrade-management-ai-real/2026-10-05T07-44-49-801Z/results.json)
- E23 [选定P6原导入解释/过期依据](../output/playwright/upgrade-management-p6-real/2026-10-05T07-50-20-166Z/results.json)
- E24 [线索不登记/原因留底/丢回包恢复](../output/playwright/upgrade-clue-rejection-real/2026-10-05T08-13-55-336Z/results.json)
- E25 [按需图像原件/PG并发/旧行/回退](../output/upgrade/u09b-image-clues-pg.json)
- E26 [按需图像页面/失败人工通道/原决定](../output/playwright/upgrade-image-clues-real/2026-10-05T09-00-02-674Z/results.json)
- E27 [版本扫描PG条件/同键/单worker/预警](../output/upgrade/u09b-scans-pg-upgrade_u03_425cf1d4b0e249878ecfd7c5905ed46f.json)
- E28 [版本扫描回包/三次失败/恢复/取消](../output/playwright/upgrade-scans-real/2026-10-05T11-05-10-853Z/results.json)
- E29 [现场文字/线索/编制配置冻结/同版导出](../output/playwright/upgrade-report-field-notes-real/2026-10-05T11-19-40-329Z/results.json)
- E30 [实际节点+2/-1/0/未知/事实截点](../output/playwright/upgrade-node-dates-real/2026-10-05T12-05-42-359Z/results.json)
- E31 [055全63表SQLite到PG搬运/回退拒绝](../output/upgrade/u18-transport-530a93c25ea542d28c2539a692521e54.json)
- E32 [独立评测空输入不得产生成绩](../output/upgrade/u10b-evaluation-not-evaluable.json)
- E33 [岗位测量零参与者不得产生成绩](../output/upgrade/u10b-role-measurement-not-run.json)
- E34 [当前模型配置存在性检查](../output/upgrade/final-ai-configuration-presence.json)
- E35 [冻结岗位任务包/答案/摘要](../output/upgrade/u10b-role-task-pack-frozen-v2.json)
- E36 [原表真实API预览零导入](../output/upgrade/history-api-preview.json)
- E37 [第二次外部条件与隔离服务核对](../output/upgrade/external-audit-2-20261005T123305Z.json)
- E38 [第三次外部条件/原表SHA/隔离服务核对](../output/upgrade/external-audit-3-20261005T123724Z.json)
- E39 [最新源表摘要与用户确认](../output/upgrade/history-confirmation-20261005T135901Z/summary.json)
- E40 [最新源表只读解析快照](../output/upgrade/history-confirmation-20261005T135901Z/preview.json)
- E41 [美元/开累后台映射草稿](../output/upgrade/history-confirmation-20261005T135901Z/mapping-draft.json)


- E42 [周界与历史相关54项回归](../output/upgrade/business-calendar-targeted-4.log)
- E43 [172前端单元与完整构建](../output/upgrade/business-calendar-frontend.log)
- E44 [10/1期初新源PG对账](../output/upgrade/business-week-upgrade_u03_5b9928eda4274f6f9d00b1870e415f61/receipt.json)
- E45 [已确认业务口径映射](../output/upgrade/business-week-upgrade_u03_5b9928eda4274f6f9d00b1870e415f61/mapping.json)
- E46 [本次试导入只读源解析](../output/upgrade/business-week-upgrade_u03_5b9928eda4274f6f9d00b1870e415f61/preview.json)

- E47 [2136项全回归](../output/upgrade/business-calendar-full-regression.log)
- E48 [UI迁移旧列3823行保持](../output/upgrade/ui-calendar-migration-db778323a3354572b09d8daca017c14e.json)
- E49 [周界与新源两尺寸浏览器](../output/playwright/upgrade-business-week-real/2026-10-05T14-47-38-475Z/results.json)
- E50 [最新源10/1期初最终PG对账](../output/upgrade/business-week-upgrade_u03_4f6c8dbb1c1940d6a6057ce6ccf076dd/receipt.json)
- E51 [可审核后台映射（无任务ID）](../output/upgrade/business-week-upgrade_u03_4f6c8dbb1c1940d6a6057ce6ccf076dd/mapping-review.json)
- E52 [当前试导入只读解析](../output/upgrade/business-week-upgrade_u03_4f6c8dbb1c1940d6a6057ce6ccf076dd/preview.json)
- E53 [172前端单元与完整构建](../output/upgrade/business-calendar-frontend-2.log)
- E54 [当前增补40项回归](../output/upgrade/business-calendar-final-related.log)
- E55 [17项迁移守卫](../output/upgrade/business-calendar-migration-final.log)
- E56 [已查看产值周报PDF页面](../output/upgrade/business-week-upgrade_u03_5b9928eda4274f6f9d00b1870e415f61/report-page-1.png)
- E57 [首次生成并一次提交周四报告](../output/playwright/upgrade-business-week-real/2026-10-05T14-42-54-769Z/results.json)
- E58 [两既有计划周与业务报告周衔接56项回归](../output/upgrade/business-week-planning-overlap.log)

## 剩余外部条件与恢复

1. 当前工作区真实模型凭据/端点/型号均未配置，只存在provider默认枚举。私下配置批准provider后跑当前真实链，保存run/prompt/schema/usage；不得把8161合成协议或旧私有目录历史模型证据当当前验收。
2. 真实模型评测记录及独立标签当前0项。评测工具接明确输入、冻结SHA/留出组、分列模型/提交/复核值与观察分类，未知不记TN。实际时间/usage/账单分别保存；官方公司分母未给，不报75%。
3. 现场/管理参与者各0，任务包已冻结；≥3+3旧新同人配对、交叉顺序、独立观察，实际版本及真机IME/HTTPS/弱网测试仍待条件。不能自造人、时间或收益。
4. 最终业务接入在已确认美元/开累/LOT2历史事实与10/1周界的基础上，按已确认周界审核最新源表隔离对账、真实目标及备份后另授权；数量关联仅按需要。应用内ASR、高级排程、实际成本/EVM、台班、IoT、仿真生成器仍后续，未扩项。

后端评测：在backend执行 `.venv/Scripts/python.exe tools/upgrade_evaluation.py --input <明确标签文件> --output <新的输出文件>`。岗位测量：在仓库执行 `zhimou_gongbi/backend/.venv/Scripts/python.exe tools/upgrade/role_measurement.py --input <明确观察文件> --output <新的输出文件>`。工具拒绝覆盖已有输出；未提供输入不执行模型/读库。

条件就绪后恢复同一Goal，先跑受影响真实链/岗位观察，不重开规划；恢复后的阻塞核对重新计轮。最终业务写入审核最新预览、真实目标与备份；工程量关联仅按需要；已确认周界不再询问；已确认的美元、开累优先与LOT2的2025零生产不再询问。

## 本地运行、保存与回退

专属预览[3160](http://127.0.0.1:3160)，API8160、PG55439，均刚核200 ready/app ok/db ok；测试库`upgrade_ui_6389e41aabbf466489ebfb6a7d8f6552`为056；当前API以未配置AI运行，旧8161合成HTTP回执保留。后台当前resume在backend执行 `.venv/Scripts/python.exe tools/upgrade_ui_runtime.py --resume`，只恢复固定专属库、不迁移/灌数；需重放已验证合成协议时加 `--text-conformance`，不可当真实模型。全局扫描/站内投递/外发/历史最终启用关闭；原3111/8111/55433及其他项目未动。

交付清单检查点`5c74171997f522a39fc0cad8e47cd9df1b10dbee`，最新代码提交`7522fff5e589078ea420f8f93f389bba44ee4699`，周界与回看实现`ef3b89e85bbace810826285fda27d35445ca4283`，周界检查点`78eb2bfd2761ddbe0cfe70f57a6aa24e25646da8`；搬运`68a8d3c920cd95194583797b6194738a25c045b1`，集成执行器`524aa2b28be6650523ea08f10dfb0ad58d6d3817`。本份交付文档提交哈希以`git log -1`实际回读为准，避免自引用未来哈希。每批精确暂存、本地提交；无push/merge/部署/外部提交。

回退先关闭新入口/AI/扫描并保留记录；用过的新schema禁止破坏性降级。最终业务迁移须先核真实备份与源锚点/目标为空，合成334锚点通过不等于任何业务库均可搬运；不reset、不删旧成果。

复核清单完整性：`zhimou_gongbi/backend/.venv/Scripts/python.exe tools/upgrade/check_delivery_evidence.py`，只读本地清单/回执，不连库/模型。先前过程原文及旧阶段状态已归档（换行按仓库LF规范）：[旧CURRENT](competition-upgrade/history/20261005-before-local-delivery-CURRENT.md) / [旧STATUS](competition-upgrade/history/20261005-before-local-delivery-STATUS.json)，归档不是当前状态。
