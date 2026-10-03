/** M08: real React/Chromium, synthetic API only; never load env files. */
import assert from 'node:assert/strict'
import { createServer } from 'vite'
import react from '@vitejs/plugin-react'
import { chromium } from 'playwright'
import { createServer as createNetServer } from 'node:net'
import { mkdir, writeFile } from 'node:fs/promises'
import path from 'node:path'

const reserve = createNetServer()
await new Promise(resolve => reserve.listen(0, '127.0.0.1', resolve))
const port = reserve.address().port
await new Promise(resolve => reserve.close(resolve))
const server = await createServer({ root: process.cwd(), configFile: false, envFile: false, plugins: [react()], define: { 'import.meta.env.VITE_API_BASE_URL': JSON.stringify('/api/v1') }, server: { host: '127.0.0.1', port, strictPort: true, open: false }, logLevel: 'error' })
await server.listen()
const base = `http://127.0.0.1:${port}`, origin = new URL(base).origin
const browser = await chromium.launch()
const ids = { a: 'a1000000-0000-4000-8000-000000000001', b: 'b1000000-0000-4000-8000-000000000001', manager: 'c1000000-0000-4000-8000-000000000001', technician: 'c1000000-0000-4000-8000-000000000002', reviewer: 'c1000000-0000-4000-8000-000000000003', wp: 'd1000000-0000-4000-8000-000000000001', issue: 'e1000000-0000-4000-8000-000000000001', warning: 'f1000000-0000-4000-8000-000000000001', discovery: 'd2000000-0000-4000-8000-000000000001', rectification: 'd2000000-0000-4000-8000-000000000002', review: 'd2000000-0000-4000-8000-000000000003' }
const projects = [{ id: ids.a, name: '闭环隔离项目 A', code: 'SYN-A', is_active: true }, { id: ids.b, name: '闭环隔离项目 B', code: 'SYN-B', is_active: true }]
const userFor = (role = 'manager', reviewer = false) => ({ id: reviewer ? ids.reviewer : ids.manager, username: reviewer ? 'synthetic-reviewer' : `synthetic-${role}`, full_name: reviewer ? '独立复查人' : '合成办理人', role, project_id: ids.a, project_ids: [ids.a, ids.b] })
const issueFor = (over = {}) => ({ id: ids.issue, project_id: ids.a, workpoint_id: ids.wp, daily_log_id: null, title: '合成现场问题', category: '质量', responsibility: '合成班组', deadline: '2026-10-09', status: 'open', risk_level: 'medium', control_measures: '合成整改要求', overdue: false, owner_id: ids.technician, work_task_id: null, version: 7, round: 2, review_submitted_by: null, review_submitted_at: null, reviewed_by: null, reviewed_at: null, rectification_note: null, review_note: null, discovery_image_id: ids.discovery, rectification_image_id: null, review_image_id: null, created_by: ids.manager, created_at: '2026-10-01T10:00:00Z', updated_at: '2026-10-01T10:00:00Z', resolved_at: null, linked_warning_ids: [], ...over })
const resolvedIssue = () => issueFor({ status: 'resolved', review_submitted_by: ids.technician, review_submitted_at: '2026-10-01T10:00:00Z', rectification_image_id: ids.rectification, rectification_note: '本轮整改完成' })
const warningFor = (over = {}) => ({ id: ids.warning, project_id: ids.a, rule_code: 'PLAN_LAG', rule_version: '1.0', rule_params: {}, plan_version: 'f2000000-0000-4000-8000-000000000001', as_of: '2026-10-01', fact_cutoff: '2026-10-01T23:59:59', subject_type: 'p6_task', subject_id: 'f3000000-0000-4000-8000-000000000001', subject_label: '合成计划作业', severity: 'warning', title: '合成计划预警', detail: '合成证据充分的计划偏差', evidence_refs: { p6_task_id: 'f3000000-0000-4000-8000-000000000001', import_id: 'f2000000-0000-4000-8000-000000000001', workpoint_id: ids.wp }, evidence_sufficient: true, evidence_label: '证据充分', owner_id: ids.technician, owner_name: '合成责任人', due_date: '2026-10-09T23:59:59', linked_issue_id: null, status: 'open', round: 2, version: 5, created_at: '2026-10-01T10:00:00Z', events: [], ...over })
const imageFor = (id, filename) => ({ id, project_id: ids.a, workpoint_id: ids.wp, original_filename: filename, capture_time: '2026-10-01T10:00:00Z', recognition_status: 'pending', uploaded_by: ids.manager })
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=', 'base64')
const results = [], artifactRoot = path.resolve('output/playwright', `mainline-closure-${new Date().toISOString().replace(/[:.]/g, '-')}`)
await mkdir(artifactRoot, { recursive: true })
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r }); return { promise, resolve } }
const decisionId = '71000000-0000-4000-8000-000000000001', workTaskId = '72000000-0000-4000-8000-000000000001'
function decisionFor(issue) {
  const measures = [{ id: '0', name: '原组织', productivity: '10', preparationShifts: '1', mobilizationCost: null, incrementalCostPerShift: null, basis: '合成原生产率待核' }, { id: '1', name: '原资源增配', productivity: '20', preparationShifts: '1', mobilizationCost: '100', incrementalCostPerShift: '10', basis: '合成班组明确承诺' }]
  return { id: decisionId, project_id: ids.a, work_task_id: workTaskId, workpoint_id: ids.wp, import_id: '73000000-0000-4000-8000-000000000001', p6_task_id: '74000000-0000-4000-8000-000000000001', issue_id: ids.issue, as_of: '2026-10-01', fact_cutoff: '2026-10-01T23:59:59', context_sha256: 'b'.repeat(64), context_snapshot: { task_options: [{ id: workTaskId, name: '合成独立施工任务', unit: 'm³', source_kind: 'synthetic', metric_code: 'quantity', remaining_quantity: '40' }], risk: { evidence_refs: { entry_ids: ['synthetic-approved-before'], mapping_ids: ['synthetic-confirmed-mapping'] } } }, comparison_snapshot: { version: 'measure_comparison_v1', input: { remainingQuantity: '40', unit: 'm³', currency: 'NGN', availableShifts: '5', measures }, quantity_basis: 'frozen_task', quantity_note: null, results: [{ option_id: '0', name: '原组织', production_shifts: 4, total_shifts: 5, window_gap: 0, incremental_cost: null, currency: 'NGN', errors: [], gaps: ['原费用未知'] }, { option_id: '1', name: '原资源增配', production_shifts: 2, total_shifts: 3, window_gap: 0, incremental_cost: '120', currency: 'NGN', errors: [], gaps: [] }] }, selected_option_id: '1', selection_reason: '原固定窗口内优先落实资源', review_goal: '独立核对区间批准量及岗位资源费用', created_at: '2026-10-01T23:59:59', created_by: ids.manager, request_id: '75000000-0000-4000-8000-000000000001', quantity_basis: 'frozen_task', quantity_note: null, issue, reviews: [] }
}

