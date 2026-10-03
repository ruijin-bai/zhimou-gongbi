# M07/M08 定向施工卡：计划来源解释与一个整改处置链

日期：2026-10-01。状态：只读定向梳理 submitted；不是实现或验收完成。本轮只新增本卡，没有修改后端、测试、前端、STATUS，没有运行 pytest、容器、迁移或业务 API。原 `12-主线贯通任务清单.md` 的 M07/M08 门槛保持不变。

## 现状及断点（源码事实）

| 范围 | 现有能力 | 尚缺的接线或约束 |
|---|---|---|
| XER 通用解析 | `utils/xer_parser.py:62` 按 %F 原样接收所有表、字段；TASKPRED、CALENDAR 不是在文本解析器被过滤。 | 导入服务没有持久化这些来源记录，内存 tables 离开导入调用即丢失；文件只留下 SHA-256/批次元数据。 |
| 作业关系 | `p6_service.py:267` 仅 `has_relation_data = bool(TASKPRED)`。 | 无前后置端点、关系类型、lag、跨源项目关系或解析异常记录；存在非空关系表也不证明关系可解析或完整。 |
| 日历 | `p6_service.py:86` 仅提取 clndr_id/name，作业保存 calendar_id/name；`has_calendar_data` 是名称 map 非空。 | 不保留工作时段、例外日、基日历、类型、小时口径、原始 clndr_data。一个有名字的日历不代表支持工作日计算。 |
| 时间与关键性 | P6Task 保留 total/free float、remaining hours、源 is_critical、各日期；当前 duration hours 固定除8得到 days；计划百分比按日期线性推算。 | 未按日历转换工期；没有本地依赖图/节点影响解释。导出浮时/关键标记可以显示来源值，不能称为本地重算的关键路径。M06 的数量/计划完成度来源治理应先完成，本卡不重写其统计口径。 |
| XER 异常边界 | 单字段解析失败通常返回 None。 | `parse_decimal` 接受 NaN/Inf；新 lag 解析须有限数校验。`build_wbs_path:178` 文档称有循环保护，实际缓存在递归返回后才写入，A→B→A 仍会递归；应补访问中集合。 |
| 预警关联问题 | Warning 模型已有 `linked_issue_id` FK→issues；to_dict 和前端 WarningItem 暴露该字段。 | warnings API 无关联/登记写入口；WarningDesk 无转整改/查看关联问题按钮，IssueManage 无预警来源回链；两套生命周期互不联动。 |
| 预警处置 | 有事件、轮次、outbox；关闭排除最近 submit_review 的 actor，要求结论。 | 无行锁/CAS/version；查询 submitter 未限当前 round；只排除 submitter，未排除真实 owner。动作只按目标状态检查：start 可从 closed 进入 in_progress 却不加轮次，reopen 可从 acknowledged 进入 in_progress 并加轮次。退回/重开没有后端强制原因。 |
| 问题处置 | open→dispatched→rectifying→resolved→closed；resolved 可退回 rectifying；状态变化 CAS；待复查部分字段冻结；进入流转不能物理删除。 | 完全没有整改提交人/独立复查人校验；closed/voided 不允许重开；无 round/version。当前 notes/images 只有最新列，审计 remark 截180字且没有影像快照，后续轮次会丢上下文。CAS 输家调用整个 db.rollback，会撤掉同事务其他工作。 |
| 问题证据与去重 | resolved/closed 必填说明和影像 ID；create_issue 先查已有未销项文本。 | 影像仅检查非空，未验证存在、同项目、所属部位；workpoint/daily_log 也未完整验证项目归属。去重注释说同分项，SQL实际只有 project+title，没有 workpoint，也无并发兜底。旧 test_issue_closure 使用同一 admin 和假的影像字符串也能销项，不能证明独立复查/真实关联证据。 |
| 站内通知 | Warning 变更与 OutboxDelivery 同事务，事件/渠道/收件人唯一；有运维积压、重试和默认 dispatch。 | 默认 in_app sender 只是标 delivered 并生成 `in_app:<时间>` receipt；没有本人收件箱读取端点，TopBar 没有通知展示。排队/回执记录不能代替收件人实际可查看。Issue 变化也未写 outbox。 |

上述是当前源码判断，不复用历史 accepted 作为本闭环完成证明；本轮没有进行动态复现。

## M07 最小实现选择

保留 P6 为计划来源权威；本地保存来源关系、lag 与日历，并提供依赖可达范围和缺口解释。此阶段不做新的排程引擎，不输出自算总浮时、工期影响天数或等价 P6 的关键路径。

