/** Full App task reference positions; every business API uses declared synthetic fixtures. */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { mkdir } from 'node:fs/promises'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const origin = new URL(process.env.ROUTE_TASK_TEST_ORIGIN || 'http://127.0.0.1:3174').origin
assert.ok(['127.0.0.1', 'localhost', '[::1]'].includes(new URL(origin).hostname), 'Only a local App origin is allowed')
const screenshotDir = join(fileURLToPath(new URL('../../output/playwright/route-task-bindings/', import.meta.url)), new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(screenshotDir, { recursive: true })
const owner = { id: 'd835e63b-cb84-44c6-b6c6-2172c79c2b37', code: 'LEKKI-LOT1-LOT2', name: '合成线路定位项目', is_active: true }
const other = { id: '33333333-3333-4333-8333-333333333333', code: 'SYNTHETIC-OTHER', name: '合成其他项目', is_active: true }
const actor = { id: 'synthetic-route-task-manager', username: 'synthetic-route-task', full_name: '合成定位经理', project_ids: [owner.id, other.id] }
const oldToken = 'synthetic-route-task-old', newToken = 'synthetic-route-task-new', password = 'synthetic-route-task-password'
const safeText = value => String(value).replaceAll(oldToken, '[old-session]').replaceAll(newToken, '[new-session]').replaceAll(password, '[synthetic-password]').replace(/Bearer\s+\S+/gi, 'Bearer [session]').slice(0, 2400)
const uid = number => `44444444-4444-4444-8444-${String(number).padStart(12, '0')}`
const catalog = { schema_version: 1, catalog_id: 'lekki-overall', asset_sha256: 'b'.repeat(64), title: '合成任务定位线路', source: { file_name: 'synthetic-route.kml', sha256: 'a'.repeat(64), basis: '纯合成点位验收' }, origin: { longitude: 3.8, latitude: 6.4 }, bounds: [0, 0, 2000, 1000], paths: [{ id: 'synthetic-path', name: '合成线路', points: [[0, 0], [2000, 1000]] }], markers: [
  { id: 'synthetic-a', name: '合成同桩号点甲', chainage_m: 0, point: [0, 0], kind: 'chainage' },
  { id: 'synthetic-b', name: '合成同桩号点乙', chainage_m: 0, point: [1500, 700], kind: 'chainage' },
  { id: 'synthetic-c', name: '合成未标桩号结构物', chainage_m: null, point: [2000, 1000], kind: 'structure' },
], limits: ['纯合成验收；不使用原资料或业务数据'] }
const plans = [1, 2].map(index => ({ mapping_id: uid(100 + index), import_id: uid(200 + index), p6_task_id: uid(300 + index), task_code: `SYN-P6-${index}`, task_name: `合成固定作业${index}`, allocation_ratio: .5, version_number: index, file_name: `synthetic-plan-${index}.xer`, source_sha256: 'd'.repeat(64) }))
const option = number => ({ id: uid(number), workpoint_id: uid(700), workpoint_name: '合成工点', process_code: `SYN-${number}`, process_name: number === 406 ? '合成完整列表末项任务' : `合成任务${number}`, source_kind: 'synthetic', status: 'open' })
const optionsList = [...Array.from({ length: 205 }, (_, index) => option(1000 + index)), option(406)]
const contextFor = (id, name) => ({ project_id: owner.id, work_task_id: id, workpoint_id: uid(700), process_code: 'SYN-PROCESS', process_name: name, metric_code: 'quantity', unit: 'm', status: 'open', source_kind: 'synthetic', target_quantity: null, actual_total: 99999,
  actuals: [{ source_kind: 'real', metric_code: 'quantity', unit: 'm', net_quantity: 4, entry_count: 2 }, { source_kind: 'demo', metric_code: 'quantity', unit: 'm3', net_quantity: 7, entry_count: 1 }], evidence: { image_count: 2, daily_log_count: 1, has_evidence: true }, plans,
  todos: [{ id: uid(801), issue_id: uid(800), title: '合成关联责任待办', severity: 'high', status: 'open', evidence_sufficient: true }], data_gaps: ['合成目标依据未配置'], report_hint: '合成实绩不代表业主计量认证' })
const binding = (id, taskId, marker, changes = {}) => ({ id, project_id: owner.id, work_task_id: taskId, catalog_id: catalog.catalog_id, asset_sha256: catalog.asset_sha256, source_sha256: catalog.source.sha256, marker_id: marker.id, marker_snapshot: marker, route_label: '合成人工核对线路', confirmation_note: '合成人工明确核对依据', source_kind: 'synthetic', status: 'confirmed', active_slot: 1, version: 1, confirmed_by: actor.id, confirmed_at: '2026-10-02T12:00:00', ...changes })
function overview(state, identity, url, options) {
  const asOf = url.searchParams.get('as_of') || '2026-10-02', cutoff = url.searchParams.get('fact_cutoff') || '2026-10-02T12:00:00'
  const resolvedCutoff = /^\d{4}-\d{2}-\d{2}$/.test(cutoff) ? `${cutoff}T23:59:59` : cutoff.replace(/Z$/, '')
  const items = identity === 'new' ? [] : [
    { binding: binding(uid(501), uid(401), catalog.markers[0], { version: state.version }), source_current: true, stale_reason: null, task_context: contextFor(uid(401), options.dateChange && asOf === '2026-10-03' ? '合成新日期任务甲' : '合成任务甲'), pin_state: 'attention' },
    { binding: binding(uid(502), uid(402), catalog.markers[0]), source_current: true, stale_reason: null, task_context: contextFor(uid(402), '合成任务乙'), pin_state: 'evidence_gap' },
    { binding: binding(uid(503), uid(403), catalog.markers[1], { asset_sha256: 'c'.repeat(64) }), source_current: false, stale_reason: '合成资产版本已变化', task_context: contextFor(uid(403), '合成旧资料任务'), pin_state: 'attention' },
    { binding: binding(uid(504), uid(404), catalog.markers[2]), source_current: true, stale_reason: '合成任务事实未取得', task_context: null, pin_state: 'unavailable' },
  ].filter(item => !(state.revoked && item.binding.id === uid(501)))
  if (identity === 'old' && state.created) items.push({ binding: state.created, source_current: true, stale_reason: null, task_context: contextFor(uid(406), '合成完整列表末项任务'), pin_state: 'no_open_alert' })
  return { project_id: options.wrongProject ? other.id : owner.id, catalog_id: catalog.catalog_id, asset_sha256: catalog.asset_sha256, source_sha256: catalog.source.sha256, as_of: asOf, fact_cutoff: resolvedCutoff, lifecycle_mode: 'current', items, notes: ['处置为当前状态，事实按固定截点读取；纯合成验收'], limited: false }
}
const deferred = () => { let release; const promise = new Promise(resolve => { release = resolve }); return { promise, release, used: 0 } }
async function until(predicate, message) { const start = Date.now(); while (!predicate()) { assert.ok(Date.now() - start < 10000, message); await new Promise(resolve => setTimeout(resolve, 25)) } }
const browser = await chromium.launch(), results = []

async function session(options = {}) {
  const role = options.role || 'manager'
  const context = await browser.newContext({ serviceWorkers: 'block', viewport: { width: options.mobile ? 390 : 1440, height: options.mobile ? 844 : 1100 }, isMobile: !!options.mobile, hasTouch: !!options.mobile })
  await context.addInitScript(({ origin, owner, actor, role, oldToken, newToken }) => {
    if (location.origin !== origin || sessionStorage.getItem('synthetic-route-task-init')) return
    localStorage.setItem('token', oldToken); localStorage.setItem('user', JSON.stringify({ ...actor, role })); localStorage.setItem('currentProjectId', owner.id)
    sessionStorage.setItem('synthetic-route-task-init', '1')
    window.__routeTaskCommits = []
    window.__REACT_DEVTOOLS_GLOBAL_HOOK__ = { supportsFiber: true, renderers: new Map(), inject(renderer) { const id = this.renderers.size + 1; this.renderers.set(id, renderer); return id }, onScheduleFiberRoot() {}, onCommitFiberUnmount() {}, onCommitFiberRoot(_renderer, root) {
      let auth, project; const stack = [root.current]
      while (stack.length) { const fiber = stack.pop(), value = fiber.memoizedProps?.value; if (value?.login && value?.logout && 'token' in value) auth = value; if (value?.setCurrentProject && Array.isArray(value.projects)) project = value; if (fiber.sibling) stack.push(fiber.sibling); if (fiber.child) stack.push(fiber.child) }
      if (!auth || !project) return
      window.__routeTaskCommits.push({ session: auth.token === newToken ? 'new' : auth.token === oldToken ? 'old' : 'none', project_id: project.currentProject?.id || null, pins: document.querySelector('[data-testid="route-scene-canvas"]')?.getAttribute('data-marker-states') || '{}', old_fact: /合成任务甲|合成旧资料任务/.test(document.querySelector('[data-testid="route-task-panel"]')?.textContent || ''), draft: !!document.querySelector('[role="dialog"]') })
    } }
  }, { origin, owner, actor, role, oldToken, newToken })
  const state = { api: [], unexpected: [], errors: [], console: [], posts: [], screenshots: [], version: 1, revoked: false, created: null, failRead: false, createConflict: !!options.createConflict, revokeConflict: !!options.revokeConflict, pending: 0 }
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url()), method = request.method()
    if (url.origin !== origin || url.pathname.startsWith('/spatial/')) { state.unexpected.push({ path: url.pathname, method, reason: 'external or public geometry' }); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    const path = url.pathname.replace(/^\/api\/v1/, ''), header = request.headers().authorization
    const identity = header === `Bearer ${oldToken}` ? 'old' : header === `Bearer ${newToken}` ? 'new' : 'none'
    const projectId = url.searchParams.get('project_id')
    state.api.push({ path, method, identity, project_id: projectId, workpoint_id: url.searchParams.get('workpoint_id'), as_of: url.searchParams.get('as_of'), fact_cutoff: url.searchParams.get('fact_cutoff') })
    const reply = (data, status = 200, message = 'synthetic route-task replay') => route.fulfill({ status, contentType: 'application/json', headers: { 'Cache-Control': 'private, no-store' }, body: JSON.stringify({ code: status, data, message }) })
    const heldReply = async (data, gate, status = 200, message) => { state.pending++; try { if (gate) { gate.used++; await gate.promise } await reply(data, status, message) } catch { /* Real scope cancellation closes an obsolete synthetic request. */ } finally { state.pending-- } }
    if (path === '/auth/login' && method === 'POST') { const body = request.postDataJSON(); assert.deepEqual(body, { username: actor.username, password }); return reply({ access_token: newToken, user: { ...actor, role, project_ids: [owner.id] } }) }
    if (identity === 'none') { state.unexpected.push({ path, method, reason: 'undeclared session' }); return route.abort() }
    if (method === 'GET' && path === '/projects') return reply(identity === 'old' ? [owner, other] : [owner])
    if (method === 'GET' && path === '/warnings/inbox/messages') return reply({ items: [], unread: 0, total: 0, page: 1, page_size: 20 })
    if (method === 'GET' && (path === '/production-cockpit/summary' || path === '/production-cockpit/plans')) {
      assert.equal(projectId, other.id, 'The plan landing after switching projects must not retain the former owner scope')
      return path.endsWith('/summary') ? reply(null, 503, '合成计划暂不可用') : reply([])
    }
    if (path.startsWith('/spatial/') && method === 'GET') {
      if (!['project_manager', 'manager', 'admin'].includes(role) || projectId !== owner.id) { state.unexpected.push({ path, method, project_id: projectId, reason: 'route owner/role violated' }); return route.abort() }
      if (path === '/spatial/route') { const data = structuredClone(catalog); if (options.legacy) { delete data.catalog_id; delete data.asset_sha256 } return reply({ project_id: owner.id, catalog: data }) }
      if (options.legacy) { state.unexpected.push({ path, method, reason: 'legacy fixture must not request binding APIs' }); return route.abort() }
      if (path === '/spatial/overview') {
        assert.equal(url.searchParams.get('catalog_id'), catalog.catalog_id)
        const data = overview(state, identity, url, options)
        const gate = identity === 'old' ? (options.oldGate || (url.searchParams.get('as_of') === '2026-10-01' ? options.dateGate : null)) : null
        return heldReply(data, gate, state.failRead ? 503 : 200, state.failRead ? '合成任务读取暂不可用' : undefined)
      }
      if (path === '/spatial/tasks') return heldReply({ project_id: owner.id, items: optionsList }, identity === 'old' ? options.tasksGate : null)
    }
    if (path === '/spatial/bindings' && method === 'POST') {
      const body = request.postDataJSON(); state.posts.push({ type: 'create', ...body })
      assert.equal(identity, 'old'); assert.ok(['project_manager', 'manager', 'admin'].includes(role))
      assert.deepEqual(Object.keys(body).sort(), ['project_id', 'work_task_id', 'catalog_id', 'asset_sha256', 'source_sha256', 'marker_id', 'route_label', 'confirmation_note', 'location_confirmed'].sort())
      assert.equal(body.project_id, owner.id); assert.equal(body.catalog_id, catalog.catalog_id); assert.equal(body.asset_sha256, catalog.asset_sha256); assert.equal(body.source_sha256, catalog.source.sha256); assert.equal(body.location_confirmed, true)
      assert.ok(optionsList.some(task => task.id === body.work_task_id)); assert.ok(catalog.markers.some(marker => marker.id === body.marker_id)); assert.ok(body.route_label.trim() && body.confirmation_note.trim())
      if (state.createConflict) { state.createConflict = false; return reply(null, 409, '合成定位并发版本冲突') }
      const saved = binding(uid(506), body.work_task_id, catalog.markers.find(marker => marker.id === body.marker_id), { route_label: body.route_label, confirmation_note: body.confirmation_note })
      if (options.createGate) { options.createGate.used++; await options.createGate.promise }
      state.created = saved
      return reply(saved)
    }
    if (path === `/spatial/bindings/${uid(501)}/revoke` && method === 'POST') {
      const body = request.postDataJSON(); state.posts.push({ type: 'revoke', ...body }); assert.equal(identity, 'old'); assert.equal(body.project_id, owner.id); assert.ok(Number.isInteger(body.expected_version) && body.expected_version > 0 && body.reason.trim())
      if (state.revokeConflict) { state.revokeConflict = false; state.version = 2; return reply(null, 409, '合成定位修订已更新') }
      assert.equal(body.expected_version, state.version); state.revoked = true
      return reply(binding(uid(501), uid(401), catalog.markers[0], { status: 'revoked', active_slot: null, version: state.version + 1, revocation_reason: body.reason }))
    }
    // The exact destinations opened by this suite are also synthetic; no catch-all business success.
    if (method === 'GET' && path === '/workpoints') { assert.ok([owner.id, other.id].includes(projectId)); return reply(projectId === owner.id ? [{ id: uid(700), project_id: owner.id, name: '合成工点', code: 'SYN-WP', parent_id: null, is_active: true }] : []) }
    if (method === 'GET' && path === '/images') return reply({ items: [], total: 0, page: 1, page_size: 20 })
    if (method === 'GET' && path === '/images/uploaders') return reply([])
    if (method === 'GET' && path === '/p6/imports') return reply(plans.map(plan => ({ id: plan.import_id, project_id: owner.id, file_name: plan.file_name, xer_project_name: '合成计划', task_count: 1, aligned_count: 1, imported_at: '2026-10-01T12:00:00' })))
    const plan = plans.find(candidate => path === `/p6/imports/${candidate.import_id}` || path === `/p6/imports/${candidate.import_id}/risk`)
    if (method === 'GET' && plan && path === `/p6/imports/${plan.import_id}`) return reply({ id: plan.import_id, project_id: owner.id, file_name: plan.file_name, task_total: 1, aligned_total: 1, excluded_total: 0, task_count: 1, aligned_count: 1, xer_project_name: '合成固定计划', imported_at: '2026-10-01T12:00:00' })
    if (method === 'GET' && path === '/p6/tasks') { const selectedPlan = plans.find(candidate => candidate.import_id === url.searchParams.get('import_id')); assert.ok(selectedPlan); return reply({ items: [{ id: selectedPlan.p6_task_id, task_id: 'synthetic-source-task', task_code: selectedPlan.task_code, task_name: selectedPlan.task_name, wbs_path: 'SYNTHETIC', workpoint_id: uid(700), workpoint_name: '合成工点', align_method: 'manual', excluded: false, planned_start: null, planned_end: null, planned_duration_days: null, planned_quantity: null, quantity_unit: 'm', phys_complete_pct: null }] }) }
    if (method === 'GET' && path === '/p6/variance') return reply({ basis: 'actual_entries', items: [], notes: [], approved_logs_without_ledger: [], summary: { task_total: 1, aligned_total: 1, lagging_count: 0, no_data_count: 1, amounts: [] } })
    if (method === 'GET' && plan && path === `/p6/imports/${plan.import_id}/risk`) {
      assert.equal(projectId, owner.id); assert.equal(url.searchParams.get('p6_task_id'), plan.p6_task_id); assert.equal(url.searchParams.get('as_of'), '2026-10-02'); assert.equal(url.searchParams.get('fact_cutoff'), '2026-10-02T12:00:00')
      return reply({ project_id: owner.id, import_id: plan.import_id, p6_task_id: plan.p6_task_id, task_code: plan.task_code, task_name: plan.task_name, as_of: '2026-10-02', fact_cutoff: '2026-10-02T12:00:00', rule_version: 'synthetic-only', headline: '合成固定风险上下文已取得', severity: 'warning', reasons: [], actual: { target_quantity: null, net_quantity: null, unit: 'm', actual_percent: null, evidence_status: 'missing' }, authority: { criticality_basis: 'p6_export', is_critical: null, total_float_hours: null, free_float_hours: null, calendar_status: 'missing', plan_curve_status: 'unavailable', planned_percent_reference: null, percent_gap: null, impact_days: null, forecast_finish: null, plan_known_at_cutoff: true, source_verification: 'captured' }, successors: [], network: { has_cycle: false, truncated: false, unresolved_relation_count: 0 }, evidence_refs: { source_sha256: 'd'.repeat(64), data_date: null, source_row_number: null, entry_ids: [], mapping_ids: [plan.mapping_id], work_task_ids: [uid(401)], relation_ids: [] }, missing_inputs: ['合成计划曲线未取得'], manager_actions: [] })
    }
    if (method === 'GET' && path === '/issues') return reply([])
    if (method === 'GET' && path === '/issues/stats') return reply({ open: 0, dispatched: 0, rectifying: 0, resolved: 0, closed: 0, voided: 0, overdue: 0, total: 0 })
    if (method === 'GET' && path === '/issues/my-todo') return reply({ scope: 'synthetic', scope_note: '合成责任范围', total: 0, items: [] })
    if (method === 'GET' && path === '/issues/owners') return reply([])
    if (method === 'GET' && path === `/issues/${uid(800)}/history`) return reply([])
    if (method === 'GET' && path === `/issues/${uid(800)}`) return reply({ id: uid(800), project_id: owner.id, workpoint_id: uid(700), work_task_id: uid(401), title: '合成关联责任待办', category: null, responsibility: null, deadline: null, status: 'open', risk_level: 'high', overdue: false, control_measures: null, rectification_note: null, review_note: null, discovery_image_id: null, rectification_image_id: null, review_image_id: null, created_by: actor.id, created_at: '2026-10-02T12:00:00', version: 1, round: 1, owner_id: null, linked_warning_ids: [] })
    if (method === 'GET' && (path === '/daily-logs' || path === '/daily-logs/report-candidates')) return reply(path.endsWith('report-candidates') ? { candidates: [], total: 0, filled_today: 0, target_date: '2026-10-02', plan_week: null, plan_week_note: 'synthetic' } : { items: [], total: 0, page: 1, page_size: 20 })
    state.unexpected.push({ path, method, identity }); return route.abort()
  })
  const page = await context.newPage()
  page.on('pageerror', error => state.errors.push(safeText(error.message)))
  page.on('console', message => { if (state.console.length < 20) state.console.push({ type: message.type(), text: safeText(message.text()) }) })
  const s = { context, page, state, options }
  try { await page.goto(`${origin}/project-control/route`); if (role === 'technician') await page.waitForURL('**/dashboard'); else await page.getByRole('heading', { name: '线路空间总览', exact: true }).waitFor(); return s } catch (error) { error.session = s; throw error }
}
const panel = s => s.page.getByTestId('route-task-panel')
const pins = async s => JSON.parse(await s.page.getByTestId('route-scene-canvas').getAttribute('data-marker-states'))
async function screenshot(s, name) {
  const path = join(screenshotDir, `${name}.png`)
  const dialogOpen = await s.page.getByRole('dialog').count() > 0
  if (!dialogOpen) await s.page.evaluate(() => window.scrollTo(0, 0))
  // Fixed headers belong at the top of document captures; a modal belongs in
  // its actual viewport, rather than halfway through a stitched full page.
  await s.page.screenshot({ path, fullPage: !dialogOpen, animations: 'disabled', caret: 'hide' })
  s.state.screenshots.push(path)
}
async function ready(s) { await panel(s).getByText('当前定位 3 项 · 旧资料定位 1 项', { exact: true }).waitFor() }
async function selectTask(s) { await s.page.getByRole('list', { name: '资料点位列表' }).getByText(catalog.markers[0].name, { exact: true }).click(); await s.page.getByTestId(`route-task-${uid(501)}`).click(); await s.page.getByTestId('route-task-detail').getByText('合成任务甲', { exact: true }).waitFor() }
async function draftCreate(s, note = '合成现场明确核对依据') {
  await panel(s).getByRole('button', { name: '登记任务位置', exact: true }).click()
  const dialog = s.page.getByRole('dialog', { name: '登记任务位置', exact: true })
  const task = dialog.getByRole('combobox', { name: /^施工任务/ }); await task.waitFor(); assert.equal(await task.inputValue(), '', 'Never implicitly select the first task')
  await task.fill('合成完整列表末项任务'); await s.page.getByRole('option', { name: /合成完整列表末项任务/ }).click()
  if (!(await dialog.getByRole('combobox', { name: /^资料点位/ }).inputValue())) { await dialog.getByRole('combobox', { name: /^资料点位/ }).fill(catalog.markers[1].name); await s.page.getByRole('option', { name: /合成同桩号点乙/ }).click() }
  await dialog.getByRole('textbox', { name: /^线路编号或名称/ }).fill('合成位置核对线路')
  await dialog.getByRole('textbox', { name: /^位置业务依据/ }).fill(note)
  return dialog
}
async function rotate(s) { await s.page.evaluate(async ({ actor, password }) => { const root = document.getElementById('root'), key = Object.keys(root).find(key => key.startsWith('__reactContainer$')), stack = [root[key].stateNode.current]; while (stack.length) { const fiber = stack.pop(), value = fiber.memoizedProps?.value; if (value?.login && value?.logout && value.user?.id === actor.id) { await value.login(actor.username, password); return } if (fiber.sibling) stack.push(fiber.sibling); if (fiber.child) stack.push(fiber.child) } throw new Error('Synthetic actual AuthProvider not found') }, { actor, password }) }
async function switchOther(s) {
  await s.page.getByRole('combobox').filter({ hasText: owner.name }).click()
  await s.page.getByRole('option', { name: other.name, exact: true }).click()
  await s.page.waitForURL('**/project-control/plan')
  await s.page.getByRole('heading', { name: '周计划兑现', exact: true }).waitFor()
  await s.page.getByText('计划兑现数据暂不可用', { exact: true }).waitFor()
  await s.page.getByRole('combobox').filter({ hasText: other.name }).waitFor()
  assert.equal(await s.page.getByRole('heading', { name: '线路空间总览', exact: true }).count(), 0)
  assert.equal(await s.page.getByRole('button', { name: '线路空间总览', exact: true }).count(), 0)
  assert.equal(await s.page.getByTestId('route-scene-canvas').count(), 0)
  assert.equal(await panel(s).count(), 0)
  assert.equal(s.state.api.filter(call => call.path.startsWith('/spatial/') && call.project_id === other.id).length, 0)
}
async function test(name, options, execute) {
  let s
  try { s = await session(options); await execute(s); assert.deepEqual(s.state.unexpected, [], 'All business APIs must have an explicit synthetic mock'); assert.deepEqual(s.state.errors, [], 'Actual App runtime errors'); results.push({ name, passed: true, api: s.state.api, posts: s.state.posts, screenshots: s.state.screenshots }); console.log(`PASS ${name}`) }
  catch (error) { s ||= error.session; results.push({ name, passed: false, error: safeText(error.message), api: s?.state.api, posts: s?.state.posts, screenshots: s?.state.screenshots, unexpected: s?.state.unexpected, errors: s?.state.errors, console: s?.state.console, page: s ? { path: new URL(s.page.url()).pathname, summary: safeText(await s.page.locator('body').innerText().catch(() => '')), commits: (await s.page.evaluate(() => window.__routeTaskCommits || []).catch(() => [])).slice(-15) } : undefined }); console.log(`FAIL ${name}: ${safeText(error.message)}`) }
  finally { for (const gate of [options.oldGate, options.dateGate, options.tasksGate, options.createGate]) gate?.release(); if (s) await s.context.close() }
}

