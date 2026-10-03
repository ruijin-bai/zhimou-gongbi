import fs from 'node:fs'
import path from 'node:path'
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

// Every API call is answered here. This script must never use a product server.
const base = process.env.ZHIMOU_UI_TEST_BASE || 'http://127.0.0.1:3918'
const target = new URL(base)
if (!['127.0.0.1', 'localhost'].includes(target.hostname) || target.port !== '3918') throw new Error('Only the isolated Vite transport on port 3918 is permitted')
const out = path.resolve('output/playwright/frontend-deepening/admin-tests')
fs.mkdirSync(out, { recursive: true })
const selected = process.env.ZHIMOU_UI_TEST_CASES ? new Set(process.env.ZHIMOU_UI_TEST_CASES.split(',').map(value => value.trim()).filter(Boolean)) : null
const results = { mode: 'real-app-synthetic-transport', selection: selected ? [...selected] : 'all', started_at: new Date().toISOString(), cases: [] }
const project = { id: 'syn-a', code: 'SYNTHETIC', name: '隔离项目 A', status: 'active', is_active: true, daily_log_count: 1 }
const wp = { id: 'syn-wp', project_id: project.id, name: '隔离工程部位', code: 'SYN-01', node_type: 'subdivision', status: 'active', parent_id: null, children: [], quantity_value: 50, quantity_unit: null, unit_price: null, output_value: null, progress_percent: null }
const log = { id: 'syn-log', project_id: project.id, workpoint_id: wp.id, workpoint_name: wp.name, construction_part: wp.name, date: '2026-06-02', status: 'submitted', version: 1, image_count: 2, images: [], field_values: { custom_note: '合成扩展字段' }, quantity_done: 5, quantity_unit: 'm³', daily_output_value: 100 }
const image = { id: 'syn-image', project_id: project.id, workpoint_id: wp.id, workpoint_name: wp.name, original_filename: '合成现场影像.png', file_type: 'png', capture_time: '2026-06-02T08:00:00', recognition_status: 'pending' }
const evidence = { total_images: 2, workpoint_count: 1, truncated: true, items: [{ workpoint_id: wp.id, workpoint_name: wp.name, count: 2, first: { image_id: image.id, date: '2026-06-02' }, last: { image_id: 'syn-image-2', date: '2026-06-03' } }] }
const report = { id: 'syn-report', project_id: project.id, workpoint_id: null, week_start: '2026-06-01', week_end: '2026-06-07', status: 'submitted', revision_number: 1, version: 1, progress: '所选报告的合成正文', next_week_plan: '原有下周计划', expected_days: 7, reported_days: 7, missing_dates: [], evidence, created_at: '2026-06-08T08:00:00' }
const issue = { id: 'syn-issue', project_id: project.id, workpoint_id: wp.id, daily_log_id: log.id, title: '合成现场整改事项', category: '质量', responsibility: '合成责任人', deadline: '2026-06-10', status: 'open', risk_level: 'high', control_measures: '核实问题后整改', overdue: false, rectification_note: null, review_note: null, discovery_image_id: image.id, rectification_image_id: null, review_image_id: null, created_by: 'syn-user', created_at: '2026-06-02' }
const p6import = { id: 'syn-p6', project_id: project.id, file_name: '合成基线.xer', xer_project_name: '合成计划', task_count: 1, aligned_count: 1, task_total: 1, aligned_total: 1, excluded_total: 0, imported_at: '2026-06-01T08:00:00' }
const p6task = { id: 'syn-p6-task', task_id: 'syn-p6-task', task_code: 'P6-SYN', task_name: '合成计划作业', wbs_path: '合成 / 分项', planned_start: '2026-06-01', planned_end: '2026-06-07', planned_quantity: 10, quantity_unit: 'm³', phys_complete_pct: 30, workpoint_id: wp.id, workpoint_name: wp.name, align_method: 'manual', align_confidence: null, excluded: false }
const p6variance = { ...p6task, planned_quantity: 10, actual_quantity: 5, quantity_gap: -5, planned_percent: 60, actual_percent: 30, percent_gap: -30, planned_finish: '2026-06-07', forecast_finish: '2026-06-09', schedule_gap_days: 2, planned_value: 200, actual_value: 100, value_gap: -100, status: 'lagging', note: '合成偏差，非真实工程数据' }
const plan = { id: 'syn-plan', project_id: project.id, workpoint_id: wp.id, workpoint_name: wp.name, name: '合成周任务', week_start: '2026-06-01', week_end: '2026-06-07', target_quantity: 10, quantity_unit: 'm³', unit_price: 20, target_output_value: 200, owner_name: '合成班组', description: null }
const cockpit = { period_start: '2026-06-01', period_end: '2026-06-07', unit_label: 'm³', planned_quantity: 10, actual_quantity: 5, planned_value: 200, actual_value: 100, completion_rate: 50, variance_rate: -50, contract_value: 1000, completed_value: 100, measureable_value: null, pending_measurement_value: null, total_task_count: 1, on_track_task_count: 0, behind_task_count: 1, evidence_coverage_rate: 100, variance_tasks: [{ id: 'syn-variance', workpoint_id: wp.id, workpoint_name: wp.name, wbs_code: 'SYN-01', planned_quantity: 10, actual_quantity: 5, quantity_unit: 'm³', completion_rate: 50, variance_rate: -50, status: 'behind', owner_name: '合成班组', evidence: { daily_log_id: log.id, daily_log_date: log.date, latest_image_id: image.id, image_count: 2 } }] }
const template = { id: 'syn-template', name: '项目专属合成模板', project_id: project.id, is_active: true, sections: [{ key: 'custom_note', label: '施工说明', enabled: true, field_type: 'textarea' }] }
const warning = { id: 'syn-warning', project_id: project.id, title: '合成计划预警', subject_type: 'p6_task', subject_id: p6task.id, subject_label: wp.name, status: 'acknowledged', severity: 'warning', rule_code: 'SYN', rule_version: '1', round: 1, evidence_sufficient: true, evidence_label: '证据充分', evidence_refs: { workpoint_id: wp.id }, owner_name: null, due_date: null, events: [], detail: '合成待处置事项' }
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jS1EAAAAASUVORK5CYII=', 'base64')
const browser = await chromium.launch()
const activeSessions = new Set()
const delayGate = () => { let release; const promise = new Promise(resolve => { release = resolve }); return { promise, release } }
async function waitGate(gate) { let timeout; try { await Promise.race([gate.promise, new Promise((_, reject) => { timeout = setTimeout(() => reject(new Error('Expected synthetic request did not arrive')), 12000) })]) } finally { clearTimeout(timeout) } }

