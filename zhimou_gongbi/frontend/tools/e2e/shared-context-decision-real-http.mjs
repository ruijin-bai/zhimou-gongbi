/** R31: same R30 gates with four explicitly synthetic shared approved rows. */
/** R30 derived from the accepted C04 native verifier; tests current decision-to-effects continuity, not a real pilot. */
/** C04: real App UI and real HTTP, only against a caller-owned synthetic run.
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
const output = path.join(ownedRoot, `shared-context-decision-${timestamp}`)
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
    if (response.status() >= 400) proof.api_errors.push(record)
    if (!['GET', 'HEAD', 'OPTIONS'].includes(record.method) && !(
      record.method === 'POST' && (record.path === '/api/v1/auth/login' || record.path === '/api/v1/measure-decisions' || /^\/api\/v1\/effects\/studies(?:\/[0-9a-f-]+(?:\/freeze|\/measurements(?:\/[0-9a-f-]+\/reviews)?)?)?$/.test(record.path) ||
        /^\/api\/v1\/issues\/[0-9a-f-]+\/transition$/.test(record.path) || /^\/api\/v1\/measure-decisions\/[0-9a-f-]+\/reviews$/.test(record.path) ||
        (process.env.ZHIMOU_DECISION_UPLOAD_IMAGES === 'true' && record.path === '/api/v1/images/upload'))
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
const p6Path = `/project-control/plan/p6?${new URLSearchParams({ import_id: ids.import, risk_task_id: ids.p6_task, as_of: fixture.as_of, fact_cutoff: fixture.fact_cutoff })}`
async function issueReady(session, status) {
  await navigate(session, `/issues?issue_id=${ids.issue}`)
  await dialog(session).waitFor(); await dialog(session).getByText('原处置决定与实施复查', { exact: true }).waitFor()
  const issue = await realGet(session, `/issues/${ids.issue}`)
  assert.equal(issue.project_id, ids.project); assert.equal(issue.work_task_id, ids.work_task); assert.equal(issue.status, status)
  return issue
}
async function transition(session, button, action, status, previousVersion) {
  const result = await uiMutation(session, `/issues/${ids.issue}/transition`, () => dialog(session).getByRole('button', { name: button, exact: true }).click())
  assert.equal(result.input.action, action); assert.equal(result.input.expected_version, previousVersion)
  assert.equal(result.data.status, status); assert.equal(result.data.version, previousVersion + 1)
  assert.equal(result.data.id, ids.issue)
  await dialog(session).getByText(`第 ${result.data.round} 轮 · 版本 ${result.data.version}`, { exact: true }).waitFor()
  return result
}
async function selectOrUpload(session, phase, label) {
  const source = fixture.evidence[phase]
  if (process.env.ZHIMOU_DECISION_UPLOAD_IMAGES !== 'true') {
    await choose(session, label, source.filename)
    return source.id
  }
  const filename = await realpath(source.path)
  const relative = path.relative(ownedRoot, filename)
  assert.ok(relative && !relative.startsWith('..') && !path.isAbsolute(relative), 'Only owned synthetic original PNGs may be uploaded')
  assert.equal(path.extname(filename).toLowerCase(), '.png')
  const bytes = await readFile(filename)
  assert.equal(bytes.subarray(0, 8).toString('hex'), '89504e470d0a1a0a')
  assert.equal(sha(bytes), source.sha256, 'Upload the exact owned synthetic original, never unrelated files')
  const waiting = session.page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/images/upload' && response.request().method() === 'POST')
  await dialog(session).getByLabel(`上传${label}`, { exact: true }).setInputFiles(filename)
  const response = await waiting; assert.equal(response.status(), 200)
  const body = await response.json(); assert.equal(body.code, 200); assert.equal(body.data.length, 1)
  const image = body.data[0]; assert.equal(image.project_id, ids.project); assert.equal(image.workpoint_id, ids.workpoint)
  assert.match(image.id, uuid); await settled(session)
  return image.id
}
function validateDecision(row) {
  assert.equal(row.id, ids.decision); assert.equal(row.issue_id, ids.issue)
  assert.equal(row.project_id, ids.project); assert.equal(row.import_id, ids.import); assert.equal(row.p6_task_id, ids.p6_task)
  assert.equal(row.work_task_id, ids.work_task); assert.equal(row.workpoint_id, ids.workpoint)
  assert.equal(row.created_by, fixture.accounts.manager.id); assert.equal(row.selected_option_id, '1'); assert.equal(row.quantity_basis, 'frozen_task')
  assert.equal(row.selection_reason, selectionReason); assert.equal(row.review_goal, reviewGoal)
  const comparison = row.comparison_snapshot
  assert.equal(comparison.version, 'measure_comparison_v1'); assert.equal(comparison.input.measures.length, 3)
  assert.equal(number(comparison.input.remainingQuantity), 80); assert.equal(number(comparison.input.availableShifts), 6)
  assert.equal(comparison.input.unit, 'm'); assert.equal(comparison.input.currency, 'USD')
  for (const expected of expectedComparison.measures) {
    const actual = comparison.input.measures.find(option => option.id === expected.id)
    assert.ok(actual); assert.equal(actual.name, expected.name); assert.equal(actual.basis, expected.basis)
    for (const field of ['productivity', 'preparationShifts', 'mobilizationCost', 'incrementalCostPerShift']) assert.equal(number(actual[field]), number(expected[field]))
  }
  const selected = comparison.results.find(option => option.option_id === '1')
  assert.equal(selected.production_shifts, 4); assert.equal(selected.total_shifts, 5); assert.equal(number(selected.incremental_cost), 140)
}

try {
  await save(); browser = await chromium.launch({ headless: true })
  const manager = await login('manager')
  await runCase('manager explicitly chooses one frozen task and compares three actual-HTTP scenarios', async () => {
    await navigate(manager, p6Path); await manager.page.getByRole('heading', { name: 'P6 关键节点研判', exact: true }).waitFor()
    await manager.page.getByTestId('measure-decision-workspace').waitFor()
    const context = await realGet(manager, `/measure-decisions/context?${new URLSearchParams({ project_id: ids.project, import_id: ids.import, p6_task_id: ids.p6_task, as_of: fixture.as_of, fact_cutoff: fixture.fact_cutoff })}`)
    const task = context.task_options.find(task => task.id === ids.work_task)
    assert.ok(task); assert.equal(task.source_kind, 'synthetic'); assert.equal(number(task.remaining_quantity), 80); assert.equal(task.unit, 'm')
    proof.context_sha256 = context.context_sha256
    proof.approved_entries_before = await realGet(manager, `/ledger/tasks/${ids.work_task}/entries?${new URLSearchParams({ project_id: ids.project, limit: '100' })}`)
    assert.equal(proof.approved_entries_before.has_more, false); assert.equal(proof.approved_entries_before.items.length, 4)
    await manager.page.getByRole('button', { name: '开始比较', exact: true }).click()
    assert.equal(await manager.page.getByLabel('待完成数量', { exact: true }).inputValue(), '', 'Task selection is mandatory even when only one candidate exists')
    await choose(manager, '关联施工任务', `${[task.code, task.name].filter(Boolean).join(' · ')} · ${task.unit}`)
    assert.equal(number(await manager.page.getByLabel('待完成数量', { exact: true }).inputValue()), 80)
    await manager.page.getByLabel('可用作业日', { exact: true }).fill('6'); await manager.page.getByLabel('费用币种', { exact: true }).fill('USD')
    for (const option of expectedComparison.measures) {
      await manager.page.getByRole('tab', { name: option.name, exact: true }).click()
      for (const [label, field] of [['有效生产率（m/作业日）', 'productivity'], ['准备/调配作业日', 'preparationShifts'], ['单次增量成本', 'mobilizationCost'], ['每生产作业日增量成本', 'incrementalCostPerShift'], ['生产率、准备时间与资源可用性的依据', 'basis']]) await manager.page.getByLabel(label, { exact: true }).fill(option[field])
    }
    const selected = manager.page.getByRole('table', { name: '处置方案比较结果', exact: true }).getByRole('row').filter({ hasText: '资源增配' })
    assert.match(await selected.innerText(), /5 作业日/); assert.match(await selected.innerText(), /140 USD/)
    await bothScreens(manager, 'three-option-comparison')
    await selected.getByRole('button', { name: '采用为处置草案', exact: true }).click()
    await manager.page.getByRole('dialog', { name: '保存处置决定与责任事项', exact: true }).waitFor()
    const owners = await realGet(manager, `/issues/owners?project_id=${ids.project}`), owner = owners.find(owner => owner.id === fixture.accounts.owner.id)
    assert.ok(owner, 'Owner must come from the actual project-scoped owner endpoint')
    await choose(manager, '决定责任人', owner.name)
    await manager.page.getByLabel('责任单位', { exact: true }).fill('合成受控施工班组')
    await manager.page.getByLabel('选择理由', { exact: true }).fill(selectionReason)
    await manager.page.getByLabel('实施后复查目标', { exact: true }).fill(reviewGoal)
    await manager.page.getByLabel('决定办理期限', { exact: true }).fill(fixture.review.end_date)
    await choose(manager, '决定发现影像', fixture.evidence.discovery.filename)
    await bothScreens(manager, 'decision-draft')
    return { selected_work_task: ids.work_task, chosen_owner: owner.id, quantity_basis: 'frozen_task' }
  })
  await runCase('manager saves all assumptions and independently reads one decision and one open Issue', async () => {
    const result = await uiMutation(manager, '/measure-decisions', () => manager.page.getByRole('button', { name: '确认保存决定', exact: true }).click())
    decision = result.data; ids.decision = decision.id; ids.issue = decision.issue_id
    assert.match(ids.decision, uuid); assert.match(ids.issue, uuid)
    assert.equal(result.input.issue.owner_id, fixture.accounts.owner.id); assert.equal(result.input.expected_context_sha256, proof.context_sha256)
    assert.equal(result.input.comparison.measures.length, 3); assert.equal(result.input.selected_option_id, '1')
    assert.equal(result.input.issue.discovery_image_id, fixture.evidence.discovery.id)
    assert.equal(decision.issue.status, 'open'); assert.equal(decision.issue.version, 1); assert.equal(decision.issue.round, 1)
    validateDecision(decision); proof.saved_input = result.input
    const fetched = await realGet(manager, `/measure-decisions/${ids.decision}`); validateDecision(fetched)
    assert.equal(fetched.request_id, result.input.request_id)
    await manager.page.reload(); await settled(manager)
    await manager.page.getByRole('button', { name: `资源增配 · ${fixture.as_of} · 办理中`, exact: true }).click()
    await manager.page.getByText(`选择理由：${selectionReason}`, { exact: true }).waitFor()
    await manager.page.getByRole('button', { name: '全部备选与原假设', exact: true }).click()
    const savedTable = manager.page.getByRole('table', { name: '已保存的全部处置方案', exact: true })
    for (const option of expectedComparison.measures) await savedTable.getByText(option.basis, { exact: true }).waitFor()
    await savedTable.getByText('140 USD', { exact: true }).waitFor(); await bothScreens(manager, 'saved-assumptions')
    return { decision_id: ids.decision, issue_id: ids.issue, issue_version: 1 }
  })
  await runCase('manager dispatches the same decision Issue through its actual detail control', async () => {
    const issue = await issueReady(manager, 'open')
    const dispatched = await transition(manager, '派发整改', 'dispatch', 'dispatched', issue.version)
    assert.equal(dispatched.data.owner_id, fixture.accounts.owner.id)
    await bothScreens(manager, 'dispatched')
    return { version: dispatched.data.version, owner: dispatched.data.owner_id }
  })
  const owner = await login('owner')
  await runCase('responsible technician starts implementation and submits separate original evidence by UI', async () => {
    const issue = await issueReady(owner, 'dispatched'); assert.equal(issue.owner_id, fixture.accounts.owner.id)
    const started = await transition(owner, '开始整改', 'start', 'rectifying', issue.version)
    await dialog(owner).getByLabel('整改说明', { exact: true }).fill('合成班组实施记录已核对，发现与整改分别保存原件；费用未知，申请独立复查')
    await choose(owner, '发现影像', fixture.evidence.discovery.filename)
    const imageId = await selectOrUpload(owner, 'rectification', '整改影像'); ids.rectification_image = imageId
    await bothScreens(owner, 'implementation-evidence')
    const submitted = await transition(owner, '提交整改证据', 'submit_review', 'resolved', started.data.version)
    assert.equal(submitted.input.discovery_image_id, fixture.evidence.discovery.id); assert.equal(submitted.input.rectification_image_id, imageId)
    assert.equal(submitted.data.review_submitted_by, fixture.accounts.owner.id)
    await dialog(owner).getByText('责任人和本轮提交人不得复查、销项或退回自己的处置。', { exact: true }).waitFor()
    assert.equal(await dialog(owner).getByRole('button', { name: '复查并销项', exact: true }).count(), 0)
    return { version: submitted.data.version, submitted_by: submitted.data.review_submitted_by, rectification_image_id: imageId }
  })
  const reviewer = await login('reviewer')
  await runCase('independent reviewer records half-day observation and preserves unknown costs on actual HTTP close', async () => {
    const issue = await issueReady(reviewer, 'resolved')
    assert.notEqual(issue.owner_id, fixture.accounts.reviewer.id); assert.notEqual(issue.review_submitted_by, fixture.accounts.reviewer.id)
    await dialog(reviewer).getByLabel('复查结论', { exact: true }).fill('合成独立复查已留存；半日为岗位测量，费用未知，技术销项不认定改善或真实收益')
    const reviewImage = await selectOrUpload(reviewer, 'review', '复查影像'); ids.review_image = reviewImage
    await choose(reviewer, '实施复查判断', '证据不足')
    for (const [label, value] of [['复查观察开始', fixture.review.start_date], ['复查观察结束', fixture.review.end_date], ['复查已知事实截至（UTC）', fixture.review.fact_cutoff], ['实际生产作业日', '0.5'], ['实际准备作业日', '0'], ['实际岗位与资源', '合成独立岗位测量：半个生产作业日，准备已核对为零，费用未取得'], ['作业日与费用测量依据', '合成半日岗位记录与批准净量分别核对；未取得费用票据或同口径成本']]) await dialog(reviewer).getByLabel(label, { exact: true }).fill(value)
    assert.equal(await dialog(reviewer).getByLabel('实际费用（范围待核）', { exact: true }).inputValue(), '')
    assert.equal(await dialog(reviewer).getByLabel('实际费用币种', { exact: true }).inputValue(), '')
    await bothScreens(reviewer, 'independent-review-input')
    const result = await uiMutation(reviewer, `/measure-decisions/${ids.decision}/reviews`, () => dialog(reviewer).getByRole('button', { name: '复查并销项', exact: true }).click())
    validateDecision(result.data); assert.equal(result.data.issue.status, 'closed'); assert.equal(result.data.issue.version, issue.version + 1)
    assert.equal(result.input.expected_issue_version, issue.version); assert.equal(result.input.expected_issue_round, issue.round)
    assert.equal(result.input.production_shifts, '0.5'); assert.equal(result.input.preparation_shifts, '0')
    assert.equal(result.input.cost_amount, null); assert.equal(result.input.currency, null); assert.equal(result.input.cost_scope, 'unspecified')
    assert.equal(result.data.reviews.length, 1)
    const review = result.data.reviews[0]; ids.review = review.id
    assert.equal(review.created_by, fixture.accounts.reviewer.id); assert.equal(review.action, 'approve_review'); assert.equal(review.assessment, 'insufficient_evidence')
    assert.equal(review.review_image_id, reviewImage); assert.equal(review.snapshot.reported.cost_amount, null); assert.equal(review.snapshot.comparison.cost_delta, null)
    assert.equal(number(review.snapshot.reported.production_shifts), 0.5); assert.equal(number(review.snapshot.reported.preparation_shifts), 0)
    const actual = review.snapshot.observation.ledger.actuals.find(group => group.metric_code === 'quantity' && group.unit === 'm' && group.source_kind === 'synthetic')
    assert.ok(actual); assert.equal(number(actual.net_quantity), number(fixture.review.quantity))
    assert.match(review.snapshot.comparison.notice, /不证明因果|不.*因果|不等于改善/)
    proof.review_input = result.input; proof.review_snapshot = review.snapshot
    await dialog(reviewer).getByText(`第 ${issue.round} 轮独立复查 · 证据不足 · 销项`, { exact: true }).waitFor()
    await bothScreens(reviewer, 'independently-closed')
    return { review_id: review.id, reviewer: review.created_by, version: result.data.issue.version, assessment: review.assessment, unknown_cost_preserved: true }
  })
  await runCase('fresh manager read keeps original alternatives, signed review and chronological Issue history', async () => {
    const fresh = await realGet(manager, `/measure-decisions/${ids.decision}`); validateDecision(fresh)
    assert.equal(fresh.issue.status, 'closed'); assert.equal(fresh.reviews.length, 1); assert.equal(fresh.reviews[0].id, ids.review)
    assert.equal(fresh.issue.reviewed_by, fixture.accounts.reviewer.id); assert.equal(fresh.issue.review_submitted_by, fixture.accounts.owner.id)
    const byIssue = await realGet(manager, `/measure-decisions/by-issue/${ids.issue}`)
    assert.equal(byIssue.id, ids.decision); assert.equal(byIssue.reviews[0].id, ids.review)
    const history = await realGet(manager, `/issues/${ids.issue}/history`)
    for (const [action, actor] of [['create', fixture.accounts.manager.id], ['dispatch', fixture.accounts.manager.id], ['start', fixture.accounts.owner.id], ['submit_review', fixture.accounts.owner.id], ['close', fixture.accounts.reviewer.id]]) {
      const events = history.filter(event => event.action === action)
      assert.equal(events.length, 1, `One accountable ${action} event`); assert.equal(events[0].actor_id, actor)
    }
    proof.history = history.map(event => ({ id: event.id, action: event.action, actor_id: event.actor_id, round: event.detail.round, version: event.detail.version }))
    await navigate(manager, p6Path)
    await manager.page.getByRole('button', { name: `资源增配 · ${fixture.as_of} · 已销项`, exact: true }).click()
    await manager.page.getByTestId('measure-decision-review').waitFor()
    await manager.page.getByRole('button', { name: '全部备选与原假设', exact: true }).click()
    await manager.page.getByRole('table', { name: '已保存的全部处置方案', exact: true }).getByText('140 USD', { exact: true }).waitFor()
    await bothScreens(manager, 'refreshed-comparison-and-review')
    proof.final_decision = { id: fresh.id, issue_id: fresh.issue_id, context_sha256: fresh.context_sha256, comparison_snapshot: fresh.comparison_snapshot, issue_status: fresh.issue.status, issue_version: fresh.issue.version, issue_round: fresh.issue.round, review_id: fresh.reviews[0].id }
    return { decision_id: fresh.id, review_count: 1, history_count: history.length }
  })
  await runCase('real integration produces no API failures, external traffic or hidden business mutations', async () => {
    for (const session of sessions) await settled(session)
    assert.deepEqual(proof.api_errors, []); assert.deepEqual(proof.browser_errors, []); assert.deepEqual(proof.external_requests, []); assert.deepEqual(proof.unexpected_mutations, [])
    const writes = proof.http.filter(row => row.method === 'POST' && row.path !== '/api/v1/auth/login')
    assert.equal(writes.filter(row => row.path === '/api/v1/measure-decisions').length, 1)
    assert.equal(writes.filter(row => row.path === `/api/v1/issues/${ids.issue}/transition`).length, 3)
    assert.equal(writes.filter(row => row.path === `/api/v1/measure-decisions/${ids.decision}/reviews`).length, 1)
    assert.ok(writes.every(row => row.status === 200)); return { real_http_count: proof.http.length, business_mutations: writes.length }
  })

  await runCase('the just-reviewed decision opens its own task use study and manager creates a frozen protocol', async () => {
    const from = new URL(manager.page.url()).pathname + new URL(manager.page.url()).search
    await manager.page.getByRole('button', { name: '记录本次复查使用效果', exact: true }).click(); await settled(manager)
    await manager.page.getByRole('heading', { name: '使用效果与复用', exact: true }).waitFor()
    const target = new URL(manager.page.url()); assert.equal(target.searchParams.get('work_task_id'), ids.work_task); assert.equal(target.searchParams.get('purpose'), 'review'); assert.equal(target.searchParams.get('from'), from)
    await manager.page.getByRole('button', { name: '新建使用研究', exact: true }).click()
    const panel = manager.page.getByRole('dialog', { name: '新建使用研究', exact: true })
    const selectValue = id => manager.page.locator(`#${id}`).evaluate(element => element.parentElement.querySelector('input').value)
    assert.equal(await selectValue('effect-purpose'), 'review'); assert.equal(await selectValue('effect-task'), ids.work_task)
    assert.equal(await selectValue('effect-source'), 'legacy_unknown'); assert.equal(await selectValue('effect-participants'), '')
    await panel.getByLabel('研究名称', { exact: false }).fill('R30合成·本次独立复查流程')
    await choose(manager, '资料来源性质', '合成')
    await panel.getByRole('combobox', { name: /^实际参与人员/ }).click(); await manager.page.getByRole('option', { name: '合成责任人', exact: true }).click(); await manager.page.keyboard.press('Escape')
    await panel.getByLabel('测量步骤（每行一步）', { exact: false }).fill('使用同一合成复查影像核对固定批准量与原假设\n按实际操作记录计时，未知保留')
    await panel.getByLabel('相同质量条件（每行一条）', { exact: false }).fill('核对固定施工任务、批准净量、复查轮次与费用未知状态一致')
    await panel.getByLabel('软件版本（未知可空）', { exact: true }).fill('b8569600')
    await panel.getByLabel('数据库版本（未知可空）', { exact: true }).fill('046_measure_decisions')
    const saved = await uiMutation(manager, '/effects/studies', () => panel.getByRole('button', { name: '保存草稿', exact: true }).click())
    proof.study = saved.data; ids.study = saved.data.id
    assert.equal(saved.data.work_task_id, ids.work_task); assert.equal(saved.data.purpose, 'review'); assert.equal(saved.data.source_kind, 'synthetic'); assert.deepEqual(saved.data.participant_ids, [fixture.accounts.owner.id])
    await panel.waitFor({ state: 'hidden' }); await settled(manager)
    const frozen = await uiMutation(manager, `/effects/studies/${ids.study}/freeze`, () => manager.page.getByRole('button', { name: '冻结协议，开始采集', exact: true }).click())
    assert.equal(frozen.data.status, 'frozen'); proof.study = frozen.data
    await bothScreens(manager, 'decision-to-frozen-use-study')
    const frozenQueue = await realGet(manager, `/effects/studies/${ids.study}/measurements?project_id=${ids.project}`); assert.deepEqual(frozenQueue, [])
    await manager.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).click(); await settled(manager)
    assert.equal(new URL(manager.page.url()).pathname + new URL(manager.page.url()).search, from)
    await manager.page.getByRole('button', { name: `资源增配 · ${fixture.as_of} · 已销项`, exact: true }).click()
    await manager.page.getByTestId('measure-decision-review').waitFor()
    const unchanged = await realGet(manager, `/measure-decisions/${ids.decision}?project_id=${ids.project}`)
    assert.equal(unchanged.context_sha256, proof.final_decision.context_sha256); assert.equal(unchanged.reviews.length, 1); assert.equal(unchanged.issue.status, 'closed')
    return { study_id: ids.study, same_work_task: ids.work_task, exact_return: from, automatic_measurements: 0 }
  })
  await runCase('the actual responsible technician records an attempt and another role reviews the exact frozen version', async () => {
    const effects = `/project-control/ledger?${new URLSearchParams({ view: 'effects', study_id: ids.study })}`
    await navigate(owner, effects); await owner.page.getByRole('button', { name: '记录实际尝试', exact: true }).click()
    const panel = owner.page.getByRole('dialog', { name: '记录一次实际尝试', exact: true })
    await panel.getByRole('textbox', { name: /^配对名称/ }).fill('r30-reviewed-decision-flow')
    await choose(owner, '共用资料依据', '选择本机资料计算摘要'); await panel.locator('input[type="file"]').setInputFiles(fixture.evidence.review.path)
    await panel.getByText(`SHA256：${fixture.evidence.review.sha256}`, { exact: true }).waitFor()
    await panel.getByLabel('主动工作（分钟）', { exact: true }).fill('1'); await panel.getByLabel('主动工作实测依据', { exact: true }).fill('SYNTHETIC ONLY: scripted continuity acceptance; not real measured benefit')
    await panel.getByLabel('实际操作与失败说明', { exact: true }).fill(`仅合成使用流程；处置决定 ${ids.decision}；独立复查 ${ids.review}。未知费用及等待不补零，不证明施工改善。`)
    const saved = await uiMutation(owner, `/effects/studies/${ids.study}/measurements`, () => panel.getByRole('button', { name: '保存实际尝试', exact: true }).click())
    ids.measurement = saved.data.id; proof.measurement = saved.data
    assert.equal(saved.data.operator_id, fixture.accounts.owner.id)
    assert.equal(saved.data.input_sha256, fixture.evidence.review.sha256); assert.equal(saved.data.wait_minutes, null); assert.equal(saved.data.actual_cost, null)
    await navigate(reviewer, effects); await reviewer.page.getByRole('button', { name: '独立质量复核', exact: true }).click()
    const reviewPanel = reviewer.page.getByRole('dialog', { name: '独立质量复核 · 版本 1', exact: true })
    await reviewPanel.getByText(`被复核记录摘要：${saved.data.measurement_sha256}`, { exact: true }).waitFor()
    await choose(reviewer, '条件1结论', '通过'); await choose(reviewer, '总体质量结论', '质量条件全部通过')
    await reviewPanel.getByLabel('复核依据引用（可空）', { exact: true }).fill(`SYNTHETIC: decision ${ids.decision}, review ${ids.review}; exact input ${fixture.evidence.review.sha256}`)
    const reviewed = await uiMutation(reviewer, `/effects/studies/${ids.study}/measurements/${ids.measurement}/reviews`, () => reviewPanel.getByRole('button', { name: '保存独立复核', exact: true }).click())
    assert.equal(reviewed.data.measurement_sha256, saved.data.measurement_sha256); assert.equal(reviewed.data.reviewed_by, fixture.accounts.reviewer.id); assert.notEqual(reviewed.data.reviewed_by, saved.data.operator_id)
    const queue = await realGet(reviewer, `/effects/studies/${ids.study}/measurements?project_id=${ids.project}`)
    assert.equal(queue.length, 1); assert.equal(queue[0].quality_review.quality_result, 'accepted')
    const summary = await realGet(reviewer, `/effects/studies/${ids.study}/summary?project_id=${ids.project}`)
    assert.equal(summary.strict_savings_percent, null); assert.equal(summary.evidence_status, 'declared_unverified'); proof.effect_summary = summary
    await bothScreens(reviewer, 'independently-reviewed-one-sided-observation')
    return { operator: saved.data.operator_id, independent_reviewer: reviewed.data.reviewed_by, missing_pair_does_not_claim_effectiveness: true }
  })
  await runCase('continuity retains the original decision and approved observation with no hidden business writes', async () => {
    const original = await realGet(manager, `/measure-decisions/${ids.decision}?project_id=${ids.project}`)
    assert.equal(original.context_sha256, proof.final_decision.context_sha256); assert.deepEqual(original.comparison_snapshot, proof.final_decision.comparison_snapshot)
    assert.equal(original.reviews.length, 1); assert.equal(original.reviews[0].id, ids.review); assert.equal(original.issue.status, 'closed')
    assert.deepEqual(original.reviews[0].snapshot, proof.review_snapshot)
    proof.approved_entries_after = await realGet(manager, `/ledger/tasks/${ids.work_task}/entries?${new URLSearchParams({ project_id: ids.project, limit: '100' })}`)
    assert.deepEqual(proof.approved_entries_after, proof.approved_entries_before)
    for (const session of sessions) await settled(session)
    for (const name of ['api_errors', 'browser_errors', 'external_requests', 'unexpected_mutations']) assert.deepEqual(proof[name], [])
    const writes = proof.http.filter(row => row.method === 'POST' && row.path !== '/api/v1/auth/login')
    const effectsWrites = writes.filter(row => row.path.startsWith('/api/v1/effects/'))
    assert.equal(effectsWrites.length, 4); assert.ok(effectsWrites.every(row => row.status === 200))
    return { effect_mutations: 4, original_decision_unchanged: true, model_or_report_calls: 0 }
  })
  proof.status = 'passed'
} catch (error) {
  proof.status = 'failed'; proof.error = safe(error.message); process.exitCode = 1
  if (current && !proof.cases.some(row => row.status === 'failed')) {
    const filename = `failure-outside-case-${current.role}.png`
    await current.page.screenshot({ path: path.join(output, filename), fullPage: true, animations: 'disabled' }).then(() => { proof.failure_screenshot = filename }).catch(() => {})
  }
} finally {
  proof.case_count = proof.cases.length; proof.passed = proof.cases.filter(row => row.status === 'passed').length
  proof.failed = proof.cases.filter(row => row.status === 'failed').length
  proof.completed_at = new Date().toISOString(); await save()
  for (const session of sessions) await session.context.close().catch(() => {})
  if (browser) await browser.close()
  console.log(JSON.stringify({ status: proof.status, cases: proof.case_count, passed: proof.passed, failed: proof.failed, output, ids, api_errors: proof.api_errors.length, external_requests: proof.external_requests.length }, null, 2))
}