async function session(options = {}) {
  const user = userFor(options.role, options.reviewer)
  const context = await browser.newContext({ serviceWorkers: 'block', viewport: { width: options.mobile ? 390 : 1440, height: options.mobile ? 844 : 1050 }, timezoneId: 'Africa/Lagos' })
  await context.addInitScript(({ user, origin, projectId }) => {
    if (location.origin !== origin || localStorage.getItem('syntheticClosureInitialized')) return
    localStorage.setItem('syntheticClosureInitialized', '1'); localStorage.setItem('token', 'synthetic-closure-initial'); localStorage.setItem('user', JSON.stringify(user)); localStorage.setItem('currentProjectId', projectId)
  }, { user, origin, projectId: ids.a })
  const state = { user, issue: options.issue === null ? null : structuredClone(options.issue || issueFor()), warning: structuredClone(options.warning || warningFor()), history: [], writes: [], reads: [], external: [], errors: [], unknown: [], associationUnavailable: options.associationUnavailable || null, associationMissingData: !!options.associationMissingData, fail: [...(options.fail || [])], images: [imageFor(ids.discovery, '发现.png'), imageFor(ids.rectification, '整改.png'), imageFor(ids.review, '复查.png')], messages: {}, gates: options.gates || {} }
  if (options.decision && state.issue) state.issue.work_task_id = workTaskId
  state.decision = options.decision ? decisionFor(state.issue) : null
  const messageFor = (pid, actor) => ({ id: `synthetic-message-${pid === ids.a ? 'a' : 'b'}-${actor}`, project_id: pid, warning_id: null, payload: { issue_id: ids.issue, title: `${pid === ids.a ? '项目 A' : '项目 B'} · ${actor === ids.reviewer ? '新账号' : '本人'}通知`, round: 2, version: 7, reason: '合成站内通知' }, delivered_at: '2026-10-01T10:00:00Z', read_at: null, created_at: '2026-10-01T10:00:00Z' })
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), method = req.method(), p = url.pathname.replace(/^\/api\/v1/, '')
    if (url.origin !== origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    const pid = url.searchParams.get('project_id') || ids.a, actor = req.headers().authorization === 'Bearer synthetic-closure-reviewer' ? ids.reviewer : user.id
    const json = data => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'synthetic acceptance', data }) })
    const error = (code, message) => route.fulfill({ status: code, contentType: 'application/json', body: JSON.stringify({ code, message }) })
    const body = req.postData() && !req.headers()['content-type']?.includes('multipart') ? req.postDataJSON() : null
    if (method === 'GET') state.reads.push({ path: p, pid, actor })
    else state.writes.push({ path: p, method, payload: body, actor, pid, multipart: req.headers()['content-type']?.includes('multipart') ? req.postData() : undefined })
    if (p === `/measure-decisions/by-issue/${ids.issue}` && method === 'GET' && state.associationUnavailable) return error(state.associationUnavailable, `合成 ${state.associationUnavailable} 拒绝`)
    if (p === `/measure-decisions/by-issue/${ids.issue}` && method === 'GET' && state.associationMissingData) return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'synthetic missing data' }) })
    const fail = state.fail.findIndex(item => item.path === p && (!item.method || item.method === method))
    if (fail >= 0) { const item = state.fail.splice(fail, 1)[0]; if (item.version && state.issue) state.issue.version = item.version; return error(item.code, `合成 ${item.code} 拒绝`) }
    if (state.gates[p] && (!state.gates[p].used || p === `/measure-decisions/by-issue/${ids.issue}`)) { const gate = state.gates[p]; gate.used = true; await gate.promise }
    if (p === '/projects') return json(projects)
    if (p === '/workpoints' || p === '/workpoints/tree') return json([{ id: ids.wp, project_id: pid, name: '合成施工分项', code: 'SYN-WP', parent_id: null, node_type: 'subdivision', children: [] }])
    if (p === '/issues/owners') return json([{ id: ids.technician, name: '合成责任人', role: 'technician' }, { id: ids.manager, name: '合成办理人', role: 'manager' }, { id: ids.reviewer, name: '独立复查人', role: 'manager' }])
    if (p === '/issues/stats') { const i = state.issue; return json({ open: +(i?.status === 'open'), dispatched: +(i?.status === 'dispatched'), rectifying: +(i?.status === 'rectifying'), resolved: +(i?.status === 'resolved'), closed: +(i?.status === 'closed'), voided: +(i?.status === 'voided'), active: i && !['closed', 'voided'].includes(i.status) ? 1 : 0, total: i ? 1 : 0, overdue: 0 }) }
    if (p === '/issues/my-todo') return json({ scope: 'review', scope_note: '合成待办', total: state.issue ? 1 : 0, items: state.issue ? [{ id: state.issue.id }] : [] })
    if (p === '/issues/collect-from-logs') return json({ collected: 1 })
    if (p === '/issues' && method === 'GET') return json(pid === ids.a && state.issue ? [state.issue] : [])
    if (p === '/issues' && method === 'POST') { state.issue = issueFor({ ...body, version: 1, round: 1 }); return json(state.issue) }
    if (p === `/issues/${ids.issue}/history`) return json(state.history)
    if (p === `/measure-decisions/by-issue/${ids.issue}` && method === 'GET') return json(state.decision ? { ...state.decision, issue: state.issue } : null)
    if (p === `/measure-decisions/${decisionId}/reviews` && method === 'POST') {
      assert.ok(state.decision, 'Only a declared synthetic linked decision may be reviewed')
      assert.equal(body.expected_context_sha256, state.decision.context_sha256); assert.equal(body.expected_issue_version, state.issue.version); assert.equal(body.expected_issue_round, state.issue.round)
      assert.ok(['approve_review', 'return_review'].includes(body.action)); assert.equal(body.assessment, 'insufficient_evidence')
      assert.ok(/^[0-9a-f-]{36}$/.test(body.request_id)); assert.equal('computed' in body, false); assert.equal('comparison' in body, false)
      assert.ok(body.start_date > state.decision.as_of && body.end_date >= body.start_date)
      const ledger = { actuals: [{ net_quantity: '10', unit: 'm³', metric_code: 'quantity', source_kind: 'synthetic', entry_count: 1 }, { net_quantity: '2', unit: 'm²', metric_code: 'area', source_kind: 'demo', entry_count: 1 }], amounts: [{ amount: '20', currency: 'NGN', source_kind: 'synthetic' }, { amount: '5', currency: 'CNY', source_kind: 'demo' }], entries_without_price: 1, approved_logs_without_ledger: [], entry_ids: ['synthetic-observed-approved'], limits: ['合成区间，非实际试点'] }
      const review = { id: `synthetic-review-${state.decision.reviews.length + 1}`, decision_id: decisionId, project_id: ids.a, issue_id: ids.issue, issue_version: state.issue.version, issue_round: state.issue.round, action: body.action, assessment: body.assessment, note: body.note, review_image_id: body.review_image_id, created_by: actor, created_at: '2026-10-03T12:00:00', snapshot: { version: 'measure_review_v1', observation: { start_date: body.start_date, end_date: body.end_date, fact_cutoff: body.fact_cutoff, ledger }, reported: { production_shifts: body.production_shifts, preparation_shifts: body.preparation_shifts, cost_amount: body.cost_amount, cost_scope: body.cost_scope, currency: body.currency, resource_note: body.resource_note, measurement_basis: body.measurement_basis, authority: 'operator_reported' }, comparison: { comparable: false, quantity_matches: false, production_shifts_delta: null, total_shifts_delta: null, cost_delta: null, gaps: ['观察量和原假设量、单位或来源不可比'], notice: '差额仅为原假设与岗位观察之差；不证明因果收益，销项不等于改善证明' } } }
      state.decision.reviews.push(review); Object.assign(state.issue, { status: body.action === 'approve_review' ? 'closed' : 'rectifying', version: state.issue.version + 1, reviewed_by: actor, review_note: body.note, review_image_id: body.review_image_id })
      if (body.action === 'return_review') { state.issue.round++; state.issue.review_submitted_by = null }
      return json({ ...state.decision, issue: state.issue })
    }
    if (p === `/issues/${ids.issue}` && method === 'GET') return state.issue ? json(state.issue) : error(404, '合成问题不存在')
    if (p === `/issues/${ids.issue}` && method === 'DELETE') { state.issue = null; return json(null) }
    if (p === `/issues/${ids.issue}` && method === 'PATCH') { assert.equal(body.expected_version, state.issue.version); const { expected_version, reason, ...fields } = body; Object.assign(state.issue, fields, { version: expected_version + 1 }); return json(state.issue) }
    if (p === `/issues/${ids.issue}/transition`) {
      const i = state.issue; assert.equal(body.expected_version, i.version)
      const action = body.action, before = { ...i }, targets = { dispatch: 'dispatched', start: 'rectifying', submit_review: 'resolved', close: 'closed', return_review: 'rectifying', reopen: 'rectifying', void: 'voided' }
      Object.assign(i, { status: targets[action], version: i.version + 1 })
      if (action === 'dispatch') Object.assign(i, { owner_id: body.owner_id, responsibility: body.responsibility, deadline: body.deadline })
      if (action === 'submit_review') Object.assign(i, { discovery_image_id: body.discovery_image_id, rectification_note: body.rectification_note, rectification_image_id: body.rectification_image_id, review_submitted_by: actor, review_submitted_at: '2026-10-01T12:00:00Z' })
      if (action === 'close') Object.assign(i, { review_note: body.review_note, review_image_id: body.review_image_id, reviewed_by: actor, reviewed_at: '2026-10-01T12:00:00Z' })
      if (['return_review', 'reopen'].includes(action)) Object.assign(i, { round: i.round + 1, rectification_note: null, rectification_image_id: null, review_note: null, review_image_id: null, review_submitted_by: null, review_submitted_at: null })
      state.history.push({ id: `synthetic-history-${state.history.length}`, action: action === 'return_review' ? 'return' : action, audit_action: `status:${before.status}->${i.status}`, actor_id: actor, created_at: '2026-10-01T12:00:00Z', detail: { round: i.round, version: i.version, actor_name: '合成实际办理人', reason: body.reason || body.review_note || body.rectification_note, before, after: { ...i } }, legacy: false }); return json(i)
    }
    if (p === '/images' && method === 'GET') { const items = state.images.filter(image => image.project_id === pid); return json({ items, total: items.length, page: 1, page_size: 100 }) }
    if (p === '/images/upload') { const i = imageFor('d2000000-0000-4000-8000-000000000009', '刚上传证据.png'); state.images.push(i); return json([i]) }
    if (p === '/warnings/outbox/pending') return json({ items: [], pending: 0 })
    if (p === '/warnings' && method === 'GET') { const w = state.warning; return json({ items: pid === ids.a ? [w] : [], total: pid === ids.a ? 1 : 0, page: 1, page_size: 20, counts: { open: +(w.status === 'open'), acknowledged: +(w.status === 'acknowledged'), in_progress: +(w.status === 'in_progress'), pending_review: +(w.status === 'pending_review'), closed: +(w.status === 'closed'), dismissed: +(w.status === 'dismissed'), evidence_insufficient_open: 0 } }) }
    if (p === '/warnings/scan') return json({ created: 0, updated: 0, warning_ids: [ids.warning], notes: [] })
    if (p === `/warnings/${ids.warning}` && method === 'GET') return json({ ...state.warning, linked_issue: state.warning.linked_issue_id ? state.issue : null })
    if (p === `/warnings/${ids.warning}/transition`) {
      const w = state.warning; assert.equal(body.expected_version, w.version)
      const action = body.action, targets = { acknowledge: 'acknowledged', start: 'in_progress', submit_review: 'pending_review', close: 'closed', return_review: 'in_progress', reopen: 'in_progress', dismiss: 'dismissed' }, before = w.status
      w.status = targets[action]; w.version += 1; if (['return_review', 'reopen'].includes(action)) w.round += 1
      if (body.owner_id) { w.owner_id = body.owner_id; w.owner_name = '合成责任人' }
      w.events.push({ round: w.round, action, actor_id: actor, actor_name: '合成办理人', note: body.note, from_status: before, to_status: w.status, created_at: '2026-10-01T12:00:00Z' }); return json({ id: w.id, status: w.status, round: w.round, version: w.version })
    }
    if (p === `/warnings/${ids.warning}/issue`) {
      assert.equal(body.expected_version, state.warning.version); if (body.create_issue) state.issue = issueFor({ ...body.create_issue, version: 1, round: 1 })
      assert.equal(body.issue_id || state.issue.id, state.issue.id); state.warning.linked_issue_id = state.issue.id; state.warning.version += 1; state.warning.status = 'acknowledged'; state.warning.handling_source = 'issue'; state.issue.linked_warning_ids = [state.warning.id]
      return json({ warning_id: state.warning.id, warning_version: state.warning.version, issue: state.issue, created: !!body.create_issue })
    }
    if (p === '/warnings/inbox/messages') { const k = `${pid}:${actor}`, message = state.messages[k] ||= messageFor(pid, actor); return json({ items: [message], total: 1, unread: message.read_at ? 0 : 1, page: 1, page_size: 20 }) }
    if (/^\/warnings\/inbox\/messages\/[^/]+\/read$/.test(p)) { const message = state.messages[`${pid}:${actor}`]; assert.equal(p, `/warnings/inbox/messages/${message.id}/read`); message.read_at ||= '2026-10-01T12:00:00Z'; return json(message) }
    if (p === '/auth/login') { state.user = userFor('manager', true); return json({ token: 'synthetic-closure-reviewer', access_token: 'synthetic-closure-reviewer', user: state.user }) }
    if (p === '/data-assets/overview') return json({ summary: {}, metrics: [], fields: [], records: [] })
    if (p === '/provenance/summary') return json({ daily_logs: {}, site_images: {}, real_totals: {}, total: {}, definitions: {}, caveats: [] })
    if (method === 'GET') { state.unknown.push(p); return route.abort() }
    return error(422, `Unmocked synthetic write: ${p}`)
  })
  const page = await context.newPage(); page.setDefaultTimeout(15000); page.setDefaultNavigationTimeout(45000); page.on('pageerror', e => state.errors.push(e.message))
  return { context, page, state }
}
async function choose(page, label, name) { await page.getByRole('combobox', { name: label, exact: false }).click(); await page.getByRole('option', { name, exact: true }).click() }
async function selectProject(page, name) { await page.getByRole('combobox').first().click(); await page.getByRole('option', { name, exact: true }).click() }
const dialog = page => page.getByTestId('issue-closure-dialog'), warningDialog = page => page.getByTestId('warning-closure-dialog')
async function issueReady(s) { await s.page.goto(`${base}/issues?issue_id=${ids.issue}`, { waitUntil: 'domcontentloaded' }); await dialog(s.page).getByText('第 2 轮 · 版本 7', { exact: true }).waitFor({ timeout: 45000 }) }
async function warningReady(s) { await s.page.goto(`${base}/project-control/warnings?warning_id=${ids.warning}`, { waitUntil: 'domcontentloaded' }); await warningDialog(s.page).getByText('第 2 轮 · 版本 5', { exact: true }).waitFor({ timeout: 45000 }) }
async function waitUntil(predicate) { const deadline = Date.now() + 15000; while (!predicate()) { if (Date.now() > deadline) throw new Error('Synthetic assertion timeout'); await new Promise(r => setTimeout(r, 30)) } }
async function run(name, fn) {
  if (process.env.MAINLINE_CLOSURE_CASE && !name.includes(process.env.MAINLINE_CLOSURE_CASE)) return
  const s = await session(fn.options || {})
  try { await fn(s); assert.deepEqual(s.state.external, []); assert.deepEqual(s.state.errors, []); assert.deepEqual(s.state.unknown, [], 'Every business request requires an explicit synthetic mock'); results.push({ name, status: 'passed', reads: s.state.reads.length, writes: s.state.writes.length }); console.log(`PASS ${name}`) }
  catch (e) { results.push({ name, status: 'failed', error: e.message }); await writeFile(path.join(artifactRoot, 'failure-dom.json'), JSON.stringify(await s.page.locator('[role="combobox"], [role="button"], label').evaluateAll(nodes => nodes.map(node => ({ tag: node.tagName, role: node.getAttribute('role'), aria: node.getAttribute('aria-label'), labelled: node.getAttribute('aria-labelledby'), text: node.textContent, id: node.id }))), null, 2)); await s.page.screenshot({ path: path.join(artifactRoot, 'failure.png'), fullPage: true, animations: 'disabled' }).catch(() => {}); throw e }
  finally { await s.context.close() }
}
const withOptions = (options, fn) => Object.assign(fn, { options })

