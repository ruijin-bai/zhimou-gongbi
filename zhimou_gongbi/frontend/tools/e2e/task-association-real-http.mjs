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
const output = path.join(ownedRoot, `task-association-real-ui-${timestamp}`)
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
      (record.method === 'POST' && (record.path === '/api/v1/auth/login' ||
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
  await save(); browser = await chromium.launch({ headless: true })
  const manager = await login('manager')
  await runCase('frozen P6 actual HTTP links the exact20m task and microsecond cutoff', async () => {
    await navigate(manager, p6Path)
    const risk = await realGet(manager, `/p6/imports/${ids.import}/risk?${new URLSearchParams({ project_id: ids.project, p6_task_id: ids.p6_task, as_of: fixture.as_of, fact_cutoff: cutoff })}`)
    assert.equal(risk.project_id, ids.project); assert.equal(risk.p6_task_id, ids.p6_task)
    assert.equal(number(risk.actual.net_quantity), 20)
    await manager.page.getByRole('button', { name: '核对批准实绩与证据', exact: true }).click()
    await taskDialog(manager).getByRole('button', { name: '下一页来源', exact: true }).waitFor()
    const summary = await realGet(manager, `/ledger/task-center?${summaryScope}`)
    assert.equal(summary.items.length, 1); assert.equal(summary.items[0].work_task_id, ids.work_task); assert.equal(summary.items[0].actual_total, 20)
    assert.equal(summary.items[0].todos.length, 2)
  })
  await runCase('actual52 sources page50 retains two exact published references', async () => {
    await taskDialog(manager).getByRole('button', { name: '下一页来源', exact: true }).click()
    secondPage = await entries(manager); assert.equal(secondPage.offset, 50); assert.equal(secondPage.items.length, 2); assert.equal(secondPage.has_more, false)
    for (const row of secondPage.items) {
      assert.equal(row.work_task_id, ids.work_task); assert.equal(row.source_log_id, fixture.r17.log_id); assert.equal(row.source_revision, 3)
      assert.deepEqual(row.evidence_image_ids, [fixture.evidence.discovery.id])
      await taskDialog(manager).getByText(new RegExp(`账本 ${escape(row.id)}$`)).waitFor()
    }
    assert.ok(await taskDialog(manager).getByRole('button', { name: '下一页来源', exact: true }).isDisabled())
    await bothScreens(manager, 'task-second-source-page')
  })
  await runCase('frozen source image is the exact real synthetic PNG and readonly', async () => {
    await taskDialog(manager).getByRole('button', { name: '发布时的影像标识', exact: true }).first().click()
    await taskDialog(manager).getByRole('button', { name: '查看引用影像 1', exact: true }).first().click()
    await manager.page.getByRole('heading', { name: '影像详情', exact: true }).waitFor()
    const drawer = manager.page.locator('.MuiDrawer-paper')
    await drawer.getByText(/不证明文件内容与发布时完全相同/).waitFor()
    const img = drawer.locator('img').first(); await img.waitFor()
    assert.ok(await img.evaluate(el => el.complete && el.naturalWidth === 128 && el.naturalHeight === 96))
    const fileHash = await img.evaluate(async el => {
      const response = await fetch(el.currentSrc || el.src)
      if (!response.ok) throw new Error('Displayed file must remain readable')
      const digest = await crypto.subtle.digest('SHA-256', await response.arrayBuffer())
      return Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, '0')).join('')
    })
    assert.equal(fileHash, fixture.evidence.discovery.sha256, 'Displayed original bytes must match the exact synthetic frozen reference')
    proof.displayed_original_sha256 = fileHash
    assert.equal(await drawer.getByRole('button', { name: '保存人工确认', exact: true }).count(), 0)
    await bothScreens(manager, 'frozen-source-image')
  })
  await runCase('published revision3 image opens current revision4 log with explicit discrepancy', async () => {
    await manager.page.locator('.MuiDrawer-paper').getByRole('button', { name: '打开日报', exact: true }).click()
    await manager.page.getByText(/修订不同，当前正文与绑定影像不能当作发布时的原件/).waitFor()
    const q = new URLSearchParams(new URL(manager.page.url()).search)
    assert.equal(q.get('source_revision'), '3'); assert.ok(secondPage.items.some(row => row.id === q.get('source_entry_id')))
    const log = await realGet(manager, `/daily-logs/${fixture.r17.log_id}`)
    assert.equal(log.revision_number, 4); assert.equal(log.source_kind, 'synthetic')
    await bothScreens(manager, 'log-revision-mismatch')
  })
  await runCase('log return restores the real second source page and cutoff', async () => {
    await manager.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await taskReady(manager)
    taskSource = new URL(manager.page.url()).pathname + new URL(manager.page.url()).search
    const read = await entries(manager); assert.deepEqual(read.items.map(x => x.id), secondPage.items.map(x => x.id))
  })
  await runCase('task todo warning keeps exact source and dirty inline registration is protected', async () => {
    await taskDialog(manager).getByText('R17合成节点跟进 · 证据充分', { exact: true }).locator('..').getByRole('button', { name: '继续处置', exact: true }).click()
    await warningDialog(manager).getByText('R17合成节点跟进', { exact: true }).waitFor()
    assert.equal(new URL(manager.page.url()).searchParams.get('from'), taskSource)
    warningSource = new URL(manager.page.url()).pathname + new URL(manager.page.url()).search
    await warningDialog(manager).getByRole('tab', { name: '登记新整改', exact: true }).click()
    await warningDialog(manager).getByLabel('责任单位', { exact: true }).fill('R17合成班组')
    const before = (await realGet(manager, `/issues?project_id=${ids.project}`)).length
    await sourceReturn(warningDialog(manager)).click(); await leaveDialog(manager).waitFor()
    await leaveDialog(manager).getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.equal(await warningDialog(manager).getByLabel('责任单位', { exact: true }).inputValue(), 'R17合成班组')
    assert.equal((await realGet(manager, `/issues?project_id=${ids.project}`)).length, before)
    await bothScreens(manager, 'warning-inline-registration')
  })
  await runCase('explicit UI registration links exactly one real issue with owner and discovery', async () => {
    const owners = await realGet(manager, `/issues/owners?project_id=${ids.project}`)
    await choose(manager, '整改责任人', owners.find(x => x.id === fixture.accounts.owner.id).name)
    await warningDialog(manager).getByLabel('整改要求与管控措施', { exact: true }).fill('R17合成：核对交接条件后施工，闭环前独立复查')
    await warningDialog(manager).getByLabel('整改期限', { exact: true }).fill('2026-10-05')
    const taskField = warningDialog(manager).getByRole('combobox', { name: '关联施工任务', exact: true })
    assert.equal(await taskField.inputValue(), '', 'Multiple tasks cannot default to one')
    await taskField.click()
    await manager.page.getByRole('option', { name: new RegExp('^' + escape(fixture.r18.task_code) + ' · ') }).waitFor()
    assert.equal(await manager.page.getByRole('option', { name: /R18-OTHER/ }).count(), 0, 'Other-workpoint task must not be offered')
    await manager.page.keyboard.press('Escape')
    await selectTask(manager, fixture.r18.task_code)
    await chooseEvidence(manager, '发现影像', 'discovery')
    const linked = await explicitMutation(manager, 'POST', `/warnings/${fixture.r17.warning_id}/issue`, () => warningDialog(manager).getByRole('button', { name: '登记整改并关联', exact: true }).click())
    assert.equal(linked.input.create_issue.work_task_id, ids.work_task); assert.equal(linked.input.expected_version, 1); assert.equal(linked.data.created, true)
    ids.issue = linked.data.issue.id; assert.match(ids.issue, uuid)
    const actual = await realGet(manager, `/issues/${ids.issue}`)
    assert.equal(actual.work_task_id, ids.work_task); assert.equal(actual.project_id, ids.project); assert.equal(actual.owner_id, fixture.accounts.owner.id)
    assert.equal(actual.discovery_image_id, fixture.evidence.discovery.id); assert.equal(actual.workpoint_id, ids.workpoint)
    assert.deepEqual(actual.linked_warning_ids, [fixture.r17.warning_id])
    assert.equal((await realGet(manager, `/issues?project_id=${ids.project}`)).length, 1)
  })
  await runCase('linked warning enters real issue and nested source return restores warning then task', async () => {
    await warningDialog(manager).getByRole('button', { name: '前往整改办理', exact: true }).click(); await issueReady(manager)
    assert.equal(new URL(manager.page.url()).searchParams.get('from'), warningSource)
    issueSource = new URL(manager.page.url()).pathname + new URL(manager.page.url()).search
    await sourceReturn(issueDialog(manager)).click(); await warningDialog(manager).getByRole('button', { name: '前往整改办理', exact: true }).waitFor()
    assert.equal(new URL(manager.page.url()).pathname + new URL(manager.page.url()).search, warningSource)
    await sourceReturn(warningDialog(manager)).click(); await taskReady(manager)
    assert.equal(new URL(manager.page.url()).pathname + new URL(manager.page.url()).search, taskSource)
  })
  const reviewer = await login('reviewer')
  await runCase('two real sessions read same issue version before explicit update', async () => {
    await navigate(manager, issueSource); await issueReady(manager)
    await navigate(reviewer, issueSource); await issueReady(reviewer)
    const a = await realGet(manager, `/issues/${ids.issue}`), b = await realGet(reviewer, `/issues/${ids.issue}`)
    assert.equal(a.version, b.version); proof.cas_initial_version = a.version
    await issueDialog(reviewer).getByLabel('责任单位', { exact: true }).fill('R17复查人未提交输入')
    await selectTask(reviewer, fixture.r18.alternative_code)
    await issueDialog(manager).getByLabel('责任单位', { exact: true }).fill('R17经理已保存班组')
    const saved = await explicitMutation(manager, 'PATCH', `/issues/${ids.issue}`, () => issueDialog(manager).getByRole('button', { name: '保存要求与责任', exact: true }).click())
    assert.equal(saved.input.expected_version, a.version); assert.equal(saved.data.version, a.version + 1)
    assert.equal((await realGet(manager, `/issues/${ids.issue}`)).responsibility, 'R17经理已保存班组')
  })
  await runCase('real409 CAS rejects stale update and preserves draft and source guard', async () => {
    current = reviewer
    const failed = await explicitMutation(reviewer, 'PATCH', `/issues/${ids.issue}`, () => issueDialog(reviewer).getByRole('button', { name: '保存要求与责任', exact: true }).click(), 409)
    assert.equal(failed.input.expected_version, proof.cas_initial_version)
    assert.equal(failed.input.work_task_id, fixture.r18.alternative_id)
    assert.match(await issueDialog(reviewer).getByRole('combobox', { name:'关联施工任务', exact:true }).inputValue(), new RegExp(escape(fixture.r18.alternative_code)))
    assert.equal(await issueDialog(reviewer).getByLabel('责任单位', { exact: true }).inputValue(), 'R17复查人未提交输入')
    assert.equal((await realGet(reviewer, `/issues/${ids.issue}`)).responsibility, 'R17经理已保存班组')
    await sourceReturn(issueDialog(reviewer)).click(); await leaveDialog(reviewer).waitFor()
    await leaveDialog(reviewer).getByRole('button', { name: '继续编辑', exact: true }).click()
    await bothScreens(reviewer, 'real-conflict-preserved-input')
  })
  await runCase('refresh keeps rejected input until explicit resubmit with current version', async () => {
    await issueDialog(reviewer).getByRole('button', { name: '刷新最新版本', exact: true }).click(); await settled(reviewer); await issueReady(reviewer)
    assert.equal(await issueDialog(reviewer).getByLabel('责任单位', { exact: true }).inputValue(), 'R17复查人未提交输入')
    const before = await realGet(reviewer, `/issues/${ids.issue}`)
    const saved = await explicitMutation(reviewer, 'PATCH', `/issues/${ids.issue}`, () => issueDialog(reviewer).getByRole('button', { name: '保存要求与责任', exact: true }).click())
    assert.equal(saved.input.expected_version, before.version); assert.equal(saved.data.version, before.version + 1)
    assert.equal(saved.input.work_task_id, fixture.r18.alternative_id); assert.equal(saved.data.work_task_id, fixture.r18.alternative_id)
    assert.equal((await realGet(reviewer, `/issues/${ids.issue}`)).responsibility, 'R17复查人未提交输入')
    await sourceReturn(issueDialog(reviewer)).click(); await warningDialog(reviewer).getByRole('button', { name: '前往整改办理', exact: true }).waitFor()
    assert.equal(await leaveDialog(reviewer).count(), 0)
  })
  await runCase('refreshing another actor task change does not silently restore an untouched old task', async () => {
    current = manager
    await issueDialog(manager).getByLabel('责任单位', {exact:true}).fill('R18仅更新责任单位，保留他人任务调整')
    await issueDialog(manager).getByRole('button',{name:'刷新最新版本',exact:true}).click(); await settled(manager); await issueReady(manager)
    const before = await realGet(manager, `/issues/${ids.issue}`)
    assert.equal(before.work_task_id, fixture.r18.alternative_id)
    const changed = await explicitMutation(manager,'PATCH',`/issues/${ids.issue}`, () => issueDialog(manager).getByRole('button',{name:'保存要求与责任',exact:true}).click())
    assert.equal('work_task_id' in changed.input, false, 'Untouched stale task must not be posted')
    assert.equal(changed.data.work_task_id, fixture.r18.alternative_id)
    await issueDialog(manager).getByText(`关联施工任务：${fixture.r18.alternative_code} · ${fixture.r18.alternative_name}`, {exact:true}).waitFor()
    await bothScreens(manager,'explicit-task-preserved-after-refresh')
  })
  await runCase('warning plan evidence link preserves exact UUID dates and returns cleanly', async () => {
    await warningDialog(reviewer).getByRole('button', { name: '查看关键节点研判与处置方案', exact: true }).click()
    await reviewer.page.getByRole('button', { name: '核对批准实绩与证据', exact: true }).waitFor()
    const q = new URL(reviewer.page.url()).searchParams
    assert.equal(q.get('import_id'), ids.import); assert.equal(q.get('risk_task_id'), ids.p6_task); assert.equal(q.get('fact_cutoff'), cutoff)
    await reviewer.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click()
    await warningDialog(reviewer).getByRole('button', { name: '前往整改办理', exact: true }).waitFor()
  })
  await runCase('manager explicitly dispatches current issue to actual project owner', async () => {
    await navigate(manager, issueSource); await issueReady(manager)
    const before = await realGet(manager, `/issues/${ids.issue}`)
    const dispatched = await explicitMutation(manager, 'POST', `/issues/${ids.issue}/transition`, () => issueDialog(manager).getByRole('button', { name: '派发整改', exact: true }).click())
    assert.equal(dispatched.input.expected_version, before.version); assert.equal(dispatched.input.action, 'dispatch')
    assert.equal(dispatched.data.status, 'dispatched'); assert.equal(dispatched.data.owner_id, fixture.accounts.owner.id)
  })
  const owner = await login('owner')
  await runCase('technician starts assigned issue via authorized source without manager controls', async () => {
    const ownSource = `/issues?${new URLSearchParams({ issue_id: ids.issue, from: `/daily-logs/${fixture.r17.log_id}` })}`
    await navigate(owner, ownSource); await issueReady(owner)
    assert.equal(await issueDialog(owner).getByRole('combobox', { name: '整改责任人', exact: true }).count(), 0)
    assert.equal(await issueDialog(owner).getByRole('button', { name: '派发整改', exact: true }).count(), 0)
    const before = await realGet(owner, `/issues/${ids.issue}`)
    const started = await explicitMutation(owner, 'POST', `/issues/${ids.issue}/transition`, () => issueDialog(owner).getByRole('button', { name: '开始整改', exact: true }).click())
    assert.equal(started.input.expected_version, before.version); assert.equal(started.data.status, 'rectifying')
  })
  await runCase('technician draft source return requires explicit discard and does not submit', async () => {
    current = owner
    await issueDialog(owner).getByLabel('整改说明', { exact: true }).fill('R17合成整改记录：未提交')
    const before = await realGet(owner, `/issues/${ids.issue}`)
    await sourceReturn(issueDialog(owner)).click(); await leaveDialog(owner).waitFor()
    await screenshot(owner, 'technician-unsaved-prompt', 390)
    await leaveDialog(owner).getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.equal((await realGet(owner, `/issues/${ids.issue}`)).version, before.version)
    assert.equal(await issueDialog(owner).getByLabel('整改说明', { exact: true }).inputValue(), 'R17合成整改记录：未提交')
  })
  await runCase('technician explicit submit includes actual rectification image and exact version', async () => {
    await chooseEvidence(owner, '整改影像', 'rectification')
    const before = await realGet(owner, `/issues/${ids.issue}`)
    const submitted = await explicitMutation(owner, 'POST', `/issues/${ids.issue}/transition`, () => issueDialog(owner).getByRole('button', { name: '提交整改证据', exact: true }).click())
    assert.equal(submitted.input.expected_version, before.version); assert.equal(submitted.data.status, 'resolved')
    assert.equal(submitted.data.rectification_image_id, fixture.evidence.rectification.id)
    assert.equal(submitted.data.review_submitted_by, fixture.accounts.owner.id)
    assert.equal(await issueDialog(owner).getByRole('button', { name: '复查并销项', exact: true }).count(), 0)
  })
  await runCase('independent reviewer closes with real review image and linked warning synchronizes', async () => {
    await navigate(reviewer, issueSource); await issueDialog(reviewer).getByLabel('复查结论', { exact: true }).waitFor()
    await issueDialog(reviewer).getByLabel('复查结论', { exact: true }).fill('R17合成独立复查：仅技术闭环，不证明真实效益')
    await chooseEvidence(reviewer, '复查影像', 'review')
    const before = await realGet(reviewer, `/issues/${ids.issue}`)
    const closed = await explicitMutation(reviewer, 'POST', `/issues/${ids.issue}/transition`, () => issueDialog(reviewer).getByRole('button', { name: '复查并销项', exact: true }).click())
    assert.equal(closed.input.expected_version, before.version); assert.equal(closed.data.status, 'closed')
    assert.equal(closed.data.reviewed_by, fixture.accounts.reviewer.id); assert.notEqual(closed.data.reviewed_by, closed.data.review_submitted_by)
    const warning = await realGet(reviewer, `/warnings/${fixture.r17.warning_id}?project_id=${ids.project}`)
    assert.equal(warning.linked_issue_id, ids.issue); assert.equal(warning.status, 'closed')
    await bothScreens(reviewer, 'independent-close')
  })
  await runCase('technical close removes only its todo and frozen ledger stays20m not settlement', async () => {
    const summary = await realGet(reviewer, `/ledger/task-center?${summaryScope}`)
    assert.equal(summary.items[0].actual_total, 20); assert.equal(summary.items[0].todos.length, 1)
    assert.equal(summary.items[0].todos[0].id, fixture.r17.insufficient_warning_id)
    assert.equal(summary.items[0].todos[0].evidence_sufficient, false)
    const sources = await entries(reviewer); assert.deepEqual(sources.items.map(x => x.id), secondPage.items.map(x => x.id))
    assert.ok(sources.items.every(x => x.source_kind === 'synthetic'))
  })
  assert.equal(proof.cases.length, 19)
  assert.equal(proof.api_errors.length, 0); assert.equal(proof.browser_errors.length, 0)
  assert.equal(proof.external_requests.length, 0); assert.equal(proof.unexpected_mutations.length, 0)
  proof.status = 'passed'
} catch (error) { proof.status = 'failed'; proof.error = safe(error.message) }
finally {
  for (const s of sessions) await s.context.close().catch(() => {})
  await browser?.close(); await save()
  console.log(JSON.stringify({ status: proof.status, cases: proof.cases.length, passed: proof.cases.filter(x => x.status === 'passed').length, http: proof.http.length, screenshots: proof.screenshots.length, output }))
}
process.exitCode = proof.status === 'passed' ? 0 : 1
