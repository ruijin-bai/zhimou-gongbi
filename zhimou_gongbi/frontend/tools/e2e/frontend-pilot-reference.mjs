/** Actual App, synthetic identities and every API intercepted; no business server. */
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'

const origin = 'http://127.0.0.1:3174'
const out = resolve('output/playwright/pilot-reference', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(out, { recursive: true })
const projects = ['a', 'b'].map(id => ({ id: `syn-${id}`, name: `隔离参考项目 ${id.toUpperCase()}`, code: `SYN-${id}`, status: 'active' }))
const group = (source, extra = {}) => ({ source_kind: source, sample_size: 1, ai_draft_count: 1,
  wall_clock_avg_minutes: null, wall_clock_sample_count: 0, missing_timestamp_count: 1,
  invalid_timestamp_count: 0, text_edit_ratio: null, text_compared_field_count: 0,
  ai_without_comparable_snapshot_count: 1, ...extra })
const metrics = extra => ({ days: 90, sample_size: 4, ai_draft_count: 4, ai_usable_rate: null,
  avg_edit_minutes: null, ai_modified_field_ratio: null, reference_only: true,
  source_groups: [group('real_capture', { wall_clock_avg_minutes: 0, wall_clock_sample_count: 1,
    missing_timestamp_count: 0, text_edit_ratio: 0, text_compared_field_count: 7,
    ai_without_comparable_snapshot_count: 0 }), group('demo', { wall_clock_avg_minutes: 1500,
    wall_clock_sample_count: 1, missing_timestamp_count: 0 }), group('synthetic'), group('legacy_unknown')], ...extra })
const gate = () => { let release; const promise = new Promise(r => { release = r }); return { promise, release } }
const browser = await chromium.launch(), results = []
async function session(options = {}) {
  const context = await browser.newContext({ viewport: { width: options.phone ? 390 : 1440, height: 960 }, serviceWorkers: 'block' })
  await context.addInitScript(() => {
    localStorage.setItem('token', 'synthetic-pilot-token')
    localStorage.setItem('user', JSON.stringify({ id: 'syn-admin', username: 'syn-admin', role: 'admin' }))
    localStorage.setItem('currentProjectId', 'syn-a'); localStorage.removeItem('zhimou.homeView')
  })
  const state = { calls: [], unexpected: [], errors: [], arrived: gate(), release: gate(), oldHeld: false, newIdentity: false }
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), p = url.pathname.replace(/^\/api\/v1/, '')
    if (url.origin !== origin) { state.unexpected.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    state.calls.push({ p, method: req.method(), project: url.searchParams.get('project_id') })
    const json = data => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ code: 200, data }) })
    if (p === '/auth/login' && req.method() === 'POST') {
      assert.deepEqual(req.postDataJSON(), { username: 'synthetic-new-user', password: 'synthetic-test-only' })
      state.newIdentity = true
      return json({ access_token: 'synthetic-pilot-new-token', user: { id: 'syn-new-admin', username: 'synthetic-new-user', role: 'admin' } })
    }
    if (p === '/projects') return json(state.newIdentity ? [projects[1]] : projects)
    if (p === '/warnings/inbox/messages') return json({ items: [], unread: 0, total: 0 })
    if (p === '/warnings') return json({ items: [], total: 0 })
    if (p === '/dashboard/kpi') return json({ active_workpoints: 0, total_workpoints: 0, total_images: 0, today_personnel: null })
    if (p === '/dashboard/multi-project-summary') return json([])
    if (p === '/dashboard/progress-trend') return json({ items: [] })
    if (p === '/dashboard/pilot-metrics') {
      assert.ok(projects.some(project => project.id === url.searchParams.get('project_id')))
      if (options.hold && !state.oldHeld && url.searchParams.get('project_id') === 'syn-a') {
        state.oldHeld = true; state.arrived.release(); await state.release.promise
        return json(metrics({ source_groups: [group('real_capture', { wall_clock_avg_minutes: 876543 })] }))
      }
      if (url.searchParams.get('project_id') === 'syn-b') return json(metrics({ sample_size: 0, source_groups: [] }))
      if (options.legacy) return json({ days: 90, sample_size: 4, ai_draft_count: 4, avg_edit_minutes: 5, ai_usable_rate: 99, ai_modified_field_ratio: 1 })
      if (options.fail) return route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ code: 500, message: 'synthetic failure' }) })
      return json(metrics())
    }
    state.unexpected.push(p); return route.abort()
  })
  const page = await context.newPage(); page.setDefaultTimeout(10000)
  page.on('pageerror', error => state.errors.push(error.message))
  await page.goto(origin + '/')
  await page.getByText('项目数据与 AI 使用记录', { exact: true }).waitFor()
  await page.getByText('项目数据与 AI 使用记录', { exact: true }).click()
  return { context, page, state }
}
async function run(id, options, action) {
  const s = await session(options); let error
  try { await action(s); assert.deepEqual(s.state.unexpected, []); assert.deepEqual(s.state.errors, []) }
  catch (e) { error = e }
  finally { s.state.release.release() }
  await s.page.screenshot({ path: resolve(out, `${id}${error ? '-failed' : ''}.png`), fullPage: true, animations: 'disabled' })
  if (error) await writeFile(resolve(out, `${id}-failed.txt`), await s.page.locator('body').innerText())
  results.push({ id, passed: !error, error: error?.stack, ...s.state, arrived: undefined, release: undefined })
  await s.context.close(); console.log(`${error ? 'FAIL' : 'PASS'} ${id}`)
}
try {
  for (const phone of [false, true]) await run(`sources-zero-null-and-wall-clock-${phone ? '390' : '1440'}`, { phone }, async s => {
    const table = s.page.getByRole('table', { name: '按来源分列的日报使用参考' })
    if (phone) {
      const cards = s.page.getByTestId('pilot-source-cards'); await cards.waitFor()
      for (const name of ['现场采集', '演示', '合成测试', '来源待核']) await cards.getByText(name, { exact: true }).waitFor()
      await cards.getByText('0 分钟', { exact: true }).waitFor()
      await cards.getByText('1500 分钟', { exact: true }).waitFor()
      assert.equal(await cards.getByText('未知', { exact: true }).count(), 2)
      await cards.getByText('0%', { exact: true }).waitFor()
      assert.equal(await cards.getByText('无可比输入', { exact: true }).count(), 3)
      for (const name of ['0 分钟', '0%']) assert.ok(await cards.getByText(name, { exact: true }).evaluate(el => { const r = el.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth }))
      assert.equal(await table.count(), 0)
    } else {
    await table.waitFor(); assert.equal(await table.getByRole('row').count(), 5)
    // 表格单元包含值和覆盖说明；按单元的可访问名称读取，不把嵌套说明误判为缺值。
    await table.getByRole('cell', { name: /^0 分钟\s*1 份有时间戳$/ }).waitFor()
    await table.getByRole('cell', { name: /^1500 分钟\s*1 份有时间戳$/ }).waitFor()
    assert.equal(await table.getByRole('cell', { name: /^未知\s*0 份有时间戳$/ }).count(), 2)
    await table.getByRole('cell', { name: /^0%\s*7 个可比字段$/ }).waitFor()
    assert.equal(await table.getByRole('cell', { name: /^无可比输入\s*0 个可比字段$/ }).count(), 3)
    }
    for (const label of ['AI 草稿可用率', '平均编制耗时', '字段修改率']) assert.equal(await s.page.getByText(label, { exact: true }).count(), 0)
    await s.page.getByText(/提交间隔包含等待与返工，不代表主动工时/).waitFor()
    await s.page.getByText(/缺时间戳 2 份.*AI草稿缺可比原稿 3 份/).waitFor()
    assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
    assert.equal(s.state.calls.some(call => call.method !== 'GET'), false)
  })
  await run('old-api-does-not-render-false-effectiveness', { legacy: true }, async s => {
    await s.page.getByText('当前接口未提供来源分组，使用统计暂不能核对。', { exact: true }).waitFor()
    assert.equal(await s.page.getByText('99%', { exact: true }).count(), 0)
    assert.equal(await s.page.getByText('5 分钟', { exact: true }).count(), 0)
  })
  await run('failure-is-visible', { fail: true }, async s => {
    await s.page.getByText('指标取数失败', { exact: true }).waitFor()
    await s.page.getByRole('button', { name: '重新加载', exact: true }).waitFor()
  })
  await run('project-change-removes-old-stats', {}, async s => {
    await s.page.getByRole('table', { name: '按来源分列的日报使用参考' }).waitFor()
    await s.page.getByRole('combobox').filter({ hasText: projects[0].name }).click()
    await s.page.getByRole('option', { name: projects[1].name, exact: true }).click()
    assert.equal(await s.page.getByRole('table', { name: '按来源分列的日报使用参考' }).count(), 0)
    await s.page.getByText('项目数据与 AI 使用记录', { exact: true }).click()
    await s.page.getByText('暂无已走提交链的日报', { exact: true }).waitFor()
  })
  await run('late-response-cannot-enter-other-project', { hold: true }, async s => {
    await s.state.arrived.promise
    await s.page.getByRole('combobox').filter({ hasText: projects[0].name }).click()
    await s.page.getByRole('option', { name: projects[1].name, exact: true }).click()
    await s.page.getByText('项目数据与 AI 使用记录', { exact: true }).click()
    await s.page.getByText('暂无已走提交链的日报', { exact: true }).waitFor()
    s.state.release.release(); await s.page.waitForTimeout(150)
    assert.equal(await s.page.getByText('876543 分钟', { exact: true }).count(), 0)
    assert.equal(await s.page.getByRole('table', { name: '按来源分列的日报使用参考' }).count(), 0)
  })
  await run('late-response-cannot-enter-new-account', { hold: true }, async s => {
    await s.state.arrived.promise
    await s.page.getByRole('button', { name: '打开用户菜单', exact: true }).click()
    await s.page.getByRole('menuitem', { name: '退出登录' }).click()
    await s.page.getByRole('textbox', { name: '用户名', exact: true }).fill('synthetic-new-user')
    await s.page.getByLabel('密码', { exact: true }).fill('synthetic-test-only')
    await s.page.getByRole('button', { name: '登录', exact: true }).click()
    await s.page.getByText('项目数据与 AI 使用记录', { exact: true }).waitFor()
    await s.page.getByText('项目数据与 AI 使用记录', { exact: true }).click()
    await s.page.getByText('暂无已走提交链的日报', { exact: true }).waitFor()
    s.state.release.release(); await s.page.waitForTimeout(150)
    assert.equal(await s.page.getByText('876543 分钟', { exact: true }).count(), 0)
    assert.equal(await s.page.getByRole('table', { name: '按来源分列的日报使用参考' }).count(), 0)
    assert.equal(await s.page.getByText(projects[0].name, { exact: true }).count(), 0)
  })
} finally {
  await browser.close()
  await writeFile(resolve(out, 'summary.json'), JSON.stringify({ scope: 'Actual App; synthetic HTTP; no business data or real-effect claim', passed: results.filter(r => r.passed).length, total: results.length, results, out }, null, 2))
}
if (results.some(r => !r.passed)) process.exitCode = 1
