import fs from 'node:fs'
import path from 'node:path'
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

// Real app, synthetic transport only. No product-server requests are permitted.
const base = process.env.ZHIMOU_UI_TEST_BASE || 'http://127.0.0.1:3918'
const origin = new URL(base)
if (!['127.0.0.1', 'localhost'].includes(origin.hostname) || origin.port !== '3918') throw new Error('Only isolated port 3918 is permitted')
const out = path.resolve('output/playwright/frontend-deepening/dictionary-tests')
fs.mkdirSync(out, { recursive: true })
const selected = process.env.ZHIMOU_UI_TEST_CASES ? new Set(process.env.ZHIMOU_UI_TEST_CASES.split(',')) : null
const results = { mode: 'real-app-synthetic-transport', started_at: new Date().toISOString(), cases: [] }
const browser = await chromium.launch()
const sessions = new Set()
const projectA = { id: 'syn-a', code: 'SYN-A', name: '隔离项目 A', status: 'active', is_active: true, daily_log_count: 1 }
const projectB = { ...projectA, id: 'syn-b', code: 'SYN-B', name: '隔离项目 B', daily_log_count: 0 }
const initial = () => ({ crew: ['合成甲班组', '合成乙班组', ...Array.from({ length: 26 }, (_, i) => `其他合成队伍 ${String(i + 1).padStart(2, '0')}`)], unit: ['m³', '立方米', 't'], process: ['合成开挖', '合成土方开挖', '合成浇筑'] })
const gate = () => { let release; const promise = new Promise(resolve => { release = resolve }); return { promise, release } }
async function arrived(g) { let timeout; try { await Promise.race([g.promise, new Promise((_, reject) => { timeout = setTimeout(() => reject(new Error('Synthetic request did not arrive')), 12000) })]) } finally { clearTimeout(timeout) } }
async function session(options = {}) {
  const context = await browser.newContext({ viewport: { width: options.phone ? 390 : 1440, height: options.phone ? 844 : 960 }, timezoneId: 'Africa/Lagos' })
  const user = { id: 'syn-user', username: 'synthetic-admin', full_name: '隔离验收用户', role: 'admin', project_id: projectA.id }
  await context.addInitScript(({ user }) => { localStorage.setItem('token', 'synthetic-ui-token'); localStorage.setItem('user', JSON.stringify(user)); localStorage.setItem('currentProjectId', 'syn-a'); localStorage.removeItem('zhimou.homeView') }, { user })
  const state = { dictionaries: { 'syn-a': initial(), 'syn-b': { crew: ['B项目独立队伍'], unit: ['B项目单位'], process: ['B项目工序'] } }, requests: [], writes: [], errors: [], unexpectedWrites: [], external: [], holds: [] }
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), method = req.method(), p = url.pathname.replace('/api/v1', '')
    if (url.origin !== origin.origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    const payload = ['GET', 'HEAD', 'OPTIONS'].includes(method) ? undefined : req.postDataJSON()
    state.requests.push({ path: p, method }); if (payload) state.writes.push({ path: p, method, payload })
    const json = data => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, data, message: '合成接收器' }) })
    const fail = message => route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ code: 500, message }) })
    if (options.handler && await options.handler({ route, req, url, p, method, payload, state, json, fail })) return
    if (p === '/projects' && method === 'GET') return json([projectA, projectB])
    if (p === '/workpoints/tree' || p === '/workpoints') return json([])
    if (p === '/workpoints/output-value-summary') return json({ items: [], total_completed_value: 0, total_output_value: 0 })
    const read = p.match(/^\/projects\/(syn-[ab])\/dictionaries$/)
    if (read && method === 'GET') return json({ project_id: read[1], ...state.dictionaries[read[1]] })
    const write = p.match(/^\/projects\/(syn-[ab])\/dictionaries\/(crew|unit|process)$/)
    if (write && method === 'PUT') { state.dictionaries[write[1]][write[2]] = [...payload.values]; return json({}) }
    if (p.endsWith('/merge')) { state.unexpectedWrites.push({ path: p, method, payload }); return fail('Historical merge is forbidden in dictionary UX') }
    if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) state.unexpectedWrites.push({ path: p, method, payload })
    return json({ items: [], total: 0 })
  })
  const page = await context.newPage(); page.setDefaultTimeout(10000)
  page.on('pageerror', error => state.errors.push(error.message))
  const s = { context, page, state }; sessions.add(s); return s
}
async function open(s) { await s.page.goto(`${base}/settings/project?tab=dictionaries`); await s.page.getByRole('tab', { name: '分包队伍', exact: true }).waitFor() }
async function ready(s) { await open(s); await s.page.getByRole('button', { name: '新增词条', exact: true }).waitFor(); await s.page.getByRole('button', { name: '新增词条', exact: true }).isEnabled() }
const modal = s => s.page.getByRole('dialog').last()
async function chooseProject(s, name) { await s.page.getByRole('combobox').first().click(); await s.page.getByRole('option', { name, exact: true }).click() }
async function replace(s, category, source, target) {
  await s.page.getByRole('tab', { name: category, exact: true }).click()
  await s.page.getByRole('button', { name: '替换词条', exact: true }).click()
  await modal(s).getByLabel('待替换词条', { exact: true }).click()
  await s.page.getByRole('option', { name: source, exact: true }).click()
  await modal(s).getByLabel('目标词条', { exact: true }).fill(target)
  await modal(s).getByRole('button', { name: '预览替换', exact: true }).click()
  await modal(s).getByText('确认词表替换范围', { exact: true }).waitFor()
}
async function noOverflow(s) {
  const d = await s.page.evaluate(() => ({ width: innerWidth, scroll: document.documentElement.scrollWidth }))
  assert.ok(d.scroll <= d.width + 1, `Page overflow: ${JSON.stringify(d)}`)
  if (await s.page.getByRole('dialog').count()) { const m = await modal(s).evaluate(el => ({ width: el.clientWidth, scroll: el.scrollWidth })); assert.ok(m.scroll <= m.width + 1, `Dialog overflow: ${JSON.stringify(m)}`) }
}
async function check(name, fn) {
  if (selected && !selected.has(name)) return
  const prior = new Set(sessions)
  try {
    await fn()
    for (const s of sessions) if (!prior.has(s)) {
      assert.deepEqual(s.state.errors, [], 'No page errors')
      assert.deepEqual(s.state.unexpectedWrites, [], 'No unapproved synthetic writes')
      assert.equal(s.state.requests.filter(r => r.path.endsWith('/merge')).length, 0, 'No historical merge calls in any flow')
      await s.page.screenshot({ path: path.join(out, `${name}.png`), animations: 'disabled' })
    }
    results.cases.push({ id: name, passed: true }); console.log(`[PASS] ${name}`)
  } catch (error) {
    results.cases.push({ id: name, passed: false, error: error.stack }); console.log(`[FAIL] ${name}: ${error.message}`)
    for (const s of sessions) if (!prior.has(s)) { await s.page.screenshot({ path: path.join(out, `${name}-failure.png`), animations: 'disabled' }).catch(() => {}); fs.writeFileSync(path.join(out, `${name}-failure-dom.txt`), await s.page.locator('body').innerText().catch(() => '')) }
  } finally { for (const s of [...sessions]) if (!prior.has(s)) { for (const release of s.state.holds) release(); await s.context.close(); sessions.delete(s) } }
}
try {
  await check('categories-search-pagination', async () => {
    const s = await session(); await ready(s)
    await s.page.getByText('匹配 28 项 / 共 28 项', { exact: true }).waitFor()
    assert.equal(await s.page.getByRole('list', { name: '分包队伍词条列表' }).locator('li').count(), 12)
    await s.page.getByRole('button', { name: 'Go to page 2', exact: true }).click()
    await s.page.getByText('其他合成队伍 11', { exact: true }).waitFor()
    await s.page.getByLabel('搜索分包队伍词条', { exact: true }).fill('甲班组')
    await s.page.getByText('匹配 1 项 / 共 28 项', { exact: true }).waitFor()
    assert.equal(await s.page.getByRole('list', { name: '分包队伍词条列表' }).locator('li').count(), 1)
    for (const [label, word] of [['工程量单位', 'm³'], ['工序名称', '合成开挖']]) { await s.page.getByRole('tab', { name: label, exact: true }).click(); await s.page.getByRole('list', { name: `${label}词条列表` }).getByText(word, { exact: true }).waitFor() }
    assert.equal(s.state.writes.length, 0)
  })
  await check('load-failure-is-not-empty-and-retries', async () => {
    let allow = false
    const s = await session({ handler: async ({ p, method, fail }) => { if (!allow && p.endsWith('/dictionaries') && method === 'GET') { await fail('合成加载故障'); return true } return false } })
    await open(s); await s.page.getByRole('button', { name: '重试加载', exact: true }).waitFor()
    assert.equal(await s.page.getByText('此类别暂无词条。', { exact: true }).count(), 0)
    assert.equal(await s.page.getByRole('button', { name: '新增词条', exact: true }).isDisabled(), true)
    allow = true; await s.page.getByRole('button', { name: '重试加载', exact: true }).click()
    await s.page.getByText('合成甲班组', { exact: true }).waitFor()
    assert.equal(await s.page.getByRole('button', { name: '新增词条', exact: true }).isEnabled(), true)
  })
  await check('add-failure-preserves-input-and-retries', async () => {
    let failed = false
    const s = await session({ handler: async ({ p, method, fail }) => { if (!failed && p.endsWith('/dictionaries/crew') && method === 'PUT') { failed = true; await fail('合成添加故障'); return true } return false } })
    await ready(s); await s.page.getByRole('button', { name: '新增词条', exact: true }).click()
    await modal(s).getByLabel('词条名称', { exact: true }).fill('新合成队伍')
    await modal(s).getByRole('button', { name: '保存词条', exact: true }).click()
    await modal(s).getByRole('alert').waitFor()
    assert.equal(await modal(s).getByLabel('词条名称', { exact: true }).inputValue(), '新合成队伍')
    await modal(s).getByRole('button', { name: '保存词条', exact: true }).click()
    await s.page.getByRole('dialog').waitFor({ state: 'hidden' })
    assert.equal(s.state.writes.length, 2); assert.deepEqual(s.state.writes[1].payload.values, [...initial().crew, '新合成队伍'])
  })
  await check('delete-requires-confirm-and-only-removes-word', async () => {
    const s = await session(); await ready(s)
    await s.page.getByRole('button', { name: '删除词条 合成甲班组', exact: true }).click()
    await modal(s).getByText('将此词条从当前项目词表移除。已保存日报中的原值和报告保持原样。', { exact: true }).waitFor()
    assert.equal(s.state.writes.length, 0)
    await modal(s).getByRole('button', { name: '取消', exact: true }).click()
    assert.equal(s.state.writes.length, 0)
    await s.page.getByRole('button', { name: '删除词条 合成甲班组', exact: true }).click()
    await modal(s).getByRole('button', { name: '确认删除词条', exact: true }).click()
    await s.page.getByRole('dialog').waitFor({ state: 'hidden' })
    assert.equal(s.state.writes.length, 1); assert.equal(s.state.writes[0].path, '/projects/syn-a/dictionaries/crew')
    assert.deepEqual(s.state.writes[0].payload.values, initial().crew.filter(v => v !== '合成甲班组'))
  })
  for (const [label, key, source, target] of [['分包队伍', 'crew', '合成甲班组', '合成乙班组'], ['工程量单位', 'unit', '立方米', 'm³'], ['工序名称', 'process', '合成土方开挖', '合成开挖']]) await check(`replace-${key}-preview-confirm-values-only`, async () => {
    const s = await session(); await ready(s); await replace(s, label, source, target)
    assert.equal(s.state.writes.length, 0, 'Preview makes no PUT or historical merge request')
    await modal(s).getByText(`只修改当前项目的${label}词表；已保存日报和报告保持原样，不进行单位换算。`, { exact: true }).waitFor()
    await modal(s).getByRole('button', { name: '确认替换词条', exact: true }).click()
    await s.page.getByRole('dialog').waitFor({ state: 'hidden' })
    assert.equal(s.state.writes.length, 1); assert.equal(s.state.writes[0].method, 'PUT'); assert.equal(s.state.writes[0].path, `/projects/syn-a/dictionaries/${key}`)
    assert.deepEqual(s.state.writes[0].payload, { values: [...new Set(initial()[key].filter(v => v !== source).concat(target))] })
  })
  await check('replacement-failure-keeps-preview-and-retries', async () => {
    let failed = false
    const s = await session({ handler: async ({ p, method, fail }) => { if (!failed && p.endsWith('/dictionaries/unit') && method === 'PUT') { failed = true; await fail('合成替换故障'); return true } return false } })
    await ready(s); await replace(s, '工程量单位', '立方米', 'm³')
    await modal(s).getByRole('button', { name: '确认替换词条', exact: true }).click()
    await modal(s).getByRole('alert').first().waitFor()
    await modal(s).getByRole('button', { name: '返回修改', exact: true }).click()
    assert.equal(await modal(s).getByLabel('目标词条', { exact: true }).inputValue(), 'm³')
    await modal(s).getByRole('button', { name: '预览替换', exact: true }).click()
    await modal(s).getByRole('button', { name: '确认替换词条', exact: true }).click()
    await s.page.getByRole('dialog').waitFor({ state: 'hidden' })
    assert.equal(s.state.writes.length, 2)
  })
  await check('dirty-cancel-escape-and-navigation-require-discard', async () => {
    const s = await session(); await ready(s); await s.page.getByRole('button', { name: '新增词条', exact: true }).click()
    await modal(s).getByLabel('词条名称', { exact: true }).fill('不可默默丢失的输入')
    await modal(s).getByRole('button', { name: '取消', exact: true }).click()
    await s.page.getByText('词条输入尚未保存', { exact: true }).waitFor()
    await s.page.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.equal(await modal(s).getByLabel('词条名称', { exact: true }).inputValue(), '不可默默丢失的输入')
    await s.page.keyboard.press('Escape'); await s.page.getByText('词条输入尚未保存', { exact: true }).waitFor()
    await s.page.getByRole('button', { name: '放弃输入', exact: true }).click()
    await s.page.getByRole('dialog').waitFor({ state: 'hidden' })
    await s.page.getByRole('button', { name: '新增词条', exact: true }).click(); await modal(s).getByLabel('词条名称', { exact: true }).fill('导航未保存输入')
    // Invoke the real app task-navigation handler behind the modal to exercise the global guard.
    await s.page.locator('nav[aria-label="项目配置任务"] button').filter({ hasText: '日报字段模板' }).evaluate(node => node.click())
    await s.page.getByText('内容尚未保存', { exact: true }).waitFor()
    await s.page.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.equal(await modal(s).getByLabel('词条名称', { exact: true }).inputValue(), '导航未保存输入')
    assert.ok(s.page.url().includes('tab=dictionaries')); assert.equal(s.state.writes.length, 0)
  })
  await check('saving-locks-fields-cancel-and-duplicate-write', async () => {
    const hold = gate(), started = gate()
    const s = await session({ handler: async ({ p, method, state, payload, json }) => { if (p.endsWith('/dictionaries/crew') && method === 'PUT') { started.release(); await hold.promise; state.dictionaries['syn-a'].crew = [...payload.values]; await json({}); return true } return false } })
    s.state.holds.push(hold.release)
    await ready(s); await s.page.getByRole('button', { name: '新增词条', exact: true }).click(); await modal(s).getByLabel('词条名称', { exact: true }).fill('保存锁验收词条')
    await modal(s).getByRole('button', { name: '保存词条', exact: true }).click(); await arrived(started)
    assert.equal(await modal(s).getByLabel('词条名称', { exact: true }).isDisabled(), true)
    assert.equal(await modal(s).getByRole('button', { name: '取消', exact: true }).isDisabled(), true)
    assert.equal(await modal(s).getByRole('button', { name: '保存中…', exact: true }).isDisabled(), true)
    await s.page.keyboard.press('Escape'); assert.equal(await modal(s).getByLabel('词条名称', { exact: true }).count(), 1)
    assert.equal(s.state.writes.length, 1)
    await s.page.locator('nav[aria-label="项目配置任务"] button').filter({ hasText: '日报字段模板' }).evaluate(node => node.click())
    await s.page.getByText('操作正在处理中', { exact: true }).waitFor()
    assert.equal(await s.page.getByRole('button', { name: '不保存离开', exact: true }).isDisabled(), true)
    await s.page.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.ok(s.page.url().includes('tab=dictionaries'))
    hold.release(); await s.page.getByRole('dialog').waitFor({ state: 'hidden' })
    assert.equal(s.state.writes.length, 1)
  })
  await check('late-project-read-cannot-replace-current-words', async () => {
    const hold = gate(), started = gate()
    const s = await session({ handler: async ({ p, method, json, state }) => { if (p === '/projects/syn-a/dictionaries' && method === 'GET') { started.release(); await hold.promise; await json({ project_id: 'syn-a', ...state.dictionaries['syn-a'] }); return true } return false } })
    s.state.holds.push(hold.release); await open(s); await arrived(started)
    await chooseProject(s, '隔离项目 B'); await s.page.getByRole('button', { name: /^数据字典/ }).click(); await s.page.getByText('B项目独立队伍', { exact: true }).waitFor()
    hold.release(); await s.page.getByRole('button', { name: '新增词条', exact: true }).click()
    assert.equal(await s.page.getByText('合成甲班组', { exact: true }).count(), 0)
    await modal(s).getByLabel('词条名称', { exact: true }).fill('仅B项目新词')
    await modal(s).getByRole('button', { name: '保存词条', exact: true }).click(); await s.page.getByRole('dialog').waitFor({ state: 'hidden' })
    assert.equal(s.state.writes.length, 1); assert.equal(s.state.writes[0].path, '/projects/syn-b/dictionaries/crew'); assert.deepEqual(s.state.writes[0].payload.values, ['B项目独立队伍', '仅B项目新词'])
  })
  await check('phone-390-categories-and-confirmation-no-overflow', async () => {
    const s = await session({ phone: true }); await ready(s); await noOverflow(s)
    await s.page.getByLabel('搜索分包队伍词条', { exact: true }).fill('不存在的合成词'); await noOverflow(s)
    await s.page.getByRole('tab', { name: '工程量单位', exact: true }).click(); await noOverflow(s)
    await s.page.getByRole('tab', { name: '工序名称', exact: true }).click(); await noOverflow(s)
    await s.page.getByRole('button', { name: '新增词条', exact: true }).click(); await noOverflow(s); await modal(s).getByRole('button', { name: '取消', exact: true }).click()
    await replace(s, '工程量单位', '立方米', 'm³'); await noOverflow(s)
    assert.equal(s.state.writes.length, 0)
  })
} finally {
  results.finished_at = new Date().toISOString(); results.passed = results.cases.filter(c => c.passed).length; results.failed = results.cases.filter(c => !c.passed).length
  fs.writeFileSync(path.join(out, 'results.json'), JSON.stringify(results, null, 2))
  await browser.close()
}
console.log(`${results.passed}/${results.cases.length} passed; ${results.failed} failed`)
if (results.failed) process.exitCode = 1