建议新增两个随 P6Import 固定的来源实体，所有查询先限制 app project 与 import_id；内部端点仅在本批次内解析，不跨批次按源 task_id 猜关联：

| 实体/字段 | 最小定义 |
|---|---|
| P6SourceRelation | UUID id、project_id、import_id（FK/cascade）、source_row_number（批次内唯一）、source_relation_id 可空；predecessor/successor 的源 task/project ID；两个可空的内部 P6Task UUID；relation_type_raw、受支持时的 relation_type；lag_hours 可空、lag_raw；parse_status/reasons；raw_fields JSON。 |
| P6SourceCalendar | UUID id、project_id、import_id（FK/cascade）、source_calendar_id（批次内唯一）、name、base_calendar_id/type 原值、raw_fields JSON；parse_status/reasons。原始工作时段与例外信息必须保留，尚未解码标 raw_only。 |
| P6Import 来源能力 | 新增可空 network_metadata JSON：source/captured_at、记录总数/有效数、缺端点/未知类型/循环等计数、network_status、calendar_status、reasons。旧导入默认 legacy_unknown；不可用已有 bool 回填完整。 |
| P6Task 时间出处 | 增 planned_duration_hours 原值；无可靠工作日转换时 planned_duration_days 不再由固定8小时计算。既有日期是 date，原时间/时区原文须在相应 raw 来源保留，不能借此宣称精确时点排程。 |

TASKPRED 候选头按合成 XER %F 固定验证：task_pred_id、task_id（后置）、pred_task_id（前置）、pred_type、lag_hr_cnt、proj_id/pred_proj_id。未知字段/类型保留 raw；缺端点、跨源项目且不在本批次的端点不补造任务。支持的 FS/SS/FF/SF 显式映射，不认识的类型不能默认为 FS。lag 可负，不能把小时直接当日历日。CALENDAR 保留 clndr_id/name、base_clndr_id、clndr_type、day/week/month/year 小时字段及 clndr_data 原文；字段不存在保持未知，不以默认值填充。

新 `p6_network_service.py` 负责保存、校验与查询，`import_xer` 在同一事务写入。依赖遍历采用 visited 集合并限制返回数量，循环/孤立节点/无法解析的端点产生 reasons；可达关系只是潜在受影响对象范围。展示导出 is_critical/float 时标 `basis=p6_export`、import_id、来源 SHA；若 flag 与 float 互相矛盾，返回冲突说明，不替来源作决定。

新增 `GET /p6/imports/{import_id}/network?project_id=&p6_task_id=`（p6:view）：返回选中作业、前后置关系、lag 原单位、日历出处、受影响对象、关键性来源与 completeness/reasons。P6AlignmentPage 作业详情增加“关系与日历出处”，列表显示“已保存/缺记录/不可解析”，不改现有任务配置入口。

已有快照不能靠本库猜回 TASKPRED/CALENDAR。最小兼容策略：旧批次显示 legacy_unknown；用户再次上传同 SHA 文件时，若需要补来源，仅向原批次新增先前未保存的来源记录，并记录 `captured_at/source=legacy_sha_replay`，必须保留原 import/task ID、计划列、映射、预警及 imported_at。没有同源文件则不补。新批次原子导入，非法数值或结构无法解释不得留下半个批次。

预警 evidence_refs 增加内部 p6_task_id、import_id、source_sha、关键性依据与图缺口。当前 variance.task_id 是源 task_id，单独它不能定位本批次内部作业；保留旧字段，再显式增加内部 ID，不默默改旧接口含义。M06 若仍返回日期线性百分比，应以来源字段区分，warning_rules 不把它当权威进度曲线生成“实测偏差”结论。

M07 文件边界：`utils/xer_parser.py`（有限数/循环守卫）、`models/p6.py`、新 `services/p6_network_service.py`、`services/p6_service.py`、`api/p6.py`、相应新后继迁移、`frontend/src/api/p6.ts`、`pages/P6AlignmentPage.tsx`、新的 targeted tests。预警只补来源字段与解释；数量权威/日期曲线改造仍由 M06 统一负责。

## M08 最小实现选择

关联后以 Issue 为唯一整改办理权威，Warning 保留风险口径/来源/历史并映射其处置状态。多个同项目预警可显式关联同一 Issue；每个 Warning 只关联一个 Issue。关联、状态、历史事件、站内 outbox 必须同事务，不增加第二套处置说明。

