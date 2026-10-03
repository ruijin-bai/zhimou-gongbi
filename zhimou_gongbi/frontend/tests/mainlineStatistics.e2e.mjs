/** Independent shared-statistics UI replay: synthetic APIs only; no env/proxy/backend. */
import assert from 'node:assert/strict'
import { createServer } from 'vite'
import react from '@vitejs/plugin-react'
import { chromium } from 'playwright'

const port = Number(process.env.STATISTICS_UI_PORT || 3935)
const server = await createServer({ root: process.cwd(), configFile: false, envFile: false, plugins: [react()],
  define: { 'import.meta.env.VITE_API_BASE_URL': JSON.stringify('/api/v1') },
  optimizeDeps: { include: ['echarts', 'echarts-for-react'] },
  server: { host: '127.0.0.1', port, strictPort: true, open: false }, logLevel: 'error' })
await server.listen()
const base = `http://127.0.0.1:${port}`, origin = new URL(base).origin
const browser = await chromium.launch()
const a = { id: 'statistics-project-a', name: '共享统计合成项目 A', code: 'SA', is_active: true, status: 'active' }
const b = { ...a, id: 'statistics-project-b', name: '共享统计合成项目 B', code: 'SB' }
const user = { id: 'statistics-admin', username: 'statistics-admin', full_name: '统计合成管理人', role: 'admin', project_ids: [a.id, b.id] }
const workpoints = [{ id: 'statistics-wp-a', project_id: a.id, name: '合成施工部位 A', code: 'WA', node_type: 'subdivision', children: [] }, { id: 'statistics-wp-b', project_id: a.id, name: '合成施工部位 B', code: 'WB', node_type: 'subdivision', children: [] }]
const money = [{ currency: 'USD', source_kind: 'synthetic', amount: 32 }, { currency: 'USD', source_kind: 'real_capture', amount: 4 }, { currency: 'EUR', source_kind: 'demo', amount: 20 }]
const counts = { real_capture: 0, demo: 1, synthetic: 2, legacy_unknown: 1 }
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r }); return { promise, resolve, used: false } }
const results = []
function assetData(pid, cutoff = '', dateTo = '') {
  const quantity = cutoff && cutoff < '2026-09-24' ? 5 : 8
  const amount = quantity * 4
  const records = [
    { id: `statistics-log-${pid}`, date: '2026-09-22', workpoint_id: workpoints[0].id, workpoint_name: pid === b.id ? 'B项目当前施工记录' : '合成已入账记录', crew: '合成班组', quantity_done: quantity, quantity_unit: 'm³', daily_output_value: amount, currency: 'USD', source_kind: 'synthetic', field_values: {} },
    { id: 'statistics-demo-log', date: '2026-09-23', workpoint_id: workpoints[1].id, workpoint_name: '演示单位与币种独立记录', quantity_done: 2, quantity_unit: 'm²', daily_output_value: 20, currency: 'EUR', source_kind: 'demo', field_values: {} },
    { id: 'statistics-zero-log', date: '2026-09-24', workpoint_id: workpoints[0].id, workpoint_name: '已知零记录', quantity_done: 0, quantity_unit: 'm³', daily_output_value: 0, currency: 'USD', source_kind: 'synthetic', field_values: {} },
    { id: 'statistics-legacy-log', date: '2026-09-24', workpoint_id: workpoints[0].id, workpoint_name: '旧批准未入账记录', quantity_done: null, quantity_unit: null, daily_output_value: null, currency: null, source_kind: 'legacy_unknown', field_values: {} },
  ].filter(row => !dateTo || row.date <= dateTo)
  return { basis: 'actual_entries', summary: { approved_log_count: records.length, workpoint_count: 2 }, quality: { evidence_coverage_rate: null, structured_coverage_rate: null }, ledger: { amounts: [{ ...money[0], amount }, ...money.slice(1)], entries_without_price: 1, approved_logs_without_ledger: [{ id: 'statistics-legacy-log', source_kind: 'legacy_unknown', reason: 'task_unbound' }] }, metrics: [{ key: 'quantity-task-a', label: '任务A净量 · 合成测试', unit: 'm³', value: quantity, aggregation: 'sum', sample_count: 1 }, { key: 'quantity-task-b', label: '任务B净量 · 演示', unit: 'm²', value: 2, aggregation: 'sum', sample_count: 1 }], fields: [], records }
}
function taskItems(pid, cutoff = '', asOf = '') {
  const quantity = cutoff && cutoff < '2026-09-24' ? 5 : 8
  const historical = cutoff && cutoff < '2026-09-25'
  const plan = { mapping_id: 'statistics-map', p6_task_id: 'statistics-p6', import_id: 'statistics-import', task_code: 'STAT-01', task_name: '合成P6作业', allocation_ratio: 0.5, file_name: '合成批次.xer', version_number: 2 }
  const common = { project_id: pid, workpoint_id: workpoints[0].id, status: 'open', source_kind: 'synthetic', metric_code: 'quantity', unit: 'm³', target_quantity: 100, evidence: { daily_log_count: 2, image_count: 1, has_evidence: true }, todos: [], data_gaps: [], report_hint: '合成已发布实绩；未批准数量不入账。' }
  const items = [
    { ...common, work_task_id: 'statistics-task-a', process_code: 'FILL', process_name: pid === b.id ? 'B项目当前任务' : '合成填筑任务', plans: historical ? [plan] : [], pricing: { unit_price: historical ? 4 : 6, currency: 'USD', basis: historical ? '历史计价依据 V1' : '当前计价依据 V2' }, actual_total: null, actuals: [{ metric_code: 'quantity', unit: 'm³', source_kind: 'synthetic', net_quantity: quantity, entry_count: 3 }, { metric_code: 'quantity', unit: 'm³', source_kind: 'real_capture', net_quantity: 1, entry_count: 1 }] },
    { ...common, work_task_id: 'statistics-task-unknown', process_code: 'UNKNOWN', process_name: '未配置目标及价格任务', unit: null, target_quantity: null, actual_total: null, actuals: [], pricing: { unit_price: null, currency: null, basis: null }, plans: [], evidence: { daily_log_count: 0, image_count: 0, has_evidence: false }, data_gaps: ['任务没有目标量：无法计算完成率', '计价依据缺失，金额未知'] },
    { ...common, work_task_id: 'statistics-task-zero', process_code: 'ZERO', process_name: '已发布零实绩任务', actual_total: 0, actuals: [{ metric_code: 'quantity', unit: 'm³', source_kind: 'demo', net_quantity: 0, entry_count: 1 }], pricing: { unit_price: 0, currency: 'EUR', basis: '合成零单价依据' }, plans: [] },
  ]
  if (asOf && asOf < '2026-09-22') for (const item of items) { item.actuals = []; item.actual_total = null }
  else if (asOf && asOf < '2026-09-24') { items[0].actuals = items[0].actuals.filter(row => row.source_kind === 'synthetic'); items[2].actuals = []; items[2].actual_total = null }
  return items
}
function trendData(pid, sameName = false, withTotal = false) {
  if (sameName) return [
    { date: '2026-09-22', progress: 20, workpoint_id: 'wp-distinct-a', workpoint_name: '同名施工部位 · USD · synthetic', currency: 'USD', source_kind: 'synthetic' },
    { date: '2026-09-23', progress: 32, workpoint_id: 'wp-distinct-a', workpoint_name: '同名施工部位 · USD · synthetic', currency: 'USD', source_kind: 'synthetic' },
    { date: '2026-09-22', progress: 12, workpoint_id: 'wp-distinct-b', workpoint_name: '同名施工部位 · USD · synthetic', currency: 'USD', source_kind: 'synthetic' },
    { date: '2026-09-23', progress: 16, workpoint_id: 'wp-distinct-b', workpoint_name: '同名施工部位 · USD · synthetic', currency: 'USD', source_kind: 'synthetic' },
  ]
  const name = pid === b.id ? 'B项目部位' : '合成部位'
  const items = [
    { date: '2026-09-22', progress: 20, workpoint_id: 'wp-a', workpoint_name: `${name} · USD · synthetic`, currency: 'USD', source_kind: 'synthetic' },
    { date: '2026-09-23', progress: 32, workpoint_id: 'wp-a', workpoint_name: `${name} · USD · synthetic`, currency: 'USD', source_kind: 'synthetic' },
    { date: '2026-09-22', progress: 0, workpoint_id: 'wp-a', workpoint_name: `${name} · USD · real_capture`, currency: 'USD', source_kind: 'real_capture' },
    { date: '2026-09-23', progress: null, workpoint_id: 'wp-a', workpoint_name: `${name} · USD · real_capture`, currency: 'USD', source_kind: 'real_capture' },
    { date: '2026-09-22', progress: 20, workpoint_id: 'wp-b', workpoint_name: `${name} · EUR · demo`, currency: 'EUR', source_kind: 'demo' },
    { date: '2026-09-23', progress: 20, workpoint_id: 'wp-b', workpoint_name: `${name} · EUR · demo`, currency: 'EUR', source_kind: 'demo' },
  ]
  if (withTotal) items.push({ date: '2026-09-22', progress: 20, workpoint_name: '项目合计 · USD · synthetic', currency: 'USD', source_kind: 'synthetic' }, { date: '2026-09-23', progress: 32, workpoint_name: '项目合计 · USD · synthetic', currency: 'USD', source_kind: 'synthetic' })
  return items
}
async function session(options = {}) {
  const context = await browser.newContext({ serviceWorkers: 'block', viewport: { width: options.mobile ? 390 : 1440, height: options.mobile ? 844 : 1000 }, timezoneId: 'Africa/Lagos' })
  await context.addInitScript(({ user, pid, origin }) => { if (location.origin === origin) { localStorage.setItem('token', 'synthetic-statistics-token'); localStorage.setItem('user', JSON.stringify(user)); localStorage.setItem('currentProjectId', pid) } }, { user, pid: a.id, origin })
  const state = { reads: [], writes: [], errors: [], external: [], fail: options.fail || [], gates: options.gates || {}, options }
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), path = url.pathname.replace(/^\/api\/v1/, ''), method = req.method(), pid = url.searchParams.get('project_id') || a.id
    if (url.origin !== origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    state.reads.push({ path, query: url.search, pid, method })
    let held = false
    const reply = async data => { await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'synthetic statistics', data }) }); if (held) state.gates[path].delivered = true }
    if (method !== 'GET') { state.writes.push(path); return route.fulfill({ status: 422, contentType: 'application/json', body: JSON.stringify({ code: 422, message: 'Synthetic read-only statistics replay' }) }) }
    const cutoff = url.searchParams.get('fact_cutoff') || '', dateTo = url.searchParams.get('date_to') || '', asOf = url.searchParams.get('as_of') || ''
    const response = path === '/data-assets/overview' ? assetData(pid, cutoff, dateTo) : path === '/ledger/task-center' ? taskItems(pid, cutoff, asOf) : null
    const gate = state.gates[path]
    if (gate && !gate.used && pid === a.id && (!gate.cutoff || cutoff === gate.cutoff)) { held = true; gate.used = true; await gate.promise }
    if (state.fail.includes(path)) return route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ code: 503, message: '合成统计取数失败' }) })
    if (path === '/projects') return reply([a, b])
    if (path === '/workpoints' || path === '/workpoints/tree') return reply(workpoints)
    if (path === '/warnings' || path === '/warnings/inbox/messages') return reply({ items: [], total: 0, unread: 0 })
    if (path === '/dashboard/kpi') return reply({ active_workpoints: pid === b.id ? 7 : 2, today_personnel: 4, total_images: 2, total_workpoints: 10 })
    if (path === '/dashboard/pilot-metrics') return reply({ sample_size: 0, days: 90, note: '合成样本；不代表真实试点。' })
    if (path === '/dashboard/multi-project-summary') return reply([a, b].map(p => ({ project_id: p.id, name: p.name, code: p.code, total_daily_logs: 5, submitted_daily_logs: 4, submission_rate: 80, active_workpoints: 2, total_images: 1, total_output_value: options.zeroSummary ? 0 : null, currency: options.zeroSummary ? 'USD' : null, amounts: options.zeroSummary ? [{ currency: 'USD', source_kind: 'synthetic', amount: 0 }] : money })))
    if (path === '/dashboard/progress-trend') return reply({ items: options.emptyTrend ? [] : trendData(pid, options.sameName, options.withTotal), basis: 'actual_entries', as_of: '2026-09-23', fact_cutoff: '2026-09-24T00:00:00' })
    if (path === '/data-assets/overview') return reply(response)
    if (path === '/ledger/task-center') return reply({ project_id: pid, as_of: url.searchParams.get('as_of'), fact_cutoff: cutoff, items: response, summary: { task_count: 3, with_actual: 2, without_actual: 1, without_evidence: 1, with_todos: 0 }, notes: ['实绩只统计已发布账本行，未批准不计入。', '待办显示当前处置状态；日期截点只约束实绩和计划关联。'] })
    if (path === '/ledger/tasks') return reply({ items: taskItems(pid).map(t => ({ id: t.work_task_id, ...t, unit_price: t.pricing.unit_price, currency: t.pricing.currency, price_basis: t.pricing.basis })) })
    if (path === '/daily-logs/verification-summary') return reply({ total: 4, intact: 3, tampered: 1, unsigned: 0, coverage_percent: 75 })
    if (path === '/provenance/summary') return reply({ scope: 'current_project', daily_logs: counts, site_images: counts, total: { daily_logs: 4, site_images: 4 }, real_totals: { daily_logs: 0, site_images: 0 }, caveats: ['合成与演示不计入真实成效。'] })
    return reply({ items: [], total: 0 })
  })
  const page = await context.newPage(); page.setDefaultTimeout(10000); page.on('pageerror', e => state.errors.push(e.message))
  return { page, state, context }
}
async function executive(s) { await s.page.goto(`${base}/dashboard`); await s.page.getByText('项目数据与 AI 使用记录', { exact: true }).click(); await s.page.getByText('累计产值趋势', { exact: true }).waitFor() }
async function assets(s) { await s.page.goto(`${base}/project-control/ledger`); await s.page.getByRole('table').waitFor() }
async function tasks(s) { await s.page.goto(`${base}/project-control/ledger?view=tasks`); await s.page.getByRole('button', { name: '核对任务', exact: true }).first().waitFor() }
async function switchProject(s) { await s.page.getByRole('combobox').first().click(); await s.page.getByRole('option', { name: b.name, exact: true }).click() }
async function waitHeld(s, path) {
  const until = Date.now() + 10000
  while (!s.state.gates[path].used && Date.now() < until) await new Promise(resolve => setTimeout(resolve, 10))
  assert.equal(s.state.gates[path].used, true, `expected an actual held ${path} request`)
}
async function releaseHeld(s, path) {
  s.state.gates[path].resolve()
  const until = Date.now() + 10000
  while (!s.state.gates[path].delivered && Date.now() < until) await new Promise(resolve => setTimeout(resolve, 10))
  assert.equal(s.state.gates[path].delivered, true, `expected actual delivery of the late ${path} response`)
  await s.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
}
async function selectCurrency(s, currency) {
  await s.page.getByRole('combobox', { name: /^币种(?:\s|$)/ }).click()
  await s.page.getByRole('option', { name: currency, exact: true }).click()
  await s.page.getByRole('listbox').waitFor({ state: 'hidden' })
  await s.page.waitForFunction(async currency => { const echarts = await import('/node_modules/.vite/deps/echarts.js'); return echarts.getInstanceByDom(document.querySelector('.echarts-for-react'))?.getOption().yAxis[0].name === currency }, currency)
}
async function chartOption(s) {
  await s.page.locator('.echarts-for-react canvas').waitFor()
  return s.page.evaluate(async () => {
    const echarts = await import('/node_modules/.vite/deps/echarts.js')
    return echarts.getInstanceByDom(document.querySelector('.echarts-for-react'))?.getOption()
  })
}
async function caseRun(name, options, fn) {
  const s = await session(options)
  try { await fn(s); assert.deepEqual(s.state.errors, [], 'browser errors'); assert.deepEqual(s.state.external, [], 'external requests'); assert.deepEqual(s.state.writes, [], 'unexpected write'); results.push({ name, passed: true }) }
  catch (error) { results.push({ name, passed: false, error: error.message }); console.error(`FAIL ${name}: ${error.message.split('\n')[0]}`) }
  finally { for (const gate of Object.values(s.state.gates)) gate.resolve(); await s.context.close() }
}
try {
  await caseRun('Executive null scalar retains per-currency/source groups', {}, async s => {
    await executive(s); await s.page.getByText(/32 USD.*合成测试/).first().waitFor()
    const block = s.page.getByText('累计产值', { exact: true }).first().locator('..')
    assert.match(await block.innerText(), /—/); assert.match(await block.innerText(), /32 USD.*合成测试/); assert.match(await block.innerText(), /20 EUR.*演示/); assert.doesNotMatch(await s.page.locator('main').innerText(), /产值来自日报结构化字段/)
  })
  await caseRun('Executive known zero is not null', { zeroSummary: true }, async s => {
    await executive(s); const block = s.page.getByText('累计产值', { exact: true }).first().locator('..'); await s.page.waitForFunction(() => document.querySelector('main').innerText.includes('0 USD')); assert.match(await block.innerText(), /0/); assert.doesNotMatch(await block.innerText(), /—/)
  })
  await caseRun('Trend currency/source lines and null versus zero', {}, async s => {
    await executive(s); const option = await chartOption(s); assert.equal(option.series.length, 2); assert.ok(option.series.some(row => row.name.includes('合成测试') && row.data[1] === 32)); assert.ok(option.series.some(row => row.name.includes('现场采集') && row.data[0] === 0 && row.data[1] === null)); await selectCurrency(s, 'EUR'); const eur = await chartOption(s); assert.equal(eur.series.length, 1, 'currency switch must remove all previous-currency series'); assert.ok(eur.series[0].name.includes('演示')); assert.equal(eur.yAxis[0].name, 'EUR'); await selectCurrency(s, 'USD'); const usd = await chartOption(s); assert.equal(usd.series.length, 2); assert.ok(usd.series.every(row => row.name.includes('USD'))); assert.ok(usd.series.some(row => row.data[1] === null))
  })
  await caseRun('Same-name workpoints retain separate chart lines', { sameName: true }, async s => {
    await executive(s); const option = await chartOption(s); assert.equal(option.series.length, 2, 'same label must not drop a distinct workpoint'); assert.deepEqual(option.series.map(row => row.data).sort((a, b) => a[0] - b[0]), [[12, 16], [20, 32]]); assert.equal(new Set(option.series.map(row => row.name)).size, 2); assert.ok(option.series.some(row => row.name.includes('同名部位1'))); assert.ok(option.series.some(row => row.name.includes('同名部位2')))
  })
  await caseRun('Project total is separate and visually thicker than workpoint lines', { withTotal: true }, async s => {
    await executive(s); const option = await chartOption(s); assert.equal(option.series.length, 3); const total = option.series.find(row => row.name.startsWith('项目合计')); assert.ok(total); assert.deepEqual(total.data, [20, 32]); assert.equal(total.lineStyle.width, 3); assert.ok(option.series.filter(row => !row.name.startsWith('项目合计')).every(row => row.lineStyle.width === 2))
  })
  await caseRun('Empty trend honestly names missing ledger basis', { emptyTrend: true }, async s => {
    await executive(s); await s.page.getByText(/尚无.*实绩账本|没有.*已入账|暂无.*入账/).first().waitFor(); assert.doesNotMatch(await s.page.locator('main').innerText(), /需要至少一份已审核日报|累计产值取自日报的结构化字段/)
  })
  await caseRun('Assets quantity/amount/source groups, zero/null, legacy and missing-price', {}, async s => {
    await assets(s); await s.page.getByRole('cell', { name: '合成已入账记录', exact: true }).waitFor(); const text = await s.page.locator('main').innerText(); assert.match(text, /32 USD/); assert.match(text, /20 EUR/); assert.match(text, /完整金额未知/); assert.match(text, /不计入数量或产值/); const zero = s.page.getByRole('row').filter({ hasText: '已知零记录' }); assert.match(await zero.innerText(), /0 USD/); assert.match(await zero.innerText(), /0 m³/); const unknown = s.page.getByRole('row').filter({ hasText: '旧批准未入账记录' }); assert.match(await unknown.innerText(), /待核/); assert.doesNotMatch(await unknown.innerText(), /0 USD/); assert.doesNotMatch(text, /¥/)
  })
  await caseRun('Assets dates and fact cutoff are distinct query axes', {}, async s => {
    await assets(s); await s.page.getByLabel('开始日期', { exact: true }).fill('2026-09-21'); await s.page.getByLabel('结束日期', { exact: true }).fill('2026-09-23'); await s.page.getByLabel('已知事实截至（UTC）', { exact: true }).fill('2026-09-23'); await s.page.getByRole('row').filter({ hasText: '合成已入账记录' }).waitFor(); await s.page.waitForFunction(() => document.querySelector('main').innerText.includes('20 USD')); const request = s.state.reads.filter(r => r.path === '/data-assets/overview').at(-1); const query = new URLSearchParams(request.query); assert.equal(query.get('date_from'), '2026-09-21'); assert.equal(query.get('date_to'), '2026-09-23'); assert.equal(query.get('fact_cutoff'), '2026-09-23'); assert.match(await s.page.getByRole('row').filter({ hasText: '合成已入账记录' }).innerText(), /5 m³/)
  })
  await caseRun('Assets stale cutoff response cannot replace newer facts', { gates: { '/data-assets/overview': Object.assign(deferred(), { cutoff: '2026-09-23' }) } }, async s => {
    await assets(s); await s.page.getByLabel('已知事实截至（UTC）', { exact: true }).fill('2026-09-23'); await waitHeld(s, '/data-assets/overview'); await s.page.waitForFunction(() => document.querySelector('main').innerText.includes('刷新中')); await s.page.getByLabel('已知事实截至（UTC）', { exact: true }).fill('2026-09-24'); await s.page.getByRole('row').filter({ hasText: '合成已入账记录' }).waitFor(); await releaseHeld(s, '/data-assets/overview'); assert.match(await s.page.getByRole('row').filter({ hasText: '合成已入账记录' }).innerText(), /8 m³/)
  })
  await caseRun('Assets stale project response cannot cross project', { gates: { '/data-assets/overview': deferred() } }, async s => {
    await s.page.goto(`${base}/project-control/ledger`); await waitHeld(s, '/data-assets/overview'); await switchProject(s); await s.page.getByRole('cell', { name: 'B项目当前施工记录', exact: true }).waitFor(); await releaseHeld(s, '/data-assets/overview'); assert.equal(await s.page.getByRole('cell', { name: '合成已入账记录', exact: true }).count(), 0)
  })
  await caseRun('Tasks source groups and unknown versus known zero', {}, async s => {
    await tasks(s); await s.page.getByRole('button', { name: '核对任务', exact: true }).first().click(); const dialog = s.page.getByRole('dialog'); assert.match(await dialog.innerText(), /8 m³/); assert.match(await dialog.innerText(), /1 m³/); assert.match(await dialog.innerText(), /合成测试/); assert.match(await dialog.innerText(), /现场采集/); await dialog.getByRole('button', { name: '返回清单', exact: true }).click(); await s.page.getByRole('button', { name: '核对任务', exact: true }).nth(1).click(); assert.match(await dialog.innerText(), /尚未配置目标量/); assert.match(await dialog.innerText(), /尚无确认单价/); assert.match(await dialog.innerText(), /未知值不显示为零/); await dialog.getByRole('button', { name: '返回清单', exact: true }).click(); await s.page.getByRole('button', { name: '核对任务', exact: true }).nth(2).click(); assert.match(await dialog.innerText(), /0 m³/); assert.match(await dialog.innerText(), /0 EUR/)
  })
  await caseRun('Task historical cutoff preserves old pricing and P6 mapping', {}, async s => {
    await tasks(s); await s.page.getByLabel('已知事实截至（UTC）', { exact: true }).fill('2026-09-23'); await s.page.getByRole('button', { name: '核对任务', exact: true }).first().click(); const text = await s.page.getByRole('dialog').innerText(); assert.match(text, /5 m³/); assert.match(text, /4 USD/); assert.match(text, /历史计价依据 V1/); assert.match(text, /STAT-01.*分配 50%/); const request = s.state.reads.filter(r => r.path === '/ledger/task-center').at(-1); assert.equal(new URLSearchParams(request.query).get('fact_cutoff'), '2026-09-23')
  })
  await caseRun('Task occurrence date and publication cutoff remain separate axes', {}, async s => {
    await tasks(s); await s.page.getByLabel('施工实绩截至', { exact: true }).fill('2026-09-22'); await s.page.getByRole('button', { name: '核对任务', exact: true }).first().waitFor(); await s.page.getByLabel('已知事实截至（UTC）', { exact: true }).fill('2026-09-23'); await s.page.getByRole('button', { name: '核对任务', exact: true }).first().click(); const query = new URLSearchParams(s.state.reads.filter(r => r.path === '/ledger/task-center').at(-1).query); assert.equal(query.get('as_of'), '2026-09-22'); assert.equal(query.get('fact_cutoff'), '2026-09-23'); assert.match(await s.page.getByRole('dialog').innerText(), /5 m³/); await s.page.getByRole('dialog').getByRole('button', { name: '返回清单', exact: true }).click(); await s.page.getByLabel('施工实绩截至', { exact: true }).fill('2026-09-21'); await s.page.getByRole('button', { name: '核对任务', exact: true }).first().click(); assert.match(await s.page.getByRole('dialog').innerText(), /尚无已发布实绩；未知值不显示为零/)
  })
  await caseRun('Task new record carries occurrence date and exact task', {}, async s => {
    await tasks(s); await s.page.getByLabel('施工实绩截至', { exact: true }).fill('2026-09-22'); await s.page.getByRole('button', { name: '核对任务', exact: true }).first().waitFor(); await s.page.getByLabel('已知事实截至（UTC）', { exact: true }).fill('2026-09-23'); await s.page.getByRole('button', { name: '记录本任务', exact: true }).first().click(); await s.page.waitForURL('**/daily-logs/new?**'); const url = new URL(s.page.url()); assert.equal(url.searchParams.get('date'), '2026-09-22'); assert.equal(url.searchParams.get('project_id'), a.id); assert.equal(url.searchParams.get('workpoint'), workpoints[0].id); assert.equal(url.searchParams.get('work_task_id'), 'statistics-task-a')
  })
  await caseRun('Task stale project response cannot cross project', { gates: { '/ledger/task-center': deferred() } }, async s => {
    await s.page.goto(`${base}/project-control/ledger?view=tasks`); await waitHeld(s, '/ledger/task-center'); await switchProject(s); await s.page.getByRole('tab', { name: '施工任务核对', exact: true }).click(); await s.page.getByText('B项目当前任务', { exact: true }).waitFor(); await releaseHeld(s, '/ledger/task-center'); assert.equal(await s.page.getByText('合成填筑任务', { exact: true }).count(), 0)
  })
  await caseRun('Executive late old project KPI/trend cannot replace new scope', { gates: { '/dashboard/kpi': deferred(), '/dashboard/progress-trend': deferred() } }, async s => {
    await executive(s); await waitHeld(s, '/dashboard/kpi'); await waitHeld(s, '/dashboard/progress-trend'); await switchProject(s); await s.page.getByText('项目数据与 AI 使用记录', { exact: true }).click(); await s.page.getByLabel('币种', { exact: true }).waitFor(); const block = s.page.getByText('在建分项', { exact: true }).first().locator('..'); assert.match(await block.innerText(), /7/); await releaseHeld(s, '/dashboard/kpi'); await releaseHeld(s, '/dashboard/progress-trend'); assert.match(await block.innerText(), /7/); assert.ok((await chartOption(s)).series.every(row => row.name.includes('B项目部位')))
  })
  for (const path of ['/data-assets/overview', '/ledger/task-center', '/dashboard/progress-trend']) await caseRun(`Read failure ${path} is explicit and not zero`, { fail: [path] }, async s => {
    if (path === '/data-assets/overview') { await s.page.goto(`${base}/project-control/ledger`); await s.page.getByText('合成统计取数失败', { exact: true }).waitFor() }
    else if (path === '/ledger/task-center') { await s.page.goto(`${base}/project-control/ledger?view=tasks`); await s.page.getByText('合成统计取数失败', { exact: true }).waitFor() }
    else { await executive(s); await s.page.getByText('趋势取数失败', { exact: true }).waitFor() }
  })
  for (const view of ['executive', 'assets', 'tasks']) await caseRun(`390px ${view} preserves groups without page overflow`, { mobile: true }, async s => {
    if (view === 'executive') { await executive(s); await s.page.getByLabel('币种', { exact: true }).waitFor() }
    if (view === 'assets') { await assets(s); await s.page.getByRole('cell', { name: '合成已入账记录', exact: true }).waitFor() }
    if (view === 'tasks') { await tasks(s); await s.page.getByRole('button', { name: '核对任务', exact: true }).first().click() }
    assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= 390), 'whole-page horizontal overflow')
  })
  console.log(JSON.stringify({ port, env_file: false, api_mocked: true, groups_passed: results.filter(r => r.passed).length, groups_failed: results.filter(r => !r.passed).length, results }, null, 2))
  if (results.some(r => !r.passed)) process.exitCode = 1
} finally { await browser.close(); await server.close() }
