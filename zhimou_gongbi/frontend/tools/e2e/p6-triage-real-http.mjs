/** R18: task assignment in built App UI and actual HTTP, only against a caller-owned synthetic run.
 * The caller owns the PostgreSQL, app.main and Vite processes. This program
 * starts no service, reads no dotenv, injects no authentication and mocks no API.
 * ZHIMOU_DECISION_UI_BASE and ZHIMOU_DECISION_FIXTURE are mandatory.
 */
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFile, writeFile, mkdir, realpath } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const frontend = fileURLToPath(new URL('../../', import.meta.url))
const repository = path.resolve(frontend, '../..')
const base = process.env.ZHIMOU_DECISION_UI_BASE || ''
assert.match(base, /^http:\/\/127\.0\.0\.1:[1-9][0-9]{1,4}$/)
const port = Number(new URL(base).port)
assert.ok(port <= 65535 && ![3000, 8000, 8001].includes(port), 'Never target an original application port')
const runtime = await realpath(path.join(repository, '.runtime'))
const fixturePath = await realpath(process.env.ZHIMOU_DECISION_FIXTURE || '__missing_owned_fixture__')
const ownedRoot = path.dirname(fixturePath)
assert.equal(path.dirname(ownedRoot), runtime, 'Fixture must belong to a direct .runtime child')
assert.match(path.basename(ownedRoot), /^mainline-pg-[A-Za-z0-9-]+$/)
assert.equal(path.extname(fixturePath).toLowerCase(), '.json')
const fixtureBytes = await readFile(fixturePath)
const fixture = JSON.parse(fixtureBytes)
assert.equal(fixture.schema_version, 'c04_integrated_fixture_v1')
assert.equal(fixture.synthetic, true); assert.equal(fixture.owned, true)
assert.equal(await realpath(fixture.owned_root), ownedRoot)
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const ids = { project: fixture.project.id, import: fixture.import_id, p6_task: fixture.p6_task.id, work_task: fixture.work_task.id, workpoint: fixture.workpoint.id }
for (const [name, id] of Object.entries(ids)) assert.match(id, uuid, `Missing synthetic ${name}`)
for (const name of ['manager', 'owner', 'reviewer']) {
  const account = fixture.accounts[name]
  assert.match(account.id, uuid); assert.ok(account.username && account.password)
}
assert.equal(new Set(Object.values(fixture.accounts).map(account => account.id)).size, 3)
assert.equal(fixture.accounts.manager.role, 'manager')
assert.equal(fixture.accounts.owner.role, 'technician')
assert.equal(fixture.accounts.reviewer.role, 'project_manager')
for (const name of ['discovery', 'rectification', 'review']) assert.match(fixture.evidence[name].id, uuid)
assert.match(fixture.as_of, /^\d{4}-\d{2}-\d{2}$/)
assert.ok(fixture.review.start_date > fixture.as_of && fixture.review.end_date >= fixture.review.start_date)
assert.ok(/Z$/.test(fixture.fact_cutoff) && /Z$/.test(fixture.review.fact_cutoff))

const sha = value => createHash('sha256').update(value).digest('hex')
const escape = value => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const passwords = new RegExp(Object.values(fixture.accounts).map(account => escape(account.password)).join('|'), 'g')
const safe = value => String(value).replace(passwords, '[synthetic-password-redacted]')
  .replace(/eyJ[A-Za-z0-9_.-]+/g, '[token-redacted]').replace(/Bearer\s+\S+/gi, 'Bearer [redacted]').slice(0, 1800)
const timestamp = new Date().toISOString().replace(/[:.]/g, '-')
const output = path.join(ownedRoot, `p6-triage-real-ui-${timestamp}`)
await mkdir(output, { recursive: false })
assert.equal(await realpath(output), output, 'Evidence directory must not redirect through a link')
const proof = { kind: 'synthetic_real_app_ui_real_http', status: 'running', frontend_origin: base,
  fixture_sha256: sha(fixtureBytes), fixture_schema: fixture.schema_version, ids, cases: [], screenshots: [],
  api_errors: [], browser_errors: [], external_requests: [], unexpected_mutations: [], http: [],
  limitations: [
    'All accounts, PostgreSQL records, original PNG files and quantities belong to this owned synthetic run.',
    'This tests actual UI, actual application HTTP and role transitions, not a real project pilot or business benefit.',
    'No business endpoint is fulfilled or mocked; browser requests outside the exact owned frontend origin are rejected.',
    'Every business mutation comes from a visible application control. Independent HTTP verification is GET-only.',
    'A technical close with insufficient evidence and unknown cost is never recorded as proven improvement.',
  ] }
