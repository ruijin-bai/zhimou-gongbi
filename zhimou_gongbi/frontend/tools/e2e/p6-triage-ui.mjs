/** R18 task association and retained R16 responsibility return and draft protection; retained R15/R14/R13/C02 UI replay. Synthetic APIs only; no env, proxy, original uploads or live writes. */
import assert from 'node:assert/strict'
import { mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from 'playwright'
import { runMeasureTradeoffCases } from './measure-tradeoffs-cases.mjs'

const base = process.env.P6_RISK_UI_BASE || 'http://127.0.0.1:3174'
const parsedBase = new URL(base)
assert.ok(['127.0.0.1', 'localhost'].includes(parsedBase.hostname) && !['3000', '8000', '8001'].includes(parsedBase.port), 'only explicitly isolated loopback preview is allowed')
const port = Number(parsedBase.port), origin = parsedBase.origin
const output = resolve('../../output/playwright', `p6-triage-${new Date().toISOString().replace(/[:.]/g, '-')}`)
await mkdir(output, { recursive: true })
const browser = await chromium.launch()
const a = { id: 'risk-project-a', name: '合成风险项目 A', code: 'RA', status: 'active', is_active: true }
const b = { ...a, id: 'risk-project-b', name: '合成风险项目 B', code: 'RB' }
const user = { id: 'risk-manager-a', role: 'manager', username: 'risk-manager', full_name: '合成经理 A', project_ids: [a.id, b.id] }
const newUser = { ...user, id: 'risk-manager-new', username: 'risk-new', full_name: '合成新经理', project_ids: [b.id] }
const pipelineReport = { id: 'synthetic-pipeline-report', project_id: a.id, workpoint_id: null, week_start: '2026-09-28', week_end: '2026-10-04', revision_number: 1, status: 'submitted', version: 1, progress: '合成冻结报告正文：批准实绩及来源仍须核对', expected_days: 7, reported_days: 7, missing_dates: [], evidence: { total_images: 1, items: [], workpoint_count: 1 }, ai_narrative: null }
const warningImportId = '11111111-1111-4111-8111-111111111111', warningTaskId = '22222222-2222-4222-8222-222222222222'
const batches = (pid) => [1, 2].map(i => ({ id: `${pid}-import-${i}`, project_id: pid, file_name: `合成固定计划 V${i}.xer`, xer_project_name: '合成P6计划', task_count: 3, aligned_count: 1, imported_at: `2026-09-2${i}T09:00:00Z`, task_total: 3, aligned_total: 1, excluded_total: 0 }))
const tasks = (pid, iid = batches(pid)[0].id) => ['PILE', 'START', 'MILE'].map((code, i) => ({
  id: `${iid}-internal-${i + 1}`, task_id: `source-id-${i + 1}`, task_code: `${code}-01`, task_name: ['桩基施工', '上部结构开工', '节点交付'][i],
  wbs_path: '桥梁 / 主线', planned_start: '2026-09-01', planned_end: '2026-09-28', planned_duration_days: null, planned_quantity: 100,
  quantity_unit: 'm³', phys_complete_pct: null, workpoint_id: 'risk-wp', workpoint_name: '合成桥梁部位', align_method: 'manual', align_confidence: 'high', excluded: false,
}))
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r }); return { promise, resolve, used: false, delivered: false } }
const results = []
function decisionContext(pid, iid, taskId, query, options, newActor) {
  const risk = assessment(pid, iid, taskId, query, options, newActor)
  return { project_id: options.decisionWrongScope ? b.id : pid, import_id: iid, p6_task_id: taskId, as_of: risk.as_of, fact_cutoff: risk.fact_cutoff, context_sha256: 'b'.repeat(64), risk,
    task_options: (options.multipleTasks ? [1, 2] : [1]).map(index => ({ id: `${pid === b.id ? 'b-' : ''}risk-work-task-${index}`, workpoint_id: 'risk-wp', name: `${pid === b.id ? 'B项目' : ''}合成施工任务${index}`, code: `施工-${index}`, unit: options.unknownTarget ? null : 'm³', metric_code: 'quantity', source_kind: 'synthetic', remaining_quantity: options.unknown || options.unknownTarget || options.incomparable ? null : index === 1 || options.sameTaskQuantity ? '40' : '20', configuration: { target_quantity: index === 1 ? '100' : '30' }, mappings: [{ id: `synthetic-mapping-${index}`, confirmed_at: '2026-09-20T12:00:00Z' }], ledger: { actuals: [] } })) }
}
function decisionFromInput(body, index, options, newActor) {
  const query = new URLSearchParams({ as_of: body.as_of, fact_cutoff: body.fact_cutoff })
  const input = { ...body.comparison, measures: body.comparison.measures.map(option => ({ ...option })) }
  const results = input.measures.map(option => {
    const valid = option.productivity != null && Number(option.productivity) > 0 && option.preparationShifts != null && option.basis.trim()
    const production = valid ? Math.ceil(Number(input.remainingQuantity) / Number(option.productivity)) : null
    const total = production == null ? null : production + Number(option.preparationShifts)
    return { option_id: option.id, name: option.name, production_shifts: production, total_shifts: total, window_gap: input.availableShifts == null || total == null ? null : Math.max(0, total - Number(input.availableShifts)), incremental_cost: production == null || option.mobilizationCost == null || option.incrementalCostPerShift == null || !input.currency ? null : String(Number(option.mobilizationCost) + production * Number(option.incrementalCostPerShift)), currency: input.currency, errors: valid ? [] : ['合成备选未补齐'], gaps: [] }
  })
  const issue = { ...body.issue, id: `synthetic-decision-issue-${index}`, project_id: body.project_id, work_task_id: body.work_task_id, workpoint_id: 'risk-wp', status: 'open', version: 1, round: 1 }
  return { ...body, id: `synthetic-decision-${index}`, context_sha256: body.expected_context_sha256, context_snapshot: decisionContext(body.project_id, body.import_id, body.p6_task_id, query, options, newActor), comparison_snapshot: { version: 'measure_comparison_v1', input, quantity_basis: body.quantity_basis, quantity_note: body.quantity_note, results }, issue_id: issue.id, issue, reviews: [], created_at: '2026-10-02T12:00:00Z', created_by: newActor ? newUser.id : user.id }
}
function assessment(pid, iid, taskId, query, options, isNewActor) {
  const list = tasks(pid, iid), selected = list.find(t => t.id === taskId), root = list[0], milestone = list[2]
  const cutoff = query.get('fact_cutoff') || '2026-10-01T20:00:00Z'
  const exactCutoff = cutoff.length === 10 ? `${cutoff}T23:59:59Z` : /Z$/.test(cutoff) ? cutoff : new Date(cutoff).toISOString()
  const unknown = options.unknown || taskId !== root.id
  const relation = { relation_id: 'risk-rel-fs', predecessor_id: root.id, successor_id: milestone.id, relation_type: 'FS', lag_hours: 8, statement: '前作业完成约束后作业开始，须确认交接条件。' }
  const result = {
    project_id: options.wrongScope ? 'wrong-project' : pid, import_id: iid, p6_task_id: taskId,
    task_code: selected?.task_code || '', task_name: selected?.task_name || '', as_of: query.get('as_of') || '2026-10-01', fact_cutoff: exactCutoff, rule_version: 'p6-risk-v1',
    headline: isNewActor ? '新账号当前研判' : pid === b.id ? 'B项目当前节点研判' : iid.endsWith('-2') ? '第二批次当前节点研判' : taskId !== root.id ? '当前交付节点待核对' : '桩基未完成，优先核对节点交接',
    severity: unknown ? 'info' : 'critical',
    reasons: unknown ? [{ code: 'FACT_MISSING', label: '当前实绩未知', detail: '未取得同任务已批准净实绩，不能当作零完成。' }] : [{ code: 'P6_TASK_OVERDUE', label: '已过完成日且批准量未完成', detail: '计划完成日 2026-09-28；批准净实绩完成率 60%，请核对交接安排。' }, { code: 'P6_FLOAT_EXHAUSTED', label: 'P6导出浮时低于阈值', detail: '导出总浮时 0 小时，未重算排程。' }, { code: 'PLAN_CURVE_UNAVAILABLE', label: '过程计划偏差待核', detail: '日期线性位置仅供参考。' }],
    actual: { target_quantity: options.unknownTarget ? null : 100, net_quantity: unknown ? null : options.zero ? 0 : 60, unit: options.unknownTarget ? null : 'm³', actual_percent: unknown ? null : options.zero ? 0 : 60, evidence_status: options.incomparable ? 'incomparable' : unknown ? 'missing' : 'known' },
    authority: { criticality_basis: 'p6_export', is_critical: unknown ? null : true, total_float_hours: unknown ? null : 0, free_float_hours: null, calendar_status: 'raw_only', plan_curve_status: 'unavailable', planned_percent_reference: 80, percent_gap: null, impact_days: null, forecast_finish: null, plan_known_at_cutoff: !options.laterPlan, source_verification: options.legacy ? 'legacy_unknown' : 'captured' },
    successors: taskId !== root.id ? [] : [{ p6_task_id: milestone.id, task_code: milestone.task_code, task_name: milestone.task_name, is_milestone: true, milestone_type: 'finish', path: [relation], implication: '可能影响交付节点的交接条件，需核对责任人。' }, ...(options.startRelations ? [{ p6_task_id: list[1].id, task_code: list[1].task_code, task_name: list[1].task_name, is_milestone: false, milestone_type: null, path: ['SS', 'SF'].map((kind, i) => ({ ...relation, relation_id: `risk-rel-${kind}`, successor_id: list[1].id, relation_type: kind, lag_hours: i === 0 ? 0 : null, statement: kind === 'SS' ? '前作业开始约束后作业开始，完成落后不能直接认定后继延期。' : '前作业开始约束后作业完成，须核对开始事实。' })), implication: '路径从开始事件出发，需核对开始事实。' }] : [])],
    network: { has_cycle: !!options.cycle, truncated: !!options.truncated, unresolved_relation_count: options.unresolved ? 2 : 0 },
    evidence_refs: { source_sha256: 'a'.repeat(64), data_date: '2026-09-22', source_row_number: 19, entry_ids: ['risk-entry-1'], mapping_ids: ['risk-mapping-1'], work_task_ids: options.noTaskRefs ? [] : options.multipleTasks ? ['risk-work-task-1', 'risk-work-task-2'] : ['risk-work-task-1'], relation_ids: ['risk-rel-fs'] },
    missing_inputs: ['已解码工作时段及例外日', '权威计划曲线'],
    manager_actions: [{ code: 'VERIFY_INPUTS', label: '补齐风险研判依据', detail: '核对批准事实、计划曲线与日历出处。', target_p6_task_ids: [taskId] }, { code: 'COORDINATE_SUCCESSORS', label: '核对后继交接安排', detail: '与后继责任人确认开始和完成交接条件，落实协调安排。', target_p6_task_ids: [milestone.id] }],
  }
  if (options.impactBranch && taskId === root.id) {
    const first = { ...relation, relation_id: 'impact-ss', successor_id: list[1].id, relation_type: 'SS', lag_hours: 0, statement: '开始约束开始，合成来源0小时' }
    const second = { ...relation, relation_id: 'impact-ff', predecessor_id: list[1].id, relation_type: 'FF', lag_hours: -8, statement: '完成约束完成，合成来源负8小时' }
    result.successors = [{ p6_task_id: list[1].id, task_code: list[1].task_code, task_name: list[1].task_name, is_milestone: false, milestone_type: null, path: [first], implication: '开始事实须核对' }, { ...result.successors[0], path: [first, second] }]
  }
  if (options.impactLarge && taskId === root.id) result.successors = Array.from({ length: 200 }, (_, i) => ({ p6_task_id: `impact-synthetic-${i}`, task_code: `NODE-${i}`, task_name: `合成交接${i}`, is_milestone: i >= 196, milestone_type: i >= 196 ? 'finish' : null, path: [{ ...relation, relation_id: `impact-edge-${i}`, successor_id: `impact-synthetic-${i}`, lag_hours: null }], implication: '仅合成依赖' }))
  if (options.noTaskRefs) result.evidence_refs.work_task_ids = []
  if (options.wrongRiskMicros) result.fact_cutoff = result.fact_cutoff.replace('.123456Z', '.123457Z')
  return result
}