1. 新增 `POST /warnings/{warning_id}/issue?project_id=`，body 在“已有 issue_id”与“新建问题字段”二者中选一。先校验 warning/issue/工点/任务/责任人/证据的项目归属，锁定对应行；同一 warning 重试返回同一关联结果，不新增 Issue/Event/Outbox。关联另一个 Issue 返回409，暂不提供静默解绑。新建由 warning 身份负责去重，不能因另一工点有相同标题自动合并；需要复用时让用户明确选已有问题。关闭/作废 Issue 不直接接收新开放预警，应明确重开或另建。
2. 增 Issue.owner_id（具体用户，现有 responsibility 文字继续保留）、work_task_id 可空、round/version 默认1、review_submitted_by/at、reviewed_by/at 可空。Warning 增 version 默认1。未绑定任务或多条 P6→WorkTask 映射时不猜具体任务，用户显式选择；未知责任人不制造收件人。旧 resolved 的 submitter 未知时不能认定 created_by 就是整改人，须退回后重新提交。
3. 新增 `POST /issues/{id}/transition`，action 为 dispatch/start/submit_review/approve_review/return_review/reopen/void，携带 expected_version、必要说明/证据/责任与期限。旧 PATCH 保留字段编辑兼容，但其状态变更委托同一受控处理器；不能让它绕过新规则。提交复查记录实际 actor，批准或退回复查的人须不同于本轮 submitter 和已知 owner，并具有 issues:review/close。重开、退回、作废必填原因；closed/voided 重开进入 rectifying，round+1，历史不覆盖。
4. 复用 OperationLog 存不可删的 issue 事件：remark 改为完整 JSON（round、version、actor、时间、前后状态、前后 owner/deadline、发现/整改/复查说明及影像 ID 快照）。返回当前状态和按轮次历史；旧纯文字审计原样展示为“历史记录，未记录完整证据”，不补签。新的 round 清理当前复查提交/结论字段前，先保存上一轮快照。验证三个 image ID 都存在、同项目；选定工点时匹配其归属，未归属影像按明确绑定规则处理。只存在 UUID 字符串不算证据。
5. 状态处理先完整校验，再在 savepoint 内改动。Issue 行锁 + expected_version CAS，输家返回409并只回滚本次 savepoint，不调用整个 db.rollback。更新关联 Warning 时按 ID 排序锁定；关联已有 Issue 时先锁 Issue 再锁 Warning，遵循同一锁顺序。创建全新 Issue 的 warning 行锁负责幂等。禁止删除被 Warning 引用的 Issue，即使其仍 open；使用带原因的作废事件。
6. 对未关联 Warning 修正 action→起始状态规则，独立新增 return_review；close 只读本轮 submit_review，排除本轮 submitter/owner，要求结论；reopen 仅 closed/dismissed，必须原因并 round+1。行锁/version CAS 保证一次赢家。关联后的 Warning 不允许独立 close/start/reopen；返回指向 Issue 的办理提示，状态由该 Issue 的处理器同步。
7. Issue→Warning 映射：open→acknowledged，dispatched/rectifying→in_progress，resolved→pending_review，closed→closed，voided→dismissed（原因写入）；退回/重开产生各自新轮次和来源 Issue 事件，不改原规则/plan/as_of/fact_cutoff/evidence 依据。新的扫描不得自动重开已关闭问题或抹掉处置状态。
8. 提取可复用的事务性 outbox enqueue（项目、可空 warning_id、event_key、recipient、payload），继续保留现有 WarningService 入口兼容。Issue 同一次事件使用 `issue:<id>:<version>:<action>`，同收件人只排队一次；payload 含 issue_id/关联 warning_ids/办理路由。责任人只来自有效同项目用户；未知不发。补本人站内收件箱 GET/阅读确认 POST，按用户+项目过滤，沿用 OutboxDelivery 可增 read_at；默认 dispatcher 标 delivered 后收件人必须能读取正文与跳转。失败/重试仍由现有运维页可见，不混入外部推送声明。

权限不整体放宽：P6 扫描/规则管理继续 p6:manage；登记/关联需 p6:view + issues:discover，涉及给他人派发/责任变更再检查 issues:dispatch。关联后整改用 issues:rectify 并校验责任人或有明确管理权限，复查用 issues:review/close 并做编审分离。项目经理可沿整改链办理，技术员可以处置分给自己的 Issue，不因缺 p6:manage 被迫让管理层代填。