const save = () => writeFile(path.join(output, 'result.json'), JSON.stringify(proof, null, 2) + '\n', 'utf8')
const sessions = []
let browser, current, decision
const dialog = session => session.page.getByTestId('issue-closure-dialog')
const number = value => { assert.notEqual(value, null); assert.notEqual(value, undefined); assert.notEqual(value, ''); assert.ok(Number.isFinite(Number(value))); return Number(value) }
const expectedComparison = {
  remainingQuantity: '80', unit: 'm', availableShifts: '6', currency: 'USD',
  measures: [
    { id: '0', name: '当前组织', productivity: '10', preparationShifts: '1', mobilizationCost: '0', incrementalCostPerShift: '5', basis: '合成岗位假设：当前组织，独立核对有效生产率与资源可用性' },
    { id: '1', name: '资源增配', productivity: '20', preparationShifts: '1', mobilizationCost: '100', incrementalCostPerShift: '10', basis: '合成岗位假设：资源增配，独立核对有效生产率与资源可用性' },
    { id: '2', name: '作业面调整', productivity: '8', preparationShifts: '0', mobilizationCost: '50', incrementalCostPerShift: '3', basis: '合成岗位假设：作业面调整，独立核对有效生产率与资源可用性' },
  ],
}
const selectionReason = '同一任务余量下资源增配满足六个作业日窗口，实际到位与费用仍须独立复查'
const reviewGoal = '按基线后独立观察区间核对批准净量、半日岗位记录及未知费用，不把销项认定为收益'