try {
  await test('01 点位精确ID与已有事实叠加，来源/单位不合计，旧资料不绘制', {}, async s => {
    await ready(s); assert.deepEqual(await pins(s), { 'synthetic-a': 'attention' }); await selectTask(s)
    const detail = s.page.getByTestId('route-task-detail'); await detail.getByText(/quantity：4 m（2 笔）/).waitFor(); await detail.getByText(/quantity：7 m3（1 笔）/).waitFor(); assert.ok(!(await detail.innerText()).includes('99999')); await detail.getByText('合成目标依据未配置', { exact: true }).waitFor()
    await screenshot(s, '01-desktop-task-detail')
    await panel(s).getByRole('button', { name: '旧资料定位（1）', exact: true }).click(); await s.page.getByTestId(`route-task-${uid(503)}`).click(); await detail.getByText(/原定位可核对，不叠加到当前线路/).waitFor(); assert.deepEqual(await pins(s), { 'synthetic-a': 'attention' })
    assert.equal(s.state.api.filter(item => item.path === '/spatial/tasks').length, 0, 'Read-only overview does not prefetch manage options')
  })
  await test('02 完整任务末项可选，未勾核对零写入，同桩号不猜点位', { role: 'project_manager' }, async s => {
    await ready(s); const dialog = await draftCreate(s); await dialog.getByRole('button', { name: '确认位置参考', exact: true }).click(); await dialog.getByText(/请明确选择点位和施工任务/).waitFor(); assert.equal(s.state.posts.length, 0)
    await dialog.getByRole('checkbox', { name: '位置已核对', exact: true }).check(); await dialog.getByRole('button', { name: '确认位置参考', exact: true }).click(); await dialog.waitFor({ state: 'hidden' }); await panel(s).getByText('当前定位 4 项 · 旧资料定位 1 项', { exact: true }).waitFor()
    assert.equal(s.state.posts[0].work_task_id, uid(406)); assert.equal(s.state.posts[0].marker_id, catalog.markers[1].id); assert.equal((await pins(s))['synthetic-b'], 'no_open_alert')
  })
  await test('03 409确认保留依据和核对勾选，只在明确重提交后创建', { createConflict: true }, async s => {
    await ready(s); const dialog = await draftCreate(s, '合成并发后仍保留依据'); await dialog.getByRole('checkbox', { name: '位置已核对', exact: true }).check(); await dialog.getByRole('button', { name: '确认位置参考', exact: true }).click(); await dialog.getByText(/输入已保留，请刷新最新版本/).waitFor(); await ready(s)
    assert.equal(await dialog.getByRole('textbox', { name: /^位置业务依据/ }).inputValue(), '合成并发后仍保留依据'); assert.equal(await dialog.getByRole('checkbox', { name: '位置已核对', exact: true }).isChecked(), true); assert.equal(s.state.posts.length, 1)
    await dialog.getByRole('button', { name: '确认位置参考', exact: true }).click(); await dialog.waitFor({ state: 'hidden' }); assert.equal(s.state.posts.length, 2)
  })
  await test('04 CAS撤销409保留原因，刷新修订后重提交，不改原任务事实', { revokeConflict: true }, async s => {
    await ready(s); await selectTask(s); await s.page.getByTestId('route-task-detail').getByRole('button', { name: '撤销位置参考', exact: true }).click(); const dialog = s.page.getByRole('dialog', { name: '撤销位置参考', exact: true }); await dialog.getByRole('textbox', { name: /^撤销原因/ }).fill('合成换位前撤销依据'); await dialog.getByRole('button', { name: '确认撤销', exact: true }).click(); await dialog.getByText(/输入已保留，请刷新最新版本/).waitFor(); await dialog.getByText('当前定位修订：2', { exact: true }).waitFor()
    assert.equal(await dialog.getByRole('textbox', { name: /^撤销原因/ }).inputValue(), '合成换位前撤销依据'); await dialog.getByRole('button', { name: '确认撤销', exact: true }).click(); await dialog.waitFor({ state: 'hidden' }); await panel(s).getByText('当前定位 2 项 · 旧资料定位 1 项', { exact: true }).waitFor(); assert.deepEqual(s.state.posts.map(item => item.expected_version), [1, 2]); assert.equal((await pins(s))['synthetic-a'], 'evidence_gap')
  })
  await test('05 刷新失败清空旧任务和pin，保留暂不可用与刷新入口', {}, async s => {
    await ready(s); await selectTask(s); s.state.failRead = true; await panel(s).getByRole('button', { name: '刷新', exact: true }).click(); await panel(s).getByText(/任务事实暂不可用：合成任务读取暂不可用/).waitFor(); assert.deepEqual(await pins(s), {}); assert.equal(await s.page.getByTestId('route-task-detail').count(), 0)
    s.state.failRead = false; await panel(s).getByRole('button', { name: '刷新', exact: true }).click(); await ready(s)
  })
  await test('06 跨项目迟到响应不恢复且其他项目零空间请求', { oldGate: deferred() }, async s => {
    await until(() => s.options.oldGate.used > 0, 'Old overview must be held'); await switchOther(s); s.options.oldGate.release(); await until(() => s.state.pending === 0, 'Obsolete read must settle'); assert.equal(await s.page.getByTestId('route-scene').count(), 0); assert.equal(await panel(s).count(), 0)
    assert.equal(s.state.api.filter(item => item.path.startsWith('/spatial/') && item.project_id === other.id).length, 0)
  })
  await test('07 同账号新token首帧隔离与迟到响应抑制', { oldGate: deferred() }, async s => {
    await until(() => s.options.oldGate.used > 0, 'Old overview must be held'); await rotate(s); await panel(s).getByText('当前定位 0 项 · 旧资料定位 0 项', { exact: true }).waitFor(); s.options.oldGate.release(); await until(() => s.state.pending === 0, 'Old credential read must settle'); assert.deepEqual(await pins(s), {})
    const commits = await s.page.evaluate(() => window.__routeTaskCommits.filter(commit => commit.session === 'new')); assert.ok(commits.length); assert.ok(commits.every(commit => !commit.old_fact && commit.pins === '{}' && !commit.draft), 'New session commits must never contain old task facts, pins, or draft')
  })
  await test('08 会话变化关闭草稿，迟到任务选项不恢复', { tasksGate: deferred() }, async s => {
    await ready(s); await selectTask(s); assert.deepEqual(await pins(s), { 'synthetic-a': 'attention' }); await panel(s).getByRole('button', { name: '登记任务位置', exact: true }).click(); await until(() => s.options.tasksGate.used > 0, 'Task options must be held'); await rotate(s); await panel(s).getByText('当前定位 0 项 · 旧资料定位 0 项', { exact: true }).waitFor(); s.options.tasksGate.release(); await until(() => s.state.pending === 0, 'Old task options must settle'); assert.equal(await s.page.getByRole('dialog').count(), 0); assert.equal(s.state.posts.length, 0)
    const commits = await s.page.evaluate(() => window.__routeTaskCommits.filter(commit => commit.session === 'new')); assert.ok(commits.length); assert.ok(commits.every(commit => !commit.old_fact && commit.pins === '{}' && !commit.draft), 'Even the first new-session commit must hide previously displayed facts, pins and draft')
  })
  await test('09 日期变化即时隐藏旧context/pin，旧日期晚到不覆盖新截点', { dateGate: deferred(), dateChange: true }, async s => {
    await ready(s); await selectTask(s); await panel(s).getByLabel('施工实绩截至', { exact: true }).fill('2026-10-01'); await until(() => s.options.dateGate.used > 0, 'Old date read must be held'); assert.deepEqual(await pins(s), {}); assert.equal(await s.page.getByTestId('route-task-detail').count(), 0)
    await panel(s).getByLabel('施工实绩截至', { exact: true }).fill('2026-10-03'); await ready(s); await s.page.getByTestId(`route-task-${uid(501)}`).click(); await s.page.getByTestId('route-task-detail').getByText('合成新日期任务甲', { exact: true }).waitFor(); s.options.dateGate.release(); await until(() => s.state.pending === 0, 'Former date read must settle'); await s.page.getByTestId('route-task-detail').getByText('合成新日期任务甲', { exact: true }).waitFor()
  })
  await test('10 已确认多个P6映射逐项深链，固定版本作业日期与事实截点', {}, async s => {
    await ready(s); await selectTask(s); const detail = s.page.getByTestId('route-task-detail'); await detail.getByRole('button', { name: '研判 SYN-P6-1', exact: true }).waitFor(); await detail.getByRole('button', { name: '研判 SYN-P6-2', exact: true }).click(); await s.page.getByText('合成固定风险上下文已取得', { exact: true }).waitFor(); const url = new URL(s.page.url()); assert.equal(url.pathname, '/project-control/plan/p6'); assert.equal(url.searchParams.get('import_id'), plans[1].import_id); assert.equal(url.searchParams.get('risk_task_id'), plans[1].p6_task_id); assert.equal(url.searchParams.get('as_of'), '2026-10-02'); assert.equal(url.searchParams.get('fact_cutoff'), '2026-10-02T12:00:00')
  })
  await test('11 点位到任务再进入工点证据，入口含义与实际过滤一致', {}, async s => {
    await ready(s); await selectTask(s); await s.page.getByTestId('route-task-detail').getByRole('button', { name: '工点现场证据', exact: true }).click(); await s.page.waitForURL('**/images?workpoint_id=*'); await until(() => s.state.api.some(item => item.path === '/images'), 'Image destination must use its API'); assert.equal(new URL(s.page.url()).searchParams.get('workpoint_id'), uid(700)); assert.ok(s.state.api.some(item => item.path === '/images' && item.workpoint_id === uid(700)))
  })
  await test('12 点位任务责任待办深链打开同项目事项', {}, async s => {
    await ready(s); await selectTask(s); await s.page.getByTestId('route-task-detail').getByRole('button', { name: '继续处置', exact: true }).click(); await s.page.waitForURL('**/issues?issue_id=*'); await s.page.getByRole('dialog').getByText('合成关联责任待办', { exact: true }).waitFor(); assert.equal(new URL(s.page.url()).searchParams.get('issue_id'), uid(800)); assert.ok(s.state.api.some(item => item.path === `/issues/${uid(800)}`))
  })
  await test('13 旧fixture元信息未获取，线路可读且零新空间业务API', { legacy: true }, async s => {
    await s.page.getByText(/资料目录或资产摘要信息未取得/).waitFor(); assert.equal(await panel(s).count(), 0); assert.equal(s.state.api.filter(item => item.path.startsWith('/spatial/') && item.path !== '/spatial/route').length, 0)
  })
  await test('14 错项目回包无事实无pin，不用空列表伪装成功', { wrongProject: true }, async s => {
    await panel(s).getByText(/点位任务与当前项目、资料或事实截点不一致/).waitFor(); assert.deepEqual(await pins(s), {}); assert.equal(await s.page.getByTestId('route-task-detail').count(), 0)
  })
  await test('15 390px点位任务与确认表单无横向溢出', { mobile: true }, async s => {
    await ready(s); await selectTask(s); const bounds = await panel(s).evaluate(element => ({ left: element.getBoundingClientRect().left, right: element.getBoundingClientRect().right, width: innerWidth, overflow: document.documentElement.scrollWidth - innerWidth })); assert.ok(bounds.left >= -1 && bounds.right <= bounds.width + 1 && bounds.overflow <= 1, JSON.stringify(bounds))
    await screenshot(s, '15-mobile-task-detail')
    const dialog = await draftCreate(s); const inside = await dialog.evaluate(element => ({ width: element.clientWidth, scroll: element.scrollWidth, left: element.getBoundingClientRect().left, right: element.getBoundingClientRect().right, viewport: innerWidth })); assert.ok(inside.scroll <= inside.width + 1 && inside.left >= 0 && inside.right <= inside.viewport, JSON.stringify(inside)); await screenshot(s, '15-mobile-position-confirmation')
  })
  await test('16 无线路入口权限角色无空间API或面板', { role: 'technician' }, async s => { assert.equal(await panel(s).count(), 0); assert.equal(s.state.api.filter(item => item.path.startsWith('/spatial/')).length, 0) })
} finally { await browser.close() }
console.log(JSON.stringify({ mode: 'actual-app-synthetic-all-api-mock', origin, screenshotDir, passed: results.filter(result => result.passed).length, total: results.length, results }, null, 2))
if (results.some(result => !result.passed)) process.exitCode = 1