前端最小动作：WarningDesk “登记整改/关联已有整改/查看整改”；IssueManage 根据权限展示“派发、开始整改、提交说明+影像、复查通过、退回整改、带原因重开”，显示当前责任人、版本、轮次、预警来源和全部历史。用 `?focus=<issue_id>` 打开关联条目。TopBar 增本人站内通知入口；关闭独立预警按钮在关联后替换为“到整改单办理”，后端仍强制规则。按钮携带实际 detail.version；发生409刷新并保留用户说明供复核。

M08 文件边界：`models/issue.py`、`models/warning.py`、`schemas/issue.py`、`services/issue_service.py`、`services/warning_service.py`、新小型关联/outbox服务、`api/issues.py`、`api/warnings.py`、本人通知 API 及路由注册、相应新后继迁移、`frontend/src/api/issues.ts`/`warnings.ts`/本人通知API、`pages/IssueManagePage.tsx`/`WarningDeskPage.tsx`、`utils/warningDesk.ts`、`components/layout/TopBar.tsx`、新的 targeted tests。既有测试若依赖同人复查或假影像，应改成两个真实合成用户+同项目合成影像夹具并新增拒绝案例，不能放宽规则维持绿色。

## 独立验收案例与顺序

先在当前 PG 运行冻结后施工 M07 来源持久化及读取，再补 M08 模型/迁移、后端统一流转/关联、收件箱、前端动作。新迁移必须接当前 head，不能复用已经执行的037；不读原始上传回填，不改历史已批准事实或已有来源类别。每个小项先定向验证，再合并进 M11/M12 的完整隔离 PG 门槛。

| 门槛 | 必须可复现的合成场景与结果 |
|---|---|
| 关系出处 | 同一导入含 FS/SS/FF/SF、正负 lag、跨源项目或缺端点、未知类型；raw 完整，supported 类型正确，未知明确降级。两个批次复用源 task_id 时不跨版连边。 |
| 图异常 | 关系环/自身依赖、重复行、孤立端点、WBS A↔B；不递归溢出、不补造节点，reasons/原行可查，不返回自算关键路径或工期损失天数。 |
| 日历口径 | 12小时日历、非工作日/例外日、仅名称、原文不可解析；不固定/8，不假称支持工作日排程，保留完整来源及 raw_only 状态。 |
| 快照稳定 | 同 SHA 重导不变 import/task/mapping/warning ID；旧来源补充仅新增出处并留采集时间。有关联的批次仍拒绝删除；非法 lag 导入不留下半批次。 |
| 项目隔离 | network/detail/登记/关联/三种证据/责任人/本人通知跨项目全部拒绝；无角色权限的动作不可通过直调API绕过。 |
| 关联幂等 | 两个独立 PG 事务同时登记同一 Warning，只1 Issue/1关联/1事件/1通知；两个同标题不同工点问题不误合；多个预警手动关联同一 Issue，处置链唯一。 |
| 独立复查 | 作者/责任人提交整改，独立复查人批准；submitter 或已知 owner 自己销项/退回复查403。缺整改/复查说明、无影像、假ID、跨项目影像拒绝且无半状态。 |
| 竞争与版本 | close vs return、重复 submit/reopen、旧版本 owner/evidence 修改竞争，1赢家、1有效事件、1通知，状态/actor/版本一致；同事务旁边的合法变更不被全量 rollback 撤销。 |
| 轮次历史 | 第一轮提交→退回→第二轮提交→独立关闭→有原因重开第三轮；三轮原说明、影像、actor、时间完整，只有当前轮 submitter 参与独立复查判断。 |
| 单一权威 | 关联 Issue 的直接 warning close/reopen 被阻止；Issue 变更同事务同步所有关联 Warning；中途失败时 Issue/Warning/Event/Outbox 全部回滚，没有一边closed一边in_progress。 |
| 真正站内可见 | 同事件重试仅1 outbox；dispatcher 成功后 owner 本人能读取正文/办理链接，其他用户不可读；未读→已读可回读，失败/积压可见；不把 receipt 字符串当外部送达。 |
| 前端岗位链 | 管理人员从预警登记/关联，责任技术员在问题页接收/整改，另一复查人关闭，再回预警页看到一致状态；证据不足仍单列，已关闭风险来源与历史不被新扫描覆盖。 |

本卡只处理软件可验收的最小闭环。真实项目关键节点判断、真实预警准确率/效果、实际交融或外部推送及最终参赛材料仍按用户已确认的后置范围办理。