async function session(role, options = {}) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 960 }, timezoneId: 'Africa/Lagos' })
  const user = { id: 'syn-user', username: 'synthetic-admin', full_name: '隔离验收用户', role, project_id: project.id }
  await context.addInitScript(({ user }) => { localStorage.setItem('token', 'synthetic-ui-token'); localStorage.setItem('user', JSON.stringify(user)); localStorage.setItem('currentProjectId', 'syn-a'); localStorage.removeItem('zhimou.homeView') }, { user })
  const state = { writes: [], requests: [], errors: [], unexpectedWrites: [], reports: [{ ...report, ...(options.report || {}) }], issues: [{ ...issue, ...(options.issue || {}) }], templates: [{ ...template }], workpoint: { ...wp }, projects: [{ ...project }], users: [user, { ...user, id: 'syn-other', username: 'synthetic-other', full_name: '另一合成账号', role: 'technician', is_active: true, created_at: '2026-06-01', project_ids: [project.id] }], holds: [] }
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), p = url.pathname.replace('/api/v1', ''), method = req.method()
    if (url.origin !== target.origin) return route.abort()
    if (!url.pathname.startsWith('/api/')) return route.continue()
    state.requests.push({ path: p, method, query: url.search })
    let payload
    if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) { try { payload = req.postDataJSON() } catch { payload = 'multipart' }; state.writes.push({ path: p, method, payload }) }
    const json = data => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, data, message: '合成接收器' }) })
    if (options.handler && await options.handler({ route, req, url, p, method, payload, json, state })) return
    if (p === '/projects' && method === 'GET') return json(state.projects)
    if (p.startsWith('/projects/') && method === 'DELETE') { state.projects = []; return json({}) }
    if (p === '/users' && method === 'GET') return json({ items: state.users, total: state.users.length, page: 1, page_size: 100 })
    if (p.endsWith('/reset-password') && method === 'POST') return json({})
    if (p === '/templates' && method === 'GET') return json(state.templates)
    if (p.startsWith('/templates/') && method === 'PATCH') { Object.assign(state.templates[0], payload); return json(state.templates[0]) }
    if (p === '/workpoints' || p === '/workpoints/tree') return json([{ ...state.workpoint }])
    if (p === '/workpoints/output-value-summary') return json({ total_completed_value: 100, total_output_value: 1000, overall_progress: 10, hidden_empty_count: 0, items: [{ id: wp.id, name: wp.name, node_type: wp.node_type, completed_value: 100, contract_value: 1000, progress_percent: 10, progress_source: 'completed/contract' }] })
    if (p === `/workpoints/${wp.id}` && method === 'PATCH') { Object.assign(state.workpoint, payload); return json(state.workpoint) }
    if (p.endsWith('/verification-summary')) return json({ total: 1, intact: 1, tampered: 0, unsigned: 0, coverage_percent: 100 })
    if (p === '/daily-logs') return json({ items: [log], total: 1, page: 1, page_size: 50 })
    if (p === '/daily-logs/report-candidates') return json({ target_date: log.date, total: 1, filled_today: 1, candidates: [] })
    if (p.startsWith('/daily-logs/')) return json(log)
    if (p === '/images') return json({ items: [image], total: 1, page: 1, page_size: 50 })
    if (p.endsWith('/thumbnail') || p.endsWith('/file')) return route.fulfill({ contentType: 'image/png', body: png })
    if (p.endsWith('/related-logs') || p.startsWith('/ai-observations/by-image/')) return json([])
    if (p.startsWith('/images/')) return json(image)
    if (p === '/reports/weekly') return json(state.reports)
    if (p === '/reports/monthly') return json([])
    if (p.endsWith('/ai-narrative') && method === 'POST') return json({ summary: '合成 AI 综述', risks: [], next_plan: '合成下周建议', daily_log_count: 1 })
    if (p.startsWith('/reports/') && method === 'PATCH') { Object.assign(state.reports[0], payload); return json(state.reports[0]) }
    if (p.endsWith('/submit') && method === 'POST') { state.reports[0].status = 'submitted'; return json(state.reports[0]) }
    if (p.endsWith('/sources')) return json({ items: [{ source_kind: 'image', source_id: image.id, source_version: 1, link: `/images?focus=${image.id}`, note: '合成来源' }], frozen: state.reports[0].status === 'submitted' })
    if (p.endsWith('/integrity')) return json({ verdict: 'unverifiable', total_sources: 1, intact: 0, changed: [], unverifiable: [], limits: ['此接收器仅验收前端交互'] })
    if (p === '/issues/stats') { const st = state.issues[0].status; return json({ open: st === 'open' ? 1 : 0, dispatched: st === 'dispatched' ? 1 : 0, rectifying: st === 'rectifying' ? 1 : 0, resolved: st === 'resolved' ? 1 : 0, closed: 0, voided: 0, active: 1, overdue: 0, total: 1 }) }
    if (p === '/issues/my-todo') return json({ scope: role === 'technician' ? 'rectify' : ['manager', 'project_manager', 'admin'].includes(role) ? 'review' : 'none', scope_note: '合成岗位待办', total: 1, items: state.issues })
    if (p === '/issues') return json(state.issues.filter(i => !url.searchParams.get('status') || i.status === url.searchParams.get('status')))
    if (p === `/issues/${issue.id}` && method === 'PATCH') { Object.assign(state.issues[0], payload); return json(state.issues[0]) }
    if (p === '/p6/imports') return json([p6import])
    if (p === `/p6/imports/${p6import.id}`) return json(p6import)
    if (p === '/p6/tasks') return json({ items: [p6task] })
    if (p === '/p6/variance') return json({ project_id: project.id, as_of: '2026-06-02', import: p6import, summary: { task_total: 1, aligned_total: 1, excluded_total: 0, lagging_count: 1, on_track_count: 0, ahead_count: 0, no_data_count: 0, planned_value_total: 200, actual_value_total: 100 }, items: [p6variance], notes: ['合成计划不证明真实进度或预测准确率'] })
    if (p === '/production-cockpit/summary') return json(cockpit)
    if (p === '/production-cockpit/plans') return json([plan])
    if (p === '/production-cockpit/weekly-value') return json({ week_start: '2026-06-01', week_end: '2026-06-07', items: [{ workpoint_id: wp.id, name: wp.name, chapter: '合成章节', unit: 'm³', week_qty: 5, week_planned_qty: 10, week_value: 100, total_value: 100, contract_value: 1000, daily_log_count: 1 }], chapters: [], totals: { week_planned_value: 200, week_value: 100, total_value: 100, contract_value: 1000, item_count: 1, log_count: 1, week_rate: 50, percent: 10 } })
    if (p === '/provenance/summary') return json({ project_id: project.id, scope: 'current_project', daily_logs: { real_capture: 0, demo: 0, synthetic: 1, legacy_unknown: 0 }, site_images: { real_capture: 0, demo: 0, synthetic: 2, legacy_unknown: 0 }, real_totals: { daily_logs: 0, site_images: 0 }, total: { daily_logs: 1, site_images: 2 }, definitions: {}, caveats: ['仅合成隔离验收，计入真实成效为零'] })
    if (p === '/data-assets/overview') return json({ records: [log], fields: [{ key: 'custom_note', label: '合成扩展栏', unit: null }], metrics: [], summary: { approved_log_count: 1, workpoint_count: 1 }, quality: { evidence_coverage_rate: 100, evidence_ready_count: 1, structured_coverage_rate: 100 } })
    if (p === '/ledger/task-center') return json({ items: [{ work_task_id: 'syn-measure', project_id: project.id, workpoint_id: wp.id, process_code: 'SYN-P', process_name: '合成计量工序', target_quantity: 10, unit: 'm³', status: 'open', actuals: [{ metric_code: 'SYN-Q', unit: 'm³', net_quantity: 5, entry_count: 1 }], evidence: { daily_log_count: 1, image_count: 2, has_evidence: true }, todos: [], data_gaps: [], report_hint: '合成实绩不代表业主计量认证' }], summary: { task_count: 1, without_actual: 0, without_evidence: 0, with_todos: 0 }, notes: ['仅查询合成任务'] })
    if (p === '/warnings') return json({ items: url.searchParams.get('status') === 'acknowledged' ? [warning] : [], total: url.searchParams.get('status') === 'acknowledged' ? 1 : 0, counts: { open: 0, acknowledged: 1, in_progress: 0, pending_review: 0, closed: 0, dismissed: 0, evidence_insufficient_open: 0 } })
    if (p.includes('/outbox')) return json({ pending: 0, items: [] })
    if (p.includes('/dashboard/kpi')) return json({ active_workpoints: 1, total_workpoints: 1, total_images: 2, today_personnel: null })
    if (p.includes('multi-project')) return json([])
    if (p.includes('pilot')) return json({ days: 90, sample_size: 0 })
    if (p === '/exceptions') return json({ summary: { critical: 0, warning: 1, info: 0, total: 1 }, items: [{ kind: 'issue', severity: 'warning', title: issue.title, detail: '合成待整改事项', workpoint_name: wp.name, occurred_at: '2026-06-02', route: '/issues', entity_id: issue.id }] })
    if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) state.unexpectedWrites.push({ path: p, method, payload })
    return json({ items: [], total: 0 })
  })
  const page = await context.newPage()
  page.setDefaultTimeout(10000)
  page.on('pageerror', e => state.errors.push(e.message))
  const s = { context, page, state, user, options }
  activeSessions.add(s)
  return s
}
async function screenshot(s, name) { await s.page.screenshot({ path: path.join(out, `${name}.png`), fullPage: false, animations: 'disabled' }) }
async function close(s) { for (const release of s.state.holds) release(); await s.context.close(); activeSessions.delete(s) }
async function check(name, fn) {
  if (selected && !selected.has(name)) return
  const before = new Set(activeSessions)
  try { await fn(name); for (const s of activeSessions) if (!before.has(s)) { assert.deepEqual(s.state.errors, [], `${name}: page errors`); assert.deepEqual(s.state.unexpectedWrites, [], `${name}: unexpected writes`); await screenshot(s, name) }; results.cases.push({ id: name, passed: true }); console.log(`[PASS] ${name}`) }
  catch (error) { results.cases.push({ id: name, passed: false, error: error.stack }); console.log(`[FAIL] ${name}: ${error.message}`); for (const s of activeSessions) if (!before.has(s)) { await screenshot(s, `${name}-failure`).catch(() => {}); fs.writeFileSync(path.join(out, `${name}-failure-dom.txt`), await s.page.locator('body').innerText().catch(() => '')); } }
  finally { for (const s of [...activeSessions]) if (!before.has(s)) await close(s) }
}
async function reportPage(s) { await s.page.goto(`${base}/project-control/reports?date=2026-06-02`); await s.page.getByText('周报正文', { exact: true }).waitFor() }
async function noOverflow(s) { const dimensions = await s.page.evaluate(() => ({ width: innerWidth, scroll: document.documentElement.scrollWidth })); assert.ok(dimensions.scroll <= dimensions.width + 1, `Page overflows: ${JSON.stringify(dimensions)}`); const dialogs = s.page.getByRole('dialog'); if (await dialogs.count()) { const d = await dialogs.last().evaluate(el => ({ width: el.clientWidth, scroll: el.scrollWidth })); assert.ok(d.scroll <= d.width + 1, `Dialog overflows: ${JSON.stringify(d)}`) } }

