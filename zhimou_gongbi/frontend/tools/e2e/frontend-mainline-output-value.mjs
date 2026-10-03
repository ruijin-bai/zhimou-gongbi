import fs from 'node:fs'
import path from 'node:path'
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const base = process.env.ZHIMOU_UI_TEST_BASE || 'http://127.0.0.1:3927'
const target = new URL(base)
if (!['127.0.0.1', 'localhost'].includes(target.hostname) || target.port !== '3927') throw new Error('Only isolated port 3927 is permitted')
const out = path.resolve('output/playwright/mainline/output-value-tests')
fs.mkdirSync(out, { recursive: true })
const selection = process.env.ZHIMOU_UI_TEST_CASES ? new Set(process.env.ZHIMOU_UI_TEST_CASES.split(',')) : null
const results = { mode: 'real-app-synthetic-transport', port: 3927, started_at: new Date().toISOString(), cases: [] }
const browser = await chromium.launch()
const sessions = new Set()
const projectA = { id: 'syn-a', code: 'SYN-A', name: '隔离项目 A', status: 'active', is_active: true, daily_log_count: 1 }
const projectB = { ...projectA, id: 'syn-b', code: 'SYN-B', name: '隔离项目 B', daily_log_count: 0 }
const group = (currency, source_kind, amount) => ({ currency, source_kind, amount })
const metric = (source_kind = 'real_capture', unit = 'm³', net_quantity = '10.000') => ({ work_task_id: 'synthetic-task-quantity', metric_code: 'quantity', source_kind, unit, net_quantity, entry_count: 1 })
const item = (id = 'syn-wp', name = '合成任务分项') => ({ id, name, node_type: 'subdivision', hierarchy_level: 2, contract_value: 100000, completed_value: null, quantity_done: null, quantity_unit: 'm³', currency: null, amounts: [], actuals: [], source_kinds: [], entries_without_price: 0, progress_percent: null })
const payload = () => ({ total_output_value: 100000, total_completed_value: null, overall_progress: null, currency: null, amounts: [], basis: 'actual_entries', as_of: null, fact_cutoff: null, workpoint_count: 1, total_workpoint_count: 1, hidden_empty_count: 0, items: [item()], approved_logs_without_ledger: [], notes: ['合成隔离验收数据，不代表实际项目成效。'] })
const gate = () => { let release; const promise = new Promise(resolve => { release = resolve }); return { promise, release } }
async function arrived(g) { let timeout; try { await Promise.race([g.promise, new Promise((_, reject) => { timeout = setTimeout(() => reject(new Error('Expected synthetic request absent')), 12000) })]) } finally { clearTimeout(timeout) } }
async function session(options = {}) {
  const context = await browser.newContext({ viewport: { width: options.phone ? 390 : 1440, height: options.phone ? 844 : 960 }, timezoneId: 'Africa/Lagos' })
  const user = { id: 'syn-user', username: 'synthetic-admin', full_name: '隔离验收用户', role: 'admin', project_id: projectA.id }
  await context.addInitScript(({ user }) => { localStorage.setItem('token', 'synthetic-ui-token'); localStorage.setItem('user', JSON.stringify(user)); localStorage.setItem('currentProjectId', 'syn-a') }, { user })
  const state = { requests: [], writes: [], errors: [], external: [], holds: [], data: options.data || payload() }
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), p = url.pathname.replace('/api/v1', ''), method = req.method()
    if (url.origin !== target.origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    state.requests.push({ path: p, method, params: Object.fromEntries(url.searchParams) })
    if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) { state.writes.push({ path: p, method }); return route.abort() }
    const json = data => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, data, message: '合成只读接收器' }) })
    const fail = message => route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ code: 500, message }) })
    if (options.handler && await options.handler({ route, req, url, p, method, state, json, fail })) return
    if (p === '/projects') return json([projectA, projectB])
    if (p === '/workpoints/output-value-summary') return json(state.data)
    if (p === '/workpoints' || p === '/workpoints/tree') return json([])
    if (p.startsWith('/workpoints/')) return json({ ...item(), project_id: 'syn-a', children: [] })
    if (p === '/daily-logs/status-counts') return json({})
    if (p === '/daily-logs' || p === '/images') return json({ items: [], total: 0, page: 1, page_size: 25 })
    if (p.startsWith('/daily-logs/') && !p.includes('readiness')) return json({ id: 'syn-old-log', project_id: 'syn-a', workpoint_id: 'syn-wp', date: '2026-10-01', status: 'submitted', version: 1, revision_number: 1, crew: null, process: '合成历史记录', quantity_done: 10, quantity_unit: 'm³', images: [], field_values: {}, source_kind: 'legacy_unknown' })
    if (p === '/data-assets/overview') return json({ records: [], fields: [], metrics: [], summary: {}, quality: {} })
    if (p.includes('verification-summary')) return json({ total: 0, intact: 0, unsigned: 0, tampered: 0, coverage_percent: null })
    if (p.includes('by-daily-log')) return json({ items: [] })
    return json({ items: [], total: 0 })
  })
  const page = await context.newPage(); page.setDefaultTimeout(10000); page.on('pageerror', error => state.errors.push(error.message))
  const s = { context, page, state }; sessions.add(s); return s
}
async function open(s, query = '') { await s.page.goto(`${base}/project-control/progress-value${query}`); await s.page.getByRole('heading', { name: '已入账金额', exact: true }).waitFor() }
async function overflow(s) { const d = await s.page.evaluate(() => ({ width: innerWidth, scroll: document.documentElement.scrollWidth })); assert.ok(d.scroll <= d.width + 1, `Page overflow: ${JSON.stringify(d)}`) }
async function check(name, fn) {
  if (selection && !selection.has(name)) return
  const before = new Set(sessions)
  try {
    await fn()
    for (const s of sessions) if (!before.has(s)) { assert.deepEqual(s.state.errors, [], 'No runtime errors'); assert.deepEqual(s.state.writes, [], 'No API writes'); await s.page.screenshot({ path: path.join(out, `${name}.png`), animations: 'disabled' }) }
    results.cases.push({ id: name, passed: true }); console.log(`[PASS] ${name}`)
  } catch (error) {
    results.cases.push({ id: name, passed: false, error: error.stack }); console.log(`[FAIL] ${name}: ${error.message}`)
    for (const s of sessions) if (!before.has(s)) { await s.page.screenshot({ path: path.join(out, `${name}-failure.png`), animations: 'disabled' }).catch(() => {}); fs.writeFileSync(path.join(out, `${name}-failure-dom.txt`), await s.page.locator('body').innerText().catch(() => '')) }
  } finally { for (const s of [...sessions]) if (!before.has(s)) { for (const release of s.state.holds) release(); await s.context.close(); sessions.delete(s) } }
}
try {
  await check('currency-source-groups-never-cross-sum-or-contract-ratio', async () => {
    const data = payload(); data.amounts = [group('NGN', 'real_capture', '500.00'), group('USD', 'real_capture', '200.00'), group('NGN', 'demo', '700.00'), group('NGN', 'legacy_unknown', '300.00'), group('NGN', 'synthetic', '400.00')]
    data.items[0].amounts = data.amounts; data.items[0].actuals = [metric()]
    const s = await session({ data }); await open(s)
    const amounts = s.page.getByRole('list', { name: '项目账本金额分组' })
    assert.equal(await amounts.locator('li').count(), 5)
    for (const word of ['NGN', 'USD', '真实现场采集', '演示数据', '来源未知', '合成/测试数据', '500.00', '200.00', '700.00', '300.00', '400.00']) assert.ok(await amounts.getByText(word, { exact: true }).count() > 0, `Missing ${word}`)
    const body = await s.page.locator('body').innerText(); assert.ok(!/人民币|万元|产值 \/ 合同|参考占比|2,100\.00|\d+%/.test(body))
    await s.page.getByRole('button', { name: '清单金额参考与口径说明', exact: true }).click()
    await s.page.getByText('末级清单金额合计：100,000.00 · 币种待核', { exact: true }).waitFor()
    assert.equal(s.state.requests.filter(r => r.path.includes('weekly-value')).length, 0)
    assert.equal(s.state.requests.find(r => r.path === '/workpoints/output-value-summary').params.include_empty, 'true')
  })
  await check('null-amount-with-historical-record-is-not-zero-or-no-construction', async () => {
    const data = payload(); data.total_output_value = null; data.approved_logs_without_ledger = [{ id: 'syn-old-log', source_kind: 'legacy_unknown', reason: 'task_unbound' }]
    const s = await session({ data }); await open(s)
    await s.page.getByRole('heading', { name: '历史资料未归入实绩账本', exact: true }).waitFor()
    await s.page.getByText('尚未关联计量任务', { exact: true }).waitFor()
    const body = await s.page.locator('body').innerText(); assert.ok(!/无施工|0\.00|合同产值|自动汇集/.test(body))
    await s.page.getByRole('button', { name: '查看未入账日报 syn-old-log', exact: true }).click()
    await s.page.waitForURL('**/daily-logs/syn-old-log?from=*')
    assert.ok(decodeURIComponent(s.page.url()).includes('/project-control/progress-value'))
  })
  await check('reversal-zero-and-negative-amount-remain-explicit-values', async () => {
    const data = payload(); data.amounts = [group('NGN', 'real_capture', '0.00'), group('USD', 'synthetic', '-25.50')]; data.items[0].amounts = data.amounts; data.items[0].actuals = [metric('real_capture', 'm³', '0.000')]
    const s = await session({ data }); await open(s)
    const amounts = s.page.getByRole('list', { name: '项目账本金额分组' })
    await amounts.getByText('0.00', { exact: true }).waitFor(); await amounts.getByText('-25.50', { exact: true }).waitFor()
    assert.equal(await s.page.getByText('尚无可计算的账本金额', { exact: true }).count(), 0)
  })
  await check('missing-price-and-unit-keep-quantity-separate-without-default-unit', async () => {
    const data = payload(); data.items[0].entries_without_price = 2; data.items[0].quantity_unit = null; data.items[0].actuals = [metric('real_capture', null, '10.000'), metric('demo', 't', '2.000')]
    const s = await session({ data }); await open(s)
    await s.page.getByText('合成任务分项', { exact: true }).waitFor()
    await s.page.getByRole('button', { name: '计量与清单参考', exact: true }).click()
    const quantities = s.page.getByRole('list', { name: '合成任务分项计量分组' })
    await quantities.getByText('工程量：10 单位未记录', { exact: true }).waitFor(); await quantities.getByText('工程量：2 t', { exact: true }).waitFor()
    assert.equal(await quantities.getByText('m³', { exact: false }).count(), 0)
    const text = await quantities.innerText(); assert.ok(text.includes('真实现场采集') && text.includes('演示数据')); assert.ok(!text.includes('12'))
    await s.page.getByText('有 2 条账本记录缺少单价或币种，金额尚未计算；以下数量仍按任务、单位和来源分别列出。', { exact: true }).waitFor()
  })
  await check('as-of-and-utc-fact-cutoff-are-applied-only-on-query', async () => {
    const s = await session(); await open(s)
    const prior = s.state.requests.filter(r => r.path === '/workpoints/output-value-summary').length
    await s.page.getByLabel('施工发生截止日', { exact: true }).fill('2026-09-30')
    await s.page.getByLabel('入账截点（UTC）', { exact: true }).fill('2026-10-01T12:30')
    assert.equal(s.state.requests.filter(r => r.path === '/workpoints/output-value-summary').length, prior)
    await s.page.getByRole('button', { name: '更新查询', exact: true }).click(); await s.page.getByRole('heading', { name: '已入账金额', exact: true }).waitFor()
    const request = s.state.requests.filter(r => r.path === '/workpoints/output-value-summary').at(-1)
    assert.equal(request.params.as_of, '2026-09-30'); assert.equal(request.params.fact_cutoff, '2026-10-01T12:30:00Z'); assert.equal(request.params.project_id, 'syn-a')
    await s.page.getByText(/当前查询：发生日期截至 2026-09-30 · 2026-10-01 12:30:00 UTC/).waitFor()
  })
  await check('get-failure-and-old-basis-are-errors-not-empty-ledger', async () => {
    let mode = 'failed'
    const s = await session({ handler: async ({ p, json, fail }) => { if (p !== '/workpoints/output-value-summary') return false; if (mode === 'failed') await fail('合成账本读取故障'); else if (mode === 'old') await json({ ...payload(), basis: 'published_daily_logs', total_completed_value: 99999 }); else await json(payload()); return true } })
    await s.page.goto(`${base}/project-control/progress-value`); await s.page.getByText('合成账本读取故障', { exact: true }).waitFor()
    assert.equal(await s.page.getByRole('heading', { name: '已入账金额', exact: true }).count(), 0)
    mode = 'old'; await s.page.getByRole('button', { name: '重试查询', exact: true }).click(); await s.page.getByText('未取得任务实绩账本口径，请更新服务后重试。', { exact: true }).waitFor()
    assert.equal(await s.page.getByText('99,999.00', { exact: true }).count(), 0)
    mode = 'success'; await s.page.getByRole('button', { name: '重试查询', exact: true }).click(); await s.page.getByRole('heading', { name: '已入账金额', exact: true }).waitFor()
  })
  await check('late-project-response-cannot-leak-currency-or-source', async () => {
    const hold = gate(), started = gate()
    const s = await session({ handler: async ({ p, url, json }) => { if (p !== '/workpoints/output-value-summary') return false; const data = payload(); if (url.searchParams.get('project_id') === 'syn-a') { started.release(); await hold.promise; data.amounts = [group('NGN', 'demo', '999.00')] } else { data.amounts = [group('EUR', 'synthetic', '77.00')] }; await json(data); return true } })
    s.state.holds.push(hold.release)
    await s.page.goto(`${base}/project-control/progress-value`); await arrived(started)
    await s.page.getByRole('combobox').first().click(); await s.page.getByRole('option', { name: '隔离项目 B', exact: true }).click()
    await s.page.getByRole('list', { name: '项目账本金额分组' }).getByText('EUR', { exact: true }).waitFor()
    hold.release(); await s.page.getByLabel('搜索分项', { exact: true }).fill('检验迟到响应')
    const amounts = s.page.getByRole('list', { name: '项目账本金额分组' }); assert.equal(await amounts.getByText('NGN', { exact: true }).count(), 0); assert.equal(await amounts.getByText('EUR', { exact: true }).count(), 1)
  })
  await check('search-all-nodes-and-source-focus-preserve-context', async () => {
    const data = payload(); data.items = [{ ...item(), amounts: [group('NGN', 'real_capture', '50.00')], actuals: [metric()] }, item('syn-idle', '合成静态清单节点')]; data.amounts = [group('NGN', 'real_capture', '50.00')]
    const s = await session({ data }); await open(s)
    assert.equal(await s.page.getByText('合成静态清单节点', { exact: true }).count(), 0)
    await s.page.getByLabel('显示全部清单节点', { exact: true }).check(); await s.page.getByText('合成静态清单节点', { exact: true }).waitFor()
    await s.page.getByLabel('搜索分项', { exact: true }).fill('静态'); assert.equal(await s.page.getByText('合成任务分项', { exact: true }).count(), 0)
    await open(s, '?workpoint_id=syn-wp&date=2026-09-30'); await s.page.getByText('下方明细限定为来源页面指定的分项；上方金额分组仍按全项目展示。', { exact: true }).waitFor()
    assert.equal(await s.page.getByText('合成静态清单节点', { exact: true }).count(), 0)
    await s.page.getByRole('button', { name: '查看分项台账', exact: true }).click(); await s.page.waitForURL('**/project-control/ledger?workpoint_id=syn-wp&from=*')
    assert.ok(decodeURIComponent(s.page.url()).includes('date=2026-09-30'))
  })
  await check('phone-390-groups-long-task-detail-no-horizontal-overflow', async () => {
    const data = payload(); data.items[0].actuals = [{ ...metric('synthetic', '未知单位文本', null), work_task_id: 'synthetic-task-identity-with-a-very-long-identifier' }]; data.items[0].amounts = [group('USD', 'synthetic', '100.00')]; data.amounts = data.items[0].amounts; data.approved_logs_without_ledger = [{ id: 'syn-old-log', source_kind: 'legacy_unknown', reason: 'quantity_unknown' }]
    const s = await session({ data, phone: true }); await open(s); await overflow(s)
    await s.page.getByRole('button', { name: '计量与清单参考', exact: true }).click(); await overflow(s)
    await s.page.getByRole('button', { name: '清单金额参考与口径说明', exact: true }).click(); await overflow(s)
    const values = s.page.getByRole('list', { name: '合成任务分项计量分组' }); await values.getByText('工程量：未取得 未知单位文本', { exact: true }).waitFor()
  })
} finally { results.finished_at = new Date().toISOString(); results.passed = results.cases.filter(c => c.passed).length; results.failed = results.cases.filter(c => !c.passed).length; fs.writeFileSync(path.join(out, 'results.json'), JSON.stringify(results, null, 2)); await browser.close() }
console.log(`${results.passed}/${results.cases.length} passed; ${results.failed} failed`)
if (results.failed) process.exitCode = 1