try {
  await run('D04 association missing data in HTTP 200 stays unknown and read-only until an explicit retry', withOptions({ issue: resolvedIssue(), reviewer: true, associationMissingData: true }, async s => {
    await issueReady(s)
    await dialog(s.page).getByText('合成现场问题', { exact: true }).waitFor(); await dialog(s.page).getByText('逐轮处理记录', { exact: true }).waitFor()
    assert.equal(await dialog(s.page).getByRole('button', { name: '复查并销项', exact: true }).isDisabled(), true, 'Only explicit data:null may enable ordinary unlinked Issue actions')
    await dialog(s.page).getByText(/关联状态未知，所有办理暂不可用/).waitFor()
    assert.equal(s.state.writes.length, 0)
    s.state.associationMissingData = false
    await dialog(s.page).getByRole('button', { name: '刷新最新版本', exact: true }).click()
    await s.page.waitForFunction(() => !Array.from(document.querySelectorAll('button')).find(button => button.textContent === '复查并销项')?.disabled)
    assert.equal(await dialog(s.page).getByText(/关联状态未知/).count(), 0); assert.equal(s.state.writes.length, 0)
  }))
  for (const code of [503, 404]) await run(`D04 association ${code} preserves read-only base detail and retries explicitly`, withOptions({ issue: resolvedIssue(), reviewer: true, associationUnavailable: code }, async s => {
    await issueReady(s)
    await dialog(s.page).getByText('合成现场问题', { exact: true }).waitFor(); await dialog(s.page).getByText('逐轮处理记录', { exact: true }).waitFor()
    await dialog(s.page).getByText(/关联状态未知，所有办理暂不可用/).waitFor()
    assert.equal(await dialog(s.page).getByRole('button', { name: '复查并销项', exact: true }).isDisabled(), true)
    assert.equal(await dialog(s.page).getByRole('button', { name: '退回整改', exact: true }).isDisabled(), true)
    assert.equal(await dialog(s.page).getByRole('button', { name: '上传复查影像', exact: true }).isDisabled(), true)
    assert.equal(s.state.writes.length, 0)
    s.state.associationUnavailable = null
    await dialog(s.page).getByRole('button', { name: '刷新最新版本', exact: true }).click()
    await dialog(s.page).getByRole('button', { name: '复查并销项', exact: true }).waitFor()
    await s.page.waitForFunction(() => !Array.from(document.querySelectorAll('button')).find(button => button.textContent === '复查并销项')?.disabled)
    assert.equal(await dialog(s.page).getByText(/关联状态未知/).count(), 0); assert.equal(s.state.writes.length, 0)
  }))
  const associationGate = deferred()
  await run('D04 late association cannot restore old project detail or enable current actions', withOptions({ issue: resolvedIssue(), reviewer: true, decision: true, gates: { [`/measure-decisions/by-issue/${ids.issue}`]: associationGate } }, async s => {
    await issueReady(s); await waitUntil(() => associationGate.used)
    assert.equal(await dialog(s.page).getByRole('button', { name: '复查并销项', exact: true }).isDisabled(), true)
    await dialog(s.page).getByRole('button', { name: '返回清单', exact: true }).click()
    await selectProject(s.page, projects[1].name)
    associationGate.resolve()
    await s.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
    assert.equal(await s.page.getByTestId('measure-decision-detail').count(), 0)
    assert.equal(s.state.writes.length, 0)
  }))
  await run('D04 linked decision independently closes with interval facts, fractional days and unknown comparison', withOptions({ issue: resolvedIssue(), reviewer: true, decision: true, mobile: true, fail: [{ path: `/measure-decisions/${decisionId}/reviews`, code: 503 }] }, async s => {
    await issueReady(s); await dialog(s.page).getByText('原处置决定与实施复查', { exact: true }).waitFor()
    await dialog(s.page).getByRole('button', { name: '全部备选与原假设', exact: true }).click(); await dialog(s.page).getByRole('table', { name: '已保存的全部处置方案' }).getByText('120 NGN', { exact: true }).waitFor()
    await dialog(s.page).getByLabel('复查结论', { exact: true }).fill('观察区间依据不足，技术复查留痕不认定改善')
    await choose(s.page, '复查影像', '复查.png')
    await dialog(s.page).getByLabel('复查观察开始', { exact: true }).fill('2026-10-02'); await dialog(s.page).getByLabel('复查观察结束', { exact: true }).fill('2026-10-03')
    await dialog(s.page).getByLabel('复查已知事实截至（UTC）', { exact: true }).fill('2026-10-03T12:00:00Z')
    await dialog(s.page).getByLabel('实际生产作业日', { exact: true }).fill('0.5'); await dialog(s.page).getByLabel('实际准备作业日', { exact: true }).fill('0')
    await dialog(s.page).getByLabel('实际费用（范围待核）', { exact: true }).fill('0')
    await choose(s.page, '实际费用范围', '观察区间总费用'); assert.equal(await dialog(s.page).getByLabel('观察区间总费用', { exact: true }).inputValue(), '0')
    await choose(s.page, '实际费用范围', '同原方案范围的增量费用'); assert.equal(await dialog(s.page).getByLabel('同范围实际增量费用', { exact: true }).inputValue(), '0')
    await choose(s.page, '实际费用范围', '范围待核'); assert.equal(await dialog(s.page).getByLabel('实际费用（范围待核）', { exact: true }).inputValue(), '0')
    await dialog(s.page).getByLabel('实际费用币种', { exact: true }).fill('NGN')
    await dialog(s.page).getByLabel('实际岗位与资源', { exact: true }).fill('独立核对半班生产记录，未将资源增配换算为产能')
    await dialog(s.page).getByLabel('作业日与费用测量依据', { exact: true }).fill('合成独立岗位记录；明确半日、准备0和费用0的依据')
    await dialog(s.page).getByRole('button', { name: '复查并销项', exact: true }).click(); await dialog(s.page).getByText(/合成 503 拒绝.*输入已保留/).waitFor()
    assert.equal(await dialog(s.page).getByLabel('实际生产作业日', { exact: true }).inputValue(), '0.5')
    await dialog(s.page).getByRole('button', { name: '复查并销项', exact: true }).click(); await dialog(s.page).getByText('第 2 轮 · 版本 8', { exact: true }).waitFor()
    const calls = s.state.writes.filter(write => write.path === `/measure-decisions/${decisionId}/reviews`)
    assert.equal(calls.length, 2); assert.deepEqual(calls[0].payload, calls[1].payload); assert.equal(calls[1].payload.expected_issue_round, 2); assert.equal(calls[1].payload.production_shifts, '0.5'); assert.equal(calls[1].payload.cost_amount, '0'); assert.equal(calls[1].payload.cost_scope, 'unspecified')
    assert.equal(s.state.writes.some(write => write.path.endsWith('/transition')), false, 'Linked close must use the independent decision-review API')
    await dialog(s.page).getByText(/区间批准净量/).waitFor(); await dialog(s.page).getByText('10 m³ · 工程量 · 合成资料', { exact: true }).waitFor(); await dialog(s.page).getByText('2 m² · 面积 · 演示资料', { exact: true }).waitFor()
    await dialog(s.page).getByText(/账本已计价金额 20 NGN/).waitFor(); await dialog(s.page).getByText(/账本已计价金额 5 CNY/).waitFor()
    await dialog(s.page).getByText(/与原假设差额：生产 未取得/).waitFor(); await dialog(s.page).getByText(/销项不等于改善证明/).first().waitFor()
    await dialog(s.page).getByText('费用范围：范围待核；金额保留，费用差额未计算', { exact: true }).waitFor()
    const width = await s.page.evaluate(() => ({ client: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth, dialog: document.querySelector('[role="dialog"]')?.getBoundingClientRect().width })); assert.ok(width.scroll <= width.client + 1 && width.dialog <= width.client, JSON.stringify(width))
    await s.page.screenshot({ path: path.join(artifactRoot, 'measure-review-390.png'), fullPage: true, animations: 'disabled' })
  }))
  await run('D04 linked independent return requires the original version and preserves historical review', withOptions({ issue: resolvedIssue(), reviewer: true, decision: true }, async s => {
    await issueReady(s)
    await dialog(s.page).getByLabel('复查结论', { exact: true }).fill('资料不足，退回补齐观察区间依据')
    await dialog(s.page).getByLabel('退回、重开或作废原因', { exact: true }).fill('缺少同口径批准工程量')
    await dialog(s.page).getByLabel('复查观察开始', { exact: true }).fill('2026-10-02'); await dialog(s.page).getByLabel('复查观察结束', { exact: true }).fill('2026-10-03'); await dialog(s.page).getByLabel('复查已知事实截至（UTC）', { exact: true }).fill('2026-10-03T12:00:00Z')
    await dialog(s.page).getByRole('button', { name: '退回整改', exact: true }).click(); await dialog(s.page).getByText('第 3 轮 · 版本 8', { exact: true }).waitFor()
    assert.equal(s.state.writes.length, 1); assert.equal(s.state.writes[0].path, `/measure-decisions/${decisionId}/reviews`); assert.equal(s.state.writes[0].payload.action, 'return_review'); assert.equal(s.state.writes[0].payload.production_shifts, null)
    assert.equal(s.state.decision.reviews[0].issue_round, 2); await dialog(s.page).getByText('第 2 轮独立复查 · 证据不足 · 退回整改', { exact: true }).waitFor()
  }))
  await run('issue edit dispatch start upload submit and self-review guard', async s => {
    await issueReady(s)
    await dialog(s.page).getByLabel('整改要求', { exact: true }).fill('已核对整改要求')
    await dialog(s.page).getByRole('button', { name: '保存要求与责任', exact: true }).click(); await dialog(s.page).getByText('第 2 轮 · 版本 8', { exact: true }).waitFor()
    await choose(s.page, '整改责任人', '合成责任人'); await dialog(s.page).getByRole('button', { name: '派发整改', exact: true }).click()
    await dialog(s.page).getByText('第 2 轮 · 版本 9', { exact: true }).waitFor()
    await dialog(s.page).getByRole('button', { name: '开始整改', exact: true }).click(); await dialog(s.page).getByLabel('整改说明', { exact: true }).waitFor()
    await dialog(s.page).getByLabel('整改说明', { exact: true }).fill('实际填入合成整改说明')
    await dialog(s.page).getByLabel('上传整改影像', { exact: true }).setInputFiles({ name: 'synthetic.png', mimeType: 'image/png', buffer: png })
    await waitUntil(() => s.state.writes.some(w => w.path === '/images/upload'))
    await dialog(s.page).getByRole('button', { name: '提交整改证据', exact: true }).click(); await dialog(s.page).getByText('第 2 轮 · 版本 11', { exact: true }).waitFor()
    const submitted = s.state.writes.find(w => w.payload?.action === 'submit_review').payload
    assert.equal(submitted.discovery_image_id, ids.discovery); assert.equal(submitted.rectification_image_id, 'd2000000-0000-4000-8000-000000000009'); assert.equal(submitted.rectification_note, '实际填入合成整改说明')
    const upload = s.state.writes.find(w => w.path === '/images/upload'); assert.match(upload.multipart, new RegExp(ids.a)); assert.match(upload.multipart, new RegExp(ids.wp))
    assert.equal(await dialog(s.page).getByRole('button', { name: '复查并销项', exact: true }).isDisabled(), true)
    assert.equal(await dialog(s.page).getByRole('button', { name: '退回整改', exact: true }).isDisabled(), true)
  })
  await run('independent issue close and reopen preserve round audit', withOptions({ issue: resolvedIssue(), reviewer: true }, async s => {
    await issueReady(s); await dialog(s.page).getByLabel('复查结论', { exact: true }).fill('独立复查合格')
    await choose(s.page, '复查影像', '复查.png'); await dialog(s.page).getByRole('button', { name: '复查并销项', exact: true }).click()
    await dialog(s.page).getByText('第 2 轮 · 版本 8', { exact: true }).waitFor(); assert.equal(s.state.issue.reviewed_by, ids.reviewer)
    await dialog(s.page).getByLabel('退回、重开或作废原因', { exact: true }).fill('复查发现再次发生')
    await dialog(s.page).getByRole('button', { name: '重开整改', exact: true }).click(); await dialog(s.page).getByText('第 3 轮 · 版本 9', { exact: true }).waitFor()
    assert.equal(s.state.issue.review_submitted_by, null); assert.equal(s.state.issue.rectification_image_id, null); assert.equal(s.state.history[1].detail.before.review_note, '独立复查合格')
  }))
  await run('independent issue return retains previous evidence audit', withOptions({ issue: resolvedIssue(), reviewer: true }, async s => {
    await issueReady(s); await dialog(s.page).getByLabel('退回、重开或作废原因', { exact: true }).fill('整改影像不足以证明完成')
    await dialog(s.page).getByRole('button', { name: '退回整改', exact: true }).click(); await dialog(s.page).getByText('第 3 轮 · 版本 8', { exact: true }).waitFor()
    await dialog(s.page).getByRole('button', { name: '留存整改影像', exact: true }).waitFor()
    assert.equal(s.state.issue.review_submitted_by, null); assert.equal(s.state.history[0].detail.before.rectification_image_id, ids.rectification)
  }))
  await run('old resolved missing submitter blocks close permits independent return', withOptions({ issue: issueFor({ status: 'resolved', rectification_image_id: ids.rectification }), reviewer: true }, async s => {
    await issueReady(s); assert.equal(await dialog(s.page).getByRole('button', { name: '复查并销项', exact: true }).isDisabled(), true)
    await dialog(s.page).getByText(/本轮缺少真实提交人/).waitFor(); await dialog(s.page).getByLabel('退回、重开或作废原因', { exact: true }).fill('旧记录缺真实提交人')
    await dialog(s.page).getByRole('button', { name: '退回整改', exact: true }).click(); await waitUntil(() => s.state.issue.round === 3)
  }))
  await run('issue void requires reason and reopens next round', async s => {
    await issueReady(s); await dialog(s.page).getByRole('button', { name: '作废问题', exact: true }).click(); assert.equal(s.state.writes.length, 0)
    await dialog(s.page).getByLabel('退回、重开或作废原因', { exact: true }).fill('合成事项重复登记'); await dialog(s.page).getByRole('button', { name: '作废问题', exact: true }).click(); await dialog(s.page).getByText('第 2 轮 · 版本 8', { exact: true }).waitFor()
    await dialog(s.page).getByLabel('退回、重开或作废原因', { exact: true }).fill('新证据要求重开'); await dialog(s.page).getByRole('button', { name: '重开整改', exact: true }).click(); await waitUntil(() => s.state.issue.round === 3)
  })
  for (const code of [409, 403]) await run(`issue ${code} retains draft refreshes version without blind retry`, withOptions({ fail: [{ path: `/issues/${ids.issue}`, method: 'PATCH', code, version: 9 }] }, async s => {
    await issueReady(s); await dialog(s.page).getByLabel('整改要求', { exact: true }).fill(`保留的 ${code} 输入`); await dialog(s.page).getByRole('button', { name: '保存要求与责任', exact: true }).click()
    await dialog(s.page).getByText(/输入已保留/).waitFor(); assert.equal(await dialog(s.page).getByLabel('整改要求', { exact: true }).inputValue(), `保留的 ${code} 输入`); assert.equal(s.state.writes.length, 1)
    await dialog(s.page).getByRole('button', { name: '刷新最新版本', exact: true }).click(); await dialog(s.page).getByText('第 2 轮 · 版本 9', { exact: true }).waitFor()
    assert.equal(await dialog(s.page).getByLabel('整改要求', { exact: true }).inputValue(), `保留的 ${code} 输入`)
    await dialog(s.page).getByRole('button', { name: '保存要求与责任', exact: true }).click(); await waitUntil(() => s.state.writes.length === 2); assert.equal(s.state.writes[1].payload.expected_version, 9)
  }))
  await run('registration real image id deletion and collect preserve APIs', withOptions({ issue: null }, async s => {
    await s.page.goto(`${base}/issues`); await s.page.getByRole('button', { name: '登记问题', exact: true }).click(); const d = s.page.getByRole('dialog')
    await d.getByLabel('问题描述', { exact: false }).fill('新合成现场问题'); await choose(s.page, '整改责任人', '合成责任人'); await choose(s.page, '发现影像', '发现.png')
    await d.getByRole('button', { name: '登记', exact: true }).click(); await dialog(s.page).getByText('第 1 轮 · 版本 1', { exact: true }).waitFor()
    const created = s.state.writes.find(w => w.path === '/issues').payload; assert.equal(created.owner_id, ids.technician); assert.equal(created.discovery_image_id, ids.discovery)
    await dialog(s.page).getByRole('button', { name: '删除未进入流程的问题', exact: true }).click(); await s.page.getByRole('button', { name: '确认删除', exact: true }).click(); await waitUntil(() => s.state.issue === null)
    await s.page.getByRole('button', { name: '归集日报问题', exact: true }).click(); await waitUntil(() => s.state.writes.some(w => w.path === '/issues/collect-from-logs'))
  }))
  const warningActions = [['acknowledge', 'open', '确认知悉', 'acknowledged'], ['start', 'acknowledged', '开始处置', 'in_progress'], ['submit_review', 'in_progress', '提交复查', 'pending_review'], ['close', 'pending_review', '复查通过并关闭', 'closed'], ['return_review', 'pending_review', '退回处置', 'in_progress'], ['reopen', 'closed', '重开', 'in_progress'], ['dismiss', 'open', '判为误报', 'dismissed'], ['reopen', 'dismissed', '重开', 'in_progress']]
  for (const [action, status, label, target] of warningActions) await run(`warning ${status} ${action} uses current version and round`, withOptions({ warning: warningFor({ status, events: status === 'pending_review' ? [{ action: 'submit_review', actor_id: ids.technician, actor_name: '合成责任人', round: 2, note: '本轮处置完成' }] : [] }), reviewer: true }, async s => {
    await warningReady(s); const d = warningDialog(s.page)
    await d.getByLabel(status === 'pending_review' ? '复查结论或退回原因' : '处置说明', { exact: true }).fill('合成本次办理依据')
    await d.getByRole('button', { name: label, exact: true }).click(); await d.getByText(`第 ${['return_review', 'reopen'].includes(action) ? 3 : 2} 轮 · 版本 6`, { exact: true }).waitFor()
    const write = s.state.writes.find(w => w.payload?.action === action).payload; assert.equal(write.expected_version, 5); assert.equal(write.note, '合成本次办理依据'); assert.equal(s.state.warning.status, target)
  }))
  await run('warning current round and responsibility self review blocked', withOptions({ warning: warningFor({ status: 'pending_review', owner_id: ids.manager, events: [{ action: 'submit_review', actor_id: ids.reviewer, round: 1 }, { action: 'submit_review', actor_id: ids.manager, round: 2 }] }) }, async s => {
    await warningReady(s); assert.equal(await warningDialog(s.page).getByRole('button', { name: '复查通过并关闭', exact: true }).isDisabled(), true); assert.equal(await warningDialog(s.page).getByRole('button', { name: '退回处置', exact: true }).isDisabled(), true)
  }))
  await run('warning old round cannot sign current review', withOptions({ warning: warningFor({ status: 'pending_review', events: [{ action: 'submit_review', actor_id: ids.technician, round: 1 }] }), reviewer: true }, async s => {
    await warningReady(s); assert.equal(await warningDialog(s.page).getByRole('button', { name: '复查通过并关闭', exact: true }).isDisabled(), true); await warningDialog(s.page).getByText(/还没有提交复查记录/).waitFor()
  }))
  for (const code of [409, 403]) await run(`warning ${code} retains note and explicit refresh`, withOptions({ fail: [{ path: `/warnings/${ids.warning}/transition`, code }] }, async s => {
    await warningReady(s); await warningDialog(s.page).getByLabel('处置说明', { exact: true }).fill('失败仍保留说明'); await warningDialog(s.page).getByRole('button', { name: '确认知悉', exact: true }).click()
    await warningDialog(s.page).getByText(/输入已保留/).waitFor(); assert.equal(await warningDialog(s.page).getByLabel('处置说明', { exact: true }).inputValue(), '失败仍保留说明'); assert.equal(s.state.writes.length, 1)
    s.state.warning.version = 8; await warningDialog(s.page).getByRole('button', { name: '刷新最新版本', exact: true }).click(); await warningDialog(s.page).getByText('第 2 轮 · 版本 8', { exact: true }).waitFor()
    await warningDialog(s.page).getByRole('button', { name: '确认知悉', exact: true }).click(); await waitUntil(() => s.state.writes.length === 2); assert.equal(s.state.writes[1].payload.expected_version, 8)
  }))
  await run('project manager links existing issue linked warning only jumps', withOptions({ role: 'project_manager' }, async s => {
    await warningReady(s); assert.equal(await warningDialog(s.page).getByRole('button', { name: '确认知悉', exact: true }).count(), 0)
    await choose(s.page, '已有整改事项', '合成现场问题'); await warningDialog(s.page).getByRole('button', { name: '确认关联整改', exact: true }).click(); await warningDialog(s.page).getByRole('button', { name: '前往整改办理', exact: true }).waitFor()
    assert.equal(s.state.writes[0].payload.expected_version, 5); assert.equal(s.state.writes[0].payload.issue_id, ids.issue); assert.equal(await warningDialog(s.page).getByRole('button', { name: '判为误报', exact: true }).count(), 0)
    await warningDialog(s.page).getByRole('button', { name: '前往整改办理', exact: true }).click(); await s.page.waitForURL(`**/issues?issue_id=${ids.issue}`); await dialog(s.page).getByText('合成现场问题', { exact: true }).waitFor()
  }))
  await run('warning registers new issue with source discovery owner', async s => {
    await warningReady(s); await warningDialog(s.page).getByRole('tab', { name: '登记新整改', exact: true }).click(); await choose(s.page, '整改责任人', '合成责任人'); await choose(s.page, '发现影像', '发现.png')
    await warningDialog(s.page).getByRole('button', { name: '登记整改并关联', exact: true }).click(); await warningDialog(s.page).getByRole('button', { name: '前往整改办理', exact: true }).waitFor()
    const body = s.state.writes[0].payload; assert.equal(body.expected_version, 5); assert.equal(body.create_issue.project_id, ids.a); assert.equal(body.create_issue.workpoint_id, ids.wp); assert.equal(body.create_issue.discovery_image_id, ids.discovery); assert.equal(body.create_issue.owner_id, ids.technician)
  })
  await run('link conflict preserves target and refreshed server version', withOptions({ fail: [{ path: `/warnings/${ids.warning}/issue`, code: 409 }] }, async s => {
    await warningReady(s); await choose(s.page, '已有整改事项', '合成现场问题'); await warningDialog(s.page).getByRole('button', { name: '确认关联整改', exact: true }).click(); await warningDialog(s.page).getByText(/输入已保留/).waitFor(); assert.equal(s.state.writes.length, 1)
    s.state.warning.version = 9; await warningDialog(s.page).getByRole('button', { name: '刷新最新版本', exact: true }).click(); await warningDialog(s.page).getByText('第 2 轮 · 版本 9', { exact: true }).waitFor(); await warningDialog(s.page).getByRole('button', { name: '确认关联整改', exact: true }).click(); await waitUntil(() => s.state.writes.length === 2); assert.equal(s.state.writes[1].payload.expected_version, 9)
  }))
  await run('inbox scoped GET own read and deep-link', async s => {
    await s.page.goto(`${base}/issues`); await s.page.getByRole('button', { name: '本人站内信', exact: true }).click(); const d = s.page.getByRole('dialog'); await d.getByText('项目 A · 本人通知', { exact: true }).waitFor(); await d.getByRole('button', { name: '标为已读', exact: true }).click(); await d.getByText(/未读 0 条/).waitFor()
    const read = s.state.writes[0]; assert.match(read.path, /\/inbox\/messages\/synthetic-message-a-/); assert.equal(read.pid, ids.a); assert.equal(read.actor, ids.manager)
    await d.getByRole('button', { name: '查看事项', exact: true }).click(); await dialog(s.page).getByText('合成现场问题', { exact: true }).waitFor()
  })
  for (const target of ['issue', 'warning']) {
    const gate = deferred(), p = target === 'issue' ? `/issues/${ids.issue}` : `/warnings/${ids.warning}`
    await run(`${target} late detail after project switch discarded`, withOptions({ gates: { [p]: gate } }, async s => {
      await s.page.goto(`${base}/${target === 'issue' ? 'issues?issue_id=' + ids.issue : 'project-control/warnings?warning_id=' + ids.warning}`); await waitUntil(() => gate.used)
      await s.page.getByRole('button', { name: '返回清单', exact: true }).click(); await selectProject(s.page, projects[1].name); gate.resolve(); await waitUntil(() => s.state.reads.some(r => r.pid === ids.b && r.path === (target === 'issue' ? '/issues' : '/warnings')))
      assert.equal(await s.page.getByRole('dialog').count(), 0); assert.equal(await s.page.getByText(target === 'issue' ? '合成现场问题' : '合成计划预警', { exact: true }).count(), 0)
    }))
  }
  const inboxGate = deferred()
  await run('late inbox project switch keeps only new project message', withOptions({ gates: { '/warnings/inbox/messages': inboxGate } }, async s => {
    await s.page.goto(`${base}/issues`); await waitUntil(() => inboxGate.used); await selectProject(s.page, projects[1].name); inboxGate.resolve(); await s.page.getByRole('button', { name: '本人站内信', exact: true }).click(); await s.page.getByRole('dialog').getByText('项目 B · 本人通知', { exact: true }).waitFor(); assert.equal(await s.page.getByText('项目 A · 本人通知', { exact: true }).count(), 0)
  }))
  const accountGate = deferred()
  await run('late old account inbox cannot enter new login session', withOptions({ gates: { '/warnings/inbox/messages': accountGate } }, async s => {
    await s.page.goto(`${base}/issues`); await waitUntil(() => accountGate.used); await s.page.getByRole('button', { name: '打开用户菜单', exact: true }).click(); await s.page.getByRole('menuitem', { name: /退出登录/ }).click()
    await s.page.getByLabel('用户名', { exact: true }).fill('synthetic-reviewer'); await s.page.getByLabel('密码', { exact: true }).fill('synthetic-only-password'); await s.page.getByRole('button', { name: '登录', exact: true }).click(); await s.page.waitForURL('**/dashboard')
    await s.page.evaluate(() => { history.pushState({}, '', '/issues'); dispatchEvent(new PopStateEvent('popstate')) })
    await waitUntil(() => s.state.reads.some(r => r.path === '/warnings/inbox/messages' && r.actor === ids.reviewer)); accountGate.resolve()
    await s.page.getByRole('button', { name: '本人站内信', exact: true }).click(); await s.page.getByRole('dialog').getByText('项目 A · 新账号通知', { exact: true }).waitFor(); assert.equal(await s.page.getByText('项目 A · 本人通知', { exact: true }).count(), 0)
  }))
  const issueFailures = [['dispatch', 'open', '派发整改'], ['start', 'dispatched', '开始整改'], ['submit_review', 'rectifying', '提交整改证据'], ['close', 'resolved', '复查并销项'], ['return_review', 'resolved', '退回整改'], ['reopen', 'closed', '重开整改'], ['void', 'open', '作废问题']]
  for (const [action, status, label] of issueFailures) for (const code of [409, 403]) await run(`issue ${action} ${code} keeps input and refreshes before retry`, withOptions({ issue: status === 'resolved' ? resolvedIssue() : issueFor({ status }), reviewer: true, fail: [{ path: `/issues/${ids.issue}/transition`, code, version: 9 }] }, async s => {
    await issueReady(s); const d = dialog(s.page)
    await d.getByLabel('退回、重开或作废原因', { exact: true }).fill('失败需保留的办理依据')
    if (action === 'submit_review') { await d.getByLabel('整改说明', { exact: true }).fill('失败仍保留整改说明'); await choose(s.page, '整改影像', '整改.png') }
    if (action === 'close') { await d.getByLabel('复查结论', { exact: true }).fill('失败仍保留独立复查结论'); await choose(s.page, '复查影像', '复查.png') }
    await d.getByRole('button', { name: label, exact: true }).click(); await d.getByText(/输入已保留/).waitFor(); assert.equal(s.state.writes.length, 1)
    assert.equal(await d.getByLabel('退回、重开或作废原因', { exact: true }).inputValue(), '失败需保留的办理依据')
    await d.getByRole('button', { name: '刷新最新版本', exact: true }).click(); await d.getByText('第 2 轮 · 版本 9', { exact: true }).waitFor()
    if (action === 'submit_review') assert.equal(await d.getByLabel('整改说明', { exact: true }).inputValue(), '失败仍保留整改说明')
    if (action === 'close') assert.equal(await d.getByLabel('复查结论', { exact: true }).inputValue(), '失败仍保留独立复查结论')
    await d.getByRole('button', { name: label, exact: true }).click(); await waitUntil(() => s.state.writes.length === 2)
    assert.equal(s.state.writes[1].payload.expected_version, 9); assert.equal(s.state.writes[1].payload.action, action)
  }))
  for (const [action, status, label] of warningActions) for (const code of [409, 403]) await run(`warning ${status} ${action} ${code} retains action draft`, withOptions({ warning: warningFor({ status, events: status === 'pending_review' ? [{ action: 'submit_review', actor_id: ids.technician, round: 2 }] : [] }), reviewer: true, fail: [{ path: `/warnings/${ids.warning}/transition`, code }] }, async s => {
    await warningReady(s); const d = warningDialog(s.page), field = status === 'pending_review' ? '复查结论或退回原因' : '处置说明'
    await d.getByLabel(field, { exact: true }).fill('失败需保留的预警说明'); await d.getByRole('button', { name: label, exact: true }).click(); await d.getByText(/输入已保留/).waitFor(); assert.equal(s.state.writes.length, 1)
    assert.equal(await d.getByLabel(field, { exact: true }).inputValue(), '失败需保留的预警说明'); s.state.warning.version = 9
    await d.getByRole('button', { name: '刷新最新版本', exact: true }).click(); await d.getByText('第 2 轮 · 版本 9', { exact: true }).waitFor()
    await d.getByRole('button', { name: label, exact: true }).click(); await waitUntil(() => s.state.writes.length === 2); assert.equal(s.state.writes[1].payload.expected_version, 9)
  }))
  await run('inbox read forbidden retains unread message for retry', withOptions({ fail: [{ path: `/warnings/inbox/messages/synthetic-message-a-${ids.manager}/read`, code: 403 }] }, async s => {
    await s.page.goto(`${base}/issues`); await s.page.getByRole('button', { name: '本人站内信', exact: true }).click(); const d = s.page.getByRole('dialog')
    await d.getByRole('button', { name: '标为已读', exact: true }).click(); await d.getByText(/输入已保留/).waitFor(); assert.equal(s.state.writes.length, 1); await d.getByText(/未读 1 条/).waitFor()
    await d.getByRole('button', { name: '标为已读', exact: true }).click(); await d.getByText(/未读 0 条/).waitFor()
  }))
  const linkGate = deferred()
  await run('pending warning link closed and project changed does not reopen old issue', withOptions({ gates: { [`/warnings/${ids.warning}/issue`]: linkGate } }, async s => {
    await warningReady(s); await choose(s.page, '已有整改事项', '合成现场问题'); await warningDialog(s.page).getByRole('button', { name: '确认关联整改', exact: true }).click(); await waitUntil(() => linkGate.used)
    await warningDialog(s.page).getByRole('button', { name: '返回清单', exact: true }).click(); await selectProject(s.page, projects[1].name); linkGate.resolve()
    await waitUntil(() => s.state.reads.some(r => r.pid === ids.b && r.path === '/warnings')); assert.equal(await s.page.getByRole('dialog').count(), 0)
    assert.equal(await s.page.getByText('合成计划预警', { exact: true }).count(), 0)
  }))
  const uploadGate = deferred()
  await run('pending upload after registration close cannot attach to new project', withOptions({ gates: { '/images/upload': uploadGate } }, async s => {
    await s.page.goto(`${base}/issues`); await s.page.getByRole('button', { name: '登记问题', exact: true }).click(); await s.page.getByLabel('上传发现影像', { exact: true }).setInputFiles({ name: 'synthetic.png', mimeType: 'image/png', buffer: png }); await waitUntil(() => uploadGate.used)
    await s.page.getByRole('button', { name: '取消', exact: true }).click(); await selectProject(s.page, projects[1].name); uploadGate.resolve()
    await waitUntil(() => s.state.reads.some(r => r.pid === ids.b && r.path === '/issues')); await s.page.getByRole('button', { name: '登记问题', exact: true }).click(); await choose(s.page, '发现影像', '请选择本项目已上传影像')
    assert.equal(await s.page.getByText('刚上传证据.png', { exact: true }).count(), 0)
  }))
  await run('390px issue warning inbox no horizontal overflow', withOptions({ mobile: true, issue: resolvedIssue(), reviewer: true }, async s => {
    await issueReady(s); await s.page.screenshot({ path: path.join(artifactRoot, 'issue-390.png'), fullPage: true, animations: 'disabled' })
    const assertFit = async () => assert.equal(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth && [...document.querySelectorAll('[role="dialog"]')].every(el => el.scrollWidth <= el.clientWidth + 1)), true)
    await assertFit(); await dialog(s.page).getByRole('button', { name: '返回清单', exact: true }).click()
    await s.page.goto(`${base}/project-control/warnings?warning_id=${ids.warning}`); await warningDialog(s.page).getByText('第 2 轮 · 版本 5', { exact: true }).waitFor(); await assertFit(); await s.page.screenshot({ path: path.join(artifactRoot, 'warning-390.png'), fullPage: true, animations: 'disabled' })
    await warningDialog(s.page).getByRole('button', { name: '返回清单', exact: true }).click(); await s.page.getByRole('button', { name: '本人站内信', exact: true }).click(); await s.page.getByRole('dialog').getByText('项目 A · 新账号通知', { exact: true }).waitFor(); await assertFit(); await s.page.screenshot({ path: path.join(artifactRoot, 'inbox-390.png'), fullPage: true, animations: 'disabled' })
  }))
} finally {
  await writeFile(path.join(artifactRoot, 'result.json'), JSON.stringify({ source_kind: 'synthetic', live_api: false, env_files_loaded: false, external_network_blocked: true, cases: results }, null, 2))
  await browser.close(); await server.close()
}
console.log(JSON.stringify({ passed: results.filter(item => item.status === 'passed').length, failed: results.filter(item => item.status === 'failed').length, result: path.relative(process.cwd(), path.join(artifactRoot, 'result.json')) }))
