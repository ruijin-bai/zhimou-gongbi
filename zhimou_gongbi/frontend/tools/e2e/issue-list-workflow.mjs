/** Actual issue workspace. All API responses synthetic, writes/external origins blocked. */
import assert from 'node:assert/strict'
import { mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from 'playwright'
const base = process.env.ISSUE_LIST_BASE || 'http://127.0.0.1:3111', origin = new URL(base).origin
assert.ok(new URL(base).hostname === '127.0.0.1' && ['3111', '3174'].includes(new URL(base).port))
const output = resolve('../../output/playwright/issue-list', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(output, { recursive: true })
const browser = await chromium.launch(), results = []
const a = { id: 'syn-issue-a', name: '合成整改项目 A', code: 'IA', status: 'active' }, b = { ...a, id: 'syn-issue-b', name: '合成整改项目 B', code: 'IB' }
const rows = (pid, options) => Array.from({ length: options.many ? 105 : 3 }, (_, index) => ({ id: `${pid}-${index + 1}`, project_id: pid, title: `${pid === a.id ? 'A' : 'B'}合成责任事项${index + 1}`, risk_level: index === 0 ? 'high' : 'medium', workpoint_id: `${pid}-wp`, work_task_id: `${pid}-task`, owner_id: index === 1 && !options.many ? null : `${pid}-owner`, responsibility: '合成施工单位', deadline: index === 1 ? null : '2026-10-01', overdue: index === 0, status: options.many ? 'resolved' : ['open', 'resolved', 'closed'][index], version: 3, round: 1, discovery_image_id: null, rectification_image_id: null, review_image_id: null, review_submitted_by: `${pid}-submitter`, linked_warning_ids: [] }))
const gate = () => { const g = {}; g.promise = new Promise(resolve => { g.release = resolve }); return g }
async function session(options) {
  const context = await browser.newContext({ serviceWorkers: 'block', timezoneId: 'Africa/Lagos', viewport: { width: options.mobile ? 390 : 1440, height: options.mobile ? 844 : 1080 } })
  const user = { id: 'syn-list-reader', username: 'synthetic-issue-reader', full_name: '合成工作岗位', role: options.role || 'manager', project_ids: [a.id, b.id] }
  await context.addInitScript(({ origin, user, pid }) => { if (location.origin === origin && !sessionStorage.getItem('syn-list-initialized')) { localStorage.setItem('token', 'synthetic-list-token'); localStorage.setItem('user', JSON.stringify(user)); localStorage.setItem('currentProjectId', pid); sessionStorage.setItem('syn-list-initialized', '1') } }, { origin, user, pid: a.id })
  const state = { options, reads: [], writes: [], external: [], unknown: [], errors: [] }
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url()), p = url.pathname.replace(/^\/api\/v1/, ''), pid = url.searchParams.get('project_id') || a.id
    if (url.origin !== origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    if (request.method() !== 'GET') { state.writes.push(p); return route.abort() }
    state.reads.push({ p, pid, query: url.search })
    const reply = data => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, data, message: 'synthetic issue workspace' }) })
    const fail = text => route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ code: 503, message: text }) })
    try {
      if (p === '/projects') return reply([a, b])
      if (p === '/workpoints' || p === '/workpoints/tree') { if (options.failPoints) return fail('合成分项读取失败'); return reply([{ id: `${pid}-wp`, project_id: pid, name: `${pid === a.id ? 'A' : 'B'}合成桥梁分项`, node_type: 'subdivision', children: [] }]) }
      if (p === '/issues/owners') { if (options.failOwners) return fail('合成责任姓名读取失败'); return reply([{ id: `${pid}-owner`, name: `${pid === a.id ? '王' : '李'}合成班长`, role: 'technician' }]) }
      if (p === '/issues/stats') {
        if (pid === a.id && options.statsGate && !options.statsGate.used) { options.statsGate.used = true; await options.statsGate.promise }
        if (options.failStats || (pid === b.id && options.failStatsB)) return fail('合成统计读取失败')
        return reply(options.invalidStats ? { total: 3, active: 2, overdue: -1 } : { open: 1, resolved: 1, closed: 1, dispatched: 0, rectifying: 0, voided: 0, active: options.zero ? 0 : 2, overdue: options.zero ? 0 : pid === a.id ? 7 : 2, total: 3 })
      }
      if (p === '/issues/my-todo') {
        if (options.failTodo) return fail('合成待办读取失败')
        const all = rows(pid, options).filter(row => row.status === 'resolved'), page = Number(url.searchParams.get('page') || 1), pageSize = Number(url.searchParams.get('page_size') || 50)
        assert.equal(pageSize, 100)
        const ids = all.slice((page - 1) * pageSize, page * pageSize).map(row => ({ id: row.id }))
        if (options.duplicateTodo && page > 1) ids[0] = { id: all[0].id }
        return reply({ scope: options.role === 'documenter' ? 'none' : options.role === 'technician' ? 'rectify' : 'review', scope_note: '合成岗位授权待办', total: options.role === 'documenter' ? 0 : all.length, items: options.role === 'documenter' ? [] : ids })
      }
      if (p === '/issues') {
        const requestedStatus = url.searchParams.get('status') || ''
        if (pid === a.id && options.listGate && !requestedStatus && !options.listGate.used) { options.listGate.used = true; await options.listGate.promise }
        if (options.failList) return fail('合成问题列表读取失败')
        let data = options.empty ? [] : rows(pid, options).filter(row => !requestedStatus || row.status === requestedStatus)
        if (options.wrongProject) data = rows(b.id, options)
        if (options.wrongFilter && requestedStatus) data = rows(pid, options)
        return reply(data)
      }
      if (/^\/issues\/syn-issue-[ab]-\d+$/.test(p)) return reply(rows(p.includes('syn-issue-b') ? b.id : a.id, options).find(row => p === `/issues/${row.id}`))
      if (/^\/issues\/syn-issue-[ab]-\d+\/history$/.test(p)) return reply([])
      if (/^\/measure-decisions\/by-issue\/syn-issue-[ab]-\d+$/.test(p)) return reply(null)
      if (p === '/ledger/tasks') return reply({ items: [] })
      if (p === '/images') return reply({ items: [], total: 0 })
      if (p === '/warnings/inbox/messages') return reply({ items: [], total: 0, unread: 0, page: 1, page_size: 20 })
      if (p === '/warnings/outbox/pending') return reply({ items: [], pending: 0, counts: { pending: 0 }, channels: [], scheduler_enabled: false })
      state.unknown.push(p); return route.abort()
    } catch (e) { state.unknown.push({ p, assertion: e.message }); return route.abort() }
  })
  const page = await context.newPage(); page.setDefaultTimeout(12000); page.on('pageerror', e => state.errors.push(e.message))
  await page.goto(base + '/issues'); await page.getByRole('heading', { name: '现场整改', exact: true }).waitFor()
  return { context, page, state, list: page.getByTestId('issue-list') }
}
async function run(name, options, check) {
  if (process.env.ISSUE_LIST_CASE && !name.includes(process.env.ISSUE_LIST_CASE)) return
  const s = await session(options); let error
  try { await check(s); for (const field of ['writes', 'unknown', 'external', 'errors']) assert.deepEqual(s.state[field], [], field) } catch (e) { error = e }
  options.statsGate?.release(); options.listGate?.release()
  await s.page.screenshot({ path: resolve(output, `${name}${error ? '-failed' : ''}.png`), animations: 'disabled' }).catch(() => {})
  if (error) await writeFile(resolve(output, name + '-failed.txt'), await s.page.locator('body').innerText())
  results.push({ name, passed: !error, error: error?.stack, reads: s.state.reads, writes: s.state.writes, unknown: s.state.unknown, external: s.state.external, errors: s.state.errors }); console.log(`${error ? 'FAIL' : 'PASS'} ${name}${error ? ': ' + error.message : ''}`); await s.context.close()
}
const ready = async s => { await s.list.getByText('A合成责任事项1', { exact: true }).waitFor(); await s.list.getByText(/^(责任人：)?王合成班长$/).first().waitFor() }
const count = (s, p) => s.state.reads.filter(r => r.p === p).length
const switchProject = async s => { await s.page.getByRole('combobox').first().click(); await s.page.getByRole('option', { name: b.name, exact: true }).click() }
try {
  for (const mobile of [false, true]) await run(`P08-independent-failed-todo-and-stats-list-action-${mobile ? 390 : 1440}`, { mobile, failTodo: true, failStats: true }, async s => { await ready(s); await s.page.getByTestId('issue-stats-error').waitFor(); await s.page.getByTestId('issue-todo-error').waitFor(); assert.match(await s.page.getByTestId('issue-overdue-count').innerText(), /逾期 —/); assert.equal(await s.list.getByText(/暂无问题/).count(), 0); await s.list.getByRole('button', { name: '查看办理', exact: true }).first().click(); await s.page.getByTestId('issue-closure-dialog').getByText('A合成责任事项1', { exact: true }).waitFor() })
  await run('P08-list-failure-keeps-known-statistics-not-empty-success', { failList: true }, async s => { await s.page.getByTestId('issue-list-error').waitFor(); await s.page.getByTestId('issue-overdue-count').getByText('逾期 7', { exact: true }).waitFor(); assert.equal(await s.list.getByText(/暂无问题/).count(), 0) })
  const statRetry = { failStats: true }
  await run('P08-statistics-retry-only-repeats-stat-read', statRetry, async s => { await ready(s); await s.page.getByTestId('issue-stats-error').waitFor(); const lists = count(s, '/issues'), todos = count(s, '/issues/my-todo'); statRetry.failStats = false; await s.page.getByRole('button', { name: '重读统计', exact: true }).click(); await s.page.getByTestId('issue-overdue-count').getByText('逾期 7', { exact: true }).waitFor(); assert.equal(count(s, '/issues'), lists); assert.equal(count(s, '/issues/my-todo'), todos) })
  const todoRetry = { failTodo: true }
  await run('P08-todo-retry-only-repeats-todo-read', todoRetry, async s => { await ready(s); await s.page.getByTestId('issue-todo-error').waitFor(); const lists = count(s, '/issues'), stats = count(s, '/issues/stats'); todoRetry.failTodo = false; await s.page.getByRole('button', { name: '重读待办', exact: true }).click(); await s.page.getByRole('button', { name: '待我办 1', exact: true }).click(); await s.list.getByText('A合成责任事项2', { exact: true }).waitFor(); assert.equal(await s.list.getByText('A合成责任事项1', { exact: true }).count(), 0); assert.equal(count(s, '/issues'), lists); assert.equal(count(s, '/issues/stats'), stats) })
  const listRetry = { failList: true }
  const failedSelectedTodo = {}
  await run('P08-failed-selected-todo-keeps-an-explicit-all-issues-exit', failedSelectedTodo, async s => { await ready(s); await s.page.getByRole('button', { name: '待我办 1', exact: true }).click(); await s.list.getByText('A合成责任事项2', { exact: true }).waitFor(); failedSelectedTodo.failTodo = true; await s.page.getByRole('button', { name: '刷新', exact: true }).click(); await s.page.getByTestId('issue-todo-error').waitFor(); await s.list.getByText('待办范围未取得，请重读待办队列或切回全部事项', { exact: true }).waitFor(); assert.equal(await s.list.getByText('A合成责任事项1', { exact: true }).count(), 0); const lists = count(s, '/issues'); await s.page.getByRole('button', { name: '查看全部事项', exact: true }).click(); await s.list.getByText('A合成责任事项1', { exact: true }).waitFor(); assert.equal(count(s, '/issues'), lists) })
  await run('P08-list-retry-keeps-valid-statistics-and-todos', listRetry, async s => { await s.page.getByTestId('issue-list-error').waitFor(); await s.page.getByRole('button', { name: '待我办 1', exact: true }).waitFor(); const stats = count(s, '/issues/stats'), todos = count(s, '/issues/my-todo'); listRetry.failList = false; await s.page.getByRole('button', { name: '重读问题列表', exact: true }).click(); await ready(s); assert.equal(count(s, '/issues/stats'), stats); assert.equal(count(s, '/issues/my-todo'), todos) })
  for (const mobile of [false, true]) await run(`P08-responsible-name-search-detail-and-return-${mobile ? 390 : 1440}`, { mobile }, async s => { await ready(s); await s.page.getByLabel('搜索问题、责任人或单位', { exact: true }).fill('王合成班长'); assert.equal(await s.list.getByText('A合成责任事项2', { exact: true }).count(), 0); await s.list.getByText('A合成责任事项1', { exact: true }).waitFor(); await s.list.getByRole('button', { name: '查看办理', exact: true }).first().click(); const dialog = s.page.getByTestId('issue-closure-dialog'); await dialog.getByText('A合成责任事项1', { exact: true }).waitFor(); await dialog.getByRole('button', { name: '返回清单', exact: true }).click(); await dialog.waitFor({ state: 'hidden' }); assert.equal(await s.page.getByLabel('搜索问题、责任人或单位', { exact: true }).inputValue(), '王合成班长'); await s.list.getByText('A合成责任事项1', { exact: true }).waitFor() })
  const ownerRetry = { failOwners: true }
  await run('P08-owner-name-read-failure-keeps-id-and-retries-alone', ownerRetry, async s => { await s.list.getByText('A合成责任事项1', { exact: true }).waitFor(); await s.page.getByRole('button', { name: '重读责任姓名', exact: true }).waitFor(); assert.match(await s.list.innerText(), /syn-issue-a-owner/); await s.page.getByLabel('搜索问题、责任人或单位', { exact: true }).fill('syn-issue-a-owner'); const lists = count(s, '/issues'); ownerRetry.failOwners = false; await s.page.getByRole('button', { name: '重读责任姓名', exact: true }).click(); await s.list.getByText(/^(责任人：)?王合成班长$/).first().waitFor(); assert.equal(count(s, '/issues'), lists) })
  await run('P08-workpoint-failure-still-shows-linked-identity-and-actions', { failPoints: true }, async s => { await ready(s); await s.list.getByText('已关联分项，名称待核对', { exact: true }).first().waitFor(); assert.equal(await s.list.getByRole('button', { name: '查看办理', exact: true }).first().isEnabled(), true) })
  await run('P08-known-zero-statistics-retain-zero', { zero: true }, async s => { await ready(s); await s.page.getByTestId('issue-overdue-count').getByText('逾期 0', { exact: true }).waitFor(); assert.equal(await s.page.getByTestId('issue-active-count').innerText(), '未销项 0 项') })
  await run('P08-invalid-statistics-never-display-negative-count', { invalidStats: true }, async s => { await ready(s); await s.page.getByTestId('issue-stats-error').waitFor(); assert.match(await s.page.getByTestId('issue-overdue-count').innerText(), /—/); assert.equal(await s.page.getByTestId('issue-overdue-count').getByText('逾期 -1', { exact: true }).count(), 0) })
  await run('P08-other-project-list-rejected', { wrongProject: true }, async s => { await s.page.getByTestId('issue-list-error').getByText('问题列表与当前项目或筛选不一致', { exact: true }).waitFor(); assert.equal(await s.list.getByText('B合成责任事项1', { exact: true }).count(), 0) })
  await run('P08-empty-and-search-no-match-distinguished', { empty: true }, async s => { await s.list.getByText('暂无问题，可登记问题或归集日报问题', { exact: true }).waitFor(); assert.equal(await s.page.getByTestId('issue-list-error').count(), 0) })
  await run('P08-search-no-match-not-an-empty-project', {}, async s => { await ready(s); await s.page.getByLabel('搜索问题、责任人或单位', { exact: true }).fill('不存在的合成班组'); await s.list.getByText('当前筛选没有匹配事项', { exact: true }).waitFor(); assert.equal(await s.list.getByText(/暂无问题/).count(), 0) })
  await run('P08-status-filter-only-rereads-issues', {}, async s => { await ready(s); const stats = count(s, '/issues/stats'), todos = count(s, '/issues/my-todo'); await s.page.getByRole('tab', { name: '待复查 1', exact: true }).click(); await s.list.getByText('A合成责任事项2', { exact: true }).waitFor(); assert.equal(await s.list.getByText('A合成责任事项1', { exact: true }).count(), 0); assert.equal(count(s, '/issues/stats'), stats); assert.equal(count(s, '/issues/my-todo'), todos) })
  await run('P08-wrong-status-response-rejected', { wrongFilter: true }, async s => { await ready(s); await s.page.getByRole('tab', { name: '待复查 1', exact: true }).click(); await s.page.getByTestId('issue-list-error').waitFor(); assert.equal(await s.list.getByText('A合成责任事项1', { exact: true }).count(), 0) })
  await run('P08-project-change-failed-statistics-never-reuses-old-count', { failStatsB: true }, async s => { await ready(s); await s.page.getByTestId('issue-overdue-count').getByText('逾期 7', { exact: true }).waitFor(); await switchProject(s); await s.list.getByText('B合成责任事项1', { exact: true }).waitFor(); await s.page.getByTestId('issue-stats-error').waitFor(); assert.match(await s.page.getByTestId('issue-overdue-count').innerText(), /—/); assert.equal(await s.list.getByText('A合成责任事项1', { exact: true }).count(), 0) })
  const lateStats = { statsGate: gate() }
  await run('P08-late-old-project-statistics-cannot-replace-current', lateStats, async s => { await ready(s); const response = s.page.waitForResponse(r => new URL(r.url()).pathname.endsWith('/issues/stats') && new URL(r.url()).searchParams.get('project_id') === a.id); assert.equal(lateStats.statsGate.used, true); await switchProject(s); await s.page.getByTestId('issue-overdue-count').getByText('逾期 2', { exact: true }).waitFor(); lateStats.statsGate.release(); await response; await s.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))); assert.equal(await s.page.getByTestId('issue-overdue-count').innerText(), '逾期 2') })
  const lateList = { listGate: gate() }
  await run('P08-late-old-filter-list-cannot-replace-current', lateList, async s => { await s.page.getByRole('tab', { name: '待复查 1', exact: true }).waitFor(); const response = s.page.waitForResponse(r => new URL(r.url()).pathname.endsWith('/issues') && !new URL(r.url()).searchParams.get('status')); assert.equal(lateList.listGate.used, true); await s.page.getByRole('tab', { name: '待复查 1', exact: true }).click(); await s.list.getByText('A合成责任事项2', { exact: true }).waitFor(); lateList.listGate.release(); await response; await s.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))); assert.equal(await s.list.getByText('A合成责任事项1', { exact: true }).count(), 0) })
  for (const mobile of [false, true]) await run(`P08-complete-server-todo-pages-and-visible-page-${mobile ? 390 : 1440}`, { many: true, mobile }, async s => { await s.page.getByRole('button', { name: '待我办 105', exact: true }).click(); await s.list.getByText('A合成责任事项1', { exact: true }).waitFor(); const todoReads = s.state.reads.filter(r => r.p === '/issues/my-todo'); assert.deepEqual([...new Set(todoReads.map(r => new URLSearchParams(r.query).get('page')))], ['1', '2']); assert.equal(await s.list.getByText(/待办范围未取得/).count(), 0); for (let page = 0; page < 5; page++) await s.list.getByRole('button', { name: 'Go to next page', exact: true }).click(); await s.list.getByText('A合成责任事项105', { exact: true }).waitFor(); await s.page.getByLabel('搜索问题、责任人或单位', { exact: true }).fill('A合成责任事项1'); await s.list.getByText('A合成责任事项1', { exact: true }).waitFor(); if (mobile) { assert.equal(await s.list.getByRole('table').count(), 0); assert.ok(await s.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)); const action = s.list.getByTestId(`${'issue-row-'}${a.id}-1`).getByRole('button', { name: '查看办理', exact: true }); await action.scrollIntoViewIfNeeded(); const box = await action.boundingBox(); assert.ok(box.x >= 0 && box.x + box.width <= 391) } })
  await run('P08-inconsistent-todo-page-not-presented-as-complete', { many: true, duplicateTodo: true }, async s => { await ready(s); await s.page.getByTestId('issue-todo-error').waitFor(); assert.equal(await s.page.getByRole('button', { name: '待我办 105', exact: true }).count(), 0); await s.list.getByText('A合成责任事项1', { exact: true }).waitFor() })
  await run('P08-documenter-read-only-no-owner-or-write-endpoint', { role: 'documenter' }, async s => { await s.list.getByText('A合成责任事项1', { exact: true }).waitFor(); assert.equal(count(s, '/issues/owners'), 0); assert.equal(await s.page.getByRole('button', { name: '登记问题', exact: true }).count(), 0); assert.equal(await s.page.getByRole('button', { name: '归集日报问题', exact: true }).count(), 0) })
} finally { await browser.close(); await writeFile(resolve(output, 'results.json'), JSON.stringify({ scope: 'actual App; every API synthetic; writes and external requests blocked', results }, null, 2)); console.log(JSON.stringify({ output, passed: results.filter(r => r.passed).length, total: results.length })) }
if (results.some(r => !r.passed)) process.exitCode = 1