try {
  for (const mode of ['late', 'failed']) await check(`template-project-${mode}-preserved`, async () => {
    const gate = delayGate(), started = delayGate()
    const s = await session('admin', { handler: async ({ url, p, method, route, json }) => {
      if (p === '/projects' && method === 'GET' && url.searchParams.get('include_inactive') === 'true') { started.release(); if (mode === 'late') { await gate.promise; await json([project]) } else await route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ code: 500, message: '合成项目列表加载故障' }) }); return true }
      return false
    } })
    s.state.holds.push(gate.release)
    await s.page.goto(`${base}/settings/project?tab=templates`)
    await waitGate(started)
    await s.page.getByRole('button', { name: `编辑模板 ${template.name}`, exact: true }).click()
    await s.page.getByLabel('模板名称', { exact: true }).fill('保留项目范围的修订模板')
    if (mode === 'late') gate.release()
    await s.page.getByRole('button', { name: '保存模板', exact: true }).click()
    await s.page.getByRole('dialog').waitFor({ state: 'hidden' })
    const write = s.state.writes.find(w => w.path === `/templates/${template.id}` && w.method === 'PATCH')
    assert.ok(write, 'No template save received')
    assert.equal(write.payload.project_id, project.id, 'Editing a name must not globalize a project template')
    assert.equal(write.payload.name, '保留项目范围的修订模板')
  })
  await check('existing-node-unknown-unit-remains-null', async () => {
    const s = await session('admin')
    await s.page.goto(`${base}/settings/project?tab=workpoints&node=${wp.id}`)
    await s.page.getByRole('button', { name: '编辑清单配置', exact: true }).click()
    await s.page.getByRole('dialog').getByLabel(/^节点名称/).fill('只修改工程部位名称')
    await s.page.getByRole('dialog').getByRole('button', { name: '保存', exact: true }).click()
    await s.page.getByRole('dialog').waitFor({ state: 'hidden' })
    const write = s.state.writes.find(w => w.path === `/workpoints/${wp.id}` && w.method === 'PATCH')
    assert.ok(write)
    assert.equal(write.payload.quantity_unit, null)
    assert.equal(write.payload.name, '只修改工程部位名称')
  })
  for (const role of ['documenter', 'project_manager']) await check(`submitted-image-pack-download-${role}`, async () => {
    const s = await session(role)
    await reportPage(s)
    await s.page.getByRole('tab', { name: '来源与影像', exact: true }).click()
    const download = s.page.getByRole('button', { name: '打包下载影像', exact: true })
    await download.waitFor(); assert.equal(await download.isEnabled(), true, 'Read-only must still allow evidence downloads')
    assert.equal(await s.page.getByRole('button', { name: '保存草稿', exact: true }).count(), 0)
    assert.equal(await s.page.getByRole('button', { name: '提交', exact: true }).count(), 0)
    assert.equal(s.state.writes.length, 0)
  })
  await check('ai-generation-blocks-report-save-submit', async () => {
    const gate = delayGate(), started = delayGate()
    const s = await session('project_manager', { report: { status: 'draft', ai_narrative: null }, handler: async ({ p, method, json }) => {
      if (p.endsWith('/ai-narrative') && method === 'POST') { started.release(); await gate.promise; await json({ summary: '合成新综述', risks: [], next_plan: '生成完成后的合成计划' }); return true } return false
    } })
    s.state.holds.push(gate.release)
    await reportPage(s); await s.page.getByRole('button', { name: 'AI 综述与计划建议', exact: true }).click()
    await s.page.getByRole('button', { name: '用 AI 写本周综述', exact: true }).click(); await waitGate(started)
    assert.equal(await s.page.getByRole('button', { name: '保存草稿', exact: true }).isDisabled(), true)
    assert.equal(await s.page.getByRole('button', { name: '提交', exact: true }).isDisabled(), true)
    assert.equal(s.state.writes.filter(w => w.method === 'PATCH' || w.path.endsWith('/submit')).length, 0)
    gate.release(); await s.page.getByRole('button', { name: '重新生成', exact: true }).waitFor()
    assert.equal(await s.page.getByRole('button', { name: '保存草稿', exact: true }).isEnabled(), true)
    await s.page.getByRole('button', { name: '写入计划栏', exact: true }).click()
    assert.equal(await s.page.getByLabel('下周计划', { exact: true }).inputValue(), '生成完成后的合成计划')
    await s.page.getByRole('button', { name: '提交', exact: true }).click()
    await s.page.getByText('已提交 · 只读', { exact: true }).waitFor()
    const writes = s.state.writes.filter(w => w.method === 'PATCH' || w.path.endsWith('/submit'))
    assert.equal(writes[0].method, 'PATCH'); assert.equal(writes[0].payload.next_week_plan, '生成完成后的合成计划'); assert.ok(writes[1].path.endsWith('/submit'))
  })
  await check('saving-blocks-ai-generation-and-plan-apply', async () => {
    const gate = delayGate(), started = delayGate()
    const s = await session('project_manager', { report: { status: 'draft', ai_narrative: { summary: '既有合成综述', risks: [], next_plan: '既有合成计划建议' } }, handler: async ({ p, method, json, state, payload }) => {
      if (p === `/reports/weekly/${report.id}` && method === 'PATCH') { started.release(); await gate.promise; Object.assign(state.reports[0], payload); await json(state.reports[0]); return true } return false
    } })
    s.state.holds.push(gate.release)
    await reportPage(s); await s.page.getByRole('button', { name: 'AI 综述与计划建议', exact: true }).click()
    await s.page.getByLabel('进展摘要', { exact: true }).fill('保存中的合成正文')
    await s.page.getByRole('button', { name: '保存草稿', exact: true }).click(); await waitGate(started)
    assert.equal(await s.page.getByRole('button', { name: '重新生成', exact: true }).isDisabled(), true)
    assert.equal(await s.page.getByRole('button', { name: '写入计划栏', exact: true }).isDisabled(), true)
    assert.equal(s.state.writes.filter(w => w.path.endsWith('/ai-narrative')).length, 0)
    gate.release(); await s.page.getByRole('button', { name: '保存草稿', exact: true }).waitFor()
  })
  await check('late-ai-result-cannot-replace-another-report', async () => {
    const gate = delayGate(), started = delayGate()
    const s = await session('project_manager', { report: { status: 'draft' }, handler: async ({ p, method, json }) => {
      if (p.endsWith('/ai-narrative') && method === 'POST') { started.release(); await gate.promise; await json({ summary: '旧报告迟到的结果不得出现在新报告', risks: [], next_plan: '旧计划不得覆盖' }); return true } return false
    } })
    s.state.holds.push(gate.release)
    await reportPage(s); await s.page.getByRole('button', { name: 'AI 综述与计划建议', exact: true }).click(); await s.page.getByRole('button', { name: '用 AI 写本周综述', exact: true }).click(); await waitGate(started)
    s.state.reports = [{ ...report, id: 'syn-report-new', status: 'draft', week_start: '2026-06-08', week_end: '2026-06-14', progress: '另一报告的独立正文', next_week_plan: '另一报告的独立计划' }]
    await s.page.goto(`${base}/project-control/reports?date=2026-06-09`); await s.page.getByText('周报正文', { exact: true }).waitFor()
    gate.release(); await s.page.getByRole('button', { name: 'AI 综述与计划建议', exact: true }).click()
    assert.equal(await s.page.getByText('旧报告迟到的结果不得出现在新报告', { exact: true }).count(), 0)
    assert.equal(await s.page.getByLabel('进展摘要', { exact: true }).inputValue(), '另一报告的独立正文')
    assert.equal(await s.page.getByLabel('下周计划', { exact: true }).inputValue(), '另一报告的独立计划')
  })
  await check('password-reset-busy-cannot-close-or-change-account', async () => {
    const gate = delayGate(), started = delayGate()
    const s = await session('admin', { handler: async ({ p, method, json }) => { if (p.endsWith('/reset-password') && method === 'POST') { started.release(); await gate.promise; await json({}); return true } return false } })
    s.state.holds.push(gate.release)
    await s.page.goto(`${base}/settings/users`)
    await s.page.getByRole('button', { name: '更多操作 synthetic-other', exact: true }).click(); await s.page.getByRole('menuitem', { name: '重置密码', exact: true }).click()
    await s.page.getByLabel('新密码', { exact: true }).fill('Synthetic-only-123')
    await s.page.getByRole('button', { name: '确认重置', exact: true }).click(); await waitGate(started)
    const dialog = s.page.getByRole('dialog')
    assert.equal(await dialog.getByRole('button', { name: '取消', exact: true }).isDisabled(), true)
    assert.equal(await s.page.getByLabel('新密码', { exact: true }).isDisabled(), true)
    await s.page.keyboard.press('Escape'); assert.equal(await dialog.isVisible(), true)
    assert.equal(s.state.writes.length, 1); assert.equal(s.state.writes[0].path, '/users/syn-other/reset-password')
    gate.release(); await dialog.waitFor({ state: 'hidden' })
  })
  await check('project-delete-confirmation-is-the-only-delete-trigger', async () => {
    const s = await session('admin')
    await s.page.goto(`${base}/settings/project?tab=projects`)
    await s.page.getByRole('button', { name: `更多操作 ${project.name}`, exact: true }).click(); await s.page.getByRole('menuitem', { name: '删除项目', exact: true }).click()
    await s.page.getByRole('dialog').waitFor(); assert.equal(s.state.writes.filter(w => w.method === 'DELETE').length, 0)
    await s.page.getByRole('dialog').getByRole('button', { name: '取消', exact: true }).click(); assert.equal(s.state.writes.filter(w => w.method === 'DELETE').length, 0)
    await s.page.getByRole('button', { name: `更多操作 ${project.name}`, exact: true }).click(); await s.page.getByRole('menuitem', { name: '删除项目', exact: true }).click()
    await s.page.getByRole('dialog').getByRole('button', { name: '确认删除', exact: true }).click(); await s.page.getByRole('dialog').waitFor({ state: 'hidden' })
    assert.equal(s.state.writes.filter(w => w.method === 'DELETE').length, 1)
  })
  await check('admin-management-nav-three-items-expanded', async () => {
    const s = await session('admin'); await s.page.goto(`${base}/settings/users`); await s.page.getByText('用户管理', { exact: true }).first().waitFor()
    const drawer = s.page.locator('.MuiDrawer-docked .MuiDrawer-paper')
    for (const label of ['项目配置', '用户管理', '模型配置']) { const row = drawer.getByRole('button', { name: label, exact: true }); await row.waitFor(); assert.equal(await row.isVisible(), true) }
    assert.equal(await drawer.getByRole('button', { name: '系统管理', exact: true }).count(), 0)
    assert.equal(await drawer.locator('.MuiCollapse-root').count(), 0)
    assert.equal(s.state.writes.length, 0)
  })
  for (const role of ['project_manager', 'manager']) await check(`p6-baseline-role-${role}`, async () => {
    const s = await session(role); await s.page.goto(`${base}/project-control/plan/p6`)
    await s.page.getByRole('button', { name: '核对详情', exact: true }).click(); await s.page.getByRole('dialog').getByText('计划 60.0% → 实际 30.0%', { exact: true }).waitFor()
    await s.page.getByRole('dialog').getByRole('button', { name: '返回清单', exact: true }).click()
    await s.page.getByRole('tab', { name: /^基线与分项关联/ }).click()
    const picker = s.page.getByRole('combobox', { name: '匹配分项', exact: true }); await picker.waitFor()
    const toggle = s.page.getByRole('checkbox'); assert.equal(await picker.isDisabled(), role === 'project_manager'); assert.equal(await toggle.isDisabled(), role === 'project_manager')
    if (role === 'manager') assert.equal(await s.page.getByRole('button', { name: '导入 .xer', exact: true }).isEnabled(), true)
    else assert.equal(await s.page.getByRole('button', { name: '导入 .xer', exact: true }).count(), 0)
    assert.equal(s.state.writes.length, 0)
  })
  await check('p6-31-tasks-local-pagination-and-390-container-scroll', async name => {
    const tasks = Array.from({ length: 31 }, (_, i) => ({ ...p6task, id: `syn-p6-${i + 1}`, task_id: `syn-p6-${i + 1}`, task_code: `P6-SYN-${String(i + 1).padStart(2, '0')}`, task_name: `合成计划作业 ${String(i + 1).padStart(2, '0')}` }))
    const variances = tasks.map(t => ({ ...p6variance, ...t }))
    const fullImport = { ...p6import, task_count: 31, aligned_count: 31, task_total: 31, aligned_total: 31 }
    const s = await session('manager', { handler: async ({ p, json }) => {
      if (p === '/p6/imports') { await json([fullImport]); return true }
      if (p === `/p6/imports/${p6import.id}`) { await json(fullImport); return true }
      if (p === '/p6/tasks') { await json({ items: tasks }); return true }
      if (p === '/p6/variance') { await json({ project_id: project.id, as_of: '2026-06-02', import: fullImport, summary: { task_total: 31, aligned_total: 31, excluded_total: 0, lagging_count: 31, on_track_count: 0, ahead_count: 0, no_data_count: 0, planned_value_total: 6200, actual_value_total: 3100 }, items: variances, notes: [] }); return true }
      return false
    } })
    await s.page.setViewportSize({ width: 390, height: 844 }); await s.page.goto(`${base}/project-control/plan/p6`)
    await s.page.getByText('合成计划作业 01', { exact: true }).waitFor()
    const rows = () => s.page.getByRole('table').locator('tbody > tr')
    const next = () => s.page.getByRole('button', { name: /Go to next page|下一页/i })
    assert.equal(await rows().count(), 25, 'Variance page must cap at 25 rows')
    await noOverflow(s)
    let dimensions = await s.page.locator('.MuiTableContainer-root').evaluate(el => ({ width: el.clientWidth, scroll: el.scrollWidth }))
    assert.ok(dimensions.scroll > dimensions.width, 'Wide variance table must scroll inside its own container')
    await next().click(); await s.page.getByText('合成计划作业 31', { exact: true }).waitFor(); assert.equal(await rows().count(), 6)
    assert.equal(await next().isDisabled(), true)
    await s.page.getByLabel('查找作业或分项', { exact: true }).fill('作业 31'); await s.page.getByText('合成计划作业 31', { exact: true }).waitFor(); assert.equal(await rows().count(), 1)
    await screenshot(s, `${name}-variance`)
    await s.page.getByRole('tab', { name: /^基线与分项关联/ }).click(); await s.page.getByText('P6-SYN-01', { exact: true }).waitFor()
    assert.equal(await rows().count(), 25, 'Association page must cap at 25 rows')
    const titleBox = await s.page.getByText('当前选用基线', { exact: true }).boundingBox()
    const purposeBox = await s.page.getByText('偏差清单使用此处选定的导入计划', { exact: true }).boundingBox()
    assert.ok(titleBox && titleBox.height <= 48, `Baseline title must remain readable without vertical character stacking: ${JSON.stringify(titleBox)}`)
    assert.ok(purposeBox && purposeBox.height <= 60, `Baseline purpose must fit within three readable lines: ${JSON.stringify(purposeBox)}`)
    await screenshot(s, `${name}-baseline-header`)
    await noOverflow(s)
    dimensions = await s.page.locator('.MuiTableContainer-root').evaluate(el => ({ width: el.clientWidth, scroll: el.scrollWidth }))
    assert.ok(dimensions.scroll > dimensions.width, 'Wide association table must scroll inside its own container')
    await next().click(); await s.page.getByText('P6-SYN-31', { exact: true }).waitFor(); assert.equal(await rows().count(), 6)
    await rows().first().getByRole('checkbox').check()
    await s.page.getByRole('button', { name: '保存对齐（1）', exact: true }).waitFor()
    await s.page.getByPlaceholder('搜索作业编码 / 名称', { exact: true }).fill('P6-SYN-31'); await s.page.getByText('P6-SYN-31', { exact: true }).waitFor(); assert.equal(await rows().count(), 1)
    assert.equal(await s.page.getByRole('button', { name: '保存对齐（1）', exact: true }).isEnabled(), true, 'Filtering must retain hidden dirty associations')
    await s.page.getByPlaceholder('搜索作业编码 / 名称', { exact: true }).fill('P6-SYN-26'); await s.page.getByText('P6-SYN-26', { exact: true }).waitFor(); assert.equal(await rows().first().getByRole('checkbox').isChecked(), true)
    await noOverflow(s); await screenshot(s, `${name}-baseline`); assert.equal(s.state.writes.length, 0)
  })
  for (const [role, status] of [['technician', 'open'], ['technician', 'dispatched'], ['technician', 'rectifying'], ['technician', 'resolved'], ['documenter', 'rectifying'], ['manager', 'open']]) await check(`issue-permissions-${role}-${status}`, async () => {
    const s = await session(role, { issue: { status } }); await s.page.goto(`${base}/issues`); await s.page.getByRole('button', { name: '查看办理', exact: true }).waitFor()
    assert.equal(await s.page.getByRole('button', { name: '登记问题', exact: true }).count(), role === 'documenter' ? 0 : 1)
    await s.page.getByRole('button', { name: '查看办理', exact: true }).click()
    const d = s.page.getByRole('dialog'); await d.getByText('整改详情', { exact: true }).waitFor()
    for (const label of ['派发整改', '开始整改', '提交整改证据', '复查并销项']) {
      const should = role === 'manager' && status === 'open' && label === '派发整改' || role === 'technician' && status === 'dispatched' && label === '开始整改' || role === 'technician' && status === 'rectifying' && label === '提交整改证据'
      assert.equal(await d.getByRole('button', { name: label, exact: true }).count(), should ? 1 : 0, `${role}/${status}: ${label}`)
    }
    assert.equal(await d.getByText('其他操作', { exact: true }).count(), role === 'manager' ? 1 : 0)
    assert.equal(s.state.writes.length, 0)
  })
  await check('control-tabs-detail-and-390px-layout', async name => {
    const s = await session('manager'); await s.page.setViewportSize({ width: 390, height: 844 })
    await s.page.goto(`${base}/project-control/plan`); await s.page.getByText('偏差任务清单', { exact: true }).waitFor(); await noOverflow(s); await screenshot(s, `${name}-weekly`)
    await s.page.getByRole('tab', { name: '计划编制', exact: true }).click(); await s.page.getByText('合成周任务', { exact: true }).waitFor(); assert.equal(await s.page.getByRole('button', { name: '新增周任务', exact: true }).count(), 1); await noOverflow(s); await screenshot(s, `${name}-plan-edit-list`)
    await s.page.goto(`${base}/project-control/plan/p6`); await s.page.getByRole('button', { name: '核对详情', exact: true }).click(); await noOverflow(s); await screenshot(s, `${name}-p6-detail`)
    await s.page.goto(`${base}/issues`); await s.page.getByRole('button', { name: '查看办理', exact: true }).click(); await noOverflow(s); await screenshot(s, `${name}-issue-detail`)
    await s.page.goto(`${base}/project-control/progress-value`); await s.page.getByRole('tab', { name: '周产值对账', exact: true }).waitFor(); await noOverflow(s); await screenshot(s, `${name}-weekly-value`)
    await s.page.getByRole('tab', { name: '累计分项汇总', exact: true }).click(); await s.page.getByRole('button', { name: '核对日报', exact: true }).waitFor(); await noOverflow(s); await screenshot(s, `${name}-total-value`)
    await s.page.goto(`${base}/project-control/ledger`); await s.page.getByLabel('显示扩展字段', { exact: true }).check(); await s.page.getByRole('columnheader', { name: '合成扩展栏', exact: true }).waitFor(); await noOverflow(s); await screenshot(s, `${name}-ledger`)
    await s.page.getByRole('tab', { name: '计量任务核对', exact: true }).click(); await s.page.getByRole('button', { name: '核对任务', exact: true }).click(); await s.page.getByRole('dialog').getByText('已发布实绩 · 按计量项与单位分别核对', { exact: true }).waitFor(); await noOverflow(s); await screenshot(s, `${name}-measure-detail`)
    await s.page.goto(`${base}/project-control/reports?date=2026-06-02`); await s.page.getByRole('tab', { name: '来源与影像', exact: true }).click(); await s.page.getByRole('button', { name: '打包下载影像', exact: true }).waitFor(); await noOverflow(s); await screenshot(s, `${name}-report-evidence`)
    assert.equal(s.state.writes.length, 0)
  })
} finally {
  for (const s of [...activeSessions]) await close(s)
  results.finished_at = new Date().toISOString()
  results.passed = results.cases.filter(c => c.passed).length
  results.failed = results.cases.filter(c => !c.passed).length
  fs.writeFileSync(path.join(out, selected ? 'result-filtered.json' : 'result.json'), JSON.stringify(results, null, 2))
  console.log(JSON.stringify(results, null, 2))
  await browser.close()
  if (results.failed) process.exitCode = 1
}
