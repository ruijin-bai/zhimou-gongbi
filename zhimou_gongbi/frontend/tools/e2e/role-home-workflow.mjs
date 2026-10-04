/** Actual App role homes. Every business API is explicitly synthetic and all writes are blocked. */
import assert from 'node:assert/strict'
import { mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from 'playwright'

const base = process.env.HOME_UI_BASE || 'http://127.0.0.1:3111', url = new URL(base), origin = url.origin
assert.ok(url.protocol === 'http:' && url.hostname === '127.0.0.1' && ['3111', '3174'].includes(url.port) && !url.username && !url.password)
const output = resolve('../../output/playwright/role-home', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(output, { recursive: true })
const browser = await chromium.launch(), cases = []
const a = { id: 'syn-home-a', name: '合成岗位项目 A', code: 'HA', status: 'active' }, b = { ...a, id: 'syn-home-b', name: '合成岗位项目 B', code: 'HB' }
const wp = pid => ({ id: `${pid}-wp`, project_id: pid, name: '合成施工部位', code: 'WP', node_type: 'subdivision', children: [] })
const log = pid => ({ id: `${pid}-log`, project_id: pid, workpoint_id: wp(pid).id, workpoint_name: wp(pid).name, construction_part: `${pid === a.id ? 'A' : 'B'}项目待复核记录`, date: '2026-10-01', status: 'pending_review', version: 2, revision_number: 1, ready: false, missing: ['现场影像待补'], image_count: null, images: [], created_by: 'syn-home-field', completion: '合成人工现场记录', field_values: {} })
const warnings = pid => [
  { id: `${pid}-info`, severity: 'info', title: '合成一般提示', due_date: '2026-10-01' },
  { id: `${pid}-critical-late`, severity: 'critical', title: '合成重要交接事项', due_date: '2026-10-06' },
  { id: `${pid}-critical-early`, severity: 'critical', title: '合成优先节点事项', due_date: '2026-10-04' },
  { id: `${pid}-warning`, severity: 'warning', title: '合成资源核对事项', owner_name: null, due_date: null },
  { id: `${pid}-closed`, severity: 'critical', title: '合成已关闭事项不重复办理', status: 'closed', due_date: '2026-10-01' },
].map(row => ({ project_id: pid, rule_code: 'synthetic', rule_version: 'v1', subject_type: 'work_task', subject_id: 'syn-task', subject_label: wp(pid).name, status: 'pending_review', version: 1, round: 1, owner_name: '合成责任人', owner_id: 'syn-owner', linked_issue_id: null, events: [], evidence_sufficient: false, evidence_label: '合成来源待核', evidence_refs: {}, ...row }))
const gate = () => { const result = {}; result.promise = new Promise(resolve => { result.release = resolve }); return result }

async function session(options) {
  const context = await browser.newContext({ serviceWorkers: 'block', timezoneId: 'Africa/Lagos', viewport: { width: options.mobile ? 390 : 1440, height: options.mobile ? 844 : 1100 } })
  const user = { id: 'syn-home-reader', username: 'synthetic-role-home', full_name: '合成岗位人员', role: options.role || 'project_manager', project_id: a.id, project_ids: [a.id, b.id] }
  await context.addInitScript(({ origin, user, pid }) => {
    if (location.origin !== origin || sessionStorage.getItem('syn-home-initialized')) return
    localStorage.setItem('token', 'synthetic-home-token'); localStorage.setItem('user', JSON.stringify(user)); localStorage.setItem('currentProjectId', pid); sessionStorage.setItem('syn-home-initialized', '1')
  }, { origin, user, pid: a.id })
  const state = { writes: [], unknown: [], external: [], errors: [], reads: [] }
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url()), p = url.pathname.replace('/api/v1', ''), pid = url.searchParams.get('project_id') || a.id
    if (url.origin !== origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    if (request.method() !== 'GET') { state.writes.push(p); return route.abort() }
    state.reads.push({ p, pid, query: url.search })
    const reply = data => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, data, message: 'synthetic role home' }) })
    const fail = message => route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ code: 503, message }) })
    if (p === '/projects') return reply([a, b])
    if (p === '/workpoints' || p === '/workpoints/tree') return reply([wp(pid)])
    if (p === '/warnings/inbox/messages') return reply({ items: [], total: 0, unread: 0, page: 1, page_size: 20 })
    if (p === '/warnings/outbox/pending') return reply({ items: [], pending: 0, counts: { pending: 0, delivered: 0, failed: 0, retrying: 0 }, channels: [], scheduler_enabled: false })
    if (p === '/issues/owners') return reply([{ id: 'syn-owner', username: 'synthetic-owner', full_name: '合成责任人', role: 'technician', project_ids: [a.id, b.id] }])
    if (p === '/daily-logs') {
      if (options.failQueue) return fail('合成复核队列读取失败')
      return reply({ items: options.emptyQueue ? [] : [{ ...log(pid), image_count: options.zeroImages ? 0 : null }], total: options.emptyQueue ? 0 : 1, page: 1, page_size: 6 })
    }
    if (/^\/daily-logs\/syn-home-[ab]-log$/.test(p)) return reply(log(p.includes('syn-home-b') ? b.id : a.id))
    if (p === '/issues/stats') {
      if (options.statsGate && pid === a.id) { options.statsGate.used = true; await options.statsGate.promise }
      if (options.failStats || (options.failStatsB && pid === b.id)) return fail('合成整改统计读取失败')
      return reply({ total: 3, open: 3, active: 3, overdue: options.zeroStats ? 0 : pid === a.id ? 7 : 2 })
    }
    if (p === '/warnings') {
      if (options.warningGate && pid === a.id) { options.warningGate.used = true; await options.warningGate.promise }
      if (options.failWarnings) return fail('合成预警读取失败')
      return reply({ items: options.emptyWarnings ? [] : warnings(pid), total: 5, counts: { open: 0, acknowledged: 0, in_progress: 0, pending_review: 4, closed: 1, dismissed: 0 } })
    }
    if (/^\/warnings\/syn-home-[ab]-(critical-early|critical-late|info|warning)$/.test(p)) return reply(warnings(p.includes('syn-home-b') ? b.id : a.id).find(w => p.endsWith(w.id)))
    if (p === '/p6/imports') return reply([])
    if (p === '/users' || p === '/issues') return reply([])
    if (p === '/issues/my-todo') return reply({ scope: 'synthetic', total: 0, items: [] })
    state.unknown.push(p); return route.abort()
  })
  const page = await context.newPage(); page.setDefaultTimeout(12000); page.on('pageerror', e => state.errors.push(e.message))
  await page.goto(`${base}/dashboard`); await page.getByRole('heading', { name: '今日工作', exact: true }).waitFor()
  return { context, page, state }
}
const review = s => s.page.getByTestId('home-review-queue'), warningList = s => s.page.getByTestId('home-warning-list')
const switchProject = async s => { await s.page.getByRole('combobox').first().click(); await s.page.getByRole('option', { name: b.name, exact: true }).click() }
async function run(name, options, action) {
  if (process.env.HOME_UI_CASE && !name.includes(process.env.HOME_UI_CASE)) return
  const s = await session(options); let error
  try { await action(s); for (const k of ['writes', 'unknown', 'external', 'errors']) assert.deepEqual(s.state[k], [], k) } catch (e) { error = e }
  options.statsGate?.release(); options.warningGate?.release()
  await s.page.screenshot({ path: resolve(output, `${name}${error ? '-failed' : ''}.png`), animations: 'disabled' }).catch(() => {})
  if (error) await writeFile(resolve(output, `${name}-failed.txt`), await s.page.locator('body').innerText())
  cases.push({ name, passed: !error, error: error?.stack, ...s.state }); console.log(`${error ? 'FAIL' : 'PASS'} ${name}${error ? ': ' + error.message : ''}`)
  await s.context.close()
}
try {
  for (const mobile of [false, true]) await run(`P06-review-stats-failure-keeps-actionable-queue-${mobile ? 390 : 1440}`, { mobile, failStats: true }, async s => {
    await review(s).getByText('A项目待复核记录', { exact: true }).waitFor(); await s.page.getByText(/整改统计读取失败，逾期数量尚未核定/).waitFor()
    await review(s).getByText(/影像数量待核/).waitFor(); assert.match(await s.page.getByTestId('home-overdue').innerText(), /—/)
    assert.equal(await review(s).getByRole('button', { name: '查看缺项 / 退回', exact: true }).isEnabled(), true)
    assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
  })
  await run('P06-review-queue-failure-keeps-known-overdue', { failQueue: true }, async s => {
    await review(s).getByText('复核队列未成功加载，请重试', { exact: true }).waitFor(); await s.page.getByTestId('home-overdue').getByText('现场整改逾期 7 项', { exact: true }).waitFor()
    assert.equal(await review(s).getByText('没有待复核记录', { exact: true }).count(), 0)
  })
  const retryOptions = { failStats: true }
  await run('P06-review-stats-readonly-retry-recovers', retryOptions, async s => {
    const alert = s.page.getByRole('alert').filter({ hasText: '整改统计读取失败' }); await alert.waitFor(); await review(s).getByText('A项目待复核记录', { exact: true }).waitFor()
    const originalQueueReads = s.state.reads.filter(r => r.p === '/daily-logs').length
    retryOptions.failStats = false; await alert.getByRole('button', { name: '重试', exact: true }).click(); await s.page.getByTestId('home-overdue').getByText('现场整改逾期 7 项', { exact: true }).waitFor(); await review(s).getByText('A项目待复核记录', { exact: true }).waitFor()
    assert.equal(s.state.reads.filter(r => r.p === '/daily-logs').length, originalQueueReads)
  })
  await run('P06-review-project-switch-failed-stats-never-reuses-old-count', { failStatsB: true }, async s => {
    await s.page.getByTestId('home-overdue').getByText('现场整改逾期 7 项', { exact: true }).waitFor(); await switchProject(s)
    await review(s).getByText('B项目待复核记录', { exact: true }).waitFor(); await s.page.getByText(/整改统计读取失败/).waitFor(); assert.match(await s.page.getByTestId('home-overdue').innerText(), /—/); assert.equal(await review(s).getByText('A项目待复核记录', { exact: true }).count(), 0)
  })
  const staleStatsOptions = { statsGate: gate() }
  await run('P06-review-late-stats-cannot-replace-current-project', staleStatsOptions, async s => {
    await review(s).getByText('A项目待复核记录', { exact: true }).waitFor(); assert.match(await s.page.getByTestId('home-overdue').innerText(), /—/)
    const response = s.page.waitForResponse(r => new URL(r.url()).pathname.endsWith('/issues/stats') && new URL(r.url()).searchParams.get('project_id') === a.id)
    await switchProject(s); await s.page.getByTestId('home-overdue').getByText('现场整改逾期 2 项', { exact: true }).waitFor()
    assert.equal(s.state.reads.some(r => r.p === '/issues/stats' && r.pid === b.id), true)
    assert.equal(staleStatsOptions.statsGate.used, true)
    staleStatsOptions.statsGate.release(); await response
    await s.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
    assert.equal(await s.page.getByTestId('home-overdue').innerText(), '现场整改逾期 2 项')
  })
  for (const role of ['project_manager', 'manager']) await run(`P06-${role}-direct-P6-entry`, { role }, async s => {
    await s.page.getByRole('link', { name: /核对P6计划与节点风险/ }).click(); await s.page.getByText('请先明确选定计划版本', { exact: true }).waitFor()
    assert.equal(new URL(s.page.url()).pathname, '/project-control/plan/p6')
  })
  for (const mobile of [false, true]) await run(`P06-executive-priority-owner-deadline-actions-${mobile ? 390 : 1440}`, { role: 'manager', mobile }, async s => {
    await warningList(s).waitFor(); const rows = warningList(s).locator('[data-testid^="home-warning-"]')
    assert.deepEqual(await rows.evaluateAll(nodes => nodes.map(n => n.dataset.testid)), ['critical-early', 'critical-late', 'warning', 'info'].map(id => `home-warning-${a.id}-${id}`))
    assert.equal(await warningList(s).getByRole('table').count(), mobile ? 0 : 1)
    for (const row of await rows.all()) { await row.getByRole('button', { name: '跟进', exact: true }).scrollIntoViewIfNeeded(); const box = await row.getByRole('button', { name: '跟进', exact: true }).boundingBox(); assert.ok(box.x >= 0 && box.x + box.width <= (mobile ? 390 : 1440) + 1) }
    await rows.nth(2).getByText(/未指派/).waitFor(); await rows.nth(2).getByText(/未设置/).waitFor(); assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
  })
  await run('P06-executive-failed-read-does-not-report-empty-closure', { role: 'manager', failWarnings: true }, async s => { await s.page.getByText('预警取数失败', { exact: true }).waitFor(); assert.equal(await s.page.getByText('暂无未闭环预警', { exact: true }).count(), 0) })
  await run('P06-executive-empty-state-still-explains-coverage', { role: 'manager', emptyWarnings: true }, async s => { await s.page.getByText('暂无未闭环预警', { exact: true }).waitFor(); await s.page.getByText(/未配置计划或未取得实绩时，需要继续核对数据覆盖情况/).waitFor() })
  await run('P06-review-known-zero-remains-zero', { zeroStats: true, zeroImages: true }, async s => { await review(s).getByText(/影像 0 张/).waitFor(); await s.page.getByTestId('home-overdue').getByText('现场整改逾期 0 项', { exact: true }).waitFor() })
  await run('P06-review-missing-queue-and-stats-never-become-empty-success', { failQueue: true, failStats: true }, async s => { await review(s).getByText('复核队列未成功加载，请重试', { exact: true }).waitFor(); await s.page.getByText(/整改统计读取失败/).waitFor(); assert.match(await s.page.getByTestId('home-overdue').innerText(), /—/); assert.equal(await review(s).getByText('没有待复核记录', { exact: true }).count(), 0) })
  await run('P06-review-focused-record-is-opened-without-approval', {}, async s => { await review(s).getByRole('button', { name: '查看缺项 / 退回', exact: true }).click(); await s.page.getByRole('heading', { name: '证据复核', exact: true }).waitFor(); await s.page.getByText('合成人工现场记录', { exact: true }).waitFor(); assert.equal(new URL(s.page.url()).searchParams.get('focus'), log(a.id).id) })
  await run('P06-executive-follow-opens-the-exact-warning', { role: 'manager', mobile: true }, async s => { await warningList(s).getByTestId(`home-warning-${a.id}-critical-early`).getByRole('button', { name: '跟进', exact: true }).click(); await s.page.getByRole('dialog').getByText('合成优先节点事项', { exact: true }).waitFor(); assert.equal(new URL(s.page.url()).searchParams.get('focus'), `${a.id}-critical-early`) })
} finally {
  await browser.close(); await writeFile(resolve(output, 'results.json'), JSON.stringify({ scope: 'actual App; APIs synthetic; no model or database calls', cases }, null, 2)); console.log(JSON.stringify({ output, passed: cases.filter(c => c.passed).length, total: cases.length }))
}
if (cases.some(c => !c.passed)) process.exitCode = 1
