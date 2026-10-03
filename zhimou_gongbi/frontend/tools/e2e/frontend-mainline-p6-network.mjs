import fs from 'node:fs'
import path from 'node:path'
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
const base = process.env.ZHIMOU_UI_TEST_BASE || 'http://127.0.0.1:3947'
const target = new URL(base)
if (!['127.0.0.1', 'localhost'].includes(target.hostname) || target.port !== '3947') throw new Error('Only isolated port 3947 permitted')
const out = path.resolve('output/playwright/mainline/p6-network-tests')
fs.mkdirSync(out, { recursive: true })
const selection = process.env.ZHIMOU_UI_TEST_CASES ? new Set(process.env.ZHIMOU_UI_TEST_CASES.split(',')) : null
const results = { mode: 'real-app-synthetic-all-api', port: 3947, started_at: new Date().toISOString(), cases: [] }
const browser = await chromium.launch()
const sessions = new Set()
const a = { id: 'syn-a', code: 'SYN-A', name: '隔离项目 A', is_active: true, status: 'active' }
const b = { ...a, id: 'syn-b', code: 'SYN-B', name: '隔离项目 B' }
const imp = (id = 'imp-a') => ({ id, file_name: id === 'imp-a' ? '合成计划A.xer' : '合成计划B.xer', xer_project_name: '合成计划', task_count: 2, aligned_count: 0, task_total: 2, aligned_total: 0, excluded_total: 0, imported_at: '2026-10-01T10:00:00' })
const task = (id = 'internal-1', external = 'source-1') => ({ id, task_id: external, task_code: 'A' + external.slice(-1), task_name: id === 'internal-1' ? '合成基坑开挖' : '合成主体施工', wbs_path: '主体 / 基坑', planned_start: '2026-10-01', planned_end: '2026-10-10', planned_duration_days: null, planned_quantity: 50, quantity_unit: 'm³', phys_complete_pct: null, workpoint_id: null, workpoint_name: null, align_method: 'none', align_confidence: null, excluded: false })
const row = (line, fields, values) => ({ line_number: line, table_row_number: line, field_names: fields, raw_values: values, fields: Object.fromEntries(fields.map((f, i) => [f, values[i]])), raw_line: '%R\t' + values.join('\t') })
const nTask = (id = 'internal-1') => ({ ...task(id, id === 'internal-1' ? 'source-1' : 'source-2'), calendar_id: 'c12', planned_duration_hours: '48.000000', source_snapshot: { sha256: 'a'.repeat(64), source: 'xer_import', captured_at: '2026-10-01T10:00:00', row: row(3, ['task_id', 'target_start_date'], [id, '2026-10-01 07:30:15.000+02:00']) }, criticality: { basis: 'p6_export', is_critical: true, total_float_hours: '12.0', free_float_hours: null, remaining_duration_hours: null, source_verification: 'captured', potential_conflict: true, note: '合成导出字段' } })
const relation = (type = 'FS', extra = {}) => ({ id: 'r-' + type, source_row_number: 9, predecessor_task_id: 'internal-1', successor_task_id: 'internal-2', predecessor_source_id: 'source-1', successor_source_id: 'source-2', relation_type: type, relation_type_raw: 'PR_' + type, lag_hours: '-12.500000', lag_raw: '-12.5', parse_status: 'resolved', reasons: [], captured_at: '2026-10-01T10:00:00', raw_fields: row(9, ['pred_type', 'lag_hr_cnt', 'custom'], ['PR_' + type, '-12.5', '完整额外出处']), ...extra })
const network = (id = 'imp-a', selected = 'internal-1', project = 'syn-a') => ({ project_id: project, import_id: id, sha256: 'a'.repeat(64), source_status: 'captured', metadata: { source: 'xer_import', captured_at: '2026-10-01T10:00:00', network_status: 'resolved', calendar_status: 'raw_only', relation_rows: 1, calendar_rows: 1 }, selected_task: selected ? nTask(selected) : null, tasks: [nTask(), nTask('internal-2')], task_total: 2, tasks_truncated: false, relations: [relation()], relation_total: 1, relations_truncated: false, calendars: [{ id: 'cal', source_calendar_id: 'c12', name: id === 'imp-a' ? '合成12小时日历A' : '合成12小时日历B', day_hours: '12.000000', week_hours: '72.000000', month_hours: null, year_hours: null, calendar_data_raw: '(CalendarData(12h;Sunday=off;exception=2026-10-01:off))', parse_status: 'raw_only', reasons: ['calendar_worktimes_not_decoded'], raw_fields: { rows: [row(13, ['clndr_id', 'clndr_data'], ['c12', '(CalendarData(12h;Sunday=off;exception=2026-10-01:off))'])] }, captured_at: '2026-10-01T10:00:00' }], downstream: { basis: 'bounded_topology', items: [nTask('internal-2')], limit: 200, truncated: false, has_cycle: false, impact_days: null, critical_path: null }, notes: ['只读取合成出处，不代表真实排程结果。'] })
const variance = (id = 'imp-a') => ({ project_id: 'syn-a', as_of: '2026-10-01', basis: 'actual_entries', import: imp(id), summary: { task_total: 2, aligned_total: 0, excluded_total: 0, lagging_count: 0, on_track_count: 0, ahead_count: 0, no_data_count: 2, planned_value_total: null, actual_value_total: null, amounts: [{ currency: 'USD', source_kind: 'synthetic', amount: 100 }, { currency: 'NGN', source_kind: 'demo', amount: 20 }] }, items: [{ ...task(), p6_task_id: 'internal-1', import_id: id, actual_basis: 'actual_entries', planned_percent_basis: 'date_linear_reference', planned_quantity: null, planned_quantity_reference: 50, actual_quantity: null, quantity_gap: null, planned_percent: 10, actual_percent: null, percent_gap: null, percent_gap_reference: null, planned_finish: '2026-10-10', forecast_finish: null, schedule_gap_days: null, planned_value: null, actual_value: null, value_gap: null, currency: null, amounts: [], actual_groups: [], mappings: [], status: 'no_data', note: '未确认计量任务映射，日期线性位置只作参考，不以零代替未知。' }], approved_logs_without_ledger: [{ id: 'legacy-log', source_kind: 'legacy_unknown', reason: 'task_unbound' }], notes: ['当前口径为任务账本；日期线性百分比为参考。'] })
const gate = () => { let release; const promise = new Promise(resolve => { release = resolve }); return { promise, release } }
async function arrived(g) { let timeout; try { await Promise.race([g.promise, new Promise((_, reject) => { timeout = setTimeout(() => reject(new Error('Synthetic request absent')), 12000) })]) } finally { clearTimeout(timeout) } }
async function session(options = {}) {
  const context = await browser.newContext({ viewport: { width: options.phone ? 390 : 1440, height: options.phone ? 844 : 1000 }, timezoneId: 'Africa/Lagos' })
  const user = { id: 'syn-user', username: 'synthetic-p6', full_name: '合成用户', role: options.role || 'admin', project_id: a.id }
  await context.addInitScript(({ user }) => { localStorage.setItem('token', 'synthetic-ui-token'); localStorage.setItem('user', JSON.stringify(user)); localStorage.setItem('currentProjectId', 'syn-a') }, { user })
  const state = { requests: [], writes: [], errors: [], external: [], holds: [] }
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), p = url.pathname.replace('/api/v1', ''), method = req.method()
    if (url.origin !== target.origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    state.requests.push({ path: p, method, params: Object.fromEntries(url.searchParams), body: req.postData() })
    const json = data => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, data, message: '合成隔离接收器' }) })
    const fail = message => route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ code: 500, message }) })
    if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) { state.writes.push({ path: p, method, body: req.postData() }); if (!options.allowWrites) return route.abort() }
    if (options.handler && await options.handler({ route, req, url, p, method, state, json, fail })) return
    if (p === '/projects') return json([a, b])
    if (p === '/p6/imports') return json(options.twoImports ? [imp(), imp('imp-b')] : [imp(url.searchParams.get('project_id') === 'syn-b' ? 'imp-b' : 'imp-a')])
    if (p === '/p6/tasks') return json({ items: [task(), task('internal-2', 'source-2')] })
    if (p === '/p6/variance') return json(variance(url.searchParams.get('import_id')))
    if (p.endsWith('/network')) return json(network(p.split('/')[3], url.searchParams.get('p6_task_id') || undefined, url.searchParams.get('project_id')))
    if (p.startsWith('/p6/imports/')) return json(imp(p.split('/')[3]))
    if (p === '/workpoints' || p === '/workpoints/tree') return json([])
    if (p === '/daily-logs/status-counts') return json({})
    return json({ items: [], total: 0 })
  })
  const page = await context.newPage(); page.setDefaultTimeout(12000); page.on('pageerror', error => state.errors.push(error.message))
  const s = { context, page, state, options }; sessions.add(s); return s
}
async function open(s) { await s.page.goto(`${base}/project-control/plan/p6`); await s.page.getByRole('heading', { name: 'P6 进度偏差', exact: true }).waitFor(); await s.page.getByRole('button', { name: '核对详情', exact: true }).waitFor() }
async function baseline(s) { await s.page.getByRole('tab', { name: /^计划版本与分项参考/ }).click(); await s.page.getByRole('button', { name: '关系与日历', exact: true }).first().waitFor() }
async function sourceDialog(s) { await baseline(s); await s.page.getByRole('button', { name: '关系与日历', exact: true }).first().click(); await s.page.getByRole('dialog').getByText('原行已保存', { exact: true }).waitFor() }
async function overflow(s) { const d = await s.page.evaluate(() => ({ width: innerWidth, scroll: document.documentElement.scrollWidth })); assert.ok(d.scroll <= d.width + 1, JSON.stringify(d)) }
async function check(name, fn) {
  if (selection && !selection.has(name)) return
  const prior = new Set(sessions)
  try {
    await fn()
    for (const s of sessions) if (!prior.has(s)) { assert.deepEqual(s.state.errors, []); if (!s.options.allowWrites) assert.deepEqual(s.state.writes, []); await s.page.screenshot({ path: path.join(out, name + '.png'), animations: 'disabled' }) }
    results.cases.push({ id: name, passed: true }); console.log('[PASS] ' + name)
  } catch (error) {
    results.cases.push({ id: name, passed: false, error: error.stack }); console.log('[FAIL] ' + name + ': ' + error.message)
    for (const s of sessions) if (!prior.has(s)) { await s.page.screenshot({ path: path.join(out, name + '-failure.png') }).catch(() => {}); fs.writeFileSync(path.join(out, name + '-failure-dom.txt'), await s.page.locator('body').innerText().catch(() => '')) }
  } finally { for (const s of [...sessions]) if (!prior.has(s)) { s.state.holds.forEach(release => release()); await s.context.close(); sessions.delete(s) } }
}
try {
  await check('raw-negative-lag-12h-calendar-criticality-strictmode', async () => {
    const s = await session(); await open(s); await sourceDialog(s)
    const d = s.page.getByRole('dialog')
    await d.getByText('原计划工期：48 小时', { exact: true }).waitFor()
    await d.getByText('源文件每日小时：12 小时 · 每周小时：72 小时', { exact: true }).waitFor()
    assert.ok((await d.innerText()).includes('lag：-12.5 小时'))
    await d.getByText(/导出关键标记与总浮时可能冲突/).waitFor()
    await d.getByRole('button', { name: '查看原始记录', exact: true }).click()
    assert.ok((await d.getByLabel('查看原始记录 9').inputValue()).includes('完整额外出处'))
    await d.getByRole('button', { name: '查看日历工作时段与例外日原文', exact: true }).click()
    assert.ok((await d.getByLabel('查看日历工作时段与例外日原文 13').inputValue()).includes('exception=2026-10-01:off'))
    assert.ok(!(await d.innerText()).includes('6 天'))
    assert.equal(s.state.requests.find(r => r.path.endsWith('/network')).params.p6_task_id, 'internal-1')
  })
  await check('all-four-types-unknown-endpoint-cycle-and-truncation', async () => {
    const s = await session({ handler: async ({ p, url, json }) => { if (!p.endsWith('/network')) return false; const data = network('imp-a', url.searchParams.get('p6_task_id')); data.relations = ['FS','SS','FF','SF'].map(type => relation(type)); data.relations.push(relation(null, { id: 'unknown', predecessor_task_id: null, relation_type_raw: 'UNKNOWN', lag_hours: null, reasons: ['unknown_relation_type', 'unresolved_predecessor', 'missing_lag', 'duplicate_relation'] })); data.downstream.has_cycle = true; data.downstream.truncated = true; await json(data); return true } })
    await open(s); await sourceDialog(s)
    const text = await s.page.getByRole('dialog').innerText()
    for (const label of ['FS（完成 → 开始）','SS（开始 → 开始）','FF（完成 → 完成）','SF（开始 → 完成）','关系类型未识别','前置作业未在本批次定位','未记录 lag 小时','包含关系循环','达到 200 项上限']) assert.ok(text.includes(label), label)
  })
  await check('legacy-provenance-no-fabricated-network', async () => {
    const s = await session({ handler: async ({ p, url, json }) => { if (!p.endsWith('/network')) return false; const data = network('imp-a', url.searchParams.get('p6_task_id')); data.metadata = null; data.source_status = 'legacy_unknown'; data.relations = []; data.calendars = []; data.selected_task.source_snapshot = null; data.selected_task.planned_duration_hours = null; data.downstream.items = []; await json(data); return true } })
    await open(s); await baseline(s); await s.page.getByRole('button', { name: '关系与日历', exact: true }).first().click()
    const d = s.page.getByRole('dialog'); await d.getByText(/历史批次未保存关系与日历原行/).waitFor()
    assert.equal(await d.getByText('原行已保存', { exact: true }).count(), 0)
    await d.getByText('原计划工期：未记录', { exact: true }).waitFor()
    assert.equal(s.state.writes.length, 0)
  })
  await check('source-get-failure-retry-is-not-empty', async () => {
    let failSource = true
    const s = await session({ handler: async ({ p, url, json, fail }) => { if (!p.endsWith('/network')) return false; if (failSource) await fail('合成来源故障'); else await json(network('imp-a', url.searchParams.get('p6_task_id'))); return true } })
    await open(s); await baseline(s); await s.page.getByRole('button', { name: '关系与日历', exact: true }).first().click()
    await s.page.getByRole('dialog').getByText('合成来源故障', { exact: true }).waitFor()
    failSource = false; await s.page.getByRole('button', { name: '重试出处', exact: true }).click(); await s.page.getByRole('dialog').getByText('原行已保存', { exact: true }).waitFor()
  })
  await check('late-network-response-cannot-enter-new-import', async () => {
    const hold = gate(), started = gate()
    const s = await session({ twoImports: true, handler: async ({ p, url, json }) => { if (!p.endsWith('/network')) return false; const id = p.split('/')[3]; if (id === 'imp-a') { started.release(); await hold.promise }; await json(network(id, url.searchParams.get('p6_task_id'))); return true } })
    s.state.holds.push(hold.release)
    await open(s); await baseline(s); await s.page.getByRole('button', { name: '关系与日历', exact: true }).first().click(); await arrived(started)
    await s.page.getByRole('button', { name: '返回计划', exact: true }).click()
    await s.page.getByRole('combobox', { name: '查看基线版本', exact: true }).click(); await s.page.getByRole('option', { name: '合成计划B.xer', exact: true }).click()
    await s.page.getByRole('button', { name: '关系与日历', exact: true }).first().click(); await s.page.getByRole('dialog').getByText('合成12小时日历B · c12', { exact: true }).waitFor()
    hold.release(); await s.page.getByRole('dialog').getByRole('button', { name: '查看作业时间与原行', exact: true }).click()
    assert.equal(await s.page.getByRole('dialog').getByText('合成12小时日历A · c12', { exact: true }).count(), 0)
  })
  await check('ledger-source-currency-reference-and-cutoff-contract', async () => {
    const s = await session(); await open(s)
    const body = await s.page.locator('body').innerText(); assert.ok(!/[¥￥]|人民币|万元|120/.test(body))
    const groups = s.page.getByRole('list', { name: 'P6 实际金额分组' }); assert.equal(await groups.locator('li').count(), 2); assert.ok((await groups.innerText()).includes('USD · 合成/测试数据 · 100')); assert.ok((await groups.innerText()).includes('NGN · 演示数据 · 20'))
    await s.page.getByLabel('已知事实截止日（UTC）', { exact: true }).fill('2026-09-30')
    await s.page.getByRole('button', { name: '核对详情', exact: true }).waitFor()
    assert.equal(s.state.requests.filter(r => r.path === '/p6/variance').at(-1).params.fact_cutoff, '2026-09-30')
    await s.page.getByRole('button', { name: '核对详情', exact: true }).click()
    const d = s.page.getByRole('dialog'); await d.getByText('日期线性位置 10.0%（参考，非计划曲线）', { exact: true }).waitFor()
    assert.ok(!(await d.innerText()).includes('差异 0'))
    await d.getByText(/无完整排程依据|未取得完整排程依据/).waitFor()
  })
  await check('old-variance-basis-is-not-authoritative-actuals', async () => {
    const s = await session({ handler: async ({ p, json }) => { if (p !== '/p6/variance') return false; const data = variance(); delete data.basis; data.items[0].actual_quantity = 999999; await json(data); return true } })
    await s.page.goto(`${base}/project-control/plan/p6`); await s.page.getByText(/未取得计量任务账本口径/).waitFor()
    assert.equal(await s.page.getByText('999,999', { exact: false }).count(), 0)
  })
  await check('project-manager-readonly-and-internal-alignment-id', async () => {
    const readonly = await session({ role: 'project_manager' }); await open(readonly); await baseline(readonly)
    assert.equal(await readonly.page.getByRole('button', { name: '导入 .xer', exact: true }).count(), 0)
    assert.equal(await readonly.page.getByRole('button', { name: '保存对齐', exact: true }).isEnabled(), false)
    for (const checkbox of await readonly.page.getByRole('checkbox').all()) assert.equal(await checkbox.isEnabled(), false)
    const s = await session({ allowWrites: true, handler: async ({ p, method, json }) => { if (p !== '/p6/alignments' || method !== 'POST') return false; await json({ updated: 1, failed: [] }); return true } })
    await open(s); await baseline(s)
    await s.page.getByRole('row').filter({ hasText: '合成基坑开挖' }).getByRole('checkbox').check()
    await s.page.getByRole('button', { name: '保存对齐（1）', exact: true }).click()
    await s.page.getByRole('button', { name: '保存对齐', exact: true }).waitFor()
    assert.equal(s.state.writes.length, 1)
    const body = JSON.parse(s.state.writes[0].body); assert.equal(body.items[0].task_id, 'internal-1'); assert.equal(body.items[0].excluded, true)
  })
  await check('explicit-import-query-keeps-source-version', async () => {
    const s = await session({ twoImports: true })
    await s.page.goto(`${base}/project-control/plan/p6?import_id=imp-b`)
    await s.page.getByRole('button', { name: '核对详情', exact: true }).waitFor()
    await s.page.getByText('当前计划版本：合成计划B.xer', { exact: true }).waitFor()
    for (const request of s.state.requests.filter(r => ['/p6/tasks', '/p6/variance'].includes(r.path))) assert.equal(request.params.import_id, 'imp-b')
    await sourceDialog(s)
    await s.page.getByRole('dialog').getByText('合成12小时日历B · c12', { exact: true }).waitFor()
    assert.ok(s.state.requests.filter(r => r.path.endsWith('/network')).every(r => r.path === '/p6/imports/imp-b/network'))
  })
  await check('missing-import-query-never-falls-back-to-latest', async () => {
    const s = await session({ twoImports: true })
    await s.page.goto(`${base}/project-control/plan/p6?import_id=missing-version`)
    await s.page.getByText(/指定计划版本不存在或不属于当前项目，未改用最新版本/).waitFor()
    assert.equal(s.state.requests.filter(r => ['/p6/tasks', '/p6/variance'].includes(r.path)).length, 0)
    assert.equal(await s.page.getByRole('button', { name: '核对详情', exact: true }).count(), 0)
    await s.page.getByRole('button', { name: '选择其他版本', exact: true }).click()
    await s.page.getByRole('combobox', { name: '查看基线版本', exact: true }).click()
    await s.page.getByRole('option', { name: '合成计划A.xer', exact: true }).click()
    await s.page.getByRole('button', { name: '关系与日历', exact: true }).first().waitFor()
    assert.equal(new URL(s.page.url()).searchParams.get('import_id'), 'imp-a')
    assert.ok(s.state.requests.filter(r => ['/p6/tasks', '/p6/variance'].includes(r.path)).every(r => r.params.import_id === 'imp-a'))
  })
  await check('phone390-detail-raw-source-and-gaps-no-overflow', async () => {
    const s = await session({ phone: true }); await open(s); await overflow(s)
    await s.page.getByRole('button', { name: '核对详情', exact: true }).click(); await s.page.getByRole('dialog').getByText('原行已保存', { exact: true }).waitFor(); await overflow(s)
    await s.page.getByRole('dialog').getByRole('button', { name: '查看日历工作时段与例外日原文', exact: true }).click(); await overflow(s)
  })
} finally { results.finished_at = new Date().toISOString(); results.passed = results.cases.filter(c => c.passed).length; results.failed = results.cases.filter(c => !c.passed).length; fs.writeFileSync(path.join(out, 'results.json'), JSON.stringify(results, null, 2)); await browser.close() }
console.log(`${results.passed}/${results.cases.length} passed`)
if (results.failed) process.exitCode = 1