async function session(options = {}) {
  const context = await browser.newContext({ serviceWorkers: 'block', viewport: { width: options.mobile ? 390 : 1440, height: options.mobile ? 844 : 1000 }, timezoneId: 'Africa/Lagos' })
  const actor = { ...user, id: options.actorId || user.id, role: options.role || user.role }
  const currentBatches = pid => options.warningSourceValid ? [...batches(pid), { ...batches(pid)[0], id: warningImportId, file_name: '合成预警引用计划.xer' }] : batches(pid)
  const currentTasks = (pid, iid) => tasks(pid, iid).map((t, i) => iid === warningImportId && i === 0 ? { ...t, id: warningTaskId } : t)
  await context.addInitScript(({ actor, pid, origin }) => {
    if (location.origin === origin && !sessionStorage.getItem('synthetic-risk-initialized')) {
      localStorage.setItem('token', 'synthetic-risk-token'); localStorage.setItem('user', JSON.stringify(actor)); localStorage.setItem('currentProjectId', pid); sessionStorage.setItem('synthetic-risk-initialized', '1')
    }
  }, { actor, pid: a.id, origin })
  const state = { reads: [], writes: [], errors: [], external: [], unexpected: [], decisions: options.savedDecisions || [], riskCount: 0, actorChanged: false, ownersUnavailable: !!options.ownersUnavailable, gates: options.gates || {}, options }
  state.closureIssue = { id: 'synthetic-node-issue', project_id: a.id, work_task_id: 'risk-work-task-1', workpoint_id: 'risk-wp', title: '合成节点整改', category: '进度', risk_level: 'medium', control_measures: '合成原整改要求', responsibility: '合成原责任单位', deadline: '2026-10-05', discovery_image_id: 'synthetic-evidence-image', rectification_image_id: null, review_image_id: null, daily_log_id: 'synthetic-approved-log', status: options.issueStatus || 'open', version: 3, round: 1, owner_id: 'risk-owner', owner_name: '合成节点责任人', review_submitted_by: 'risk-owner', reviewed_by: null, linked_warning_ids: ['synthetic-node-warning'], overdue: false }
  state.closureWarning = { id: 'synthetic-node-warning', project_id: a.id, rule_code: 'synthetic-node-risk', rule_version: 'v1', plan_version: batches(a.id)[0].id, as_of: '2026-10-01', fact_cutoff: '2026-10-01T10:12:13.123456Z', subject_type: 'p6_task', subject_id: tasks(a.id)[0].id, title: '合成节点预警', detail: '合成预警用于办理往返验证', evidence_refs: { p6_task_id: tasks(a.id)[0].id, import_id: batches(a.id)[0].id, workpoint_id: 'risk-wp', as_of: '2026-10-01', fact_cutoff: '2026-10-01T10:12:13.123456Z' }, evidence_sufficient: true, evidence_label: '合成依据充分', severity: 'warning', status: 'open', version: 2, round: 1, owner_id: 'risk-owner', owner_name: '合成节点责任人', due_date: '2026-10-05T23:59:59', linked_issue_id: options.linkedWarning ? state.closureIssue.id : null, linked_issue: options.linkedWarning ? state.closureIssue : null, events: [] }
  if (options.warningSourceValid) state.closureWarning.evidence_refs.risk_context = { import_id: warningImportId, p6_task_id: warningTaskId, as_of: state.closureWarning.as_of, fact_cutoff: state.closureWarning.fact_cutoff }
  await context.route('**/*', async route => {
    try {
    const req = route.request(), url = new URL(req.url()), path = url.pathname.replace(/^\/api\/v1/, ''), method = req.method(), pid = url.searchParams.get('project_id') || a.id
    if (url.origin !== origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    state.reads.push({ path, query: url.search, method, pid, authorization: req.headers().authorization })
    const reply = async (data, status = 200, message = 'synthetic risk replay') => { try { await route.fulfill({ status, contentType: 'application/json', body: JSON.stringify({ code: status, message, data }) }) } catch { /* prior request may be deliberately aborted after a scope change */ } }
    if (options.api && await options.api({ route, request: req, url, path, method, pid, state, actor, reply })) return
    if (path === '/auth/login' && method === 'POST') { assert.deepEqual(req.postDataJSON(), { username: 'synthetic-new-account', password: 'synthetic-only' }); state.actorChanged = true; return reply({ access_token: 'synthetic-risk-new-token', user: newUser }) }
    if (method !== 'GET') {
      const payload = req.postDataJSON(); state.writes.push({ path, payload, method })
      if (path === '/issues/synthetic-node-issue' && method === 'PATCH') {
        assert.equal(payload.expected_version, state.closureIssue.version)
        const gate = state.gates.issueSave
        if (gate && !gate.used) { gate.used = true; await gate.promise }
        const count = state.writes.filter(w => w.path === path).length
        if (options.closureSaveFail && count === 1) { await reply(null, options.closureConflict ? 409 : 503, '合成整改保存失败'); if (gate) gate.delivered = true; return }
        state.closureIssue = { ...state.closureIssue, ...payload, version: state.closureIssue.version + 1 }
        await reply(state.closureIssue); if (gate) gate.delivered = true; return
      }
      if (path === '/warnings/synthetic-node-warning/transition' && method === 'POST') {
        assert.equal(payload.expected_version, state.closureWarning.version)
        const gate = state.gates.warningSave
        if (gate && !gate.used) { gate.used = true; await gate.promise }
        if (options.warningSaveFail && state.writes.filter(w => w.path === path).length === 1) { await reply(null, 409, '合成预警版本冲突'); if (gate) gate.delivered = true; return }
        state.closureWarning = { ...state.closureWarning, version: state.closureWarning.version + 1, status: payload.action === 'acknowledge' ? 'acknowledged' : 'in_progress' }
        await reply({ id: state.closureWarning.id, status: state.closureWarning.status, round: 1, version: state.closureWarning.version }); if (gate) gate.delivered = true; return
      }
      if (path === '/warnings/synthetic-node-warning/issue' && method === 'POST') {
        assert.equal(payload.expected_version, state.closureWarning.version)
        const gate = state.gates.linkSave
        if (gate && !gate.used) { gate.used = true; await gate.promise }
        if (options.linkSaveFail) { await reply(null, 409, '合成关联版本冲突'); if (gate) gate.delivered = true; return }
        assert.equal(payload.issue_id, state.closureIssue.id)
        state.closureWarning = { ...state.closureWarning, version: state.closureWarning.version + 1, linked_issue_id: state.closureIssue.id, linked_issue: state.closureIssue }
        await reply({ warning_id: state.closureWarning.id, warning_version: state.closureWarning.version, issue: state.closureIssue, created: false }); if (gate) gate.delivered = true; return
      }
      if (path === '/measure-decisions' && method === 'POST') {
        assert.ok(/^[0-9a-f-]{36}$/.test(payload.request_id)); assert.equal(payload.expected_context_sha256, 'b'.repeat(64))
        assert.ok(['risk-work-task-1', 'risk-work-task-2'].includes(payload.work_task_id))
        assert.equal('results' in payload.comparison, false, 'Client must not post calculated results')
        assert.equal('computed' in payload, false)
        assert.ok(payload.selection_reason.trim() && payload.review_goal.trim() && payload.issue.owner_id)
        if (options.decisionFail && state.writes.filter(write => write.path === path).length === 1) return reply(null, 503, '合成决定保存失败')
        const previous = state.decisions.find(row => row.request_id === payload.request_id)
        const row = previous || decisionFromInput(payload, state.decisions.length + 1, options, state.actorChanged)
        if (!previous) state.decisions.push(row)
        const gate = state.gates.decision
        if (gate && !gate.used) { gate.used = true; await gate.promise }
        await reply(row)
        if (gate) gate.delivered = true
        return
      }
      if (path !== '/issues' || method !== 'POST') { state.unexpected.push({ path, method }); return route.abort() }
      if (options.issueFail && state.writes.filter(w => w.path === '/issues').length === 1) return reply(null, 503, '合成协调登记失败')
      const gate = state.gates.issue
      if (gate && !gate.used) { gate.used = true; await gate.promise }
      if (options.taskRegistration) { state.closureIssue = {...state.closureIssue,...payload,id:'synthetic-node-issue',status:'open',version:1}; await reply(state.closureIssue) } else await reply({ id:'risk-created-issue',project_id:payload.project_id,...payload,status:'open',version:1 })
      if (gate) gate.delivered = true
      return
    }
    if (path === '/projects') return reply(state.actorChanged ? [b] : [a, b])
    if (path === '/workpoints' || path === '/workpoints/tree') return reply([{id:'risk-wp',project_id:pid,name:'合成桥梁部位',node_type:'subdivision',children:[]}, ...(options.otherWorkpointChoice ? [{id:'risk-other-wp',project_id:pid,name:'合成另一部位',node_type:'subdivision',children:[]}] : [])])
    if (options.rolePipeline && path === '/reports/weekly') return reply([pipelineReport])
    if (options.rolePipeline && path === '/reports/monthly') return reply([])
    if (options.rolePipeline && path === `/reports/weekly/${pipelineReport.id}/correction-impact`) return reply({ report_id: pipelineReport.id, report_kind: 'weekly', affected: false, corrections: [], note: '合成冻结版本' })
    if (options.rolePipeline && path === `/reports/weekly/${pipelineReport.id}/sources`) return reply({ report_id: pipelineReport.id, report_kind: 'weekly', frozen: true, source_state: 'captured', items: [
      { source_kind: 'daily_log', source_id: 'synthetic-approved-log', source_version: 4, content_sha256: 'a'.repeat(64), captured_at: '2026-10-01T10:12:13.123456Z', link: '/daily-logs/synthetic-approved-log', note: '合成批准日报' },
      { source_kind: 'image', source_id: 'synthetic-evidence-image', source_version: null, content_sha256: 'a'.repeat(64), captured_at: '2026-10-01T10:12:13.123456Z', link: '/images?focus=synthetic-evidence-image', note: '合成现场影像' },
    ], note: '合成软件验收，不代表真实项目' })
    if (options.rolePipeline && path === `/reports/weekly/${pipelineReport.id}/integrity`) return reply({ report_id: pipelineReport.id, report_kind: 'weekly', verdict: 'intact', total_sources: 2, intact: 2, changed: [], unverifiable: [], limits: ['内容一致不证明工程事实真实'] })
    if (path === '/issues/owners') return state.ownersUnavailable ? reply(null, 503, '合成责任人接口不可用') : reply([{ id: 'risk-owner', name: '合成节点责任人', role: 'technician' }])
    if (path === '/images') return reply({ items: [], total: 0 })
    if (path === '/measure-decisions/context') {
      const iid = url.searchParams.get('import_id'), taskId = url.searchParams.get('p6_task_id')
      assert.ok(currentTasks(pid, iid).some(task => task.id === taskId), 'Decision context must use an internal task in the selected batch')
      const originalTaskId = iid === warningImportId && taskId === warningTaskId ? tasks(pid, iid)[0].id : taskId
      const originalData = decisionContext(pid, iid, originalTaskId, url.searchParams, options, state.actorChanged)
      const data = originalTaskId === taskId ? originalData : JSON.parse(JSON.stringify(originalData).replaceAll(originalTaskId, taskId))
      const gate = state.gates.decisionContext
      if (gate && !gate.used && pid === a.id && !state.actorChanged) { gate.used = true; await gate.promise; await reply(data); gate.delivered = true; return }
      return reply(data)
    }
    if (path === '/measure-decisions') {
      assert.equal(url.searchParams.has('as_of'), false, 'Saved decisions must not be filtered by the new dynamic construction date')
      assert.equal(url.searchParams.has('fact_cutoff'), false, 'Saved decisions must keep each original knowledge cutoff')
      return reply(state.decisions.filter(row => row.project_id === pid && row.import_id === url.searchParams.get('import_id') && row.p6_task_id === url.searchParams.get('p6_task_id')))
    }

    const centerItems = (ids) => ids.filter(id => ['risk-work-task-1', 'risk-work-task-2'].includes(id)).map((id, i) => ({ work_task_id: id, project_id: pid, workpoint_id: 'risk-wp', process_code: `施工-${id.endsWith('2') ? 2 : 1}`, process_name: `合成施工任务${id.endsWith('2') ? 2 : 1}`, metric_code: 'quantity', unit: 'm³', status: 'open', source_kind: 'synthetic', target_quantity: 100, plans: [{ mapping_id: 'risk-mapping-1', p6_task_id: tasks(pid)[0].id, import_id: batches(pid)[0].id, task_code: 'PILE-01', task_name: '桩基施工', allocation_ratio: 1, version_number: 1 }], actuals: [{ metric_code: 'quantity', unit: 'm³', source_kind: 'synthetic', net_quantity: 60, entry_count: 1 }], actual_total: 60, evidence: { daily_log_count: 1, image_count: 1, has_evidence: true }, todos: options.withTodo ? [{ id: 'synthetic-node-warning', issue_id: options.withTodo === 'issue' ? 'synthetic-node-issue' : null, title: '合成责任事项', evidence_sufficient: true }] : [], data_gaps: [], report_hint: '合成来源任务' }))
    const normalizedCutoff = value => !value ? null : value.length === 10 ? `${value}T23:59:59.999999` : value.replace(/Z$/, '')
    if (path === '/ledger/task-center') {
      const gate = state.gates.center
      if (gate && !gate.used) { gate.used = true; await gate.promise }
      const requested = url.searchParams.getAll('work_task_id')
      const ids = requested.length ? requested : ['risk-work-task-1', 'risk-work-task-2']
      const items = options.missingSourceTask ? [] : centerItems(ids)
      const value = { project_id: options.wrongCenter ? b.id : pid, as_of: url.searchParams.get('as_of'), fact_cutoff: normalizedCutoff(url.searchParams.get('fact_cutoff')), items, summary: { task_count: items.length, with_actual: items.length, without_actual: 0, without_evidence: 0, with_todos: 0 }, notes: [] }
      await reply(value); if (gate) gate.delivered = true; return
    }
    if (path === '/ledger/tasks') {
      state.taskReadCount = (state.taskReadCount || 0) + 1
      const gate = state.gates.taskRead
      if (gate && !gate.used && pid === a.id) { gate.used = true; await gate.promise }
      let items = centerItems(options.singleTaskChoice ? ['risk-work-task-1'] : ['risk-work-task-1','risk-work-task-2']).map(item => ({...item,id:item.work_task_id}))
      if (options.otherWorkpointChoice) items.push({...items[0],id:'risk-work-task-other',process_code:'OTHER',process_name:'合成另一部位任务',workpoint_id:'risk-other-wp'})
      if (options.missingRecordedTask) items = items.filter(item => item.id !== 'risk-work-task-1')
      if (options.closedRecordedTask) items = items.map(item => ({...item,status:item.id === 'risk-work-task-1' ? 'closed' : item.status}))
      if (options.wrongTaskCandidates) items = items.map((item,i) => i === 0 ? {...item,project_id:b.id} : item)
      if (options.taskReadFailFirst && state.taskReadCount === 1) await reply(null,503,'合成任务元数据读取失败')
      else await reply({items})
      if (gate) gate.delivered = true
      return
    }
    if (path === '/data-assets/overview') return reply({ summary: { approved_log_count: 0, workpoint_count: 0 }, ledger: { amounts: [], approved_logs_without_ledger: [], entries_without_price: 0 }, fields: [], metrics: [], records: [] })
    if (path === '/daily-logs/verification-summary') return reply({ total: 0, intact: 0, tampered: 0, unsigned: 0, coverage_percent: 0 })
    if (path === '/provenance/summary') return reply({ project_id: pid, scope: 'current_project', daily_logs: {}, site_images: {}, total: { daily_logs: 0, site_images: 0 }, real_totals: { daily_logs: 0, site_images: 0 }, definitions: {}, caveats: ['合成验收项目，没有真实成效样本'] })
    const sourceMatch = path.match(/^\/ledger\/tasks\/([^/]+)\/entries$/)
    if (sourceMatch) {
      const gate = state.gates.source
      if (gate && !gate.used) { gate.used = true; await gate.promise }
      const count = state.reads.filter(r => r.path === path).length
      if (options.sourceFail && count === 1) return reply(null, 503, '合成来源读取失败')
      const id = decodeURIComponent(sourceMatch[1]), offset = Number(url.searchParams.get('offset') || 0)
      const entry = { id: 'synthetic-entry-original', work_task_id: id, metric_code: 'quantity', unit: 'm³', quantity: '60', occurrence_date: '2026-10-01', released_at: '2026-10-01T07:00:00', source_log_id: options.noSourceLog ? null : 'synthetic-approved-log', source_revision: 3, source_kind: 'synthetic', evidence_image_ids: ['synthetic-evidence-image'], kind: 'original', corrects_entry_id: null }
      let entries = options.noSourceRows ? [] : [entry]
      if (options.sourceCorrections) entries.push({ ...entry, id: 'synthetic-entry-reversal', kind: 'reversal', quantity: '-60', corrects_entry_id: entry.id }, { ...entry, id: 'synthetic-entry-replacement', kind: 'replacement', quantity: '55', corrects_entry_id: entry.id })
      if (options.sourcePaged && offset === 0) entries = Array.from({ length: 50 }, (_, i) => ({ ...entry, id: `synthetic-entry-page-${i}`, source_log_id: null }))
      if (options.sourcePaged && offset > 0) entries = [{ ...entry, id: 'synthetic-entry-page-last' }]
      await reply({ project_id: options.wrongSources ? b.id : pid, work_task_id: id, as_of: url.searchParams.get('as_of'), fact_cutoff: normalizedCutoff(url.searchParams.get('fact_cutoff')), items: entries, offset, has_more: !!options.sourcePaged && offset === 0 })
      if (gate) gate.delivered = true; return
    }
    if (path === '/daily-logs/synthetic-approved-log') return options.logMissing ? reply(null, 404, '合成来源日报不可访问') : reply({ id: 'synthetic-approved-log', project_id: pid, workpoint_id: 'risk-wp', work_task_id: 'risk-work-task-1', date: '2026-10-01', status: 'submitted', version: 4, revision_number: options.sameLogRevision ? 3 : 4, quantity_done: 60, quantity_unit: 'm³', completion: '合成批准记录供办理链验收', construction_part: '合成桥梁部位', process: '桩基施工', crew: '合成班组', source_kind: 'synthetic', counts_as_real: false, image_count: 1, approved_by_name: '合成批准人', output_value_published_at: '2026-10-01T07:00:00Z', images: [{ id: 'synthetic-evidence-image', original_filename: '合成验收影像.png', recognition_status: 'pending', thumbnail_path: 'synthetic-only', file_path: 'synthetic-only' }] })
    if (path === '/daily-logs/synthetic-approved-log/readiness') return reply({ ready: true, missing: [], image_count: 1 })
    if (path === '/daily-logs/synthetic-approved-log/evidence-reviews') return reply([])
    if (/^\/projects\/[^/]+\/dictionaries$/.test(path)) return reply({ crews: [], processes: [], units: ['m³'] })
    if (path === '/vocabulary/units') return reply({ units: ['m³'] })
    if (path === '/images/synthetic-evidence-image') {
      const gate = state.gates.image
      if (gate && !gate.used) { gate.used = true; await gate.promise }
      const image = { id: options.wrongImageId ? 'another-image' : 'synthetic-evidence-image', project_id: options.wrongImageProject ? b.id : a.id, original_filename: '合成引用原件.png', file_type: 'png', capture_method: 'upload', capture_time: '2026-10-01T05:00:00Z', created_at: '2026-10-01T06:00:00Z', recognition_status: 'recognized', workpoint_id: 'risk-wp', workpoint_name: '合成桥梁部位', uploader_name: '合成核对人', file_size: 100, source_kind: 'synthetic', source_kind_label: '合成验收资料', counts_as_real: false }
      await (options.imageMissing ? reply(null, 404, '合成引用原件不可访问') : reply(image))
      if (gate) gate.delivered = true
      return
    }
    if (path === '/images/synthetic-evidence-image/related-logs') return options.relatedMissing ? reply(null, 503, '合成日报关联读取失败') : reply(options.noSourceLog ? [] : [{ id: 'synthetic-approved-log', date: '2026-10-01', status: 'submitted' }])
    if (path === '/ai-observations/by-image/synthetic-evidence-image') return reply([{ id: 'synthetic-current-observation', project_id: a.id, primary_image_id: 'synthetic-evidence-image', status: 'pending', attempt: 2, provider: 'synthetic', model_name: '受控合成接口', is_referenced: false, fields: { quantity_done: '61' }, confirmations: {}, field_citations: { quantity_done: ['synthetic-evidence-image'] }, contradictions: [], created_at: '2026-10-02T09:00:00Z' }])
    if (path === '/images/synthetic-evidence-image/file' && options.fileMissing) return route.fulfill({ status: 404, contentType: 'application/json', body: JSON.stringify({ message: '合成文件缺失' }) })
    if (/^\/images\/synthetic-evidence-image\/(thumbnail|file)$/.test(path)) return route.fulfill({ status: 200, contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jz0kAAAAASUVORK5CYII=', 'base64') })

    if (path === '/p6/imports') return reply(currentBatches(pid))
    if (path === '/p6/tasks') {
      let rows=currentTasks(pid,url.searchParams.get('import_id')||batches(pid)[0].id)
      if(options.triage) rows=rows.map((row,i)=>({...row,source_status:'captured',excluded:options.triageExcluded&&i===2}))
      if(options.triageLarge) rows=[...rows,...Array.from({length:9},(_,i)=>({...rows[i%3],id:`triage-task-${i}`,task_id:`source-triage-${i}`,task_code:`T-${String(i).padStart(2,'0')}`,task_name:`合成队列作业${i}`}))]
      return reply({items:rows})
    }
    if (path === '/p6/variance') {
      const iid = url.searchParams.get('import_id') || batches(pid)[0].id
      if(options.triage) {
        if(options.triageFail) return reply(null,503,'合成进度核对读取失败')
        let rows=tasks(pid,iid)
        if(options.triageLarge) rows=[...rows,...Array.from({length:9},(_,i)=>({...rows[i%3],id:`triage-task-${i}`,task_id:`source-triage-${i}`,task_code:`T-${String(i).padStart(2,'0')}`,task_name:`合成队列作业${i}`}))]
        return reply({project_id:options.triageForeign?b.id:pid,as_of:url.searchParams.get('as_of'),fact_cutoff:normalizedCutoff(url.searchParams.get('fact_cutoff')),import:{...batches(pid).find(i=>i.id===iid),imported_at:options.triageFuture?'2026-10-02T00:00:00Z':'2026-09-21T09:00:00Z'},summary:{task_total:rows.length},notes:[],items:rows.map((row,i)=>({...row,p6_task_id:row.id,import_id:iid,status:options.triageNormal?(i===0?'on_track':'no_data'):'lagging',is_critical:i===1?true:i===0?false:null,total_float_hours:i===2?0:null,critical_basis:'p6_export',actual_quantity:60,planned_quantity:100}))})
      }
      return reply({ project_id: pid, as_of: url.searchParams.get('as_of'), fact_cutoff: url.searchParams.get('fact_cutoff'), import: batches(pid).find(i => i.id === iid), summary: { task_total: 3, aligned_total: 1, excluded_total: 0, lagging_count: 1, on_track_count: 0, ahead_count: 0, no_data_count: 2, planned_quantity_total: null, actual_quantity_total: null, planned_value_total: null, actual_value_total: null }, items: tasks(pid, iid).map((task, index) => ({ ...task, task_id: task.task_id, p6_task_id: task.id, import_id: iid, actual_quantity: index === 0 ? 60 : null, quantity_gap: index === 0 ? 40 : null, planned_percent: null, actual_percent: index === 0 ? 60 : null, percent_gap: null, planned_finish: '2026-09-28', forecast_finish: null, schedule_gap_days: null, planned_value: null, actual_value: null, value_gap: null, status: index === 0 ? 'lagging' : 'no_data', note: null })), notes: [] })
    }
    const riskMatch = path.match(/^\/p6\/imports\/([^/]+)\/risk$/)
    if (riskMatch) {
      state.riskCount += 1
      const iid = decodeURIComponent(riskMatch[1]), taskId = url.searchParams.get('p6_task_id')
      if (!currentTasks(pid, iid).some(task => task.id === taskId)) return reply(null, 404, '批次内作业不存在')
      const originalTaskId = iid === warningImportId && taskId === warningTaskId ? tasks(pid, iid)[0].id : taskId
      const originalData = assessment(pid, iid, originalTaskId, url.searchParams, options, state.actorChanged)
      const data = originalTaskId === taskId ? originalData : JSON.parse(JSON.stringify(originalData).replaceAll(originalTaskId, taskId))
      const gate = state.gates.risk
      if (gate && !gate.used && pid === a.id && !iid.endsWith('-2') && !state.actorChanged) { gate.used = true; await gate.promise; await reply(data); gate.delivered = true; return }
      if ((options.riskFail && state.riskCount === 1) || options.forbidden) return reply(null, options.forbidden ? 403 : 503, options.forbidden ? '当前研判未授权' : '合成研判读取失败')
      return reply(data)
    }
    const importMatch = path.match(/^\/p6\/imports\/([^/]+)$/)
    if (importMatch) return reply(currentBatches(pid).find(i => i.id === decodeURIComponent(importMatch[1])))
    if (path === '/dashboard/kpi') return reply({ active_workpoints: 1, today_personnel: 0, total_images: 0, total_workpoints: 1 })
    if (path === '/dashboard/multi-project-summary') return reply([])
    if (path === '/dashboard/pilot-metrics') return reply({ sample_size: 0, note: '合成工程验证' })
    if (path === '/dashboard/progress-trend') return reply({ items: [], basis: 'actual_entries' })
    if (path === '/issues/stats') return reply({ open: 0, dispatched: 0, rectifying: 0, resolved: 0, closed: 0, voided: 0, overdue: 0, total: 0, active: 0 })
    if (path === '/issues/my-todo') return reply({ scope: 'none', scope_note: '', total: 0, items: [] })
    const linkedDecision = state.decisions.find(row => [
      `/issues/${row.issue_id}`, `/issues/${row.issue_id}/history`, `/measure-decisions/by-issue/${row.issue_id}`,
    ].includes(path))
    if (linkedDecision) {
      if (path === `/measure-decisions/by-issue/${linkedDecision.issue_id}`) return reply(linkedDecision)
      if (path.endsWith('/history')) return reply([])
      return reply({ ...state.closureIssue, ...linkedDecision.issue, linked_warning_ids: [] })
    }
    if (path === '/issues') return reply(options.withTodo ? [state.closureIssue] : [])
    if (path === '/issues/synthetic-node-issue') {
      const gate = state.gates.issueRead
      if (gate && !gate.used) { gate.used = true; await gate.promise }
      await reply(options.wrongClosureProject ? { ...state.closureIssue, project_id: b.id } : { ...state.closureIssue, owner_id: options.ownIssue ? actor.id : state.closureIssue.owner_id })
      if (gate) gate.delivered = true; return
    }
    if (path === '/issues/synthetic-node-issue/history') return reply([])
    if (path === '/measure-decisions/by-issue/synthetic-node-issue') return options.closureAssociationFail ? reply(null, 503, '合成关联决定无法读取') : reply(null)
    if (path === '/warnings') return reply({ items: [state.closureWarning], total: 1, page: 1, page_size: 20, counts: { open: 1, acknowledged: 0, in_progress: 0, pending_review: 0, closed: 0, dismissed: 0, evidence_insufficient_open: 0 } })
    if (path === '/warnings/synthetic-node-warning') return reply(options.wrongWarningId ? { ...state.closureWarning, id: 'another-warning' } : state.closureWarning)
    if (path === '/warnings/outbox/pending') return reply({ items: [], pending: 0, counts: { pending: 0, delivered: 0, failed: 0, retrying: 0 }, channels: [], scheduler_enabled: false })
    if (path === '/images/uploaders') return reply([])
    if (path === '/images') return reply({ items: [], total: 0, page: 1, page_size: 20 })
    if (path === '/warnings/inbox/messages') return reply({ items: [], total: 0, unread: 0, page: 1, page_size: 20 })
    state.unexpected.push({ path, method }); return route.abort()
    } catch (error) {
      state.unexpected.push({ path: new URL(route.request().url()).pathname, fixture_assertion: error.message })
      await route.abort().catch(() => {})
    }
  })
  const page = await context.newPage(); page.setDefaultTimeout(12000); page.setDefaultNavigationTimeout(45000); page.on('pageerror', error => state.errors.push(error.message))
  return { context, page, state }
}
async function open(s, query = '') { await s.page.goto(`${base}/project-control/plan/p6?as_of=2026-10-01${query}`, { waitUntil: 'domcontentloaded' }) }
async function ready(s, headline = '桩基未完成，优先核对节点交接') { await s.page.getByText(headline, { exact: true }).waitFor({ timeout: 45000 }) }
async function choose(s, label, name) { await s.page.getByRole('combobox', { name: label, exact: false }).click(); await s.page.getByRole('option', { name, exact: true }).click() }
async function waitGate(gate) { const until = Date.now() + 12000; while (!gate.used && Date.now() < until) await new Promise(r => setTimeout(r, 10)); assert.equal(gate.used, true) }
async function release(gate) { gate.resolve(); const until = Date.now() + 12000; while (!gate.delivered && Date.now() < until) await new Promise(r => setTimeout(r, 10)); assert.equal(gate.delivered, true); }
async function register(s) { await s.page.getByRole('button', { name: '登记协调事项', exact: true }).first().click(); await s.page.getByRole('dialog', { name: '登记进度协调事项' }).waitFor() }
async function draftDecision(s, skipOwner = false) {
  await open(s); await ready(s); await s.page.getByRole('button', { name: '开始比较', exact: true }).click()
  await choose(s, '关联施工任务', '施工-1 · 合成施工任务1 · m³')
  for (const [name, productivity] of [['当前组织', '10'], ['资源增配', '20']]) {
    await s.page.getByRole('tab', { name, exact: true }).click()
    await s.page.getByLabel('有效生产率（m³/作业日）', { exact: true }).fill(productivity)
    await s.page.getByLabel('准备/调配作业日', { exact: true }).fill('1')
    await s.page.getByLabel('生产率、准备时间与资源可用性的依据', { exact: true }).fill(`合成输入依据：${name}`)
  }
  await s.page.getByRole('table', { name: '处置方案比较结果' }).getByRole('row').filter({ hasText: '资源增配' }).getByRole('button', { name: '采用为处置草案' }).click()
  await s.page.getByRole('dialog', { name: '保存处置决定与责任事项' }).waitFor()
  if (!skipOwner) await choose(s, '决定责任人', '合成节点责任人')
  await s.page.getByLabel('责任单位', { exact: true }).fill('合成落实班组')
  await s.page.getByLabel('选择理由', { exact: true }).fill('合成原选择理由')
  await s.page.getByLabel('实施后复查目标', { exact: true }).fill('核对区间批准量及资源实际到位情况')
}
async function caseRun(name, options, check) {
  if (process.env.P6_RISK_UI_CASE_FILTER && !name.includes(process.env.P6_RISK_UI_CASE_FILTER)) return
  if (process.env.MEASURE_DECISION_CASE && !name.includes(process.env.MEASURE_DECISION_CASE)) return
  const s = await session(options)
  try { await check(s); assert.deepEqual(s.state.errors, [], 'browser errors'); assert.deepEqual(s.state.external, [], 'outside requests'); assert.deepEqual(s.state.unexpected, [], 'Every API requires an explicit synthetic mock'); assert.equal(s.state.writes.some(w => !['/issues', '/measure-decisions', '/issues/synthetic-node-issue', '/warnings/synthetic-node-warning/transition', '/warnings/synthetic-node-warning/issue'].includes(w.path)), false, 'unexpected write'); results.push({ name, passed: true }); console.log(`PASS ${name}`) }
  catch (error) { results.push({ name, passed: false, error: error.message, unexpected: s.state.unexpected, browser_errors: s.state.errors, reads: s.state.reads.map(({ path, query, method, pid }) => ({ path, query, method, pid })), body: (await s.page.locator('body').innerText().catch(() => '')).slice(0, 3000) }); console.error(`FAIL ${name}: ${error.message.split('\n')[0]}`); await s.page.screenshot({ path: resolve(output, `failure-${results.length}.png`), fullPage: true }).catch(() => {}) }
  finally { for (const gate of Object.values(s.state.gates)) gate.resolve(); await s.context.close() }
}
if (process.env.P6_RISK_UI_FIXTURE_ONLY !== '1') {
try {
  await caseRun('D03 scoped owner failure keeps the complete draft and offers an explicit retry', { ownersUnavailable: true }, async s => {
    await draftDecision(s, true)
    const form = s.page.getByRole('dialog', { name: '保存处置决定与责任事项' })
    await form.getByText(/合成责任人接口不可用/).waitFor()
    assert.equal(await form.getByLabel('选择理由', { exact: true }).inputValue(), '合成原选择理由')
    assert.equal(s.state.writes.length, 0)
    s.state.ownersUnavailable = false
    await form.getByRole('button', { name: '重读本项目责任人', exact: true }).click()
    await choose(s, '决定责任人', '合成节点责任人')
    assert.equal(await form.getByLabel('选择理由', { exact: true }).inputValue(), '合成原选择理由')
    assert.equal(await form.getByText(/合成责任人接口不可用/).count(), 0)
    assert.equal(s.state.writes.length, 0)
    assert.ok(s.state.reads.filter(read => read.path === '/issues/owners').every(read => read.pid === a.id))
  })
  await caseRun('D03 scoped task switch clears assumptions even with identical quantity and unit', { multipleTasks: true, sameTaskQuantity: true }, async s => {
    await open(s); await ready(s); await s.page.getByRole('button', { name: '开始比较', exact: true }).click()
    await choose(s, '关联施工任务', '施工-1 · 合成施工任务1 · m³')
    await s.page.getByLabel('待完成数量', { exact: true }).fill('55')
    await s.page.getByLabel('可用作业日', { exact: true }).fill('5'); await s.page.getByLabel('费用币种', { exact: true }).fill('NGN')
    await s.page.getByLabel('有效生产率（m³/作业日）', { exact: true }).fill('17')
    await s.page.getByLabel('单次增量成本', { exact: true }).fill('19')
    await s.page.getByLabel('生产率、准备时间与资源可用性的依据', { exact: true }).fill('仅适用于任务一的合成岗位依据')
    await choose(s, '关联施工任务', '施工-2 · 合成施工任务2 · m³')
    assert.equal(await s.page.getByLabel('待完成数量', { exact: true }).inputValue(), '40', 'Switching tasks must restore the selected frozen quantity even when the props have equal values')
    for (const label of ['可用作业日', '费用币种', '有效生产率（m³/作业日）', '单次增量成本', '生产率、准备时间与资源可用性的依据']) assert.equal(await s.page.getByLabel(label, { exact: true }).inputValue(), '', `${label} must not migrate to another task`)
    assert.equal(s.state.writes.length, 0)
  })
  await caseRun('D03 explicit task choice before saving a complete decision', { multipleTasks: true }, async s => {
    await open(s); await ready(s)
    await s.page.getByRole('button', { name: '开始比较', exact: true }).click()
    await s.page.getByRole('combobox', { name: '关联施工任务', exact: true }).waitFor()
    assert.equal(await s.page.getByLabel('待完成数量', { exact: true }).inputValue(), '', 'No P6 aggregate or first task is chosen implicitly')
    await choose(s, '关联施工任务', '施工-2 · 合成施工任务2 · m³')
    assert.equal(await s.page.getByLabel('待完成数量', { exact: true }).inputValue(), '20', 'Use only the selected task remaining quantity')
    assert.equal(s.state.writes.length, 0)
  })
  await caseRun('D02 same-payload retry keeps request UUID and unknown costs without an ordinary Issue write', { decisionFail: true }, async s => {
    await draftDecision(s)
    await s.page.getByRole('button', { name: '确认保存决定', exact: true }).click(); await s.page.getByText(/合成决定保存失败.*输入已保留/).waitFor()
    assert.equal(await s.page.getByLabel('选择理由', { exact: true }).inputValue(), '合成原选择理由')
    await s.page.getByRole('button', { name: '确认保存决定', exact: true }).click(); await s.page.getByRole('button', { name: '资源增配 · 2026-10-01 · 办理中', exact: true }).waitFor()
    assert.equal(s.state.writes.length, 2); assert.deepEqual(s.state.writes[0].payload, s.state.writes[1].payload)
    assert.equal(s.state.decisions.length, 1); assert.ok(s.state.writes.every(write => write.path === '/measure-decisions'))
    assert.equal(s.state.writes[1].payload.comparison.currency, null); assert.equal(s.state.writes[1].payload.comparison.measures[1].mobilizationCost, null)
    assert.equal(s.state.decisions[0].comparison_snapshot.results[1].incremental_cost, null)
  })
  await caseRun('D02 changing a retained selection reason creates a fresh request UUID', { decisionFail: true }, async s => {
    await draftDecision(s); await s.page.getByRole('button', { name: '确认保存决定', exact: true }).click(); await s.page.getByText(/合成决定保存失败.*输入已保留/).waitFor()
    await s.page.getByLabel('选择理由', { exact: true }).fill('核对后更新选择理由')
    await s.page.getByRole('button', { name: '确认保存决定', exact: true }).click(); await s.page.getByRole('button', { name: '资源增配 · 2026-10-01 · 办理中', exact: true }).waitFor()
    assert.notEqual(s.state.writes[0].payload.request_id, s.state.writes[1].payload.request_id)
    assert.equal(s.state.writes[1].payload.selection_reason, '核对后更新选择理由'); assert.equal(s.state.decisions.length, 1)
  })
  await caseRun('D03 saved decisions survive a later risk date with their own original cutoffs', {}, async s => {
    await draftDecision(s); await s.page.getByRole('button', { name: '确认保存决定', exact: true }).click(); await s.page.getByRole('button', { name: '资源增配 · 2026-10-01 · 办理中', exact: true }).waitFor()
    await s.page.getByLabel('研判施工截至', { exact: true }).fill('2026-10-02'); await ready(s)
    await s.page.getByRole('button', { name: '资源增配 · 2026-10-01 · 办理中', exact: true }).click()
    await s.page.getByText(/施工截至 2026-10-01 · 已知事实截至/).waitFor()
    assert.ok(s.state.reads.filter(read => read.path === '/measure-decisions').every(read => !new URLSearchParams(read.query).has('as_of') && !new URLSearchParams(read.query).has('fact_cutoff')))
  })
  await caseRun('D03 late task context from the former project cannot replace the current choices', { gates: { decisionContext: deferred() } }, async s => {
    await open(s); await ready(s); await waitGate(s.state.gates.decisionContext)
    await s.page.getByRole('combobox').first().click(); await s.page.getByRole('option', { name: b.name, exact: true }).click(); await ready(s, 'B项目当前节点研判')
    await s.page.getByRole('button', { name: '开始比较', exact: true }).click(); await release(s.state.gates.decisionContext)
    await choose(s, '关联施工任务', '施工-1 · B项目合成施工任务1 · m³')
    assert.equal(await s.page.getByLabel('待完成数量', { exact: true }).inputValue(), '40')
    assert.equal(await s.page.getByText('所选任务：合成施工任务1', { exact: false }).count(), 0)
    assert.equal(s.state.writes.length, 0)
  })
  await caseRun('D03 wrong-project task context offers no selectable assumed binding', { decisionWrongScope: true }, async s => {
    await open(s); await ready(s); await s.page.getByRole('button', { name: '开始比较', exact: true }).click()
    await s.page.getByText(/任务依据与当前计划、作业或截点不一致/).waitFor()
    assert.equal(await s.page.getByRole('combobox', { name: '关联施工任务', exact: true }).isDisabled(), true); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('D03 390px comparison and decision form stay within the viewport', { mobile: true }, async s => {
    await draftDecision(s)
    const size = await s.page.evaluate(() => ({ width: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth, dialog: document.querySelector('[role="dialog"]')?.getBoundingClientRect().width }))
    assert.ok(size.scroll <= size.width + 1, JSON.stringify(size)); assert.ok(size.dialog <= size.width, JSON.stringify(size))
    await s.page.screenshot({ path: resolve(output, 'measure-decision-mobile-390.png'), fullPage: true })
  })
  await caseRun('Main view connects anomaly, milestone and actual manager action', {}, async s => {
    await open(s); await ready(s); await s.page.getByText('完成里程碑', { exact: true }).last().waitFor(); await s.page.getByText('经理下一步', { exact: true }).waitFor()
    assert.equal(await s.page.getByText('P6 导出总浮时', { exact: true }).isVisible(), false)
    await s.page.screenshot({ path: resolve(output, 'risk-desktop.png'), fullPage: true })
    const req = s.state.reads.find(r => r.path.endsWith('/risk')); assert.equal(new URLSearchParams(req.query).get('p6_task_id'), tasks(a.id)[0].id)
    assert.equal(s.state.writes.length, 0)
  })
  await caseRun('Dependency node click uses internal ID within the fixed batch', {}, async s => {
    await open(s); await ready(s); await s.page.getByRole('button', { name: 'MILE-01 · 节点交付', exact: true }).first().click(); await ready(s, '当前交付节点待核对')
    assert.equal(new URL(s.page.url()).searchParams.get('risk_task_id'), tasks(a.id)[2].id)
    assert.equal(new URLSearchParams(s.state.reads.filter(r => r.path.endsWith('/risk')).at(-1).query).get('p6_task_id'), tasks(a.id)[2].id)
  })
  await caseRun('SS and SF retain start-event meaning with original lag only in evidence', { startRelations: true }, async s => {
    await open(s); await ready(s); await s.page.getByText('→ 开始约束开始 →', { exact: true }).waitFor(); await s.page.getByText('→ 开始约束完成 →', { exact: true }).waitFor()
    await s.page.getByRole('button', { name: '路径约束出处' }).last().click(); await s.page.getByText(/前作业开始约束后作业完成，须核对开始事实/).waitFor()
    assert.doesNotMatch(await s.page.locator('main').innerText(), /预测延期\s*\d/)
  })
  await caseRun('Known zero remains zero; no fabricated duration or forecast', { zero: true }, async s => {
    await open(s); await ready(s); assert.match(await s.page.locator('main').innerText(), /已入账 0 m³/)
    await s.page.getByRole('button', { name: '核查依据与读取边界' }).click(); await s.page.getByText('0 小时', { exact: true }).waitFor(); await s.page.getByText(/影响天数、完工预测均未取得/).waitFor()
  })
  await caseRun('Unknown target and actual never become zero remaining work', { unknown: true, unknownTarget: true }, async s => {
    await open(s); await ready(s); assert.match(await s.page.locator('main').innerText(), /已入账 未取得/)
    await s.page.getByRole('button', { name: '开始比较', exact: true }).click(); assert.equal(await s.page.getByLabel('待完成数量', { exact: true }).inputValue(), '')
    assert.equal(await s.page.getByLabel('费用币种', { exact: true }).inputValue(), '')
  })
  await caseRun('Incomparable source groups do not supply an automatic measure quantity', { incomparable: true }, async s => {
    await open(s); await ready(s); await s.page.getByRole('button', { name: '开始比较', exact: true }).click(); assert.equal(await s.page.getByLabel('待完成数量', { exact: true }).inputValue(), '')
  })
  await caseRun('User-selected construction and knowledge dates both reach the API', {}, async s => {
    await open(s); await ready(s); await s.page.getByLabel('研判施工截至', { exact: true }).fill('2026-09-28'); await ready(s)
    await s.page.getByLabel('研判已知事实截至（UTC）', { exact: true }).fill('2026-09-30'); await ready(s)
    const q = new URLSearchParams(s.state.reads.filter(r => r.path.endsWith('/risk')).at(-1).query); assert.equal(q.get('as_of'), '2026-09-28'); assert.equal(q.get('fact_cutoff'), '2026-09-30')
  })
  await caseRun('Warning deep link preserves batch task and precise UTC instant', {}, async s => {
    const iid = batches(a.id)[1].id, task = tasks(a.id, iid)[0].id
    await open(s, `&import_id=${iid}&risk_task_id=${task}&fact_cutoff=2026-09-30T11%3A12%3A13Z`); await ready(s, '第二批次当前节点研判')
    const req = s.state.reads.find(r => r.path.endsWith('/risk')), q = new URLSearchParams(req.query)
    assert.equal(req.path, `/p6/imports/${iid}/risk`); assert.equal(q.get('p6_task_id'), task); assert.equal(q.get('fact_cutoff'), '2026-09-30T11:12:13Z')
    assert.equal(await s.page.getByLabel('研判已知事实截至（UTC）').inputValue(), '2026-09-30T11:12:13Z')
  })
  await caseRun('Missing fixed task never falls back to another task', {}, async s => {
    await open(s, `&import_id=${batches(a.id)[0].id}&risk_task_id=${tasks(a.id, batches(a.id)[1].id)[0].id}`)
    await s.page.getByText(/指定研判作业不存在或不属于此计划版本/).waitFor(); assert.equal(s.state.riskCount, 0)
  })
  await caseRun('Missing fixed batch never falls back to latest import', {}, async s => {
    await open(s, '&import_id=absent-batch&risk_task_id=absent-task'); await s.page.getByText(/指定计划版本不存在或不属于当前项目/).waitFor(); assert.equal(s.state.riskCount, 0)
  })
  await caseRun('Invalid fixed date is visible and is not replaced with today', {}, async s => {
    await s.page.goto(`${base}/project-control/plan/p6?as_of=2026-02-31`); await s.page.getByText(/固定研判截点格式无效/).waitFor(); assert.equal(s.state.riskCount, 0)
  })
  await caseRun('Read failure stays distinct from no risk and retries successfully', { riskFail: true }, async s => {
    await open(s); await s.page.getByText(/合成研判读取失败/).waitFor(); await s.page.getByRole('button', { name: '重试研判', exact: true }).click(); await ready(s); assert.equal(s.state.riskCount, 2)
  })
  await caseRun('Response scope mismatch rejects current result', { wrongScope: true }, async s => {
    await open(s); await s.page.getByText(/研判结果与当前项目、计划版本、作业或截点不一致/).waitFor(); assert.equal(await s.page.getByText('经理下一步', { exact: true }).count(), 0)
  })
  await caseRun('Late old project risk cannot replace the newly selected project', { gates: { risk: deferred() } }, async s => {
    await open(s); await waitGate(s.state.gates.risk); await s.page.getByRole('combobox').first().click(); await s.page.getByRole('option', { name: b.name, exact: true }).click(); await ready(s, 'B项目当前节点研判'); await release(s.state.gates.risk)
    assert.equal(await s.page.getByText('桩基未完成，优先核对节点交接', { exact: true }).count(), 0)
  })
  await caseRun('Late old batch risk cannot replace another fixed batch', { gates: { risk: deferred() } }, async s => {
    await open(s); await waitGate(s.state.gates.risk); await choose(s, '研判计划版本', /^合成固定计划 V2\.xer/); await ready(s, '第二批次当前节点研判'); await release(s.state.gates.risk)
    assert.equal(await s.page.getByText('桩基未完成，优先核对节点交接', { exact: true }).count(), 0)
  })
  await caseRun('Late old account risk cannot enter a newly authenticated account', { gates: { risk: deferred() } }, async s => {
    await open(s); await waitGate(s.state.gates.risk); await s.page.getByRole('button', { name: '打开用户菜单', exact: true }).click(); await s.page.getByText('退出登录', { exact: true }).click()
    await s.page.getByLabel('用户名', { exact: true }).fill('synthetic-new-account'); await s.page.getByLabel('密码', { exact: true }).fill('synthetic-only'); await s.page.getByRole('button', { name: '登录', exact: true }).click()
    await s.page.getByRole('button', { name: '打开用户菜单', exact: true }).waitFor(); await open(s); await ready(s, '新账号当前研判'); await release(s.state.gates.risk)
    assert.equal(await s.page.getByText('桩基未完成，优先核对节点交接', { exact: true }).count(), 0)
  })
  await caseRun('Actual coordination registration preserves fixed source and explicit owner deadline', {}, async s => {
    await open(s); await ready(s); await register(s)
    assert.match(await s.page.getByRole('textbox', { name: /^问题描述/ }).inputValue(), /桩基施工.*核对后继交接安排/)
    assert.doesNotMatch(await s.page.getByLabel('整改要求与管控措施', { exact: true }).inputValue(), /SHA-256/)
    assert.equal(await s.page.getByLabel('整改期限', { exact: true }).inputValue(), '')
    await s.page.getByRole('combobox',{name:'关联施工任务',exact:true}).fill('施工-1'); await s.page.getByRole('option',{name:/^施工-1 · /}).click()
    await choose(s, '整改责任人', '合成节点责任人'); await s.page.getByLabel('整改期限', { exact: true }).fill('2026-10-05')
    await s.page.getByRole('button', { name: '确认登记', exact: true }).click(); await s.page.getByText(/协调事项已登记/).waitFor()
    const body = s.state.writes[0].payload; assert.equal(body.project_id, a.id); assert.equal(body.work_task_id, 'risk-work-task-1'); assert.equal(body.owner_id, 'risk-owner'); assert.equal(body.deadline, '2026-10-05')
    assert.match(body.control_measures, /固定研判来源/); assert.match(body.control_measures, /risk-entry-1/); assert.match(body.control_measures, /p6-risk-v1/); assert.doesNotMatch(JSON.stringify(body), /synthetic-risk-token/)
    await s.page.screenshot({ path: resolve(output, 'risk-coordination-saved.png'), fullPage: true })
  })
  await caseRun('Registration failure preserves the entered coordination draft', { issueFail: true }, async s => {
    await open(s); await ready(s); await register(s); await s.page.getByLabel('责任单位', { exact: true }).fill('合成桥梁班组'); await s.page.getByLabel('整改期限', { exact: true }).fill('2026-10-06')
    await s.page.getByRole('button', { name: '确认登记', exact: true }).click(); await s.page.getByText(/合成协调登记失败.*输入已保留/).waitFor(); assert.equal(await s.page.getByLabel('责任单位', { exact: true }).inputValue(), '合成桥梁班组'); assert.equal(await s.page.getByLabel('整改期限', { exact: true }).inputValue(), '2026-10-06')
    await s.page.getByRole('button', { name: '确认登记', exact: true }).click(); await s.page.getByText(/协调事项已登记/).waitFor(); assert.equal(s.state.writes.length, 2)
  })
  await caseRun('Busy coordination locks duplicate registration and page controls', { gates: { issue: deferred() } }, async s => {
    await open(s); await ready(s); await register(s); await s.page.getByRole('button', { name: '确认登记', exact: true }).click(); await waitGate(s.state.gates.issue)
    assert.equal(await s.page.getByRole('button', { name: '登记中…', exact: true }).isDisabled(), true); assert.equal(await s.page.getByRole('button', { name: '取消', exact: true }).isDisabled(), true)
    assert.equal(s.state.writes.length, 1); await release(s.state.gates.issue); await s.page.getByText(/协调事项已登记/).waitFor()
  })
  await caseRun('Multiple work task mappings neither bind a guessed task nor supply single-task quantity', { multipleTasks: true }, async s => {
    await open(s); await ready(s); await s.page.getByRole('button', { name: '开始比较', exact: true }).click(); assert.equal(await s.page.getByLabel('待完成数量', { exact: true }).inputValue(), '')
    await register(s); await s.page.getByRole('button', { name: '确认登记', exact: true }).click(); await s.page.getByText(/协调事项已登记/).waitFor(); assert.equal('work_task_id' in s.state.writes[0].payload, false)
  })
  await caseRun('Documenter keeps the existing P6 route permission boundary', { role: 'documenter' }, async s => {
    await open(s); await s.page.getByRole('button', { name: '打开用户菜单', exact: true }).waitFor(); assert.equal(s.state.riskCount, 0); assert.equal(await s.page.getByRole('button', { name: '登记协调事项', exact: true }).count(), 0); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('Project manager has existing coordination rights without new baseline write rights', { role: 'project_manager' }, async s => {
    await open(s); await ready(s); await register(s); await s.page.getByRole('button', { name: '取消', exact: true }).click(); await s.page.getByRole('tab', { name: /^计划版本与分项参考/ }).click(); assert.equal(await s.page.getByRole('button', { name: '导入 .xer', exact: true }).isVisible(), false)
  })
  await caseRun('390px operational view wraps readable paths without page overflow', { mobile: true }, async s => {
    await open(s); await ready(s); await s.page.getByText('经理下一步', { exact: true }).waitFor()
    const planBox = await s.page.getByRole('combobox', { name: '研判计划版本' }).boundingBox()
    const taskBox = await s.page.getByRole('combobox', { name: '研判作业' }).boundingBox()
    assert.ok(planBox && taskBox && taskBox.y - planBox.y < 100,
      `Mobile filters should remain adjacent instead of consuming the viewport: ${JSON.stringify({ planBox, taskBox })}`)
    const dimensions = await s.page.evaluate(() => ({ width: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth })); assert.ok(dimensions.scroll <= dimensions.width + 1, JSON.stringify(dimensions))
    await s.page.screenshot({ path: resolve(output, 'risk-mobile-390.png'), fullPage: true })
  })
  await caseRun('Forbidden risk read is explicit and does not offer fabricated action', { forbidden: true }, async s => {
    await open(s); await s.page.getByText(/当前研判未授权/).waitFor(); assert.equal(await s.page.getByRole('button', { name: '登记协调事项', exact: true }).count(), 0)
  })
  await caseRun('Three explicit measure tabs retain and save all assumptions plus independent responsibility', {}, async s => {
    await open(s); await ready(s); await s.page.getByRole('button', { name: '开始比较', exact: true }).click()
    await choose(s, '关联施工任务', '施工-1 · 合成施工任务1 · m³')
    assert.equal(await s.page.getByLabel('待完成数量', { exact: true }).inputValue(), '40')
    await s.page.getByLabel('可用作业日', { exact: true }).fill('5'); await s.page.getByLabel('费用币种', { exact: true }).fill('NGN')
    for (const [name, productivity, preparation, mobilization, daily] of [['当前组织', '10', '1', '0', '5'], ['资源增配', '20', '1', '100', '10'], ['作业面调整', '8', '0', '50', '3']]) {
      await s.page.getByRole('tab', { name, exact: true }).click(); await s.page.getByLabel('有效生产率（m³/作业日）', { exact: true }).fill(productivity)
      await s.page.getByLabel('准备/调配作业日', { exact: true }).fill(preparation); await s.page.getByLabel('单次增量成本', { exact: true }).fill(mobilization)
      await s.page.getByLabel('每生产作业日增量成本', { exact: true }).fill(daily); await s.page.getByLabel('生产率、准备时间与资源可用性的依据', { exact: true }).fill(`合成明确假设：${name}`)
    }
    await s.page.getByRole('tab', { name: '当前组织', exact: true }).click(); assert.equal(await s.page.getByLabel('有效生产率（m³/作业日）', { exact: true }).inputValue(), '10')
    const row = s.page.getByRole('table', { name: '处置方案比较结果', exact: true }).getByRole('row').filter({ hasText: '资源增配' })
    assert.match(await row.innerText(), /3 作业日/); assert.match(await row.innerText(), /120 NGN/)
    await s.page.screenshot({ path: resolve(output, 'risk-measures-comparison.png'), fullPage: true })
    await row.getByRole('button', { name: '采用为处置草案', exact: true }).click(); await s.page.getByRole('dialog', { name: '保存处置决定与责任事项' }).waitFor()
    await choose(s, '决定责任人', '合成节点责任人'); await s.page.getByLabel('责任单位', { exact: true }).fill('合成桩基班组')
    await s.page.getByLabel('选择理由', { exact: true }).fill('同样数量下满足窗口，资源需责任人落实')
    await s.page.getByLabel('实施后复查目标', { exact: true }).fill('按独立观察区间核对批准量与实际资源费用')
    await s.page.getByRole('button', { name: '确认保存决定', exact: true }).click()
    await s.page.getByRole('button', { name: '资源增配 · 2026-10-01 · 办理中', exact: true }).waitFor()
    assert.equal(s.state.writes.length, 1); const body = s.state.writes[0].payload
    assert.equal(s.state.writes[0].path, '/measure-decisions'); assert.equal(body.comparison.measures.length, 3); assert.equal(body.work_task_id, 'risk-work-task-1'); assert.equal(body.selected_option_id, '1'); assert.equal(body.quantity_basis, 'frozen_task')
    assert.equal(body.comparison.remainingQuantity, '40'); assert.equal(body.comparison.measures[1].mobilizationCost, '100'); assert.equal(body.comparison.measures[1].incrementalCostPerShift, '10'); assert.equal(body.issue.owner_id, 'risk-owner')
    await s.page.reload(); await ready(s)
    await s.page.getByRole('button', { name: '资源增配 · 2026-10-01 · 办理中', exact: true }).click(); await s.page.getByText(/选择理由：同样数量下满足窗口/).waitFor()
    await s.page.getByRole('button', { name: '全部备选与原假设', exact: true }).click()
    await s.page.getByRole('table', { name: '已保存的全部处置方案' }).getByText('120 NGN', { exact: true }).waitFor()
  })

  await caseRun('R13 exact source event types and lag in shared graph', { impactBranch: true }, async s => {
    await open(s); await ready(s); const map = s.page.getByTestId('p6-impact-map')
    assert.equal(await map.getByTestId('p6-impact-node').count(), 3); assert.equal(await map.getByTestId('p6-impact-edge').count(), 2)
    assert.match(await map.innerText(), /SS · 0h/); assert.match(await map.innerText(), /FF · -8h/); assert.match(await map.innerText(), /其中里程碑 1/)
    assert.match(await map.innerText(), /不表示时间或正式关键路径/)
    await map.screenshot({ path: resolve(output, 'impact-branch-1440.png') }); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R13 keyboard graph node retains fixed plan scope', { impactBranch: true }, async s => {
    await open(s); await ready(s)
    await s.page.getByTestId('p6-impact-map').getByRole('button', { name: '研判START-01 · 上部结构开工', exact: true }).focus()
    await s.page.keyboard.press('Enter'); await ready(s, '当前交付节点待核对')
    const req = s.state.reads.filter(r => r.path.endsWith('/risk')).at(-1), q = new URLSearchParams(req.query)
    assert.equal(req.path, `/p6/imports/${batches(a.id)[0].id}/risk`); assert.equal(q.get('p6_task_id'), tasks(a.id)[1].id); assert.equal(q.get('as_of'), '2026-10-01')
    assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R13 bounded large graph preserves source gaps on mobile', { impactLarge: true, cycle: true, truncated: true, unresolved: true }, async s => {
    await open(s); await ready(s); const map = s.page.getByTestId('p6-impact-map')
    assert.equal(await map.getByTestId('p6-impact-node').count(), 12); assert.equal(await map.getByTestId('p6-impact-edge').count(), 11)
    for (const pattern of [/未展示 189 个/, /已解析后继 200/, /其中里程碑 4/, /包含循环/, /2 条源关系尚未解析/, /滞后待核/]) assert.match(await map.innerText(), pattern)
    await s.page.setViewportSize({ width: 390, height: 844 }); await map.getByRole('region').evaluate(el => { el.scrollLeft = el.scrollWidth })
    assert.equal(await s.page.evaluate(() => document.documentElement.scrollWidth <= 390), true)
    assert.ok((await map.getByRole('region').boundingBox()).height <= 360)
    await map.getByRole('region').evaluate(el => { el.scrollTop = el.scrollHeight })
    assert.ok(await map.getByRole('region').evaluate(el => el.scrollTop > 0))
    await map.screenshot({ path: resolve(output, 'impact-large-390.png') })
  })
  await caseRun('R13 denied role cannot enter graph or trigger reads or writes', { role: 'documenter', impactBranch: true }, async s => {
    await open(s); await s.page.getByRole('button', { name: '打开用户菜单', exact: true }).waitFor(); assert.equal(await s.page.getByTestId('p6-impact-map').count(), 0); assert.equal(s.state.riskCount, 0)
    assert.equal(await s.page.getByRole('button', { name: '登记协调事项', exact: true }).count(), 0); assert.equal(s.state.writes.length, 0)
  })

  const sourceDialog = s => s.page.getByRole('dialog', { name: '施工任务核对', exact: true })
  const enterSources = async s => { await open(s, '&fact_cutoff=2026-10-01T10%3A12%3A13.123456Z'); await ready(s); await s.page.getByRole('button', { name: '核对批准实绩与证据', exact: true }).click() }
  const handoff = (ids = ['risk-work-task-1'], overrides = {}) => {
    const from = `/project-control/plan/p6?${new URLSearchParams({ import_id: batches(a.id)[0].id, risk_task_id: tasks(a.id)[0].id, as_of: '2026-10-01', fact_cutoff: '2026-10-01T10:12:13.123456Z' })}`
    const q = new URLSearchParams({ view: 'tasks', project_id: a.id, as_of: '2026-10-01', fact_cutoff: '2026-10-01T10:12:13.123456Z', from, ...overrides }); ids.forEach(id => q.append('work_task_id', id)); return `${base}/project-control/ledger?${q}`
  }
  for (const mobile of [false, true]) await caseRun(`P06 management task risk decision responsibility and frozen report full chain ${mobile ? '390' : '1440'}`, { mobile, sourcePaged: true, rolePipeline: true }, async s => {
    await s.page.goto(`${base}/dashboard`)
    await s.page.getByRole('button', { name: '查看任务履约链', exact: true }).click()
    await s.page.getByTestId('task-open-risk-work-task-1').click(); await sourceDialog(s).waitFor()
    // Explicitly choose an auditable historical scope; never imply the current day is the saved report cutoff.
    await s.page.goto(handoff(['risk-work-task-1', 'risk-work-task-2'], { focus_task_id: 'risk-work-task-1', source_offset: '50' }))
    await sourceDialog(s).getByText(/账本 synthetic-entry-page-last/).waitFor()
    await sourceDialog(s).getByRole('button', { name: '核对计划', exact: true }).click(); await ready(s)
    const taskReturn = new URL(s.page.url()).searchParams.get('from')
    assert.equal(new URL(taskReturn, origin).searchParams.get('focus_task_id'), 'risk-work-task-1')
    await s.page.getByRole('button', { name: '开始比较', exact: true }).click()
    await choose(s, '关联施工任务', '施工-1 · 合成施工任务1 · m³')
    for (const [name, productivity] of [['当前组织', '10'], ['资源增配', '20']]) {
      await s.page.getByRole('tab', { name, exact: true }).click()
      await s.page.getByLabel('有效生产率（m³/作业日）', { exact: true }).fill(productivity)
      await s.page.getByLabel('准备/调配作业日', { exact: true }).fill('1')
      await s.page.getByLabel('生产率、准备时间与资源可用性的依据', { exact: true }).fill(`合成人工落实依据：${name}`)
    }
    await s.page.getByLabel('可用作业日', { exact: true }).fill('4')
    const selectedResult = mobile ? s.page.getByTestId('measure-result-1') : s.page.getByRole('table', { name: '处置方案比较结果', exact: true }).getByRole('row').filter({ hasText: '资源增配' })
    await selectedResult.getByRole('button', { name: '采用为处置草案', exact: true }).click()
    await choose(s, '决定责任人', '合成节点责任人'); await s.page.getByLabel('责任单位', { exact: true }).fill('合成人工落实班组')
    await s.page.getByLabel('选择理由', { exact: true }).fill('核对交接窗口，费用保持待核')
    await s.page.getByLabel('实施后复查目标', { exact: true }).fill('由独立岗位核对实施证据与批准量')
    await s.page.getByRole('button', { name: '确认保存决定', exact: true }).click()
    await s.page.getByRole('button', { name: '资源增配 · 2026-10-01 · 办理中', exact: true }).click()
    const decision = s.state.decisions[0], originalPayload = structuredClone(s.state.writes[0].payload)
    await s.page.getByText('尚无独立实施复查。保存或销项本身不代表已产生改善。', { exact: true }).waitFor()
    assert.equal(decision.comparison_snapshot.input.remainingQuantity, '40'); assert.equal(originalPayload.comparison.currency, null)
    assert.equal(decision.comparison_snapshot.results.find(r => r.option_id === '1').incremental_cost, null)
    await s.page.getByRole('button', { name: '查看责任办理', exact: true }).click()
    const issue = s.page.getByTestId('issue-closure-dialog'); await issue.getByText('合成施工任务1：资源增配', { exact: true }).waitFor()
    await issue.getByRole('button', { name: '返回来源工作区', exact: true }).click(); await ready(s)
    assert.equal(await s.page.getByRole('button', { name: '资源增配 · 2026-10-01 · 办理中', exact: true }).getAttribute('aria-expanded'), 'true')
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-page-last/).waitFor()
    await sourceDialog(s).getByRole('button', { name: '核对周期报告', exact: true }).click()
    await s.page.getByRole('textbox', { name: '进展摘要', exact: true }).waitFor()
    assert.equal(await s.page.getByRole('textbox', { name: '进展摘要', exact: true }).inputValue(), pipelineReport.progress)
    assert.notEqual(await s.page.getByRole('textbox', { name: '进展摘要', exact: true }).getAttribute('readonly'), null)
    await s.page.getByRole('tab', { name: '来源与影像', exact: true }).click()
    const sources = s.page.getByTestId('report-sources-panel'); await sources.getByText('来源全部未变（可核验）', { exact: true }).waitFor()
    await sources.scrollIntoViewIfNeeded(); await sources.screenshot({ path: resolve(output, `role-pipeline-frozen-report-${mobile ? '390' : '1440'}.png`), animations: 'disabled' })
    await sources.getByRole('button', { name: '打开日报', exact: true }).click()
    await s.page.getByTestId('evidence-source-version').getByText(/报告时保存版本 4；当前保存版本 4/).waitFor()
    const reportReturn = new URL(new URL(s.page.url()).searchParams.get('from'), origin)
    assert.equal(reportReturn.searchParams.get('focus'), pipelineReport.id); assert.equal(reportReturn.searchParams.get('from'), taskReturn)
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await s.page.getByRole('textbox', { name: '进展摘要', exact: true }).waitFor()
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-page-last/).waitFor()
    const restored = new URL(s.page.url()).searchParams
    assert.equal(restored.get('source_offset'), '50'); assert.equal(restored.get('fact_cutoff'), '2026-10-01T10:12:13.123456Z')
    assert.deepEqual(restored.getAll('work_task_id'), ['risk-work-task-1', 'risk-work-task-2'])
    assert.equal(restored.get('focus_task_id'), 'risk-work-task-1'); assert.equal(s.state.writes.length, 1); assert.deepEqual(s.state.writes[0].payload, originalPayload)
    await sourceDialog(s).screenshot({ path: resolve(output, `role-pipeline-final-task-${mobile ? '390' : '1440'}.png`), animations: 'disabled' })
    assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
    await writeFile(resolve(output, `role-pipeline-network-${mobile ? '390' : '1440'}.json`), JSON.stringify({ mode: 'all API requests intercepted with synthetic data', reads: s.state.reads.map(({ path, query, method, pid }) => ({ path, query, method, pid })), writes: s.state.writes, unexpected: s.state.unexpected, external: s.state.external, browser_errors: s.state.errors }, null, 2))
  })
  for (const mobile of [false, true]) await caseRun(`P01 task plan return restores the focused second source page and complete fixed task set ${mobile ? '390' : '1440'}`, { mobile, sourcePaged: true }, async s => {
    const ids = ['risk-work-task-1', 'risk-work-task-2']
    await s.page.goto(handoff(ids, { focus_task_id: ids[1], source_offset: '50' }))
    await sourceDialog(s).getByText(/账本 synthetic-entry-page-last/).waitFor()
    await sourceDialog(s).getByRole('button', { name: '核对计划', exact: true }).click(); await ready(s)
    const planQuery = new URL(s.page.url()).searchParams
    assert.equal(planQuery.get('import_id'), batches(a.id)[0].id)
    assert.equal(planQuery.get('risk_task_id'), tasks(a.id)[0].id)
    assert.equal(planQuery.get('fact_cutoff'), '2026-10-01T10:12:13.123456Z')
    const taskQuery = new URL(planQuery.get('from'), origin).searchParams
    assert.deepEqual(taskQuery.getAll('work_task_id'), ids); assert.equal(taskQuery.get('focus_task_id'), ids[1]); assert.equal(taskQuery.get('source_offset'), '50')
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click()
    await sourceDialog(s).getByText(/账本 synthetic-entry-page-last/).waitFor()
    const query = new URL(s.page.url()).searchParams
    assert.deepEqual(query.getAll('work_task_id'), ids); assert.equal(query.get('focus_task_id'), ids[1]); assert.equal(query.get('fact_cutoff'), '2026-10-01T10:12:13.123456Z')
    assert.equal(s.state.writes.length, 0)
    await sourceDialog(s).screenshot({ path: resolve(output, `product-plan-return-${mobile ? '390' : '1440'}.png`), animations: 'disabled' })
  })
  await caseRun('P01 ordinary task plan return keeps editable cutoffs and closed-task filter without fixing the whole list', {}, async s => {
    const query = new URLSearchParams({ view: 'tasks', focus_task_id: 'risk-work-task-1', as_of: '2026-10-01', fact_cutoff: '2026-10-01T10:12:13.123456Z', include_closed: 'true' })
    await s.page.goto(`${base}/project-control/ledger?${query}`)
    await sourceDialog(s).getByRole('button', { name: '核对计划', exact: true }).click(); await ready(s)
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click()
    await sourceDialog(s).getByRole('button', { name: '回查日报与影像', exact: true }).waitFor()
    const lastRead = new URLSearchParams(s.state.reads.filter(r => r.path === '/ledger/task-center').at(-1).query)
    assert.deepEqual(lastRead.getAll('work_task_id'), []); assert.equal(lastRead.get('include_closed'), 'true'); assert.equal(lastRead.get('as_of'), '2026-10-01'); assert.equal(lastRead.get('fact_cutoff'), '2026-10-01T10:12:13.123456Z')
    assert.equal(s.state.writes.length, 0)
  })
  await caseRun('P01 evidence recheck preserves the earlier task origin through a nested risk return', { sourcePaged: true }, async s => {
    await s.page.goto(handoff(['risk-work-task-1', 'risk-work-task-2'], { focus_task_id: 'risk-work-task-2', source_offset: '50' }))
    await sourceDialog(s).getByText(/账本 synthetic-entry-page-last/).waitFor()
    await sourceDialog(s).getByRole('button', { name: '核对计划', exact: true }).click(); await ready(s)
    const taskOrigin = new URL(s.page.url()).searchParams.get('from')
    await s.page.getByRole('button', { name: '核对批准实绩与证据', exact: true }).click()
    await sourceDialog(s).getByRole('button', { name: '返回来源研判', exact: true }).waitFor()
    const returnRisk = new URL(new URL(s.page.url()).searchParams.get('from'), origin)
    assert.equal(returnRisk.searchParams.get('from'), taskOrigin)
    await sourceDialog(s).getByRole('button', { name: '返回来源研判', exact: true }).click(); await ready(s)
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-page-last/).waitFor()
    const query = new URL(s.page.url()).searchParams
    assert.deepEqual(query.getAll('work_task_id'), ['risk-work-task-1', 'risk-work-task-2']); assert.equal(query.get('focus_task_id'), 'risk-work-task-2'); assert.equal(query.get('source_offset'), '50'); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('P01 mobile comparison keeps unknowns gates and original selection then returns through responsibility and exact task', { mobile: true, sourcePaged: true }, async s => {
    const source = new URL(handoff(['risk-work-task-1', 'risk-work-task-2'], { focus_task_id: 'risk-work-task-2', source_offset: '50' }))
    const from = `${source.pathname}${source.search}`
    await open(s, `&import_id=${batches(a.id)[0].id}&risk_task_id=${tasks(a.id)[0].id}&fact_cutoff=2026-10-01T10%3A12%3A13.123456Z&from=${encodeURIComponent(from)}`)
    await ready(s); await s.page.getByRole('button', { name: '开始比较', exact: true }).click()
    const result = id => s.page.getByTestId(`measure-result-${id}`)
    const region = s.page.getByRole('region', { name: '处置方案比较结果', exact: true })
    await region.waitFor(); assert.equal(await s.page.getByRole('table', { name: '处置方案比较结果', exact: true }).count(), 0)
    assert.match(await result('0').innerText(), /待补依据/); assert.match(await result('0').innerText(), /窗口未判定/)
    assert.equal(await result('0').getByRole('button').isDisabled(), true)
    await choose(s, '关联施工任务', '施工-1 · 合成施工任务1 · m³')
    for (const [name, rate] of [['当前组织', '10'], ['资源增配', '20']]) {
      await s.page.getByRole('tab', { name, exact: true }).click()
      await s.page.getByLabel('有效生产率（m³/作业日）', { exact: true }).fill(rate)
      await s.page.getByLabel('准备/调配作业日', { exact: true }).fill('1')
      await s.page.getByLabel('生产率、准备时间与资源可用性的依据', { exact: true }).fill(`合成人工输入：${name}`)
      if (name === '当前组织') assert.equal(await result('0').getByRole('button').isDisabled(), true, 'One valid option cannot be selected')
    }
    await s.page.getByLabel('可用作业日', { exact: true }).fill('4')
    assert.match(await result('0').innerText(), /超出 1 作业日/); assert.match(await result('1').innerText(), /满足输入窗口/)
    assert.match(await result('1').innerText(), /增量费用 待补依据/)
    assert.equal(await region.evaluate(el => el.scrollWidth <= el.clientWidth), true)
    assert.equal(await s.page.evaluate(() => document.documentElement.scrollWidth <= 390), true)
    await region.screenshot({ path: resolve(output, 'product-mobile-measure-results.png'), animations: 'disabled' })
    await result('1').getByRole('button', { name: '采用为处置草案', exact: true }).click()
    await choose(s, '决定责任人', '合成节点责任人')
    await s.page.getByLabel('责任单位', { exact: true }).fill('合成人工落实班组')
    await s.page.getByLabel('选择理由', { exact: true }).fill('人工确认方案，费用仍待核定')
    await s.page.getByLabel('实施后复查目标', { exact: true }).fill('独立核对实际实施与批准量')
    await s.page.getByRole('button', { name: '确认保存决定', exact: true }).click()
    await s.page.getByRole('button', { name: '资源增配 · 2026-10-01 · 办理中', exact: true }).click()
    const payload = structuredClone(s.state.writes[0].payload)
    assert.equal(payload.comparison.remainingQuantity, '40'); assert.equal(payload.comparison.currency, null)
    assert.equal(payload.comparison.measures.length, 3); assert.equal(payload.selected_option_id, '1'); assert.equal(payload.comparison.measures[1].mobilizationCost, null)
    await s.page.getByRole('button', { name: '查看责任办理', exact: true }).click()
    const issue = s.page.getByTestId('issue-closure-dialog'); await issue.getByText('合成施工任务1：资源增配', { exact: true }).waitFor()
    const riskQuery = new URL(new URL(s.page.url()).searchParams.get('from'), origin).searchParams
    assert.equal(riskQuery.get('focus_decision_id'), s.state.decisions[0].id); assert.equal(riskQuery.get('from'), from)
    await issue.getByRole('button', { name: '返回来源工作区', exact: true }).click(); await ready(s)
    await s.page.getByTestId('measure-decision-detail').getByRole('button', { name: '查看责任办理', exact: true }).waitFor({ state: 'visible' })
    assert.equal(await s.page.getByRole('button', { name: '资源增配 · 2026-10-01 · 办理中', exact: true }).getAttribute('aria-expanded'), 'true')
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-page-last/).waitFor()
    const query = new URL(s.page.url()).searchParams
    assert.deepEqual(query.getAll('work_task_id'), ['risk-work-task-1', 'risk-work-task-2']); assert.equal(query.get('focus_task_id'), 'risk-work-task-2'); assert.equal(query.get('source_offset'), '50')
    assert.equal(query.get('fact_cutoff'), '2026-10-01T10:12:13.123456Z'); assert.equal(s.state.writes.length, 1); assert.deepEqual(s.state.writes[0].payload, payload)
  })
  await caseRun('P01 missing focused decision has no substituted expanded decision', {}, async s => {
    await draftDecision(s); await s.page.getByRole('button', { name: '确认保存决定', exact: true }).click()
    const query = new URL(s.page.url()).searchParams; query.set('focus_decision_id', 'absent-decision')
    await s.page.goto(`${base}/project-control/plan/p6?${query}`); await ready(s)
    await s.page.getByText(/来源处置决定未在当前项目、计划和作业下取得/).waitFor()
    assert.equal(await s.page.getByRole('button', { name: '资源增配 · 2026-10-01 · 办理中', exact: true }).getAttribute('aria-expanded'), 'false')
    assert.equal(s.state.writes.length, 1)
  })
  await caseRun('P01 registered coordination returns to the exact source risk and originating task', { taskRegistration: true }, async s => {
    const source = new URL(handoff(['risk-work-task-1'], { focus_task_id: 'risk-work-task-1' }))
    const from = `${source.pathname}${source.search}`
    await open(s, `&fact_cutoff=2026-10-01T10%3A12%3A13.123456Z&from=${encodeURIComponent(from)}`); await ready(s); await register(s)
    await s.page.getByRole('combobox', { name: '关联施工任务', exact: true }).fill('施工-1'); await s.page.getByRole('option', { name: /^施工-1 · / }).click()
    await choose(s, '整改责任人', '合成节点责任人'); await s.page.getByLabel('整改期限', { exact: true }).fill('2026-10-05')
    await s.page.getByRole('button', { name: '确认登记', exact: true }).click(); await s.page.getByText(/协调事项已登记/).waitFor()
    await s.page.getByRole('button', { name: '查看办理', exact: true }).click()
    const issue = s.page.getByTestId('issue-closure-dialog'); await issue.getByLabel('责任单位', { exact: true }).waitFor()
    const query = new URL(new URL(s.page.url()).searchParams.get('from'), origin).searchParams
    assert.equal(query.get('import_id'), batches(a.id)[0].id); assert.equal(query.get('risk_task_id'), tasks(a.id)[0].id); assert.equal(query.get('fact_cutoff'), '2026-10-01T10:12:13.123456Z'); assert.equal(query.get('from'), from)
    await issue.getByRole('button', { name: '返回来源工作区', exact: true }).click(); await ready(s)
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await sourceDialog(s).getByRole('button', { name: '核对计划', exact: true }).waitFor()
    assert.equal(s.state.writes.length, 1)
  })
  await caseRun('R14 risk task source log image and precise return complete chain', {}, async s => {
    await enterSources(s); const dialog = sourceDialog(s); await dialog.getByRole('button', { name: '回查日报与影像' }).waitFor()
    const center = s.state.reads.filter(r => r.path === '/ledger/task-center').at(-1), q = new URLSearchParams(center.query)
    assert.deepEqual(q.getAll('work_task_id'), ['risk-work-task-1']); assert.equal(q.get('fact_cutoff'), '2026-10-01T10:12:13.123456Z'); assert.equal(q.get('as_of'), '2026-10-01')
    assert.equal(await s.page.getByLabel('已知事实截至（UTC）', { exact: true }).isDisabled(), true)
    await dialog.getByText('发布时的影像标识', { exact: true }).click(); await dialog.getByText('synthetic-evidence-image', { exact: true }).waitFor()
    await dialog.screenshot({ animations: 'disabled', path: resolve(output, 'handoff-task-sources-1440.png') })
    await dialog.getByRole('button', { name: '回查日报与影像' }).click(); await s.page.getByText(/修订不同，当前正文与绑定影像不能当作发布时的原件/).waitFor()
    const image = s.page.getByRole('img', { name: '合成验收影像.png', exact: true }); await image.waitFor(); assert.ok(await image.evaluate(async el => { await el.decode(); return el.naturalWidth > 0 })); await image.click(); await s.page.getByRole('img', { name: '现场影像', exact: true }).waitFor(); await s.page.keyboard.press('Escape')
    await s.page.screenshot({ animations: 'disabled', path: resolve(output, 'handoff-log-revision-1440.png'), fullPage: true })
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await sourceDialog(s).getByRole('button', { name: '回查日报与影像' }).waitFor()
    await sourceDialog(s).getByRole('button', { name: '返回来源研判', exact: true }).click(); await ready(s)
    const risk = s.state.reads.filter(r => r.path.endsWith('/risk')).at(-1), returned = new URLSearchParams(risk.query)
    assert.equal(risk.path, `/p6/imports/${batches(a.id)[0].id}/risk`); assert.equal(returned.get('p6_task_id'), tasks(a.id)[0].id); assert.equal(returned.get('fact_cutoff'), '2026-10-01T10:12:13.123456Z'); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R14 multiple source tasks require explicit choice', { multipleTasks: true }, async s => {
    await enterSources(s); await s.page.getByText(/请逐项核对，多任务不默认选取一项/).waitFor(); assert.equal(await sourceDialog(s).count(), 0)
    assert.equal(s.state.reads.filter(r => r.path.endsWith('/entries')).length, 0)
    await s.page.getByRole('button', { name: '核对任务', exact: true }).nth(1).click(); await sourceDialog(s).getByRole('button', { name: '回查日报与影像' }).waitFor()
    assert.equal(s.state.reads.filter(r => r.path.endsWith('/entries')).at(-1).path, '/ledger/tasks/risk-work-task-2/entries'); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R14 unavailable source task does not show project creation or another task', { missingSourceTask: true }, async s => {
    await enterSources(s); await s.page.getByText('来源任务在当前项目与截点未取得，不自动改查其他任务。', { exact: true }).waitFor()
    assert.equal(await s.page.getByRole('button', { name: '创建施工任务', exact: true }).count(), 0); assert.equal(s.state.reads.filter(r => r.path.endsWith('/entries')).length, 0)
  })
  await caseRun('R14 incomplete handoff makes no ledger read', {}, async s => {
    await s.page.goto(handoff(['risk-work-task-1'], { fact_cutoff: '' })); await s.page.getByText(/来源任务或研判截点不完整/).waitFor(); assert.equal(s.state.reads.filter(r => r.path.startsWith('/ledger/')).length, 0)
  })
  await caseRun('R14 foreign project handoff makes no replacement ledger read', {}, async s => {
    await s.page.goto(handoff(['risk-work-task-1'], { project_id: b.id })); await s.page.getByText(/来源研判属于另一项目/).waitFor(); assert.equal(s.state.reads.filter(r => r.path.startsWith('/ledger/')).length, 0)
  })
  await caseRun('R14 late former-project source response cannot reappear', { gates: { source: deferred() } }, async s => {
    await enterSources(s); await waitGate(s.state.gates.source); await sourceDialog(s).getByRole('button', { name: '返回清单', exact: true }).click()
    await s.page.getByRole('combobox').first().click(); await s.page.getByRole('option', { name: b.name, exact: true }).click(); await s.page.waitForURL(url => url.pathname === '/project-control/ledger' && url.search === ''); await s.page.getByText('暂无符合条件的已审核结构化记录', { exact: true }).waitFor(); await release(s.state.gates.source)
    assert.equal(await s.page.getByText('synthetic-entry-original', { exact: false }).count(), 0); assert.equal(s.state.reads.filter(r => r.path.startsWith('/ledger/') && r.pid === b.id).length, 0)
  })
  await caseRun('R14 source read error retries the same task and instant', { sourceFail: true }, async s => {
    await enterSources(s); await sourceDialog(s).getByRole('button', { name: '重读来源', exact: true }).click(); await sourceDialog(s).getByRole('button', { name: '回查日报与影像' }).waitFor()
    const requests = s.state.reads.filter(r => r.path.endsWith('/entries')); assert.equal(requests.length, 2); assert.equal(requests[0].query, requests[1].query); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R14 wrong scope response is visible failure without source links', { wrongSources: true }, async s => {
    await enterSources(s); await sourceDialog(s).getByText(/来源账本与当前任务或截点不一致/).waitFor(); assert.equal(await sourceDialog(s).getByRole('button', { name: '回查日报与影像' }).count(), 0)
  })
  await caseRun('R14 signed correction entries and paginated sources remain separate', { sourceCorrections: true }, async s => {
    await enterSources(s); await sourceDialog(s).getByText(/更正原行 synthetic-entry-original/).first().waitFor(); assert.match(await sourceDialog(s).innerText(), /-60 m³/); assert.match(await sourceDialog(s).innerText(), /替代/); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R14 source pagination retains occurrence and exact fact cutoff', { sourcePaged: true }, async s => {
    await enterSources(s); await sourceDialog(s).getByRole('button', { name: '下一页来源', exact: true }).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-page-last/).waitFor()
    const q = new URLSearchParams(s.state.reads.filter(r => r.path.endsWith('/entries')).at(-1).query); assert.equal(q.get('offset'), '50'); assert.equal(q.get('fact_cutoff'), '2026-10-01T10:12:13.123456Z'); assert.equal(await sourceDialog(s).getByRole('button', { name: '下一页来源', exact: true }).isDisabled(), true)
    await sourceDialog(s).getByRole('button', { name: '上一页来源', exact: true }).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-page-0$/).waitFor()
  })
  await caseRun('R14 missing original log preserves source return and no guessed evidence', { logMissing: true }, async s => {
    await enterSources(s); await sourceDialog(s).getByRole('button', { name: '回查日报与影像' }).click(); await s.page.getByText(/日报加载失败，记录可能不存在/).waitFor(); await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await sourceDialog(s).getByRole('button', { name: '回查日报与影像' }).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R14 documenter source review is read only and retains exact context', { role: 'documenter', sameLogRevision: true }, async s => {
    await s.page.goto(handoff()); await sourceDialog(s).getByRole('button', { name: '回查日报与影像' }).waitFor(); assert.equal(await s.page.getByRole('button', { name: '创建施工任务', exact: true }).count(), 0)
    await sourceDialog(s).getByRole('button', { name: '回查日报与影像' }).click(); await s.page.getByText(/当前记录不替代历史发布快照/).waitFor(); assert.equal(await s.page.getByRole('button', { name: '保存草稿', exact: true }).count(), 0); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R14 source detail and signed values fit 390px screen', { mobile: true, sourceCorrections: true }, async s => {
    await enterSources(s); await sourceDialog(s).getByText(/账本 synthetic-entry-replacement/).waitFor(); assert.equal(await s.page.evaluate(() => document.documentElement.scrollWidth <= 390), true)
    assert.ok((await sourceDialog(s).boundingBox()).width <= 390); await sourceDialog(s).getByText(/账本 synthetic-entry-replacement/).scrollIntoViewIfNeeded(); await s.page.screenshot({ animations: 'disabled', path: resolve(output, 'handoff-sources-390.png'), fullPage: true }); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R14 missing mapping reference does not offer inferred task link', { noTaskRefs: true }, async s => {
    await open(s); await ready(s); await s.page.getByText(/未取得可回查的施工任务或固定截点/).waitFor(); assert.equal(await s.page.getByRole('button', { name: '核对批准实绩与证据', exact: true }).count(), 0); assert.equal(s.state.writes.length, 0)
  })

  await caseRun('R14 a one microsecond risk mismatch cannot open fact handoff', { wrongRiskMicros: true }, async s => {
    await open(s, '&fact_cutoff=2026-10-01T10%3A12%3A13.123456Z'); await s.page.getByText(/研判结果与当前项目、计划版本、作业或截点不一致/).waitFor(); assert.equal(await s.page.getByRole('button', { name: '核对批准实绩与证据', exact: true }).count(), 0); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R14 old task-center response cannot leak after a project switch', { gates: { center: deferred() } }, async s => {
    await s.page.goto(handoff()); await waitGate(s.state.gates.center); await s.page.getByRole('combobox').first().click(); await s.page.getByRole('option', { name: b.name, exact: true }).click(); await s.page.waitForURL(url => url.pathname === '/project-control/ledger' && url.search === ''); await s.page.getByText('暂无符合条件的已审核结构化记录', { exact: true }).waitFor(); await release(s.state.gates.center)
    assert.equal(await sourceDialog(s).count(), 0); assert.equal(s.state.reads.filter(r => r.path.endsWith('/entries')).length, 0)
  })
  await caseRun('R14 wrong project summary cannot expose source task', { wrongCenter: true }, async s => {
    await s.page.goto(handoff()); await s.page.getByText(/任务结果与当前项目、来源任务或截点不一致/).waitFor(); assert.equal(await sourceDialog(s).count(), 0); assert.equal(s.state.reads.filter(r => r.path.endsWith('/entries')).length, 0)
  })
  await caseRun('R14 absent original log reference has no guessed log link', { noSourceLog: true }, async s => {
    await s.page.goto(handoff()); await sourceDialog(s).getByText('无来源日报引用，不能猜配原图。', { exact: true }).waitFor(); assert.equal(await sourceDialog(s).getByRole('button', { name: '回查日报与影像' }).count(), 0); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R14 empty source rows stay unknown and do not trigger writes', { noSourceRows: true }, async s => {
    await s.page.goto(handoff()); await sourceDialog(s).getByText('当前任务与截点没有已发布账本行；未知值不补零。', { exact: true }).waitFor(); assert.equal(await sourceDialog(s).getByRole('button', { name: '回查日报与影像' }).count(), 0); assert.equal(s.state.writes.length, 0)
  })
  const openReferencedImage = async s => {
    const dialog = sourceDialog(s)
    await dialog.getByText('发布时的影像标识', { exact: true }).first().click()
    await dialog.getByRole('button', { name: '查看引用影像 1', exact: true }).first().click()
  }
  const imageReady = async s => {
    await s.page.getByRole('heading', { name: '影像详情', exact: true }).waitFor()
    await s.page.getByText(/冻结的是影像标识/).waitFor()
    const image = s.page.getByRole('img', { name: '合成引用原件.png', exact: true })
    await image.waitFor(); assert.ok(await image.evaluate(async el => { await el.decode(); return el.naturalWidth > 0 }))
    return s.page.locator('.MuiDrawer-paper').filter({ has: s.page.getByRole('heading', { name: '影像详情', exact: true }) })
  }
  await caseRun('R15 frozen image opens directly as read-only current evidence and returns in place', {}, async s => {
    await enterSources(s); await openReferencedImage(s); const drawer = await imageReady(s)
    await drawer.locator('summary').filter({ hasText: 'AI 识别与人工确认' }).click()
    await drawer.getByText('AI：61', { exact: true }).waitFor(); await drawer.getByText('人工确认：未确认', { exact: true }).waitFor()
    assert.equal(await drawer.getByRole('button', { name: '确认所填字段', exact: true }).count(), 0)
    assert.equal(await drawer.getByRole('textbox').count(), 0)
    assert.equal(s.state.reads.find(r => r.path === '/images/synthetic-evidence-image').authorization, 'Bearer synthetic-risk-token')
    await drawer.screenshot({ animations: 'disabled', path: resolve(output, 'source-image-readonly-1440.png') })
    await drawer.getByRole('button', { name: '返回实绩核对', exact: true }).click()
    await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R15 paged image to source log return preserves second page and precise risk context', { sourcePaged: true }, async s => {
    await enterSources(s); await sourceDialog(s).getByRole('button', { name: '下一页来源', exact: true }).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-page-last/).waitFor()
    await openReferencedImage(s); const drawer = await imageReady(s); await drawer.getByRole('button', { name: '打开日报', exact: true }).click()
    await s.page.getByText(/修订不同，当前正文与绑定影像不能当作发布时的原件/).waitFor()
    const query = new URL(s.page.url()).searchParams; assert.equal(query.get('source_entry_id'), 'synthetic-entry-page-last'); assert.equal(query.get('source_revision'), '3')
    const back = new URL(query.get('from'), origin); assert.equal(back.searchParams.get('source_offset'), '50'); assert.equal(back.searchParams.get('fact_cutoff'), '2026-10-01T10:12:13.123456Z')
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-page-last/).waitFor()
    assert.equal(new URLSearchParams(s.state.reads.filter(r => r.path.endsWith('/entries')).at(-1).query).get('offset'), '50')
    await sourceDialog(s).getByRole('button', { name: '返回来源研判', exact: true }).click(); await ready(s); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R15 direct source log return also preserves second page', { sourcePaged: true }, async s => {
    await enterSources(s); await sourceDialog(s).getByRole('button', { name: '下一页来源', exact: true }).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-page-last/).waitFor()
    await sourceDialog(s).getByRole('button', { name: '回查日报与影像' }).click(); await s.page.getByText(/修订不同，当前正文与绑定影像不能当作发布时的原件/).waitFor()
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-page-last/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R15 missing source log does not prevent exact frozen image access or guess a log', { noSourceLog: true }, async s => {
    await enterSources(s); await sourceDialog(s).getByText('无来源日报引用，不能猜配原图。', { exact: true }).waitFor(); await openReferencedImage(s)
    const drawer = await imageReady(s); await drawer.getByText('暂无日报引用', { exact: true }).waitFor(); assert.equal(await drawer.getByRole('button', { name: '打开日报', exact: true }).count(), 0); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R15 missing image metadata gives explicit retry and keeps the original task', { imageMissing: true }, async s => {
    await enterSources(s); await openReferencedImage(s); await s.page.getByText(/引用影像无法核对/).waitFor(); assert.equal(await s.page.getByRole('heading', { name: '影像详情', exact: true }).count(), 0)
    s.state.options.imageMissing = false
    await s.page.getByRole('button', { name: '重读引用影像', exact: true }).click(); const drawer = await imageReady(s); await drawer.getByRole('button', { name: '返回实绩核对', exact: true }).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  for (const option of ['wrongImageProject', 'wrongImageId']) await caseRun(`R15 ${option} cannot display image or request its bytes or AI`, { [option]: true }, async s => {
    await enterSources(s); await openReferencedImage(s); await s.page.getByText(/引用影像无法核对/).waitFor(); assert.equal(await s.page.getByRole('heading', { name: '影像详情', exact: true }).count(), 0)
    assert.equal(s.state.reads.some(r => r.path.endsWith('/file') || r.path.includes('/ai-observations/')), false); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R15 missing bytes are visible and retry never substitutes thumbnail or gallery', { fileMissing: true }, async s => {
    await enterSources(s); await openReferencedImage(s); await s.page.getByText(/引用文件加载失败/).waitFor()
    assert.equal(await s.page.getByRole('img', { name: '合成引用原件.png', exact: true }).count(), 0)
    s.state.options.fileMissing = false; await s.page.getByRole('button', { name: '重读文件', exact: true }).click(); await imageReady(s)
    assert.equal(s.state.reads.filter(r => r.path === '/images').length, 0); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R15 failed related logs stay unknown while exact image remains viewable', { relatedMissing: true }, async s => {
    await enterSources(s); await openReferencedImage(s); const drawer = await imageReady(s); await drawer.getByText(/日报关联加载失败/).waitFor()
    assert.equal(await drawer.getByText('暂无日报引用', { exact: true }).count(), 0); assert.equal(await drawer.getByRole('button', { name: '打开日报', exact: true }).count(), 0); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R15 closing pending image prevents late detail from reopening it', { gates: { image: deferred() } }, async s => {
    await enterSources(s); await openReferencedImage(s); await waitGate(s.state.gates.image); await s.page.getByRole('button', { name: '返回实绩核对', exact: true }).click(); await release(s.state.gates.image)
    await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(await s.page.getByRole('heading', { name: '影像详情', exact: true }).count(), 0); assert.equal(s.state.reads.some(r => r.path.includes('/ai-observations/')), false)
  })
  await caseRun('R15 project switch before delayed detail cannot expose prior image', { gates: { image: deferred() } }, async s => {
    await enterSources(s); await openReferencedImage(s); await waitGate(s.state.gates.image); await s.page.getByRole('button', { name: '返回实绩核对', exact: true }).click(); await sourceDialog(s).getByRole('button', { name: '返回清单', exact: true }).click()
    await s.page.getByRole('combobox').first().click(); await s.page.getByRole('option', { name: b.name, exact: true }).click(); await s.page.waitForURL(url => url.pathname === '/project-control/ledger' && url.search === ''); await release(s.state.gates.image)
    await s.page.getByText('暂无符合条件的已审核结构化记录', { exact: true }).waitFor(); assert.equal(await s.page.getByRole('heading', { name: '影像详情', exact: true }).count(), 0); assert.equal(s.state.reads.some(r => r.path.includes('/ai-observations/')), false)
  })
  await caseRun('R15 documenter may view reference but cannot confirm current AI', { role: 'documenter' }, async s => {
    await s.page.goto(handoff()); await sourceDialog(s).getByRole('button', { name: '回查日报与影像' }).waitFor(); await openReferencedImage(s); const drawer = await imageReady(s)
    await drawer.locator('summary').filter({ hasText: 'AI 识别与人工确认' }).click(); await drawer.getByText('AI：61', { exact: true }).waitFor(); assert.equal(await drawer.getByRole('textbox').count(), 0); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R15 source image and cutoff disclosure fit 390px without horizontal overflow', { mobile: true }, async s => {
    await enterSources(s); await openReferencedImage(s); const drawer = await imageReady(s)
    assert.equal(await drawer.evaluate(el => el.scrollWidth <= el.clientWidth), true); assert.ok((await drawer.boundingBox()).width <= 390)
    await s.page.screenshot({ animations: 'disabled', path: resolve(output, 'source-image-390.png'), fullPage: true }); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R15 invalid bookmarked offset refuses source read', {}, async s => {
    await s.page.goto(handoff(['risk-work-task-1'], { focus_task_id: 'risk-work-task-1', source_offset: '51' })); await sourceDialog(s).getByText(/来源页码无效/).waitFor(); assert.equal(s.state.reads.filter(r => r.path.endsWith('/entries')).length, 0)
  })
  await caseRun('R15 ordinary task return retains editable construction cutoff and closed-task filter', {}, async s => {
    const q = new URLSearchParams({ view: 'tasks', as_of: '2026-10-01', fact_cutoff: '2026-10-01T10:12:13.123456Z', focus_task_id: 'risk-work-task-1', include_closed: 'true' })
    await s.page.goto(`${base}/project-control/ledger?${q}`); await sourceDialog(s).getByRole('button', { name: '回查日报与影像' }).waitFor()
    await openReferencedImage(s); const drawer = await imageReady(s); await drawer.getByRole('button', { name: '打开日报', exact: true }).click(); await s.page.getByText(/修订不同，当前正文与绑定影像不能当作发布时的原件/).waitFor()
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await sourceDialog(s).getByRole('button', { name: '回查日报与影像' }).waitFor()
    const query = new URLSearchParams(s.state.reads.filter(r => r.path === '/ledger/task-center').at(-1).query)
    assert.equal(query.get('as_of'), '2026-10-01'); assert.equal(query.get('fact_cutoff'), '2026-10-01T10:12:13.123456Z'); assert.equal(query.get('include_closed'), 'true'); assert.deepEqual(query.getAll('work_task_id'), []); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R15 unrestricted ordinary image review labels both date scopes explicitly', {}, async s => {
    await s.page.goto(`${base}/project-control/ledger?view=tasks&focus_task_id=risk-work-task-1`); await sourceDialog(s).getByRole('button', { name: '回查日报与影像' }).waitFor()
    await openReferencedImage(s); await imageReady(s); await s.page.getByText(/施工日期截至 不限 · 入账截至 不限/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  const issueDialog = s => s.page.getByTestId('issue-closure-dialog')
  const warningDialog = s => s.page.getByTestId('warning-closure-dialog')
  const leaveDialog = s => s.page.getByRole('dialog', { name: '内容尚未保存', exact: true })
  const sourceReturn = dialog => dialog.getByRole('button', { name: '返回来源工作区', exact: true })
  const enterClosure = async (s, kind = 'issue') => {
    await enterSources(s); await sourceDialog(s).getByRole('button', { name: '继续处置', exact: true }).click()
    const dialog = kind === 'issue' ? issueDialog(s) : warningDialog(s)
    await dialog.waitFor(); await dialog.getByText(kind === 'issue' ? '合成节点整改' : '合成节点预警', { exact: true }).waitFor()
    return dialog
  }
  await caseRun('R16 fixed task to issue return keeps tasks dates focus and source risk', { withTodo: 'issue' }, async s => {
    const dialog = await enterClosure(s); const from = new URL(new URL(s.page.url()).searchParams.get('from'), origin)
    assert.deepEqual(from.searchParams.getAll('work_task_id'), ['risk-work-task-1']); assert.equal(from.searchParams.get('fact_cutoff'), '2026-10-01T10:12:13.123456Z'); assert.equal(from.searchParams.get('focus_task_id'), 'risk-work-task-1')
    await sourceReturn(dialog).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); await sourceDialog(s).getByRole('button', { name: '返回来源研判', exact: true }).click(); await ready(s); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 task second source page remains selected through responsibility review', { withTodo: 'issue', sourcePaged: true }, async s => {
    await enterSources(s); await sourceDialog(s).getByRole('button', { name: '下一页来源', exact: true }).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-page-last/).waitFor()
    await sourceDialog(s).getByRole('button', { name: '继续处置', exact: true }).click(); await issueDialog(s).getByText('合成节点整改', { exact: true }).waitFor(); await sourceReturn(issueDialog(s)).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-page-last/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 linked warning to issue returns through warning to original task', { withTodo: 'warning', linkedWarning: true }, async s => {
    const warning = await enterClosure(s, 'warning'); await warning.getByRole('button', { name: '前往整改办理', exact: true }).click(); await issueDialog(s).getByText('合成节点整改', { exact: true }).waitFor()
    await sourceReturn(issueDialog(s)).click(); await warningDialog(s).getByText('合成节点预警', { exact: true }).waitFor(); await sourceReturn(warningDialog(s)).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 clean issue close retains source return on the list without a false draft prompt', { withTodo: 'issue' }, async s => {
    const dialog = await enterClosure(s); await dialog.getByRole('button', { name: '返回清单', exact: true }).click(); await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(await leaveDialog(s).count(), 0); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 unsaved issue return preserves draft on continue and only leaves after explicit discard', { withTodo: 'issue' }, async s => {
    const dialog = await enterClosure(s); await dialog.getByLabel('责任单位', { exact: true }).fill('合成未提交责任单位'); await sourceReturn(dialog).click(); await leaveDialog(s).waitFor()
    assert.equal(await leaveDialog(s).getByRole('button', { name: '保存并离开', exact: true }).count(), 0); await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click(); assert.equal(await dialog.getByLabel('责任单位', { exact: true }).inputValue(), '合成未提交责任单位')
    await sourceReturn(dialog).click(); await leaveDialog(s).getByRole('button', { name: '不保存离开', exact: true }).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 issue list close also guards unsaved values', { withTodo: 'issue' }, async s => {
    const dialog = await enterClosure(s); await dialog.getByLabel('整改要求', { exact: true }).fill('合成未保存措施'); await dialog.getByRole('button', { name: '返回清单', exact: true }).click(); await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click(); assert.equal(await dialog.getByLabel('整改要求', { exact: true }).inputValue(), '合成未保存措施'); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 issue Escape guards the draft instead of silently closing', { withTodo: 'issue' }, async s => {
    const dialog = await enterClosure(s)
    for (let i=0;i<5;i++) {
      const text=`合成Escape草稿${i}`;await dialog.getByLabel('责任单位', { exact: true }).fill(text);await s.page.keyboard.press('Escape');await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click();assert.equal(await dialog.getByLabel('责任单位', { exact: true }).inputValue(),text)
      await s.page.locator('[role="dialog"]').filter({hasText:'内容尚未保存'}).waitFor({state:'detached'})
    }
    assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 evidence navigation guards issue input and log returns to exact issue context', { withTodo: 'issue' }, async s => {
    const dialog = await enterClosure(s); await dialog.getByLabel('责任单位', { exact: true }).fill('合成查证据草稿'); await dialog.getByRole('button', { name: '来源日报', exact: true }).click(); await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click(); assert.equal(await dialog.getByLabel('责任单位', { exact: true }).inputValue(), '合成查证据草稿')
    await dialog.getByRole('button', { name: '来源日报', exact: true }).click(); await leaveDialog(s).getByRole('button', { name: '不保存离开', exact: true }).click(); await s.page.getByText('合成批准记录供办理链验收', { exact: true }).waitFor()
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await issueDialog(s).getByLabel('责任单位', { exact: true }).waitFor(); assert.equal(await issueDialog(s).getByLabel('责任单位', { exact: true }).inputValue(), '合成原责任单位'); await sourceReturn(issueDialog(s)).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 image and related log can return through focused image to source issue', { withTodo: 'issue' }, async s => {
    const dialog = await enterClosure(s); await dialog.getByRole('button', { name: '发现影像', exact: true }).first().click(); await s.page.getByRole('heading', { name: '影像详情', exact: true }).waitFor()
    const drawer = s.page.locator('.MuiDrawer-paper').filter({ has: s.page.getByRole('heading', { name: '影像详情', exact: true }) }); await drawer.getByRole('button', { name: '打开日报', exact: true }).click(); await s.page.getByText('合成批准记录供办理链验收', { exact: true }).waitFor()
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await s.page.getByRole('heading', { name: '影像详情', exact: true }).waitFor(); await s.page.getByRole('button', { name: '关闭影像详情', exact: true }).click(); await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await issueDialog(s).getByText('合成节点整改', { exact: true }).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 successful explicit issue save clears dirty state and preserves exact version payload', { withTodo: 'issue' }, async s => {
    const dialog = await enterClosure(s); await dialog.getByLabel('责任单位', { exact: true }).fill('合成已提交责任单位'); await dialog.getByRole('button', { name: '保存要求与责任', exact: true }).click(); await dialog.getByText('第 1 轮 · 版本 4', { exact: true }).waitFor()
    assert.equal(s.state.writes.length, 1); assert.equal(s.state.writes[0].payload.expected_version, 3); assert.equal(s.state.writes[0].payload.responsibility, '合成已提交责任单位')
    await sourceReturn(dialog).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(await leaveDialog(s).count(), 0)
  })
  await caseRun('R16 failed issue save retains input and does not bypass the return guard', { withTodo: 'issue', closureSaveFail: true }, async s => {
    const dialog = await enterClosure(s); await dialog.getByLabel('责任单位', { exact: true }).fill('合成失败保留'); await dialog.getByRole('button', { name: '保存要求与责任', exact: true }).click(); await dialog.getByText(/合成整改保存失败/).waitFor(); assert.equal(await dialog.getByLabel('责任单位', { exact: true }).inputValue(), '合成失败保留')
    await sourceReturn(dialog).click(); await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click(); await dialog.getByRole('button', { name: '保存要求与责任', exact: true }).click(); await dialog.getByText('第 1 轮 · 版本 4', { exact: true }).waitFor(); await sourceReturn(dialog).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(s.state.writes.length, 2)
  })
  await caseRun('R16 issue CAS conflict and refresh preserve unsaved content until explicit resubmission', { withTodo: 'issue', closureSaveFail: true, closureConflict: true }, async s => {
    const dialog = await enterClosure(s); await dialog.getByLabel('责任单位', { exact: true }).fill('合成冲突后草稿'); await dialog.getByRole('button', { name: '保存要求与责任', exact: true }).click(); await dialog.getByText(/合成整改保存失败/).waitFor()
    s.state.closureIssue.version = 4; await dialog.getByRole('button', { name: '刷新最新版本', exact: true }).click(); await dialog.getByText('第 1 轮 · 版本 4', { exact: true }).waitFor(); assert.equal(await dialog.getByLabel('责任单位', { exact: true }).inputValue(), '合成冲突后草稿')
    await sourceReturn(dialog).click(); await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click(); await dialog.getByRole('button', { name: '保存要求与责任', exact: true }).click(); await dialog.getByText('第 1 轮 · 版本 5', { exact: true }).waitFor(); assert.equal(s.state.writes.at(-1).payload.expected_version, 4)
  })
  await caseRun('R16 in-flight issue save blocks return discard and evidence departure', { withTodo: 'issue', gates: { issueSave: deferred() } }, async s => {
    const dialog = await enterClosure(s); await dialog.getByLabel('责任单位', { exact: true }).fill('合成正在保存'); await dialog.getByRole('button', { name: '保存要求与责任', exact: true }).click(); await waitGate(s.state.gates.issueSave)
    assert.equal(await sourceReturn(dialog).isDisabled(), true); assert.equal(await dialog.getByRole('button', { name: '返回清单', exact: true }).isDisabled(), true); await dialog.getByRole('button', { name: '来源日报', exact: true }).click()
    const blocked = s.page.getByRole('dialog', { name: '操作正在处理中', exact: true }); await blocked.waitFor(); assert.equal(await blocked.getByRole('button', { name: '不保存离开', exact: true }).isDisabled(), true); await blocked.getByRole('button', { name: '继续编辑', exact: true }).click(); await release(s.state.gates.issueSave); await dialog.getByText('第 1 轮 · 版本 4', { exact: true }).waitFor(); assert.equal(s.state.writes.length, 1)
  })
  await caseRun('R16 missing association stays unknown with all issue writes unavailable', { withTodo: 'issue', closureAssociationFail: true }, async s => {
    const dialog = await enterClosure(s); await dialog.getByText(/关联状态未知/).waitFor(); assert.equal(await dialog.getByRole('button', { name: '保存要求与责任', exact: true }).isDisabled(), true); await sourceReturn(dialog).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 documenter issue review has no mutation entry and can return to the task', { withTodo: 'issue', role: 'documenter' }, async s => {
    await s.page.goto(handoff()); await sourceDialog(s).getByRole('button', { name: '继续处置', exact: true }).click(); await issueDialog(s).getByText('合成节点整改', { exact: true }).waitFor(); assert.equal(await issueDialog(s).getByRole('button', { name: '保存要求与责任', exact: true }).count(), 0); await sourceReturn(issueDialog(s)).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 technician rectification note receives the same unsaved return protection', { withTodo: 'issue', role: 'technician', issueStatus: 'rectifying', ownIssue: true }, async s => {
    const q = new URLSearchParams({ issue_id: 'synthetic-node-issue', from: '/daily-logs/synthetic-approved-log' })
    await s.page.goto(`${base}/issues?${q}`); const dialog = issueDialog(s); await dialog.getByLabel('整改说明', { exact: true }).fill('合成施工员尚未提交说明'); await sourceReturn(dialog).click(); await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click(); assert.equal(await dialog.getByLabel('整改说明', { exact: true }).inputValue(), '合成施工员尚未提交说明'); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 warning note return preserves content until explicit discard', { withTodo: 'warning' }, async s => {
    const dialog = await enterClosure(s, 'warning'); await dialog.getByLabel('处置说明', { exact: true }).fill('合成预警草稿'); await sourceReturn(dialog).click(); await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click(); assert.equal(await dialog.getByLabel('处置说明', { exact: true }).inputValue(), '合成预警草稿')
    await sourceReturn(dialog).click(); await leaveDialog(s).getByRole('button', { name: '不保存离开', exact: true }).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 changed warning date alone is treated as unsaved', { withTodo: 'warning' }, async s => {
    const dialog = await enterClosure(s, 'warning'); await dialog.getByLabel('处理期限', { exact: true }).fill('2026-10-08'); await sourceReturn(dialog).click(); await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click(); assert.equal(await dialog.getByLabel('处理期限', { exact: true }).inputValue(), '2026-10-08'); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 explicit warning submission clears its note and enables a clean source return', { withTodo: 'warning' }, async s => {
    const dialog = await enterClosure(s, 'warning'); await dialog.getByLabel('处置说明', { exact: true }).fill('合成确认知悉'); await dialog.getByRole('button', { name: '确认知悉', exact: true }).click(); await dialog.getByText('第 1 轮 · 版本 3', { exact: true }).waitFor(); assert.equal(await dialog.getByLabel('处置说明', { exact: true }).inputValue(), '')
    await sourceReturn(dialog).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(await leaveDialog(s).count(), 0); assert.equal(s.state.writes.length, 1); assert.equal(s.state.writes[0].payload.expected_version, 2)
  })
  await caseRun('R16 warning conflict preserves note and still prompts before return', { withTodo: 'warning', warningSaveFail: true }, async s => {
    const dialog = await enterClosure(s, 'warning'); await dialog.getByLabel('处置说明', { exact: true }).fill('合成预警冲突草稿'); await dialog.getByRole('button', { name: '确认知悉', exact: true }).click(); await dialog.getByText(/合成预警版本冲突/).waitFor(); await sourceReturn(dialog).click(); await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click(); assert.equal(await dialog.getByLabel('处置说明', { exact: true }).inputValue(), '合成预警冲突草稿'); assert.equal(s.state.writes.length, 1)
  })
  await caseRun('R16 selecting an existing warning issue is an aggregated unsaved draft', { withTodo: 'warning' }, async s => {
    const dialog = await enterClosure(s, 'warning'); await choose(s, '已有整改事项', '合成节点整改'); await sourceReturn(dialog).click(); await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click(); assert.match(await dialog.getByRole('combobox', { name: '已有整改事项' }).innerText(), /合成节点整改/); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 warning new-registration fields are protected by the parent return guard', { withTodo: 'warning' }, async s => {
    const dialog = await enterClosure(s, 'warning'); await dialog.getByRole('tab', { name: '登记新整改', exact: true }).click(); await dialog.getByLabel('整改要求与管控措施', { exact: true }).fill('合成预警新整改草稿'); await sourceReturn(dialog).click(); await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click(); assert.equal(await dialog.getByLabel('整改要求与管控措施', { exact: true }).inputValue(), '合成预警新整改草稿'); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 warning link submission blocks parent return and clears draft only after server association', { withTodo: 'warning', warningSourceValid: true, gates: { linkSave: deferred() } }, async s => {
    const dialog = await enterClosure(s, 'warning'); await choose(s, '已有整改事项', '合成节点整改'); await dialog.getByRole('button', { name: '确认关联整改', exact: true }).click(); await waitGate(s.state.gates.linkSave)
    assert.equal(await sourceReturn(dialog).isDisabled(), true); assert.equal(await dialog.getByLabel('处置说明', { exact: true }).isDisabled(), true); await dialog.getByRole('button', { name: '查看关键节点研判与处置方案', exact: true }).click()
    const blocked = s.page.getByRole('dialog', { name: '操作正在处理中', exact: true }); await blocked.waitFor(); assert.equal(await blocked.getByRole('button', { name: '不保存离开', exact: true }).isDisabled(), true); await blocked.getByRole('button', { name: '继续编辑', exact: true }).click(); await release(s.state.gates.linkSave)
    await dialog.getByRole('button', { name: '前往整改办理', exact: true }).waitFor(); await sourceReturn(dialog).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(await leaveDialog(s).count(), 0); assert.equal(s.state.writes.length, 1)
  })
  await caseRun('R16 failed warning association retains selection and the leave guard', { withTodo: 'warning', linkSaveFail: true }, async s => {
    const dialog = await enterClosure(s, 'warning'); await choose(s, '已有整改事项', '合成节点整改'); await dialog.getByRole('button', { name: '确认关联整改', exact: true }).click(); await dialog.getByText(/合成关联版本冲突/).waitFor(); await sourceReturn(dialog).click(); await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click(); assert.match(await dialog.getByRole('combobox', { name: '已有整改事项' }).innerText(), /合成节点整改/); assert.equal(s.state.writes.length, 1)
  })
  await caseRun('R16 warning source plan navigation guards draft and has an exact return', { withTodo: 'warning', warningSourceValid: true }, async s => {
    const dialog = await enterClosure(s, 'warning'); await dialog.getByLabel('处置说明', { exact: true }).fill('合成查计划草稿'); await dialog.getByRole('button', { name: '查看关键节点研判与处置方案', exact: true }).click(); await leaveDialog(s).getByRole('button', { name: '不保存离开', exact: true }).click(); await ready(s)
    const q = new URL(s.page.url()).searchParams; assert.equal(q.get('import_id'), warningImportId); assert.equal(q.get('risk_task_id'), warningTaskId); assert.equal(q.get('fact_cutoff'), '2026-10-01T10:12:13.123456Z')
    await s.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await warningDialog(s).getByText('合成节点预警', { exact: true }).waitFor(); await sourceReturn(warningDialog(s)).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 beforeunload requests browser confirmation for a dirty issue', { withTodo: 'issue' }, async s => {
    const dialog = await enterClosure(s); await dialog.getByLabel('责任单位', { exact: true }).fill('合成刷新保护'); assert.equal(await s.page.evaluate(() => { const event = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(event); return event.defaultPrevented }), true); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 newly registered issue cancellation protects its input', { withTodo: 'issue' }, async s => {
    const dialog = await enterClosure(s); await dialog.getByRole('button', { name: '返回清单', exact: true }).click(); await s.page.getByRole('button', { name: '登记问题', exact: true }).click()
    const registration = s.page.getByRole('dialog', { name: '登记现场问题', exact: true }); await registration.getByLabel('问题描述', { exact: false }).fill('合成新问题草稿'); await registration.getByRole('button', { name: '取消', exact: true }).click(); await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click(); assert.equal(await registration.getByLabel('问题描述', { exact: false }).inputValue(), '合成新问题草稿'); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 wrong issue project remains unreadable with source return and no writes', { withTodo: 'issue', wrongClosureProject: true }, async s => {
    await enterSources(s); await sourceDialog(s).getByRole('button', { name: '继续处置', exact: true }).click(); await issueDialog(s).getByText(/该整改事项不属于当前项目或事项/).waitFor(); await sourceReturn(issueDialog(s)).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 wrong warning id is rejected rather than showing another item', { withTodo: 'warning', wrongWarningId: true }, async s => {
    await enterSources(s); await sourceDialog(s).getByRole('button', { name: '继续处置', exact: true }).click(); await warningDialog(s).getByText(/该预警不属于当前项目或事项/).waitFor(); assert.equal(await warningDialog(s).getByLabel('处置说明', { exact: true }).count(), 0); await sourceReturn(warningDialog(s)).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 late closed issue detail cannot reopen a former task dialog', { withTodo: 'issue', gates: { issueRead: deferred() } }, async s => {
    await enterSources(s); await sourceDialog(s).getByRole('button', { name: '继续处置', exact: true }).click(); await waitGate(s.state.gates.issueRead); await sourceReturn(issueDialog(s)).click(); await sourceDialog(s).getByText(/账本 synthetic-entry-original/).waitFor(); await release(s.state.gates.issueRead); assert.equal(await issueDialog(s).count(), 0); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 390px issue and draft prompt keep actions visible without horizontal overflow', { withTodo: 'issue', mobile: true }, async s => {
    const dialog = await enterClosure(s); assert.equal(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth), true); await dialog.getByLabel('责任单位', { exact: true }).fill('合成手机草稿'); await dialog.screenshot({ animations: 'disabled', path: resolve(output, 'closure-issue-390.png') })
    await sourceReturn(dialog).click(); await leaveDialog(s).screenshot({ animations: 'disabled', path: resolve(output, 'closure-draft-390.png') }); await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 390px warning and inline registration fit the same source return workflow', { withTodo: 'warning', mobile: true }, async s => {
    const dialog = await enterClosure(s, 'warning'); assert.equal(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth), true); await dialog.getByRole('tab', { name: '登记新整改', exact: true }).click(); await dialog.getByLabel('整改要求与管控措施', { exact: true }).fill('合成手机新整改'); await dialog.screenshot({ animations: 'disabled', path: resolve(output, 'closure-warning-390.png') }); await sourceReturn(dialog).click(); await leaveDialog(s).getByRole('button', { name: '继续编辑', exact: true }).click(); assert.equal(s.state.writes.length, 0)
  })
  await caseRun('R16 completed issue action dismisses an obsolete busy prompt without auto navigation', { withTodo: 'issue', gates: { issueSave: deferred() } }, async s => {
    const dialog = await enterClosure(s); await dialog.getByLabel('责任单位', { exact: true }).fill('合成完成后提示'); await dialog.getByRole('button', { name: '保存要求与责任', exact: true }).click(); await waitGate(s.state.gates.issueSave); await dialog.getByRole('button', { name: '来源日报', exact: true }).click()
    const blocked = s.page.getByRole('dialog', { name: '操作正在处理中', exact: true }); await blocked.waitFor(); await release(s.state.gates.issueSave); await blocked.waitFor({ state: 'hidden' }); await leaveDialog(s).waitFor({ state: 'hidden' }); await dialog.getByText('第 1 轮 · 版本 4', { exact: true }).waitFor(); assert.equal(new URL(s.page.url()).pathname, '/issues'); assert.equal(await leaveDialog(s).count(), 0); assert.equal(s.state.writes.length, 1)
  })
  const taskField = d => d.getByRole('combobox',{name:'关联施工任务',exact:true})
  const selectTaskChoice = async(s,d,code) => {
    await taskField(d).fill(code)
    await s.page.getByRole('option',{name:new RegExp('^'+code+' · ')}).click()
  }
  const startRegistration = async s => {
    await s.page.goto(`${base}/issues`)
    await s.page.getByRole('button',{name:'登记问题',exact:true}).click()
    const d=s.page.getByRole('dialog',{name:'登记现场问题',exact:true})
    await d.waitFor(); await taskField(d).waitFor()
    await d.getByLabel('问题描述',{exact:false}).fill('合成任务归属登记')
    return d
  }
  await caseRun('R18 registration keeps task unselected even with one available candidate', {taskRegistration:true,singleTaskChoice:true}, async s => {
    const d=await startRegistration(s); assert.equal(await taskField(d).inputValue(),'')
    await d.getByRole('button',{name:'登记',exact:true}).click(); await issueDialog(s).waitFor()
    assert.equal(s.state.writes.length,1); assert.equal('work_task_id' in s.state.writes[0].payload,false)
  })
  await caseRun('R18 explicit searchable task selection brings its workpoint into registration', {taskRegistration:true,otherWorkpointChoice:true}, async s => {
    const d=await startRegistration(s); await selectTaskChoice(s,d,'施工-2')
    assert.match(await d.getByRole('combobox',{name:'分项',exact:true}).inputValue(),/合成桥梁部位/)
    await d.getByRole('button',{name:'登记',exact:true}).click(); await issueDialog(s).waitFor()
    assert.equal(s.state.writes[0].payload.work_task_id,'risk-work-task-2'); assert.equal(s.state.writes[0].payload.workpoint_id,'risk-wp')
  })
  await caseRun('R18 changing registration workpoint clears previous task without guessing next', {taskRegistration:true,otherWorkpointChoice:true}, async s => {
    const d=await startRegistration(s); await selectTaskChoice(s,d,'施工-2')
    const wp=d.getByRole('combobox',{name:'分项',exact:true}); await wp.fill('另一'); await s.page.getByRole('option',{name:/合成另一部位/}).click()
    const deadline=Date.now()+3000;while(await taskField(d).inputValue()!==''){assert.ok(Date.now()<deadline,'Task selection must clear after workpoint change');await s.page.waitForTimeout(20)}
    assert.equal(await taskField(d).inputValue(),''); assert.equal(s.state.writes.length,0)
  })
  await caseRun('R18 a changed task is a draft until explicit issue save preserves version', {withTodo:'issue'}, async s => {
    const d=await enterClosure(s); await selectTaskChoice(s,d,'施工-2')
    await sourceReturn(d).click(); await leaveDialog(s).getByRole('button',{name:'继续编辑',exact:true}).click()
    assert.equal(s.state.writes.length,0)
    await d.getByRole('button',{name:'保存要求与责任',exact:true}).click(); await d.getByText('第 1 轮 · 版本 4',{exact:true}).waitFor()
    assert.equal(s.state.writes[0].payload.work_task_id,'risk-work-task-2'); assert.equal(s.state.writes[0].payload.expected_version,3)
    await d.getByText('关联施工任务：施工-2 · 合成施工任务2',{exact:true}).waitFor()
  })
  await caseRun('R18 explicit discard of a changed task never submits association', {withTodo:'issue'}, async s => {
    const d=await enterClosure(s); await selectTaskChoice(s,d,'施工-2'); await sourceReturn(d).click()
    await leaveDialog(s).getByRole('button',{name:'不保存离开',exact:true}).click(); await sourceDialog(s).waitFor()
    assert.equal(s.state.writes.length,0); assert.equal(s.state.closureIssue.work_task_id,'risk-work-task-1')
  })
  await caseRun('R18 same-workpoint task choices exclude another workpoint even during search', {withTodo:'issue',otherWorkpointChoice:true}, async s => {
    const d=await enterClosure(s); await taskField(d).fill('OTHER')
    await s.page.getByText('当前分项没有匹配任务',{exact:true}).waitFor(); assert.equal(await s.page.getByRole('option',{name:/OTHER/}).count(),0)
    assert.equal(s.state.writes.length,0)
  })
  await caseRun('R18 foreign project task response is rejected without exposing candidates', {withTodo:'issue',wrongTaskCandidates:true}, async s => {
    const d=await enterClosure(s); await d.getByText(/施工任务结果与当前项目不一致/).waitFor()
    assert.equal(await taskField(d).isDisabled(),true); assert.equal(s.state.writes.length,0)
    assert.equal(await d.getByText('关联施工任务：施工-1 · 合成施工任务1',{exact:true}).count(),0)
  })
  await caseRun('R18 failed task metadata preserves recorded id and offers an explicit retry', {withTodo:'issue',taskReadFailFirst:true}, async s => {
    const d=await enterClosure(s); await d.getByText(/合成任务元数据读取失败/).waitFor(); assert.match(await taskField(d).inputValue(),/risk-work-task-1/)
    await d.getByRole('button',{name:'重读任务',exact:true}).first().click(); await d.getByText('关联施工任务：施工-1 · 合成施工任务1',{exact:true}).waitFor()
    assert.equal(s.state.writes.length,0)
  })
  await caseRun('R18 missing recorded task is visible and editing responsibility does not replace it', {withTodo:'issue',missingRecordedTask:true}, async s => {
    const d=await enterClosure(s); await d.getByText(/已记录关联，任务资料待核对/).waitFor()
    await d.getByLabel('责任单位',{exact:true}).fill('合成仅改责任单位'); await d.getByRole('button',{name:'保存要求与责任',exact:true}).click()
    await d.getByText('第 1 轮 · 版本 4',{exact:true}).waitFor(); assert.equal('work_task_id' in s.state.writes[0].payload,false)
    assert.equal(s.state.closureIssue.work_task_id,'risk-work-task-1')
  })
  await caseRun('R18 closed current task remains identified instead of switching to an open task', {withTodo:'issue',closedRecordedTask:true}, async s => {
    const d=await enterClosure(s); await s.page.waitForFunction(()=>Array.from(document.querySelectorAll('input')).some(el=>el.value.includes('已关闭')))
    assert.match(await taskField(d).inputValue(),/施工-1.*已关闭/)
    assert.equal(new URLSearchParams(s.state.reads.find(r=>r.path==='/ledger/tasks').query).get('include_closed'),'true')
    assert.equal(s.state.writes.length,0)
  })
  await caseRun('R18 a late task read cannot restore previous project labels after switching', {withTodo:'issue',gates:{taskRead:deferred()}}, async s => {
    const d=await enterClosure(s); await waitGate(s.state.gates.taskRead); await d.getByRole('button',{name:'返回清单',exact:true}).click()
    await s.page.getByRole('combobox').first().click(); await s.page.getByRole('option',{name:b.name,exact:true}).click()
    await release(s.state.gates.taskRead); assert.equal(await issueDialog(s).count(),0)
    assert.equal(await s.page.getByText('关联施工任务：施工-1 · 合成施工任务1',{exact:true}).count(),0); assert.equal(s.state.writes.length,0)
  })
  await caseRun('R18 mobile task selection and source actions fit without internal API hints', {withTodo:'issue',mobile:true}, async s => {
    const d=await enterClosure(s); await selectTaskChoice(s,d,'施工-2')
    assert.equal(await d.evaluate(el=>el.scrollWidth<=el.clientWidth),true)
    await d.screenshot({animations:'disabled',path:resolve(output,'task-association-draft-390.png')})
    await sourceReturn(d).click(); await leaveDialog(s).getByRole('button',{name:'不保存离开',exact:true}).click()
    await sourceDialog(s).getByText(/报告按项目和周期汇总/).waitFor()
    assert.equal((await sourceDialog(s).innerText()).includes('/reports/{kind}'),false)
    await sourceDialog(s).screenshot({animations:'disabled',path:resolve(output,'task-source-help-390.png')})
    assert.equal(s.state.writes.length,0)
  })

  await caseRun('R19 unique source task remains unselected and unbound until explicit choice', {}, async s => {
    await open(s); await ready(s); await register(s)
    const d=s.page.getByRole('dialog',{name:'登记进度协调事项',exact:true})
    await taskField(d).waitFor(); assert.equal(await taskField(d).inputValue(),'')
    await d.getByRole('button',{name:'确认登记',exact:true}).click(); await s.page.getByText(/协调事项已登记/).waitFor()
    assert.equal('work_task_id' in s.state.writes[0].payload,false)
  })
  await caseRun('R19 unique source excludes other tasks at the same workpoint', {}, async s => {
    await open(s); await ready(s); await register(s)
    const d=s.page.getByRole('dialog',{name:'登记进度协调事项',exact:true})
    await taskField(d).fill('施工-2'); await s.page.getByText(/当前分项没有匹配任务|没有匹配任务/).waitFor()
    assert.equal(await s.page.getByRole('option',{name:/施工-2/}).count(),0); assert.equal(s.state.writes.length,0)
  })
  await caseRun('R19 explicit single source selection saves its visible task and workpoint', {}, async s => {
    await open(s); await ready(s); await register(s)
    const d=s.page.getByRole('dialog',{name:'登记进度协调事项',exact:true}); await selectTaskChoice(s,d,'施工-1')
    await d.getByRole('button',{name:'确认登记',exact:true}).click(); await s.page.getByText(/协调事项已登记/).waitFor()
    const body=s.state.writes[0].payload; assert.equal(body.work_task_id,'risk-work-task-1'); assert.equal(body.workpoint_id,'risk-wp')
    assert.ok(body.control_measures.includes('[固定研判来源]'))
  })
  await caseRun('R19 multiple fixed source candidates require explicit choice and preserve selected task', {multipleTasks:true}, async s => {
    await open(s); await ready(s); await register(s)
    const d=s.page.getByRole('dialog',{name:'登记进度协调事项',exact:true}); assert.equal(await taskField(d).inputValue(),'')
    await selectTaskChoice(s,d,'施工-2'); await d.getByRole('button',{name:'确认登记',exact:true}).click(); await s.page.getByText(/协调事项已登记/).waitFor()
    assert.equal(s.state.writes[0].payload.work_task_id,'risk-work-task-2'); assert.equal(s.state.writes[0].payload.workpoint_id,'risk-wp')
  })
  await caseRun('R19 absent fixed task references never expose current unrelated task candidates', {noTaskRefs:true}, async s => {
    await open(s); await ready(s); await register(s)
    const d=s.page.getByRole('dialog',{name:'登记进度协调事项',exact:true}); await taskField(d).fill('施工-1')
    await s.page.getByText(/当前分项没有匹配任务|没有匹配任务/).waitFor(); assert.equal(await s.page.getByRole('option',{name:/施工-1/}).count(),0)
    await d.getByRole('button',{name:'确认登记',exact:true}).click(); await s.page.getByText(/协调事项已登记/).waitFor()
    assert.equal('work_task_id' in s.state.writes[0].payload,false)
  })
  await caseRun('R19 metadata read failure never creates a hidden source task binding', {taskReadFailFirst:true}, async s => {
    await open(s); await ready(s); await register(s)
    const d=s.page.getByRole('dialog',{name:'登记进度协调事项',exact:true}); await d.getByText(/合成任务元数据读取失败/).waitFor()
    await d.getByRole('button',{name:'确认登记',exact:true}).click(); await s.page.getByText(/协调事项已登记/).waitFor()
    assert.equal('work_task_id' in s.state.writes[0].payload,false)
  })

  await caseRun('R19 missing fixed source task is disclosed without replacement', {missingRecordedTask:true}, async s => {
    await open(s); await ready(s); await register(s)
    const d=s.page.getByRole('dialog',{name:'登记进度协调事项',exact:true}); await d.getByText(/本次研判关联的部分施工任务当前未取得/).waitFor()
    await taskField(d).fill('施工-2'); await s.page.getByText(/当前分项没有匹配任务|没有匹配任务/).waitFor()
    assert.equal(await s.page.getByRole('option',{name:/施工-2/}).count(),0); assert.equal(s.state.writes.length,0)
  })
  await caseRun('R19 explicit metadata retry preserves responsibility and enables source task choice', {taskReadFailFirst:true}, async s => {
    await open(s); await ready(s); await register(s)
    const d=s.page.getByRole('dialog',{name:'登记进度协调事项',exact:true}); await d.getByText(/合成任务元数据读取失败/).waitFor()
    await d.getByLabel('责任单位',{exact:true}).fill('合成重读后责任单位'); assert.equal(await taskField(d).isDisabled(),true)
    await d.getByRole('button',{name:'重读任务',exact:true}).click(); await selectTaskChoice(s,d,'施工-1')
    assert.equal(await d.getByLabel('责任单位',{exact:true}).inputValue(),'合成重读后责任单位')
    await d.getByRole('button',{name:'确认登记',exact:true}).click(); await s.page.getByText(/协调事项已登记/).waitFor()
    assert.equal(s.state.writes[0].payload.work_task_id,'risk-work-task-1'); assert.equal(s.state.writes[0].payload.responsibility,'合成重读后责任单位')
  })
  await caseRun('R19 mobile source task scope and explicit selection fit the coordination dialog', {mobile:true}, async s => {
    await open(s); await ready(s); await register(s)
    assert.equal(s.page.viewportSize().width,390)
    const d=s.page.getByRole('dialog',{name:'登记进度协调事项',exact:true}); await d.getByText(/本次固定研判关联 1 项施工任务/).waitFor()
    await selectTaskChoice(s,d,'施工-1'); await taskField(d).scrollIntoViewIfNeeded()
    assert.equal(await d.evaluate(el=>el.scrollWidth<=el.clientWidth),true)
    await d.screenshot({animations:'disabled',path:resolve(output,'risk-coordination-task-390.png')})
    assert.equal(await d.getByRole('button',{name:'确认登记',exact:true}).isVisible(),true); assert.equal(s.state.writes.length,0)
  })

  const queueRiskReady=async s=>{await s.page.getByLabel('关键节点研判结果',{exact:true}).waitFor()}
  const queue=s=>s.page.getByLabel('优先核查清单',{exact:true})
  const openQueue=async(s,query='')=>{await open(s,`&fact_cutoff=2026-10-01T20:00:00Z${query}`);await queue(s).getByRole('table',{name:'优先核查作业'}).waitFor()}
  await caseRun('R20 known overdue critical task leads queue and default actual risk read', {triage:true}, async s=>{
    await openQueue(s);await queueRiskReady(s)
    const rows=queue(s).getByRole('table',{name:'优先核查作业'}).getByRole('row');assert.match(await rows.nth(1).innerText(),/START-01/)
    assert.match(await rows.nth(1).innerText(),/逾期＋关键标记/);assert.match(await rows.nth(2).innerText(),/逾期＋浮时用尽/)
    assert.ok(s.state.reads.filter(r=>r.path.endsWith('/risk')).every(r=>new URLSearchParams(r.query).get('p6_task_id')===tasks(a.id)[1].id))
    assert.equal(s.state.writes.length,0)
  })
  await caseRun('R20 queue direct entry preserves the fixed batch and two cutoffs', {triage:true},async s=>{
    await openQueue(s);await queueRiskReady(s);await queue(s).getByRole('button',{name:'核查 PILE-01 · 桩基施工',exact:true}).click();await queueRiskReady(s)
    const q=new URL(s.page.url()).searchParams;assert.equal(q.get('risk_task_id'),tasks(a.id)[0].id);assert.equal(q.get('import_id'),batches(a.id)[0].id);assert.equal(q.get('as_of'),'2026-10-01');assert.equal(q.get('fact_cutoff'),'2026-10-01T20:00:00Z')
    assert.equal(s.state.writes.length,0)
  })
  await caseRun('R20 bookmarked task stays fixed when queue ranks and filters other tasks first', {triage:true},async s=>{
    await openQueue(s,`&risk_task_id=${tasks(a.id)[0].id}`);await queueRiskReady(s)
    await queue(s).getByLabel('查找核查作业',{exact:true}).fill('START');await queue(s).getByText(/当前研判作业不在此筛选中/).waitFor()
    assert.equal(new URL(s.page.url()).searchParams.get('risk_task_id'),tasks(a.id)[0].id)
    assert.ok(s.state.reads.filter(r=>r.path.endsWith('/risk')).every(r=>new URLSearchParams(r.query).get('p6_task_id')===tasks(a.id)[0].id))
  })
  await caseRun('R20 future plan at historical cutoff remains unclassified instead of risk zero', {triage:true,triageFuture:true},async s=>{
    await openQueue(s);await queue(s).getByText(/此计划在所选已知事实截点尚不可知/).waitFor();await queue(s).getByText('逾期未核定',{exact:true}).waitFor()
    assert.equal(await queue(s).getByText('逾期 0',{exact:true}).count(),0);assert.equal(await queue(s).getByText('逾期＋关键标记',{exact:true}).count(),0)
  })
  await caseRun('R20 failed variance cannot be displayed as no risk or inherited classifications', {triage:true,triageFail:true},async s=>{
    await openQueue(s);await queue(s).getByText(/进度核对读取失败/).waitFor();await queue(s).getByText('逾期未核定',{exact:true}).waitFor()
    assert.equal(await queue(s).getByText('逾期＋关键标记',{exact:true}).count(),0);assert.equal(s.state.writes.length,0)
  })
  await caseRun('R20 foreign variance response invalidates the queue classification', {triage:true,triageForeign:true},async s=>{
    await openQueue(s);await queue(s).getByText(/与当前范围不一致/).waitFor();assert.equal(await queue(s).getByText('逾期＋关键标记',{exact:true}).count(),0)
  })
  await caseRun('R20 excluded tasks stay out of default queue and remain discoverable in all tasks', {triage:true,triageExcluded:true},async s=>{
    await openQueue(s);assert.equal(await queue(s).getByRole('button',{name:/核查 MILE/}).count(),0)
    await choose(s,'核查分类','全部作业');await queue(s).getByText('作业已排除',{exact:true}).waitFor();assert.equal(s.state.writes.length,0)
  })
  await caseRun('R20 search has explicit empty results and never changes the selected risk task', {triage:true},async s=>{
    await openQueue(s);await queueRiskReady(s);const before=s.state.riskCount;await queue(s).getByLabel('查找核查作业',{exact:true}).fill('不存在')
    await queue(s).getByText(/未找到匹配作业/).waitFor();assert.equal(s.state.riskCount,before);assert.equal(s.state.writes.length,0)
  })
  await caseRun('R20 mobile queue wraps priorities and direct action within390 pixels', {triage:true,mobile:true},async s=>{
    await openQueue(s);await queueRiskReady(s);assert.equal(s.page.viewportSize().width,390);await queue(s).scrollIntoViewIfNeeded()
    assert.equal(await queue(s).evaluate(el=>el.scrollWidth<=el.clientWidth),true)
    await queue(s).screenshot({animations:'disabled',path:resolve(output,'p6-triage-390.png')});assert.equal(s.state.writes.length,0)
  })

  await caseRun('R20 queue pagination is bounded and search resets only its own page', {triage:true,triageLarge:true},async s=>{
    await openQueue(s);await queueRiskReady(s);const before=s.state.riskCount
    const table=queue(s).getByRole('table',{name:'优先核查作业'});assert.equal(await table.getByRole('row').count(),6)
    await queue(s).getByRole('button',{name:'下一页核查',exact:true}).click();await queue(s).getByText('12 项 · 第 2/3 页',{exact:true}).waitFor();assert.equal(await table.getByRole('row').count(),6)
    await queue(s).getByRole('button',{name:'下一页核查',exact:true}).click();await queue(s).getByText('12 项 · 第 3/3 页',{exact:true}).waitFor();assert.equal(await table.getByRole('row').count(),3)
    await queue(s).getByLabel('查找核查作业',{exact:true}).fill('T-08');await queue(s).getByText('1 项 · 第 1/1 页',{exact:true}).waitFor();assert.equal(await table.getByRole('row').count(),2)
    assert.equal(s.state.riskCount,before);assert.equal(s.state.writes.length,0)
  })

  await runMeasureTradeoffCases({caseRun,open,ready,choose,output})
} finally {
  const summary = { scope: 'R16 closure return and retained R15/R14 actual built App, all business APIs explicitly synthetic; retained R13 and C02 cases', port, output, cases: results.length, passed: results.filter(r => r.passed).length, failed: results.filter(r => !r.passed).length, results }
  await writeFile(resolve(output, 'summary.json'), JSON.stringify(summary, null, 2) + '\n'); console.log(JSON.stringify(summary, null, 2))
  await browser.close(); if (summary.failed) process.exitCode = 1
}
}
export { browser, session, assessment, decisionContext, decisionFromInput, a, b, user, batches, tasks }