async function screenshot(session, name, width = 1440) {
  await session.page.setViewportSize({ width, height: width === 390 ? 844 : 1000 })
  await session.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  const layout = await session.page.evaluate(() => ({ width: document.documentElement.clientWidth, document: document.documentElement.scrollWidth, body: document.body.scrollWidth, dialog: document.querySelector('[role="dialog"]')?.getBoundingClientRect().width || null }))
  const filename = `${session.role}-${name}-${width}.png`
  await session.page.screenshot({ path: path.join(output, filename), fullPage: true, animations: 'disabled' })
  proof.screenshots.push({ role: session.role, name, file: filename, layout })
  assert.ok(Math.max(layout.document, layout.body) <= layout.width + 1, `Page overflow: ${JSON.stringify(layout)}`)
  if (layout.dialog) assert.ok(layout.dialog <= layout.width + 1, 'Dialog must fit within the viewport')
}
async function bothScreens(session, name) {
  await screenshot(session, name); await screenshot(session, name, 390)
  await session.page.setViewportSize({ width: 1440, height: 1000 })
}
async function runCase(name, task) {
  const started = Date.now()
  try { const result = await task(); proof.cases.push({ name, status: 'passed', elapsed_ms: Date.now() - started, ...(result || {}) }); console.log(`PASS ${name}`) }
  catch (error) {
    const record = { name, status: 'failed', elapsed_ms: Date.now() - started, error: safe(error.message) }
    if (current) {
      const filename = `failure-${proof.cases.length + 1}-${current.role}.png`
      await current.page.screenshot({ path: path.join(output, filename), fullPage: true, animations: 'disabled' }).then(() => { record.screenshot = filename }).catch(() => {})
      record.page_text = safe(await current.page.locator('body').innerText().catch(() => ''))
    }
    proof.cases.push(record); console.error(`FAIL ${name}: ${safe(error.message).split('\n')[0]}`)
    throw error
  } finally { await save() }
}
async function createSession(role) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'zh-CN', timezoneId: 'UTC', serviceWorkers: 'block' })
  const session = { role, context, page: await context.newPage() }
  sessions.push(session); current = session
  session.page.setDefaultTimeout(35000)
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url())
    if (url.origin !== base || /[?&](token|access_token|password|secret)=/i.test(url.search)) {
      proof.external_requests.push({ role, method: request.method(), origin: url.origin, path: url.pathname, reason: url.origin !== base ? 'outside_owned_origin' : 'credential_in_url' })
      return route.abort('blockedbyclient')
    }
    // No fulfill/mock path exists. All application requests reach real Vite/API.
    await route.continue()
  })
  await context.routeWebSocket('**/*', socket => {
    const url = new URL(socket.url()), frontendUrl = new URL(base)
    if (url.protocol !== 'ws:' || url.hostname !== frontendUrl.hostname || url.port !== frontendUrl.port) {
      proof.external_requests.push({ role, method: 'WEBSOCKET', origin: url.origin, path: url.pathname, reason: 'outside_owned_origin' })
      socket.close({ code: 1008, reason: 'Only the owned loopback websocket is allowed' })
      return
    }
    socket.connectToServer()
  })
  session.page.on('pageerror', error => proof.browser_errors.push({ role, error: safe(error.message) }))
  session.page.on('requestfailed', request => {
    const url = new URL(request.url()), failure = request.failure()?.errorText || 'unknown'
    if (url.origin === base && url.pathname.startsWith('/api/') && !failure.includes('ERR_ABORTED')) proof.api_errors.push({ role, method: request.method(), path: url.pathname, failure: safe(failure) })
  })
  session.page.on('response', response => {
    const request = response.request(), url = new URL(response.url())
    if (!url.pathname.startsWith('/api/')) return
    const record = { role, method: request.method(), path: url.pathname, status: response.status() }
    proof.http.push(record)
    if (response.status() >= 400 && !(response.status() === 409 && request.method() === 'PATCH' && url.pathname === `/api/v1/issues/${ids.issue}`)) proof.api_errors.push(record)
    if (!['GET', 'HEAD', 'OPTIONS'].includes(record.method) && !(
      (record.method === 'POST' && (record.path === '/api/v1/auth/login' || record.path === '/api/v1/issues' ||
        /^\/api\/v1\/issues\/[0-9a-f-]+\/transition$/.test(record.path) || /^\/api\/v1\/warnings\/[0-9a-f-]+\/issue$/.test(record.path))) ||
      (record.method === 'PATCH' && /^\/api\/v1\/issues\/[0-9a-f-]+$/.test(record.path))
    )) proof.unexpected_mutations.push(record)
  })
  return session
}
async function settled(session) { await session.page.waitForLoadState('networkidle', { timeout: 45000 }) }
async function navigate(session, pathname) {
  current = session
  await session.page.goto(`${base}${pathname}`, { waitUntil: 'domcontentloaded' }); await settled(session)
  assert.equal(new URL(session.page.url()).pathname, new URL(pathname, base).pathname, 'Authorized page must not silently redirect')
}
async function choose(session, label, option) {
  await session.page.getByRole('combobox', { name: label, exact: false }).click()
  await session.page.getByRole('option', { name: option, exact: true }).click()
}
async function realGet(session, endpoint) {
  assert.ok(endpoint.startsWith('/') && !endpoint.startsWith('//') && !/[?&](token|password|secret)=/i.test(endpoint))
  const response = await session.page.evaluate(async endpoint => {
    const token = localStorage.getItem('token')
    const result = await fetch(`/api/v1${endpoint}`, { method: 'GET', headers: token ? { Authorization: `Bearer ${token}` } : {} })
    return { status: result.status, body: result.headers.get('content-type')?.includes('json') ? await result.json() : null }
  }, endpoint)
  assert.equal(response.status, 200, `Actual GET ${endpoint}`); assert.equal(response.body?.code, 200)
  return response.body.data
}
async function uiMutation(session, endpoint, action) {
  const waiting = session.page.waitForResponse(response => new URL(response.url()).pathname === `/api/v1${endpoint}` && response.request().method() === 'POST')
  await action()
  const response = await waiting
  assert.equal(response.status(), 200, `Actual visible UI mutation ${endpoint}`)
  const body = await response.json(); assert.equal(body.code, 200)
  await settled(session)
  return { data: body.data, input: response.request().postDataJSON() }
}
async function login(role) {
  const session = await createSession(role), account = fixture.accounts[role]
  await navigate(session, '/login')
  await session.page.getByLabel('用户名', { exact: true }).fill(account.username)
  await session.page.getByLabel('密码', { exact: true }).fill(account.password)
  const waiting = session.page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/auth/login' && response.request().method() === 'POST')
  await session.page.getByRole('button', { name: '登录', exact: true }).click()
  const logged = await waiting; assert.equal(logged.status(), 200)
  const actual = (await logged.json()).data.user
  assert.equal(actual.id, account.id); assert.equal(actual.role, account.role); assert.equal(actual.username, account.username)
  await session.page.waitForURL(`${base}/dashboard`); await session.page.getByRole('heading', { name: '今日工作', exact: true }).waitFor(); await settled(session)
  const projects = await realGet(session, '/projects')
  assert.ok(projects.some(project => project.id === ids.project && project.name === fixture.project.name))
  if (await session.page.evaluate(() => localStorage.getItem('currentProjectId')) !== ids.project) {
    await session.page.locator('.MuiAppBar-root').getByRole('combobox').click()
    await session.page.getByRole('option', { name: fixture.project.name, exact: true }).click(); await settled(session)
  }
  assert.equal(await session.page.evaluate(() => localStorage.getItem('currentProjectId')), ids.project)
  return session
}
assert.ok(fixture.r17 && fixture.r17.source_rows === 52)
const cutoff = fixture.r17.fact_cutoff
const p6Path = `/project-control/plan/p6?${new URLSearchParams({ import_id: ids.import, risk_task_id: ids.p6_task, as_of: fixture.as_of, fact_cutoff: cutoff })}`
const taskDialog = s => s.page.getByRole('dialog', { name: '施工任务核对', exact: true })
const issueDialog = s => s.page.getByTestId('issue-closure-dialog')
const warningDialog = s => s.page.getByTestId('warning-closure-dialog')
const leaveDialog = s => s.page.getByRole('dialog', { name: '内容尚未保存', exact: true })
const sourceReturn = d => d.getByRole('button', { name: '返回来源工作区', exact: true })
const summaryScope = new URLSearchParams({ project_id: ids.project, as_of: fixture.as_of, fact_cutoff: cutoff, work_task_id: ids.work_task, include_closed: 'true' })
const entries = s => realGet(s, `/ledger/tasks/${ids.work_task}/entries?${new URLSearchParams({ project_id: ids.project, as_of: fixture.as_of, fact_cutoff: cutoff, offset: '50', limit: '50' })}`)
async function selectTask(s, code) {
  const field = s.page.getByRole('combobox', { name: '关联施工任务', exact: true })
  await s.page.waitForFunction(() => Array.from(document.querySelectorAll('input')).some(el => el.getAttribute('role') === 'combobox' && el.id && document.querySelector(`label[for="${el.id}"]`)?.textContent?.includes('关联施工任务') && !el.disabled))
  await field.fill(code)
  await s.page.getByRole('option', { name: new RegExp('^' + escape(code) + ' · ') }).click()
}
let taskSource, warningSource, issueSource, secondPage
async function taskReady(s) {
  await taskDialog(s).waitFor(); await taskDialog(s).getByRole('button', { name: '回查日报与影像' }).first().waitFor()
  assert.ok(await taskDialog(s).getByRole('button', { name: '上一页来源', exact: true }).isEnabled())
  const q = new URLSearchParams(new URL(s.page.url()).search)
  assert.equal(q.get('source_offset'), '50'); assert.equal(q.get('focus_task_id'), ids.work_task)
  assert.equal(q.get('fact_cutoff'), cutoff); assert.deepEqual(q.getAll('work_task_id'), [ids.work_task])
}
async function explicitMutation(s, method, endpoint, action, expectedStatus = 200) {
  current = s
  const waiting = s.page.waitForResponse(r => new URL(r.url()).pathname === `/api/v1${endpoint}` && r.request().method() === method)
  await action(); const response = await waiting
  assert.equal(response.status(), expectedStatus, `Visible ${method} ${endpoint}`)
  const body = await response.json(); await settled(s)
  return { data: body.data, input: response.request().postDataJSON(), status: response.status() }
}
async function issueReady(s) {
  await issueDialog(s).waitFor(); await issueDialog(s).getByRole('button', { name: '保存要求与责任', exact: true }).waitFor()
  await s.page.waitForFunction(() => Array.from(document.querySelectorAll('[data-testid="issue-closure-dialog"] button')).some(el => el.textContent === '保存要求与责任' && !el.matches(':disabled')))
  assert.ok(await issueDialog(s).getByRole('button', { name: '保存要求与责任', exact: true }).isEnabled())
}
async function chooseEvidence(s, label, phase) { await choose(s, label, fixture.evidence[phase].filename) }
try {
  await save();browser=await chromium.launch({headless:true})
  const manager=await login('manager')
  const queue=()=>manager.page.getByLabel('优先核查清单',{exact:true})
  await runCase('actual variance fields support critical overdue priority and unknown mapping separately',async()=>{
    await navigate(manager,p6Path);await queue().getByRole('table',{name:'优先核查作业'}).waitFor()
    const variance=await realGet(manager,`/p6/variance?${new URLSearchParams({project_id:ids.project,import_id:ids.import,as_of:fixture.as_of,fact_cutoff:cutoff})}`)
    const row=variance.items.find(i=>i.p6_task_id===ids.p6_task);assert.equal(row.is_critical,true);assert.equal(number(row.total_float_hours),0);assert.equal(row.critical_basis,'p6_export');assert.equal(row.status,'lagging');assert.equal(number(row.actual_quantity),20)
    assert.equal(variance.items.find(i=>i.p6_task_id===fixture.r20.unmapped_id).status,'no_data')
    await queue().getByText('逾期＋关键标记',{exact:true}).waitFor();await queue().getByText('P6导出关键标记',{exact:true}).waitFor();assert.equal(await queue().getByRole('button',{name:new RegExp(escape(fixture.r20.excluded_code))}).count(),0)
    const table=queue().getByRole('table',{name:'优先核查作业'});assert.ok((await table.getByRole('row').nth(1).innerText()).includes(fixture.r20.critical_code))
    proof.variance_checks={critical_id:row.p6_task_id,is_critical:row.is_critical,total_float_hours:row.total_float_hours,critical_basis:row.critical_basis,status:row.status,actual_quantity:row.actual_quantity,source_kind:'synthetic'}
    await bothScreens(manager,'actual-priority-queue')
  })
  await runCase('actual queue search and classification preserve the bookmarked task and quantities',async()=>{
    await queue().getByLabel('查找核查作业',{exact:true}).fill(fixture.r20.unmapped_code)
    await queue().getByRole('button',{name:new RegExp(escape(fixture.r20.unmapped_code))}).waitFor()
    assert.equal(new URL(manager.page.url()).searchParams.get('risk_task_id'),ids.p6_task)
    await queue().getByLabel('查找核查作业',{exact:true}).fill('')
    await choose(manager,'核查分类','全部作业');await queue().getByText('作业已排除',{exact:true}).waitFor()
    await queue().getByRole('button',{name:new RegExp('^核查 '+escape(fixture.r20.critical_code))}).click();await settled(manager)
    const q=new URL(manager.page.url()).searchParams;assert.equal(q.get('import_id'),ids.import);assert.equal(q.get('risk_task_id'),ids.p6_task);assert.equal(q.get('as_of'),fixture.as_of);assert.equal(q.get('fact_cutoff'),cutoff)
    const summary=await realGet(manager,`/ledger/task-center?${summaryScope}`);assert.equal(summary.items[0].actual_total,20)
    assert.equal((await realGet(manager,`/issues?project_id=${ids.project}`)).length,0)
  })
  const reviewer=await login('reviewer')
  await runCase('second authorized role reads the same actual queue without writing any business object',async()=>{
    await navigate(reviewer,p6Path);await reviewer.page.getByLabel('优先核查清单',{exact:true}).getByText('逾期＋关键标记',{exact:true}).waitFor()
    await bothScreens(reviewer,'shared-priority-queue')
    assert.equal((await realGet(reviewer,`/issues?project_id=${ids.project}`)).length,0)
    assert.ok(proof.http.filter(i=>!['GET','HEAD','OPTIONS'].includes(i.method)).every(i=>i.path==='/api/v1/auth/login'))
  })
  assert.equal(proof.cases.length,3);assert.equal(proof.api_errors.length,0);assert.equal(proof.browser_errors.length,0);assert.equal(proof.external_requests.length,0);assert.equal(proof.unexpected_mutations.length,0);proof.status='passed'
} catch (error) { proof.status = 'failed'; proof.error = safe(error.message) }
finally {
  for (const s of sessions) await s.context.close().catch(() => {})
  await browser?.close(); await save()
  console.log(JSON.stringify({ status: proof.status, cases: proof.cases.length, passed: proof.cases.filter(x => x.status === 'passed').length, http: proof.http.length, screenshots: proof.screenshots.length, output }))
}
process.exitCode = proof.status === 'passed' ? 0 : 1
