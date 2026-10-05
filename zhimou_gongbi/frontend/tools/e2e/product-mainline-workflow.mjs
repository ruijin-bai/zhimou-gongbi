/** One shared synthetic task across real App roles. No database, model, upload or external traffic. */
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
process.env.P6_RISK_UI_BASE ||= 'http://127.0.0.1:3111'
process.env.P6_RISK_UI_FIXTURE_ONLY = '1'
const { browser, session, assessment, decisionContext, decisionFromInput, a, batches, tasks } = await import('./p6-triage-ui.mjs')
const base = process.env.P6_RISK_UI_BASE, output = resolve('../../output/playwright/product-mainline', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(output, { recursive: true })
const taskId = 'risk-work-task-1', imageId = 'synthetic-evidence-image', entryId = id => `synthetic-entry-${id}`, ownerId = 'risk-owner', reviewerId = 'synthetic-independent-reviewer'
const cutoff = '2026-10-01T10:12:13.123456Z', laterCutoff = '2026-10-03T10:12:13.123456Z'
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jz0kAAAAASUVORK5CYII=', 'base64')
const sha = value => createHash('sha256').update(typeof value === 'string' || Buffer.isBuffer(value) ? value : JSON.stringify(value)).digest('hex')
const results = []
const followupImageId = 'synthetic-evidence-image-2'
const baselineEntry = { id: 'synthetic-baseline-entry', work_task_id: taskId, metric_code: 'quantity', unit: 'm³', quantity: '60', occurrence_date: '2026-09-20', released_at: '2026-09-20T10:00:00Z', source_log_id: null, source_revision: null, source_kind: 'synthetic', evidence_image_ids: [], kind: 'original', corrects_entry_id: null, unit_price: null, currency: null, amount: null, price_basis: null }
function sharedState() { return { logs: [], decisions: [], issueHistory: [], entries: [], report: null, sources: [], events: [], context: null, images: [imageId, followupImageId].map((id, index) => ({ id, project_id: a.id, workpoint_id: null, original_filename: index ? '合成实施原件.png' : '合成引用原件.png', file_type: 'png', created_at: `2026-10-0${index + 1}T05:00:00Z`, capture_time: `2026-10-0${index + 1}T05:00:00Z`, source_kind: 'synthetic', counts_as_real: false, recognition_status: 'pending' })) } }
function net(shared, asOf = '2026-10-03') { return 60 + shared.entries.filter(entry => entry.occurrence_date <= asOf).reduce((sum, entry) => sum + Number(entry.quantity), 0) }
function taskItem(shared, date) {
  return { id: taskId, work_task_id: taskId, project_id: a.id, workpoint_id: 'risk-wp', process_code: '施工-1', process_name: '合成施工任务1', metric_code: 'quantity', unit: 'm³', target_quantity: 100, unit_price: '10', currency: 'USD', price_basis: '合成清单依据V1，仅为内部计价', status: 'open', source_kind: 'synthetic', plans: [{ mapping_id: 'risk-mapping-1', p6_task_id: tasks(a.id)[0].id, import_id: batches(a.id)[0].id, task_code: 'PILE-01', task_name: '桩基施工', allocation_ratio: 1, version_number: 1 }], actuals: [{ metric_code: 'quantity', unit: 'm³', source_kind: 'synthetic', net_quantity: net(shared, date), entry_count: shared.entries.length + 1 }], actual_total: net(shared, date), evidence: { daily_log_count: shared.logs.length, image_count: shared.logs.filter(log => log.images.length).length, has_evidence: !!shared.logs.length }, todos: shared.decisions.filter(decision => decision.issue.status !== 'closed').map(decision => ({ id: decision.issue_id, issue_id: decision.issue_id, title: decision.issue.title, evidence_sufficient: true })), data_gaps: ['合成历史基线60m³未取得计价依据，金额不覆盖全部量'], report_hint: '合成软件验收；无真实施工成效证明' }
}
function riskFor(shared, url) {
  const risk = assessment(a.id, url.searchParams.get('import_id') || batches(a.id)[0].id, url.searchParams.get('p6_task_id') || tasks(a.id)[0].id, url.searchParams, {}, false)
  risk.actual.net_quantity = net(shared, risk.as_of); risk.actual.actual_percent = risk.actual.net_quantity
  risk.reasons[0].detail = `计划完成日2026-09-28；同任务批准净量${risk.actual.net_quantity}m³，交接条件仍须独立核对。`
  risk.evidence_refs.entry_ids = ['synthetic-baseline-entry', ...shared.entries.filter(entry => entry.occurrence_date <= risk.as_of).map(entry => entry.id)]
  risk.evidence_refs.work_task_ids = [taskId]
  return risk
}
// Standard stored ZIP, deliberately labelled synthetic. The application must deliver these exact bytes.
function archive(files) {
  const crc = buffer => { let value = 0xffffffff; for (const byte of buffer) { value ^= byte; for (let n = 0; n < 8; n++) value = value & 1 ? (value >>> 1) ^ 0xedb88320 : value >>> 1 } return (value ^ 0xffffffff) >>> 0 }
  const locals = [], central = []; let offset = 0
  for (const [name, content] of Object.entries(files)) {
    const filename = Buffer.from(name), data = Buffer.isBuffer(content) ? content : Buffer.from(content), checksum = crc(data), header = Buffer.alloc(30), directory = Buffer.alloc(46)
    header.writeUInt32LE(0x04034b50); header.writeUInt16LE(20, 4); header.writeUInt16LE(0x800, 6); header.writeUInt32LE(checksum, 14); header.writeUInt32LE(data.length, 18); header.writeUInt32LE(data.length, 22); header.writeUInt16LE(filename.length, 26)
    directory.writeUInt32LE(0x02014b50); directory.writeUInt16LE(20, 4); directory.writeUInt16LE(20, 6); directory.writeUInt16LE(0x800, 8); directory.writeUInt32LE(checksum, 16); directory.writeUInt32LE(data.length, 20); directory.writeUInt32LE(data.length, 24); directory.writeUInt16LE(filename.length, 28); directory.writeUInt32LE(offset, 42)
    locals.push(header, filename, data); central.push(directory, filename); offset += header.length + filename.length + data.length
  }
  const directory = Buffer.concat(central), end = Buffer.alloc(22); end.writeUInt32LE(0x06054b50); end.writeUInt16LE(central.length / 2, 8); end.writeUInt16LE(central.length / 2, 10); end.writeUInt32LE(directory.length, 12); end.writeUInt32LE(offset, 16)
  return Buffer.concat([...locals, directory, end])
}
function sourceItems(shared) {
  const logSources = shared.logs.filter(log => log.status === 'submitted').map(log => ({ source_kind: 'daily_log', source_id: log.id, source_version: log.version, content_sha256: sha(log), captured_at: laterCutoff, note: '合成独立批准日报', link: `/daily-logs/${log.id}` }))
  const frozen = (kind, id, value) => ({ source_kind: kind, source_id: id, source_version: 1, content_sha256: sha(value), captured_at: laterCutoff, note: JSON.stringify({ snapshot: structuredClone(value), snapshot_sha256: sha(value) }), link: null })
  return [...logSources, ...[baselineEntry, ...shared.entries].map(entry => ({ ...frozen('actual_entry', entry.id, entry), link: `/project-control/ledger?view=tasks&focus_task_id=${taskId}` })), frozen('work_task', taskId, taskItem(shared)), frozen('issue', shared.decisions[0].issue_id, shared.decisions[0].issue), frozen('p6_import', batches(a.id)[0].id, batches(a.id)[0]), ...shared.images.map(image => ({ source_kind: 'image', source_id: image.id, source_version: null, content_sha256: sha(png), captured_at: laterCutoff, note: '合成影像，不能证明真实现场', link: `/images?focus=${image.id}` }))]
}
function receiver(shared) {
  return async ({ route, request, url, path, method, state, actor, reply }) => {
    const answer = async data => { await reply(data); return true }
    if (method !== 'GET') {
      const body = request.postData() ? request.postDataJSON() : null
      state.writes.push({ path, method, payload: body }); shared.events.push({ path, method, actor: actor.id, role: actor.role, payload: body })
      if (path === '/daily-logs' && method === 'POST') {
        assert.equal(actor.id, ownerId); assert.equal(body.work_task_id, taskId); assert.equal(body.workpoint_id, 'risk-wp'); assert.ok(['2026-10-01', '2026-10-02'].includes(body.date))
        const log = { ...body, id: `synthetic-mainline-log-${shared.logs.length + 1}`, project_id: a.id, workpoint_id: 'risk-wp', workpoint_name: '合成桥梁部位', work_task_id: taskId, status: 'draft', version: 1, created_by: actor.id, revision_number: 0, images: [], image_count: 0, field_values: {}, ai_observation_refs: [], confirmed_facts: {}, completion: '', issues: '无', personnel_count: null, machinery_count: null, quantity_done: null, quantity_unit: null }
        shared.logs.push(log); return answer(log)
      }
      const logMatch = path.match(/^\/daily-logs\/(synthetic-mainline-log-\d+)(?:\/(images|submit|approve))?$/)
      if (logMatch) {
        const log = shared.logs.find(row => row.id === logMatch[1]); assert.ok(log); const action = logMatch[2]
        if (action === 'approve') {
          assert.equal(actor.id, reviewerId); assert.notEqual(actor.id, log.created_by); assert.equal(body.expected_version, log.version); assert.equal(log.status, 'pending_review'); assert.equal(log.quantity_unit, 'm³'); assert.ok(log.images.length)
          log.status = 'submitted'; log.version++; log.revision_number = 1; log.approved_by = actor.id; log.approved_by_name = '合成独立审批人'; log.approved_at = `${log.date}T10:00:00Z`; log.output_value_published_at = log.approved_at; log.archive_signature = { revision: 1, sha256: sha(log), signed_at: log.approved_at }
          assert.equal(shared.entries.some(entry => entry.source_log_id === log.id), false)
          shared.entries.push({ id: entryId(log.id), work_task_id: taskId, metric_code: 'quantity', unit: log.quantity_unit, quantity: String(log.quantity_done), occurrence_date: log.date, released_at: log.approved_at, source_log_id: log.id, source_revision: 1, source_kind: 'synthetic', evidence_image_ids: log.images.map(image => image.id), kind: 'original', corrects_entry_id: null, unit_price: '10', currency: 'USD', amount: String(Number(log.quantity_done) * 10), price_basis: '合成清单依据V1，仅为内部计价' }); return answer(log)
        }
        assert.equal(actor.id, log.created_by); assert.equal(log.status, 'draft')
        if (action === 'images') { assert.deepEqual(body.image_ids, [log.date === '2026-10-01' ? imageId : followupImageId]); const image = shared.images.find(image => image.id === body.image_ids[0]); assert.equal(image.workpoint_id, null); image.workpoint_id = log.workpoint_id; log.images = [structuredClone(image)]; log.image_count = 1; return answer(log) }
        if (action === 'submit') { assert.ok(log.images.length && log.completion && Number(log.quantity_done) > 0); log.status = 'pending_review'; log.version++; return answer(log) }
        assert.equal(method, 'PATCH'); assert.equal(body.work_task_id, taskId); Object.assign(log, body); log.version++; return answer(log)
      }
      if (path === '/measure-decisions') {
        assert.equal(actor.role, 'manager'); assert.equal(body.work_task_id, taskId); assert.equal(body.expected_context_sha256, shared.context.context_sha256); assert.equal(body.comparison.remainingQuantity, '35'); assert.equal(body.selected_option_id, '1'); assert.equal(body.comparison.currency, null)
        const decision = decisionFromInput(body, 1, {}, false); decision.context_snapshot = structuredClone(shared.context); Object.assign(decision.issue, { daily_log_id: shared.logs[0].id, discovery_image_id: imageId, rectification_image_id: null, review_image_id: null, linked_warning_ids: [], created_by: actor.id }); shared.decisions.push(decision); return answer(decision)
      }
      const decision = shared.decisions[0]
      if (decision && path === `/issues/${decision.issue_id}/transition`) {
        const issue = decision.issue; assert.equal(body.expected_version, issue.version)
        const pair = { dispatch: ['open', 'dispatched'], start: ['dispatched', 'rectifying'], submit_review: ['rectifying', 'resolved'] }[body.action]; assert.ok(pair); assert.equal(issue.status, pair[0])
        assert.equal(body.action === 'dispatch' ? actor.role : actor.id, body.action === 'dispatch' ? 'manager' : ownerId)
        if (body.action === 'submit_review') { assert.equal(body.rectification_image_id, followupImageId); assert.ok(body.rectification_note); issue.review_submitted_by = actor.id }
        Object.assign(issue, body, { version: issue.version + 1, status: pair[1] }); shared.issueHistory.push({ id: `syn-issue-event-${issue.version}`, action: body.action, actor_id: actor.id, created_at: laterCutoff, detail: { round: issue.round, version: issue.version, actor_name: '合成办理人' }, legacy: false }); return answer(issue)
      }
      if (decision && path === `/measure-decisions/${decision.id}/reviews`) {
        const issue = decision.issue; assert.equal(actor.id, reviewerId); assert.notEqual(actor.id, issue.owner_id); assert.notEqual(actor.id, issue.review_submitted_by); assert.equal(issue.status, 'resolved'); assert.equal(body.expected_issue_version, issue.version); assert.equal(body.expected_issue_round, issue.round); assert.equal(body.expected_context_sha256, decision.context_sha256); assert.equal(body.start_date, '2026-10-02'); assert.equal(body.end_date, '2026-10-03'); assert.equal(body.fact_cutoff, laterCutoff); assert.equal(body.action, 'approve_review')
        const entries = shared.entries.filter(entry => entry.occurrence_date >= body.start_date && entry.occurrence_date <= body.end_date), quantity = entries.reduce((sum, entry) => sum + Number(entry.quantity), 0); assert.equal(quantity, 35)
        decision.reviews.push({ id: 'synthetic-mainline-review', issue_version: issue.version, issue_round: issue.round, action: body.action, assessment: body.assessment, note: body.note, review_image_id: body.review_image_id, created_by: actor.id, created_at: laterCutoff, snapshot: { version: 'measure_review_v1', observation: { start_date: body.start_date, end_date: body.end_date, fact_cutoff: body.fact_cutoff, ledger: { actuals: [{ metric_code: 'quantity', unit: 'm³', source_kind: 'synthetic', net_quantity: String(quantity), entry_count: entries.length }], amounts: [{ currency: 'USD', source_kind: 'synthetic', amount: String(quantity * 10) }], entry_ids: entries.map(entry => entry.id), daily_log_ids: entries.map(entry => entry.source_log_id), entries_without_price: 0, approved_logs_without_ledger: [] } }, reported: { ...body, authority: 'role_reported' }, comparison: { comparable: false, quantity_matches: true, production_shifts_delta: null, total_shifts_delta: null, cost_delta: null, gaps: ['岗位费用未知；实施起止与因果效果尚未独立证明'], notice: '销项、批准净量和岗位观察均不能自动证明因果改善' } } }); issue.status = 'closed'; issue.version++; issue.reviewed_by = actor.id; issue.review_note = body.note; issue.review_image_id = body.review_image_id; return answer(decision)
      }
      if (path === '/reports/weekly/generate') {
        assert.equal(actor.role, 'manager'); assert.equal(body.project_id, a.id); assert.equal(shared.entries.length, 2); assert.equal(shared.decisions[0].issue.status, 'closed'); shared.sources = sourceItems(shared)
        shared.report = { id: 'synthetic-mainline-report', project_id: a.id, workpoint_id: null, week_start: body.week_start, week_end: '2026-10-04', status: 'draft', revision_number: 1, version: 1, progress: '合成内部批准实绩40m³；基线60m³计价依据未取得，不能认定认证金额或真实改善', expected_days: 7, reported_days: 2, missing_dates: ['2026-09-28', '2026-09-29', '2026-09-30', '2026-10-03', '2026-10-04'], evidence: { total_images: 2, records_count: 2, verification_basis: '合成冻结引用；字节由合成接口返回，不证明真实工程', items: [], workpoint_count: 1 }, ai_narrative: null }; return answer(shared.report)
      }
      if (shared.report && path === `/reports/weekly/${shared.report.id}`) { assert.equal(method, 'PATCH'); assert.equal(actor.role, 'manager'); assert.equal(shared.report.status, 'draft'); Object.assign(shared.report, body); return answer(shared.report) }
      if (shared.report && path === `/reports/weekly/${shared.report.id}/submit`) { assert.equal(actor.role, 'manager'); shared.report.status = 'submitted'; return answer(shared.report) }
      throw new Error(`No synthetic write protocol for ${method} ${path}`)
    }
    if (path === '/daily-logs') { const items = shared.logs.filter(log => !url.searchParams.get('status') || log.status === url.searchParams.get('status')); return answer({ items, total: items.length, page: 1, page_size: 100 }) }
    if (path === '/daily-logs/report-candidates') return answer({ target_date: url.searchParams.get('date'), total: 1, filled_today: 0, candidates: [{ workpoint_id: 'risk-wp', name: '合成桥梁部位', code: 'WP', source: 'synthetic', filled_today: false }] })
    // This old mainline fixture has no workbench metric basis. Keep its new reads
    // explicit and unavailable; the new workbench runs against real PG separately.
    if (path === '/workbench') {
      assert.equal(method, 'GET')
      return answer({ project_id: url.searchParams.get('project_id'), role: actor.role,
        as_of: url.searchParams.get('as_of') || '2026-10-03', fact_cutoff: url.searchParams.get('fact_cutoff'),
        read_at: laterCutoff, timezone: 'Africa/Lagos', data_environment: 'demo',
        modules: Object.fromEntries((url.searchParams.get('section') ? [url.searchParams.get('section')] : ['summary', 'progress', 'attention', 'todos', 'configuration', 'reports'])
          .map(name => [name, { state: 'failed', data: null, error: '旧合成接收器没有工作台依据；工作台由专属真实PG单独联验' }])) })
    }
    if (path === '/daily-logs/status-counts') return answer(Object.fromEntries(['draft', 'pending_review', 'submitted', 'returned'].map(status => [status, shared.logs.filter(log => log.status === status).length])))
    const log = shared.logs.find(log => path === `/daily-logs/${log.id}` || path.startsWith(`/daily-logs/${log.id}/`))
    if (log) { if (path.endsWith('/readiness')) return answer({ ready: !!log.images.length, missing: log.images.length ? [] : ['影像依据'], image_count: log.images.length, statistics_ready: !!log.work_task_id }); if (path.endsWith('/evidence-reviews')) return answer([]); if (path.endsWith('/verification')) return answer({ status: 'intact', message: '合成冻结资料', revision: 1, history: [] }); if (path.endsWith('/images')) return answer(log.images); return answer(log) }
    if (path === '/images') {
      const start = url.searchParams.get('start_date'), end = url.searchParams.get('end_date')
      const workpoint = url.searchParams.get('workpoint_id')
      const items = shared.images.filter(image => {
        const date = image.capture_time.slice(0, 10)
        return (!start || date >= start) && (!end || date <= end)
          && (url.searchParams.get('unassigned') !== 'true' || !image.workpoint_id)
          && (!workpoint || image.workpoint_id === workpoint)
      })
      return answer({ items, total: items.length })
    }
    for (const image of shared.images) {
      if (path === `/images/${image.id}`) return answer(image)
      if (path === `/images/${image.id}/related-logs`) return answer(shared.logs.filter(log => log.images.some(bound => bound.id === image.id)).map(log => ({ id: log.id, date: log.date, status: log.status })))
      if (path === `/ai-observations/by-image/${image.id}`) return answer([])
      if ([`/images/${image.id}/file`, `/images/${image.id}/thumbnail`].includes(path)) { await route.fulfill({ contentType: 'image/png', body: png }); return true }
    }
    if (path === '/ledger/tasks') return answer({ items: [taskItem(shared, url.searchParams.get('as_of'))] })
    if (path === '/ledger/task-center') return answer({ project_id: a.id, as_of: url.searchParams.get('as_of'), fact_cutoff: (url.searchParams.get('fact_cutoff') || '').replace(/Z$/, ''), items: [taskItem(shared, url.searchParams.get('as_of'))], summary: { task_count: 1, with_actual: 1 }, notes: ['合成历史基线保留；新批准量按来源逐条追加'] })
    if (path === `/ledger/tasks/${taskId}/entries`) return answer({ project_id: a.id, work_task_id: taskId, as_of: url.searchParams.get('as_of'), fact_cutoff: (url.searchParams.get('fact_cutoff') || '').replace(/Z$/, ''), items: [baselineEntry, ...shared.entries].filter(entry => entry.occurrence_date <= (url.searchParams.get('as_of') || '2026-10-03')), offset: 0, has_more: false })
    if (/^\/p6\/imports\/[^/]+\/risk$/.test(path)) return answer(riskFor(shared, url))
    if (path === '/p6/variance') {
      const iid = url.searchParams.get('import_id') || batches(a.id)[0].id
      return answer({ project_id: a.id, as_of: url.searchParams.get('as_of'), fact_cutoff: (url.searchParams.get('fact_cutoff') || '').replace(/Z$/, ''), import: batches(a.id).find(batch => batch.id === iid), summary: { task_total: 3, aligned_total: 1, excluded_total: 0, lagging_count: net(shared, url.searchParams.get('as_of')) < 100 ? 1 : 0, no_data_count: 2, actual_quantity_total: null, planned_quantity_total: null }, notes: ['合成同任务发布量；无计划曲线，不据线性日期计算延误'], items: tasks(a.id, iid).map((task, index) => ({ ...task, import_id: iid, p6_task_id: task.id, actual_quantity: index ? null : net(shared, url.searchParams.get('as_of')), actual_percent: index ? null : net(shared, url.searchParams.get('as_of')), quantity_gap: index ? null : 100 - net(shared, url.searchParams.get('as_of')), planned_percent: null, percent_gap: null, status: index ? 'no_data' : net(shared, url.searchParams.get('as_of')) < 100 ? 'lagging' : 'on_track', planned_value: null, actual_value: null, value_gap: null, forecast_finish: null, schedule_gap_days: null })) })
    }
    if (path === '/measure-decisions/context') { const context = decisionContext(a.id, url.searchParams.get('import_id'), url.searchParams.get('p6_task_id'), url.searchParams, {}, false); context.risk = riskFor(shared, url); context.task_options = [{ ...taskItem(shared, context.as_of), code: '施工-1', name: '合成施工任务1', remaining_quantity: String(100 - net(shared, context.as_of)), configuration: { target_quantity: '100' }, mappings: [{ id: 'risk-mapping-1', confirmed_at: '2026-09-20T12:00:00Z' }], ledger: { actuals: taskItem(shared, context.as_of).actuals } }]; shared.context = structuredClone(context); return answer(context) }
    if (path === '/measure-decisions') return answer(shared.decisions)
    const decision = shared.decisions[0]
    if (decision && path === `/issues/${decision.issue_id}`) return answer(decision.issue)
    if (decision && path === `/issues/${decision.issue_id}/history`) return answer(shared.issueHistory)
    if (decision && path === `/measure-decisions/by-issue/${decision.issue_id}`) return answer(decision)
    if (path === '/issues') return answer(decision ? [decision.issue] : [])
    if (path === '/issues/my-todo') return answer({ scope: actor.role === 'technician' ? 'rectify' : actor.role === 'documenter' ? 'none' : 'review', scope_note: '合成受控岗位范围', total: decision && decision.issue.status !== 'closed' ? 1 : 0, items: decision && decision.issue.status !== 'closed' ? [{ id: decision.issue_id }] : [] })
    if (path === '/reports/weekly') return answer(shared.report ? [shared.report] : [])
    if (path === '/reports/monthly') return answer([])
    if (shared.report && path === `/reports/weekly/${shared.report.id}/correction-impact`) return answer({ report_id: shared.report.id, report_kind: 'weekly', affected: false, corrections: [], note: '合成修订范围' })
    if (shared.report && path === `/reports/weekly/${shared.report.id}/sources`) return answer({ report_id: shared.report.id, report_kind: 'weekly', frozen: true, source_state: 'captured', items: shared.sources, note: '合成UI验证，不代表真实工程事实' })
    if (shared.report && path === `/reports/weekly/${shared.report.id}/integrity`) return answer({ report_id: shared.report.id, report_kind: 'weekly', verdict: 'intact', total_sources: shared.sources.length, intact: shared.sources.length, changed: [], unverifiable: [], limits: ['合成接口；内容一致不能证明真实工程事实'] })
    if (path === '/export/report-package') { assert.equal(url.searchParams.get('report_id'), shared.report.id); assert.equal(url.searchParams.get('kind'), 'weekly'); assert.equal(url.searchParams.has('token'), false); shared.package = archive({ 'manifest.json': JSON.stringify({ mode: 'synthetic-ui-acceptance', report_id: shared.report.id, project_id: a.id, revision: 1, real_business_proof: false, sources: shared.sources }), 'sources.json': JSON.stringify(shared.sources), 'evidence/synthetic.png': png }); await route.fulfill({ contentType: 'application/zip', body: shared.package }); return true }
    return false
  }
}
async function choose(s, label, name) { await s.page.getByRole('combobox', { name: label, exact: false }).click(); await s.page.getByRole('option', { name, exact: true }).click() }
const taskUrl = date => `/project-control/ledger?${new URLSearchParams({ view: 'tasks', project_id: a.id, as_of: date, fact_cutoff: date === '2026-10-01' ? cutoff : laterCutoff, focus_task_id: taskId, work_task_id: taskId })}`
async function diary(shared, s, date, quantity) {
  await s.page.goto(`${base}/daily-logs/new?${new URLSearchParams({ date, project_id: a.id, workpoint_id: 'risk-wp', work_task_id: taskId })}`); await s.page.getByRole('button', { name: '创建并填写', exact: true }).click(); await s.page.waitForURL(url => url.pathname.startsWith('/daily-logs/synthetic-mainline-log-'))
  const id = new URL(s.page.url()).pathname.split('/').at(-1); await s.page.getByRole('spinbutton', { name: '完成工程量', exact: true }).fill(String(quantity)); await s.page.getByRole('combobox', { name: '工程量单位', exact: true }).fill('m³'); await s.page.getByLabel('完成情况', { exact: true }).fill(`人工确认合成完成${quantity}m³，须由另一人审批`); await s.page.getByRole('spinbutton', { name: '现场人数', exact: true }).fill('2'); await s.page.getByRole('spinbutton', { name: '机械台数', exact: true }).fill('1')
  await s.page.getByRole('button', { name: '从影像库选', exact: true }).click(); const picker = s.page.getByRole('dialog', { name: /从影像库选择/ })
  await picker.getByText('本施工分项', { exact: true }).click(); await s.page.getByRole('option', { name: '未指定分项', exact: true }).click()
  await picker.getByRole('button', { name: `选择影像 ${date === '2026-10-01' ? '合成引用原件.png' : '合成实施原件.png'}`, exact: true }).click()
  await picker.getByRole('button', { name: '绑定 1 张', exact: true }).click(); await picker.waitFor({ state: 'hidden' }); await s.page.getByRole('button', { name: '提交复核', exact: true }).click(); await s.page.getByText(/已提交复核，等待有权限的人员独立核对/).waitFor(); assert.equal(shared.logs.find(log => log.id === id).status, 'pending_review'); assert.equal(shared.entries.some(entry => entry.source_log_id === id), false); return id
}
async function approve(shared, s, id) {
  await s.page.goto(`${base}/review?focus=${id}`); await s.page.getByTestId(`review-queue-item-${id}`).waitFor(); await s.page.getByText(/人工确认合成完成/).first().waitFor(); await s.page.getByRole('button', { name: /批准/ }).last().click(); await s.page.getByText('日报已批准', { exact: true }).waitFor(); assert.equal(shared.logs.find(log => log.id === id).status, 'submitted'); assert.equal(shared.entries.filter(entry => entry.source_log_id === id).length, 1)
}
async function decide(shared, s, mobile) {
  await s.page.goto(base + taskUrl('2026-10-01'))
  await s.page.getByRole('dialog', { name: '施工任务核对', exact: true }).getByRole('button', { name: '核对计划', exact: true }).click()
  await s.page.getByText('桩基未完成，优先核对节点交接', { exact: true }).waitFor()
  await s.page.getByRole('button', { name: '开始比较', exact: true }).click(); await choose(s, '关联施工任务', '施工-1 · 合成施工任务1 · m³')
  for (const [name, rate] of [['当前组织', '10'], ['资源增配', '20']]) {
    await s.page.getByRole('tab', { name, exact: true }).click()
    await s.page.getByLabel('有效生产率（m³/作业日）', { exact: true }).fill(rate)
    await s.page.getByLabel('准备/调配作业日', { exact: true }).fill('1')
    await s.page.getByLabel('生产率、准备时间与资源可用性的依据', { exact: true }).fill('合成人工依据：只核对软件计算，不证明实际生产率')
  }
  await s.page.getByLabel('可用作业日', { exact: true }).fill('4')
  const selected = mobile ? s.page.getByTestId('measure-result-1') : s.page.getByRole('table', { name: '处置方案比较结果', exact: true }).getByRole('row').filter({ hasText: '资源增配' })
  await selected.getByRole('button', { name: '采用为处置草案', exact: true }).click()
  await choose(s, '决定责任人', '合成节点责任人')
  for (const [label, value] of Object.entries({ '责任单位': '合成责任单位', '选择理由': '同任务批准净量65，剩余35；费用依据尚缺', '实施后复查目标': '由另一人核对后续批准量、影像及未知费用' })) await s.page.getByLabel(label, { exact: true }).fill(value)
  await s.page.getByRole('button', { name: '确认保存决定', exact: true }).click()
  await s.page.getByRole('button', { name: '资源增配 · 2026-10-01 · 办理中', exact: true }).click()
  await s.page.getByTestId('measure-decision-detail').getByRole('button', { name: '查看责任办理', exact: true }).click()
  const issue = s.page.getByTestId('issue-closure-dialog'); await issue.getByRole('button', { name: '派发整改', exact: true }).click(); await issue.getByText('已派发', { exact: true }).first().waitFor()
  assert.equal(shared.decisions[0].comparison_snapshot.input.remainingQuantity, '35'); assert.equal(shared.decisions[0].context_snapshot.risk.actual.net_quantity, 65)
  shared.issueReturn = new URL(s.page.url()).pathname + new URL(s.page.url()).search
}
async function issuePage(s, shared) { await s.page.goto(base + shared.issueReturn); const dialog = s.page.getByTestId('issue-closure-dialog'); await dialog.getByText('合成施工任务1：资源增配', { exact: true }).waitFor(); return dialog }
async function selectIn(s, dialog, label) { await dialog.getByRole('combobox', { name: label, exact: false }).click(); await s.page.getByRole('option', { name: '合成实施原件.png', exact: true }).click() }
async function implementAndReview(shared, field, reviewer) {
  let dialog = await issuePage(field, shared); await dialog.getByRole('button', { name: '开始整改', exact: true }).click(); await dialog.getByText('整改中', { exact: true }).first().waitFor()
  const logId = await diary(shared, field, '2026-10-02', 35); await approve(shared, reviewer, logId)
  dialog = await issuePage(field, shared); await dialog.getByLabel('整改说明', { exact: true }).fill('合成后续日报由另一人批准；实际费用和改善原因待核'); await selectIn(field, dialog, '整改影像'); await dialog.getByRole('button', { name: '提交整改证据', exact: true }).click(); await dialog.getByText('责任人和本轮提交人不得复查、销项或退回自己的处置。', { exact: true }).waitFor()
  dialog = await issuePage(reviewer, shared)
  for (const [label, value] of Object.entries({ '复查结论': '区间批准量35m³，费用与因果改善未知', '复查观察开始': '2026-10-02', '复查观察结束': '2026-10-03', '复查已知事实截至（UTC）': laterCutoff, '实际生产作业日': '2', '实际准备作业日': '1', '实际岗位与资源': '合成责任人记录，独立复查', '作业日与费用测量依据': '合成观察输入；费用没有原始依据，保留未知' })) await dialog.getByLabel(label, { exact: true }).fill(value)
  await selectIn(reviewer, dialog, '复查影像'); await dialog.getByRole('button', { name: '复查并销项', exact: true }).click()
  const frozen = dialog.getByTestId('measure-decision-review'); await frozen.waitFor(); assert.match(await frozen.innerText(), /35 m³/); assert.match(await frozen.innerText(), /350 USD/); assert.match(await frozen.innerText(), /费用 未取得/)
  assert.equal(shared.decisions[0].issue.status, 'closed'); assert.equal(shared.decisions[0].reviews[0].assessment, 'insufficient_evidence'); assert.equal(shared.decisions[0].reviews[0].snapshot.comparison.cost_delta, null)
  assert.equal(net(shared), 100); assert.equal(shared.decisions[0].context_snapshot.risk.actual.net_quantity, 65); assert.equal(shared.decisions[0].comparison_snapshot.input.remainingQuantity, '35')
  return logId
}
async function reportAndReturn(shared, manager, reader, logId) {
  await manager.page.goto(base + taskUrl('2026-10-03'))
  const task = manager.page.getByRole('dialog', { name: '施工任务核对', exact: true }); await task.getByText(new RegExp(`账本 ${entryId(logId)}`)).waitFor()
  await task.getByRole('button', { name: '核对周期报告', exact: true }).click()
  const origin = new URL(manager.page.url()).searchParams.get('from'); assert.ok(origin?.includes(taskId))
  await manager.page.getByRole('button', { name: '生成本期草稿', exact: true }).click()
  const progress = manager.page.getByRole('textbox', { name: '进展摘要', exact: true }); await progress.fill('人工核对合成批准量40m³，内部计价400USD；原历史60m³缺计价依据。销项不证明因果改善，批准不等于业主计量认证。')
  await manager.page.getByRole('button', { name: '提交', exact: true }).click(); await manager.page.getByText('已提交 · 只读', { exact: true }).waitFor(); assert.equal(await progress.getAttribute('readonly'), '')
  const frozenSources = structuredClone(shared.sources); assert.equal(shared.report.status, 'submitted'); assert.equal(frozenSources.filter(source => source.source_kind === 'daily_log').length, 2)
  const reportUrl = `/project-control/reports?${new URLSearchParams({ period: 'weekly', date: '2026-10-03', focus: shared.report.id, from: origin })}`
  await reader.page.goto(base + reportUrl); await reader.page.getByText('已提交 · 只读', { exact: true }).waitFor(); assert.equal(await reader.page.getByRole('textbox', { name: '进展摘要', exact: true }).getAttribute('readonly'), ''); assert.equal(await reader.page.getByRole('button', { name: '提交', exact: true }).count(), 0)
  const sources = async () => { await reader.page.getByRole('tab', { name: '来源与影像', exact: true }).click(); await reader.page.getByText('来源全部未变（可核验）', { exact: true }).waitFor() }
  await sources()
  const row = (kind, id) => reader.page.getByTestId(`report-source-${kind}-${id}`)
  await row('daily_log', logId).getByRole('button', { name: '打开日报', exact: true }).click(); await reader.page.getByTestId('evidence-source-version').waitFor(); assert.equal(new URL(reader.page.url()).searchParams.get('report_source_log_version'), String(shared.logs.find(log => log.id === logId).version))
  await reader.page.getByRole('button', { name: /返回来源工作区/ }).first().click(); await reader.page.waitForURL(url => url.pathname === '/project-control/reports'); assert.equal(new URL(reader.page.url()).searchParams.get('focus'), shared.report.id); assert.equal(new URL(reader.page.url()).searchParams.get('from'), origin)
  await sources(); await row('actual_entry', entryId(logId)).getByRole('button', { name: '打开实绩来源日报', exact: true }).click(); await reader.page.getByText(/正在回查发布账本的来源日报/).waitFor(); assert.equal(new URL(reader.page.url()).searchParams.get('source_revision'), '1'); assert.equal(new URL(reader.page.url()).searchParams.get('source_entry_id'), entryId(logId))
  await reader.page.getByRole('button', { name: /返回来源工作区/ }).first().click(); await reader.page.waitForURL(url => url.pathname === '/project-control/reports'); await sources()
  const [download] = await Promise.all([reader.page.waitForEvent('download'), reader.page.getByRole('button', { name: '下载完整证据包（含 manifest）', exact: true }).first().click()]); const packagePath = resolve(output, `synthetic-package-${reader.page.viewportSize().width}.zip`); await download.saveAs(packagePath); assert.equal(await download.failure(), null); assert.deepEqual(await readFile(packagePath), shared.package, 'Browser must deliver the selected synthetic archive bytes')
  assert.ok(shared.package?.length); assert.deepEqual(shared.sources, frozenSources); assert.equal(reader.state.writes.length, 0, 'Read-only role must never write'); await reader.page.screenshot({ path: resolve(output, `submitted-report-${reader.page.viewportSize().width}.png`), animations: 'disabled' })
  await manager.page.goto(base + reportUrl); await manager.page.getByRole('button', { name: /返回来源工作区/ }).first().click(); await manager.page.waitForURL(url => url.pathname === '/project-control/ledger'); await manager.page.getByRole('dialog', { name: '施工任务核对', exact: true }).getByText(new RegExp(`账本 ${entryId(logId)}`)).waitFor(); const query = new URL(manager.page.url()).searchParams; assert.equal(query.get('focus_task_id'), taskId); assert.equal(query.get('fact_cutoff'), laterCutoff); assert.equal(query.get('as_of'), '2026-10-03')
}
async function run(mobile) {
  const shared = sharedState(), sessions = [], name = `P09-product-mainline-${mobile ? 390 : 1440}`; let error
  const open = async (role, actorId) => { const s = await session({ role, actorId, mobile, singleTaskChoice: true, savedDecisions: shared.decisions, api: receiver(shared) }); sessions.push(s); return s }
  try {
    const field = await open('technician', ownerId), logId = await diary(shared, field, '2026-10-01', 5)
    const independent = await open('manager', reviewerId); await approve(shared, independent, logId)
    await independent.page.goto(base + taskUrl('2026-10-01')); const source = independent.page.getByRole('dialog', { name: '施工任务核对', exact: true }); await source.getByText(new RegExp(`账本 ${entryId(logId)}`)).waitFor(); assert.match(await source.innerText(), /5/); assert.equal(net(shared, '2026-10-01'), 65)
    const manager = await open('manager', 'risk-manager-a'); await decide(shared, manager, mobile); const followupLog = await implementAndReview(shared, field, independent); const reader = await open('documenter', 'synthetic-document-reader'); await reportAndReturn(shared, manager, reader, followupLog)
    for (const s of sessions) { assert.deepEqual(s.state.unexpected, [], 'Every API explicitly mocked'); assert.deepEqual(s.state.errors, [], 'browser errors'); assert.deepEqual(s.state.external, [], 'external traffic') }
  } catch (e) { error = e }
  const s = sessions.at(-1); if (s) { await s.page.screenshot({ path: resolve(output, name + (error ? '-failed' : '') + '.png'), animations: 'disabled' }).catch(() => {}); if (error) for (let index = 0; index < sessions.length; index++) await writeFile(resolve(output, `${name}-failed-${index}.txt`), await sessions[index].page.locator('body').innerText()) }
  results.push({ name, passed: !error, error: error?.stack, proven_scope: 'manual diaries / images / submit / independent approve / published sources / task / P6 decision / owner implementation / independent review / submitted report / frozen source return / package download; synthetic UI behavior only', shared, sessions: sessions.map(s => ({ reads: s.state.reads.map(({ path, query, method, pid }) => ({ path, query, method, pid })), writes: s.state.writes, unexpected: s.state.unexpected, errors: s.state.errors, external: s.state.external })) }); console.log(`${error ? 'FAIL' : 'PASS'} ${name}${error ? ': ' + error.message : ''}`)
  for (const s of sessions) await s.context.close()
}
try { for (const mobile of [false, true]) { if (process.env.MAINLINE_UI_CASE && !String(mobile ? 390 : 1440).includes(process.env.MAINLINE_UI_CASE)) continue; await run(mobile) } }
finally { await browser.close(); await writeFile(resolve(output, 'results.json'), JSON.stringify({ mode: 'actual App; all APIs synthetic; no DB/model calls', results }, null, 2)); console.log(JSON.stringify({ output, passed: results.filter(result => result.passed).length, total: results.length })) }
if (results.some(result => !result.passed)) process.exitCode = 1
