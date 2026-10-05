/** Configuration audit: actual App; all APIs synthetic; no live writes or external requests. */
import assert from 'node:assert/strict'
import { mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { chromium } from 'playwright'
const base = 'http://127.0.0.1:3111', origin = new URL(base).origin
const output = resolve('../../output/playwright/configuration-audit', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(output, { recursive: true })
const browser = await chromium.launch(), results = []
const project = (id, name) => ({ id, name, code: id, is_active: true, status: 'active', country: null, manager: null, workpoint_count: 0 })
const a = project('syn-config-a', '合成配置项目甲'), b = project('syn-config-b', '合成配置项目乙')
const person = (id, ids) => ({ id, username: id, full_name: id, role: 'technician', is_active: true, project_ids: ids, project_id: ids[0] || null })
const gate = () => { const g = {}; g.promise = new Promise(resolve => { g.release = resolve }); return g }
async function run(name, options, check) {
  if (process.env.CONFIG_ONLY && !name.includes(process.env.CONFIG_ONLY)) return
  const ctx = await browser.newContext({ serviceWorkers: 'block', viewport: { width: options.mobile ? 390 : 1440, height: 900 } })
  const state = { projects: structuredClone(options.projects ?? [a, b]), users: structuredClone(options.users ?? [person('合成多项目成员', [a.id, b.id]), person('合成候选成员', [b.id])]), requests: [], unknown: [], errors: [], external: [], scriptFailures: [] }
  const user = { id: 'syn-config-admin', username: 'synthetic-config', full_name: '合成配置管理员', role: options.role || 'admin', project_ids: [a.id, b.id] }
  await ctx.addInitScript(({ user, origin }) => { if (location.origin === origin && !sessionStorage.getItem('syn-config-init')) { localStorage.setItem('token', 'synthetic-config-token'); localStorage.setItem('user', JSON.stringify(user)); sessionStorage.setItem('syn-config-init', '1') } }, { user, origin })
  await ctx.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), p = decodeURIComponent(url.pathname).replace(/^\/api\/v1/, ''), method = req.method()
    if (url.origin !== origin) { state.external.push(url.origin); return route.abort() }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    const body = req.postDataJSON(), q = Object.fromEntries(url.searchParams)
    state.requests.push({ p, method, q, body })
    const reply = data => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ code: 200, message: 'synthetic config', data }) })
    const fail = () => route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ code: 503, message: '合成读取或保存失败' }) })
    if (method === 'GET' && p === '/projects') {
      if ((!q.include_inactive && options.failProjects) || (q.include_inactive && options.failProjectOptions)) return fail()
      return reply(q.include_inactive ? state.projects : state.projects.filter(p => p.is_active))
    }
    if (method === 'POST' && p === '/projects') {
      if (options.saveGate) await options.saveGate.promise
      const created = { ...project('syn-created', body.name), ...body }; state.projects.push(created); return reply(created)
    }
    if (method === 'PUT' && p.startsWith('/projects/')) { const index = state.projects.findIndex(row => p.endsWith(row.id)); assert.ok(index >= 0); state.projects[index] = { ...state.projects[index], ...body }; return reply(state.projects[index]) }
    if (method === 'GET' && p === '/users') {
      if (options.failMembers) return fail()
      const users = q.project_id ? state.users.filter(u => u.project_ids.includes(q.project_id)) : state.users
      const page = Number(q.page), size = Number(q.page_size), items = users.slice((page - 1) * size, page * size)
      return reply({ items: options.duplicatePage && page > 1 ? users.slice(0, size) : items, total: users.length, page, page_size: size })
    }
    if (method === 'PATCH' && p.startsWith('/users/')) {
      if (options.failSaveMember) return fail()
      const item = state.users.find(u => p.endsWith(u.id)); assert.ok(item)
      item.project_ids = body.project_ids ?? (body.project_id ? [body.project_id] : [])
      item.project_id = item.project_ids[0] || null; return reply(item)
    }
    if (method === 'GET' && p === '/workpoints/tree') return reply([])
    if (method === 'GET' && p === '/templates') { if (options.failTemplates) return fail(); return reply([]) }
    if (method === 'GET' && p === '/warnings/inbox/messages') return reply({ items: [], total: 0, page: 1, page_size: 30 })
    state.unknown.push({ p, method }); return route.abort()
  })
  const page = await ctx.newPage(); page.on('pageerror', e => state.errors.push(e.message))
  page.setDefaultTimeout(10000)
  page.on('response', res => { if (res.status() >= 400 && !new URL(res.url()).pathname.startsWith('/api/')) state.scriptFailures.push({ url: res.url(), status: res.status() }) })
  const result = { name, passed: false }
  try {
    await page.goto(`${base}${options.path || `/settings/project?tab=${options.tab || 'projects'}`}`)
    if (!options.path) await page.getByRole('navigation', { name: '项目配置任务' }).waitFor()
    await check({ page, state, options, dialog: () => page.getByRole('dialog') })
    assert.deepEqual(state.unknown, []); assert.deepEqual(state.external, []); assert.deepEqual(state.errors, [])
    await page.screenshot({ path: resolve(output, `${name}.png`) })
    result.passed = true
  } catch (e) { result.error = e.message; await page.screenshot({ path: resolve(output, `${name}-failed.png`) }).catch(() => {}) }
  finally { options.saveGate?.release(); result.requests = state.requests; result.errors = state.errors; result.unknown = state.unknown; result.scriptFailures = state.scriptFailures; results.push(result); await ctx.close(); console.log(JSON.stringify({ name, passed: result.passed, error: result.error, scriptFailures: state.scriptFailures })) }
}
const create = async s => { await s.page.getByRole('button', { name: '新建项目', exact: true }).click(); await s.dialog().getByLabel('项目名称', { exact: true }).fill('合成首次项目'); await s.dialog().getByLabel('项目编号', { exact: true }).fill('SYN-FIRST'); await s.dialog().getByRole('button', { name: '保存', exact: true }).click() }
const members = async s => { await s.page.getByRole('row').filter({ hasText: a.name }).getByRole('button', { name: '成员', exact: true }).click() }
try {
  for (const mobile of [false, true]) await run(`project-time-environment-${mobile ? 390 : 1440}`, { projects: [], mobile }, async s => {
    await s.page.getByRole('button', { name: '新建项目', exact: true }).click()
    await s.dialog().getByLabel('项目名称', { exact: true }).fill('合成时区项目')
    await s.dialog().getByLabel('项目编号', { exact: true }).fill('SYN-TIME')
    await s.dialog().getByLabel('项目时区', { exact: true }).fill('Africa/Lagos')
    await s.dialog().getByText('历史未配置', { exact: true }).click()
    await s.page.getByRole('option', { name: '实际业务', exact: true }).click()
    await s.dialog().getByRole('button', { name: '保存', exact: true }).click()
    await s.dialog().waitFor({ state: 'hidden' })
    const created = s.state.requests.find(r => r.method === 'POST' && r.p === '/projects')
    assert.equal(created.body.timezone, 'Africa/Lagos'); assert.equal(created.body.data_environment, 'production')
    await s.page.getByRole('row').filter({ hasText: '合成时区项目' }).getByRole('button', { name: '编辑', exact: true }).click()
    assert.equal(await s.dialog().getByLabel('项目时区', { exact: true }).inputValue(), 'Africa/Lagos')
    await s.dialog().getByText('实际业务', { exact: true }).waitFor()
    await s.page.screenshot({ path: resolve(output, `project-time-${mobile ? 390 : 1440}.png`), animations: 'disabled' })
  })
  for (const mobile of [false, true]) await run(`first-project-refresh-${mobile ? 390 : 1440}`, { projects: [], mobile }, async s => {
    await create(s); await s.page.getByRole('dialog').waitFor({ state: 'hidden' })
    await s.page.locator('header').getByRole('combobox').filter({ hasText: '合成首次项目' }).waitFor({ timeout: 5000 })
    await s.page.getByRole('navigation', { name: '项目配置任务' }).getByRole('button', { name: /^工程结构与清单/ }).click()
    await s.page.getByRole('button', { name: '新建节点', exact: true }).waitFor()
    assert.equal(await s.page.getByRole('button', { name: '新建节点', exact: true }).isEnabled(), true)
    assert.ok(s.state.requests.filter(r => r.p === '/workpoints/tree').every(r => r.q.project_id === 'syn-created'))
  })
  await run('project-list-failure-retry', { failProjects: true }, async s => {
    await s.page.getByTestId('project-load-error').waitFor({ timeout: 5000 })
    assert.equal(await s.page.getByText('未分配项目，请联系管理员', { exact: true }).count(), 0)
    s.options.failProjects = false; await s.page.getByTestId('project-load-error').getByRole('button', { name: '重读项目', exact: true }).click()
    await s.page.locator('header').getByRole('combobox').filter({ hasText: a.name }).waitFor()
  })
  await run('empty-structure-no-unscoped-api', { projects: [], tab: 'workpoints' }, async s => {
    await s.page.getByText('请先新建或选择项目，再配置工程结构与清单。', { exact: true }).waitFor({ timeout: 5000 })
    assert.equal(s.state.requests.filter(r => r.p === '/workpoints/tree').length, 0)
  })
  await run('edit-project-refresh-name', {}, async s => {
    await s.page.getByRole('row').filter({ hasText: a.name }).getByRole('button', { name: '编辑', exact: true }).click()
    await s.dialog().getByLabel('项目名称', { exact: true }).fill('合成改名项目')
    await s.dialog().getByRole('button', { name: '保存', exact: true }).click()
    await s.page.locator('header').getByRole('combobox').filter({ hasText: '合成改名项目' }).waitFor({ timeout: 5000 })
  })
  await run('deactivate-current-project-refresh', {}, async s => {
    await s.page.getByLabel(`更多操作 ${a.name}`, { exact: true }).click(); await s.page.getByRole('menuitem', { name: '停用项目', exact: true }).click()
    await s.page.locator('header').getByRole('combobox').filter({ hasText: b.name }).waitFor({ timeout: 5000 })
  })
  await run('add-member-preserves-other-project', {}, async s => {
    await members(s); await s.dialog().getByRole('button', { name: '加入', exact: true }).click()
    await s.dialog().getByText('已分配成员（2）', { exact: true }).waitFor()
    assert.deepEqual(s.state.users.find(u => u.id === '合成候选成员').project_ids, [b.id, a.id])
  })
  await run('remove-member-preserves-other-project', {}, async s => {
    await members(s); await s.dialog().getByRole('button', { name: '移出本项目 合成多项目成员', exact: true }).click({ timeout: 5000 })
    await s.dialog().getByText('已分配成员（0）', { exact: true }).waitFor()
    assert.deepEqual(s.state.users.find(u => u.id === '合成多项目成员').project_ids, [b.id])
  })
  await run('members-fetch-error-retry', { failMembers: true }, async s => {
    await members(s); await s.dialog().getByRole('alert').waitFor({ timeout: 5000 }); assert.equal(await s.dialog().getByText('暂无成员', { exact: true }).count(), 0)
    s.options.failMembers = false; await s.dialog().getByRole('button', { name: '重读成员', exact: true }).click(); await s.dialog().getByText('已分配成员（1）', { exact: true }).waitFor()
  })
  await run('member-save-error-visible', { failSaveMember: true }, async s => {
    await members(s); await s.dialog().getByRole('button', { name: '加入', exact: true }).click(); await s.dialog().getByRole('alert').filter({ hasText: '合成读取或保存失败' }).waitFor()
    assert.equal(s.state.users.find(u => u.id === '合成候选成员').project_ids.includes(a.id), false)
  })
  await run('complete-member-pagination', { users: Array.from({ length: 205 }, (_, i) => person(`合成人员${i}`, [a.id])) }, async s => {
    await members(s); await s.dialog().getByText('已分配成员（205）', { exact: true }).waitFor({ timeout: 5000 }); assert.ok(s.state.requests.some(r => r.p === '/users' && r.q.page === '2'))
  })
  await run('invalid-member-pagination-rejected', { users: Array.from({ length: 205 }, (_, i) => person(`合成人员${i}`, [a.id])), duplicatePage: true }, async s => {
    await members(s); await s.dialog().getByRole('alert').filter({ hasText: '成员分页数据不完整，请重试' }).waitFor({ timeout: 5000 }); assert.equal(await s.dialog().getByRole('button', { name: '加入', exact: true }).count(), 0)
  })
  await run('unsaved-project-form-discard-explicit', {}, async s => {
    await s.page.getByRole('button', { name: '新建项目', exact: true }).click(); await s.dialog().getByLabel('项目名称', { exact: true }).fill('合成未保存项目'); await s.dialog().getByRole('button', { name: '取消', exact: true }).click()
    await s.page.getByRole('dialog').filter({ hasText: '项目输入尚未保存' }).waitFor({ timeout: 5000 }); await s.page.getByRole('button', { name: '继续编辑', exact: true }).click(); assert.equal(await s.dialog().getByLabel('项目名称', { exact: true }).inputValue(), '合成未保存项目')
    await s.dialog().getByRole('button', { name: '取消', exact: true }).click(); await s.page.getByRole('button', { name: '放弃输入', exact: true }).click(); assert.equal(s.state.requests.filter(r => r.method === 'POST').length, 0)
  })
  await run('busy-project-form-blocks-dismissal', { saveGate: gate() }, async s => {
    await create(s); await s.dialog().getByRole('button', { name: '保存中...', exact: true }).waitFor(); assert.equal(await s.dialog().getByRole('button', { name: '取消', exact: true }).isDisabled(), true)
    await s.page.keyboard.press('Escape'); assert.equal(await s.dialog().count(), 1); s.options.saveGate.release(); await s.dialog().waitFor({ state: 'hidden' }); assert.equal(s.state.requests.filter(r => r.method === 'POST').length, 1)
  })
  await run('users-complete-paging-and-local-search', { path: '/settings/users', users: Array.from({ length: 205 }, (_, i) => person(`合成人员${i}`, [a.id])) }, async s => {
    await s.page.getByText('205 名用户 · 205 名启用', { exact: true }).waitFor()
    await s.page.getByLabel('搜索账号', { exact: true }).fill('合成人员204'); await s.page.getByRole('row').filter({ hasText: '合成人员204' }).waitFor()
    assert.ok(s.state.requests.some(r => r.p === '/users' && r.q.page === '2'))
  })
  await run('users-project-options-failure-blocks-save-and-retries', { path: '/settings/users', failProjectOptions: true }, async s => {
    await s.page.getByRole('row').filter({ hasText: '合成多项目成员' }).getByRole('button', { name: '权限与项目', exact: true }).click()
    await s.dialog().getByRole('alert').filter({ hasText: '项目候选加载失败' }).waitFor(); assert.equal(await s.dialog().getByRole('button', { name: '保存', exact: true }).isDisabled(), true)
    assert.equal(s.state.requests.filter(r => r.method === 'PATCH').length, 0)
    s.options.failProjectOptions = false; await s.dialog().getByRole('button', { name: '重读项目候选', exact: true }).click()
    await s.dialog().getByRole('button', { name: '保存', exact: true }).waitFor(); await s.dialog().getByLabel('姓名', { exact: true }).fill('合成改名成员'); await s.dialog().getByRole('button', { name: '保存', exact: true }).click(); await s.dialog().waitFor({ state: 'hidden' })
    assert.deepEqual(s.state.requests.find(r => r.method === 'PATCH').body.project_ids, [a.id, b.id])
  })
  await run('users-missing-project-id-preserved-on-save', { path: '/settings/users', projects: [a] }, async s => {
    await s.page.getByRole('row').filter({ hasText: '合成多项目成员' }).getByRole('button', { name: '权限与项目', exact: true }).click()
    await s.dialog().getByRole('alert').filter({ hasText: '部分原项目未取得候选' }).waitFor(); await s.dialog().getByLabel('姓名', { exact: true }).fill('合成改名成员'); await s.dialog().getByRole('button', { name: '保存', exact: true }).click(); await s.dialog().waitFor({ state: 'hidden' })
    assert.deepEqual(s.state.requests.find(r => r.method === 'PATCH').body.project_ids, [a.id, b.id])
  })
  await run('template-load-error-no-request-storm', { tab: 'templates', failTemplates: true }, async s => {
    await s.page.getByRole('alert').filter({ hasText: '合成读取或保存失败' }).waitFor()
    // 时间窗口用于发现错误反馈造成的请求循环；不代替业务状态等待。
    await s.page.waitForTimeout(600)
    const before = s.state.requests.filter(r => r.p === '/templates').length
    assert.ok(before <= 2, `模板加载失败导致 ${before} 次重复读取`)
    await s.page.getByRole('alert').filter({ hasText: '合成读取或保存失败' }).getByRole('button', { name: 'Close', exact: true }).click()
    await s.page.waitForTimeout(600)
    assert.equal(s.state.requests.filter(r => r.p === '/templates').length, before)
    assert.equal(s.state.requests.filter(r => r.p === '/projects' && r.q.include_inactive).length <= 2, true)
  })
} finally { await browser.close(); await writeFile(resolve(output, 'results.json'), JSON.stringify({ scope: 'all APIs synthetic; explicit receivers only; no real database/model/external requests', results }, null, 2)); console.log(JSON.stringify({ output, passed: results.filter(r => r.passed).length, total: results.length })) }
if (results.some(r => !r.passed)) process.exitCode = 1
