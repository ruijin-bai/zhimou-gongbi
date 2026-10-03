/** R09/R10 plus the accepted C04 chain: real UI/HTTP in a caller-owned run.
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
for (const name of ['manager', 'owner', 'reviewer', 'documenter']) {
  const account = fixture.accounts[name]
  assert.match(account.id, uuid); assert.ok(account.username && account.password)
}
assert.equal(new Set(Object.values(fixture.accounts).map(account => account.id)).size, 4)
assert.equal(fixture.accounts.manager.role, 'manager')
assert.equal(fixture.accounts.owner.role, 'technician')
assert.equal(fixture.accounts.reviewer.role, 'project_manager')
assert.equal(fixture.accounts.documenter.role, 'documenter')
assert.match(fixture.second_project?.id, uuid); assert.notEqual(fixture.second_project.id, ids.project)
assert.ok(fixture.second_project.name && fixture.second_project.code)
assert.equal(process.env.ZHIMOU_DECISION_UPLOAD_IMAGES, 'true', 'Keep both actual UI original-PNG uploads')
for (const name of ['discovery', 'rectification', 'review']) assert.match(fixture.evidence[name].id, uuid)
assert.match(fixture.as_of, /^\d{4}-\d{2}-\d{2}$/)
assert.ok(fixture.review.start_date > fixture.as_of && fixture.review.end_date >= fixture.review.start_date)
assert.ok(/Z$/.test(fixture.fact_cutoff) && /Z$/.test(fixture.review.fact_cutoff))

const sha = value => createHash('sha256').update(value).digest('hex')
assert.equal(fixture.methods?.synthetic, true); assert.equal(fixture.methods.external_declarations_only, true)
assert.equal(fixture.methods.model_invocations, 0); assert.equal(fixture.methods.expected_queue, 9); assert.equal(fixture.methods.sample_count, 3)
async function ownedFile(filename, expectedHash) {
  const resolved = await realpath(filename), relative = path.relative(ownedRoot, resolved)
  assert.ok(relative && !relative.startsWith('..') && !path.isAbsolute(relative), 'Only caller-owned synthetic files may be read/uploaded')
  assert.equal(path.extname(resolved).toLowerCase(), '.json')
  const bytes = await readFile(resolved)
  if (expectedHash) { assert.match(expectedHash, /^[a-f0-9]{64}$/i); assert.equal(sha(bytes), expectedHash) }
  return { path: resolved, bytes, sha256: sha(bytes) }
}
const methodFiles = {}
for (const name of ['set', 'manifest', 'results']) {
  const descriptor = fixture.methods.files[`${name}.json`]
  assert.ok(descriptor?.path && descriptor.sha256)
  methodFiles[name] = await ownedFile(descriptor.path, descriptor.sha256)
}
const expectedDescriptor = fixture.methods.files['expected-comparison.json']
assert.ok(expectedDescriptor?.path && expectedDescriptor.sha256)
const expectedFile = await ownedFile(expectedDescriptor.path, expectedDescriptor.sha256)
const expectedMethods = JSON.parse(expectedFile.bytes), frozenSamples = JSON.parse(methodFiles.set.bytes)
assert.equal(expectedMethods.queue.length, 9); assert.equal(frozenSamples.length, 3)
assert.equal(expectedMethods.can_claim_real_accuracy, false)

const baselineProbe = process.env.ZHIMOU_R11_BASELINE_PROBE === 'true'
const referenceVariants = {}
for (const name of ['wrong-version', 'wrong-version-type', 'wrong-hash', 'missing-source', 'legacy-ambiguous']) {
  const descriptor = fixture.reference_variants?.[name]
  assert.equal(descriptor?.synthetic, true); assert.equal(descriptor.model_invocations, 0)
  const files = {}
  for (const key of ['set', 'manifest', 'results']) files[key] = await ownedFile(descriptor.files[`${key}.json`].path, descriptor.files[`${key}.json`].sha256)
  const expected = await ownedFile(descriptor.files['expected-comparison.json'].path, descriptor.files['expected-comparison.json'].sha256)
  referenceVariants[name] = { files, expected: JSON.parse(expected.bytes) }
}

const escape = value => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const passwords = new RegExp(Object.values(fixture.accounts).map(account => escape(account.password)).join('|'), 'g')
const safe = value => String(value).replace(passwords, '[synthetic-password-redacted]')
  .replace(/eyJ[A-Za-z0-9_.-]+/g, '[token-redacted]').replace(/Bearer\s+\S+/gi, 'Bearer [redacted]').slice(0, 1800)
const timestamp = new Date().toISOString().replace(/[:.]/g, '-')
const output = path.join(ownedRoot, `method-review-real-ui-${timestamp}`)
await mkdir(output, { recursive: false })
assert.equal(await realpath(output), output, 'Evidence directory must not redirect through a link')
const tamperedManifest = await ownedFile(path.join(path.dirname(methodFiles.manifest.path), 'tampered-manifest.json'))
assert.deepEqual(JSON.parse(tamperedManifest.bytes), { ...JSON.parse(methodFiles.manifest.bytes), manifest_sha256: '0'.repeat(64) })
const duplicateResults = Buffer.from(methodFiles.results.bytes.toString('utf8').replace(/^\s*\{/, '{"protocol":"formal_v2",'))
assert.deepEqual(JSON.parse(duplicateResults), JSON.parse(methodFiles.results.bytes), 'Duplicate-key probe keeps JSON values while breaking strict syntax')
const duplicatePath = path.join(output, 'duplicate-results.json'), oversizedPath = path.join(output, 'oversized-set.json')
await writeFile(duplicatePath, duplicateResults, { flag: 'wx' })
await writeFile(oversizedPath, `{"synthetic":true,"padding":"${'x'.repeat(3 * 1024 * 1024)}"}`, { flag: 'wx' })
const invalidFiles = { 'tampered manifest': { key: 'manifest', path: tamperedManifest.path }, 'duplicate JSON keys': { key: 'results', path: duplicatePath }, 'oversized file': { key: 'set', path: oversizedPath } }
const proof = { kind: 'synthetic_real_app_ui_real_http', status: 'running', frontend_origin: base,
  fixture_sha256: sha(fixtureBytes), fixture_schema: fixture.schema_version, ids, cases: [], screenshots: [],
  api_errors: [], expected_api_errors: [], browser_errors: [], external_requests: [], unexpected_mutations: [], http: [],
  method_file_sha256: Object.fromEntries(Object.entries(methodFiles).map(([key, value]) => [key, value.sha256])), expected_comparison_sha256: expectedFile.sha256,
  method_reference_checks: [], scope_checks: [],
  limitations: [
    'All accounts, PostgreSQL records, original PNG files and quantities belong to this owned synthetic run.',
    'This tests actual UI, actual application HTTP and role transitions, not a real project pilot or business benefit.',
    'No business endpoint is fulfilled or mocked; browser requests outside the exact owned frontend origin are rejected.',
    'Every business mutation comes from a visible application control. Independent HTTP verification is GET-only.',
    'A technical close with insufficient evidence and unknown cost is never recorded as proven improvement.',
    'The method files and labels are synthetic external declarations. The inspector invokes no model and certifies no real accuracy.',
    'Only exact named tampered-manifest/duplicate-key/oversized-file requests may return their declared 422/413; every other HTTP error fails.',
  ] }
const save = () => writeFile(path.join(output, 'result.json'), JSON.stringify(proof, null, 2) + '\n', 'utf8')
const sessions = []
const negativeRequests = new WeakMap(), scopeRequests = new WeakMap()
const negativeCases = { 'tampered manifest': 422, 'duplicate JSON keys': 422, 'oversized file': 413 }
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

async function mobileMethodTab(session) {
  const tab = session.page.getByRole('tab', { name: '方法对照', exact: true })
  assert.equal(await tab.count(), 1)
  return tab.evaluate(async element => {
    const scroller = element.closest('.MuiTabs-scroller'), root = element.closest('.MuiTabs-root')
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT)
    let node, labelNode
    while ((node = walker.nextNode())) if (node.textContent.trim() === '方法对照') { labelNode = node; break }
    if (!scroller || !labelNode) throw new Error('The actual tab label and its Tabs scroller must exist')
    const range = document.createRange(); range.selectNodeContents(labelNode)
    const rect = value => ({ left: value.left, right: value.right, top: value.top, bottom: value.bottom, width: value.width, height: value.height })
    const started = performance.now()
    let previous, stable = 0, latest
    while (performance.now() - started < 5000) {
      await new Promise(resolve => requestAnimationFrame(resolve))
      const label = rect(range.getBoundingClientRect()), visible = rect(scroller.getBoundingClientRect())
      const indicator = root?.querySelector('.MuiTabs-indicator')?.getBoundingClientRect()
      latest = { selected: element.getAttribute('aria-selected') === 'true', label, scroller: visible, scroll_left: scroller.scrollLeft,
        indicator: indicator ? rect(indicator) : null }
      const signature = [label.left, label.right, label.top, label.bottom, visible.left, visible.right, scroller.scrollLeft, indicator?.left || 0, indicator?.width || 0]
      const inside = latest.selected && label.width > 0 && label.height > 0 && visible.width > 0 && visible.height > 0 &&
        label.left >= visible.left - .5 && label.right <= visible.right + .5 && label.top >= visible.top - .5 && label.bottom <= visible.bottom + .5 &&
        visible.left >= -.5 && visible.right <= document.documentElement.clientWidth + .5
      stable = inside && previous && signature.every((value, index) => Math.abs(value - previous[index]) <= .2) ? stable + 1 : 0
      if (stable >= 6) return latest
      previous = signature
    }
    throw new Error(`The selected method label must fit completely inside its stable mobile scroller: ${JSON.stringify(latest)}`)
  })
}
async function screenshot(session, name, width = 1440) {
  await session.page.setViewportSize({ width, height: width === 390 ? 844 : 1000 })
  await session.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  const methodTab = width === 390 && (name === 'method-comparison-and-citations' || name.startsWith('rejected-')) ? await mobileMethodTab(session) : null
  const layout = await session.page.evaluate(() => ({ width: document.documentElement.clientWidth, document: document.documentElement.scrollWidth, body: document.body.scrollWidth, dialog: document.querySelector('[role="dialog"]')?.getBoundingClientRect().width || null }))
  const filename = `${session.role}-${name}-${width}.png`
  await session.page.screenshot({ path: path.join(output, filename), fullPage: true, animations: 'disabled' })
  proof.screenshots.push({ role: session.role, name, file: filename, layout, ...(methodTab ? { method_tab_geometry: methodTab } : {}) })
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
    const scoped = scopeRequests.get(request)
    if (scoped && /ERR_ABORTED|ERR_FAILED/i.test(failure)) { scoped.cancelled = true; scoped.failure = safe(failure); return }
    if (url.origin === base && url.pathname.startsWith('/api/') && !failure.includes('ERR_ABORTED')) proof.api_errors.push({ role, method: request.method(), path: url.pathname, failure: safe(failure) })
  })
  session.page.on('request', request => {
    const url = new URL(request.url())
    if (session.negative && request.method() === 'POST' && url.origin === base && url.pathname === '/api/v1/method-comparisons/inspect' && url.searchParams.get('project_id') === ids.project) {
      if (session.negative.requests !== 0) proof.unexpected_mutations.push({ role: session.role, method: 'POST', path: url.pathname, reason: 'duplicate_named_negative_request' })
      session.negative.requests += 1; negativeRequests.set(request, session.negative)
    }
  })
  session.page.on('response', response => {
    const request = response.request(), url = new URL(response.url())
    if (!url.pathname.startsWith('/api/')) return
    const record = { role: session.role, method: request.method(), path: url.pathname, status: response.status(), ...(url.searchParams.has('project_id') ? { project_id: url.searchParams.get('project_id') } : {}) }
    proof.http.push(record)
    const expectedFailure = negativeRequests.get(request)
    if (response.status() >= 400) {
      if (expectedFailure && response.status() === expectedFailure.status) proof.expected_api_errors.push({ ...record, case: expectedFailure.name })
      else proof.api_errors.push(record)
    }
    const scoped = scopeRequests.get(request)
    if (scoped) { scoped.status = response.status(); scoped.responded = true }
    if (!['GET', 'HEAD', 'OPTIONS'].includes(record.method) && !(
      record.method === 'POST' && (record.path === '/api/v1/auth/login' || record.path === '/api/v1/measure-decisions' ||
        /^\/api\/v1\/issues\/[0-9a-f-]+\/transition$/.test(record.path) || /^\/api\/v1\/measure-decisions\/[0-9a-f-]+\/reviews$/.test(record.path) ||
        (process.env.ZHIMOU_DECISION_UPLOAD_IMAGES === 'true' && record.path === '/api/v1/images/upload') ||
        (record.path === '/api/v1/method-comparisons/inspect' && record.project_id === ids.project))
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

const effectButton = session => session.page.getByRole('button', { name: '记录本次复查使用效果', exact: true })
const methodPanel = session => session.page.getByTestId('method-comparison-panel')
const methodResult = session => session.page.getByTestId('method-comparison-result')
const methodPath = '/project-control/ledger?view=methods'
const inspectPath = '/api/v1/method-comparisons/inspect'
async function effectsHandoff(session, from) {
  const start = proof.http.length, before = await realGet(session, `/effects/studies?project_id=${ids.project}`)
  assert.equal(await effectButton(session).count(), 1, 'One shared entry even inside the Issue detail')
  await session.page.getByText('只记录该复查流程的使用研究；任务仅预填，进入后仍需新建研究并冻结协议。施工日、批准净量和施工增量费用不会复制为软件使用工时、费用或因果效益。', { exact: true }).waitFor()
  await effectButton(session).click(); await settled(session)
  const target = new URL(session.page.url())
  assert.equal(target.pathname, '/project-control/ledger')
  assert.deepEqual(Object.fromEntries(target.searchParams), { view: 'effects', purpose: 'review', work_task_id: ids.work_task, from })
  const returnButton = session.page.getByRole('button', { name: '← 返回来源工作区', exact: true })
  await returnButton.waitFor()
  await session.page.getByRole('button', { name: '新建使用研究', exact: true }).click()
  const form = session.page.getByRole('dialog', { name: '新建使用研究', exact: true })
  await form.waitFor()
  const selectValue = id => form.locator(`#${id}`).locator('..').locator('input').inputValue()
  assert.equal(await selectValue('effect-purpose'), 'review')
  assert.equal(await selectValue('effect-task'), ids.work_task)
  assert.equal(await selectValue('effect-source'), 'legacy_unknown')
  assert.equal(await selectValue('effect-participants'), '')
  const requiredLabels = new Set(['研究名称', '测量步骤（每行一步）', '相同质量条件（每行一条）'])
  for (const label of ['研究名称', '测量开始日期（可不填）', '测量结束日期（可不填）', '测量步骤（每行一步）', '相同质量条件（每行一条）', '顺序与学习效应控制说明', '软件版本（未知可空）', '数据库版本（未知可空）', '实际模型版本（未知可空）', '提示版本（未知可空）']) {
    const input = requiredLabels.has(label) ? form.getByLabel(new RegExp(`^${escape(label)}(?:\\s*\\*)?$`)) : form.getByLabel(label, { exact: true })
    assert.equal(await input.count(), 1, `Exactly one real input has the complete label ${label}`)
    assert.equal(await input.inputValue(), '', `Only task/purpose are prefilled; ${label} stays blank`)
  }
  assert.equal(await form.getByRole('checkbox', { name: '已有实际的独立操作顺序安排', exact: true }).isChecked(), false)
  assert.equal(await form.getByRole('spinbutton').count(), 0, 'No construction quantity/time/cost field is carried into the protocol')
  await bothScreens(session, 'review-use-protocol-prefill')
  await form.getByRole('button', { name: '取消', exact: true }).click(); await form.waitFor({ state: 'hidden' })
  const after = await realGet(session, `/effects/studies?project_id=${ids.project}`)
  assert.deepEqual(after, before, 'Opening/cancelling a protocol cannot create a study or measurement')
  assert.deepEqual(proof.http.slice(start).filter(row => !['GET', 'HEAD', 'OPTIONS'].includes(row.method)), [], 'The handoff performs zero business writes')
  const returnedUrls = [], onNavigation = frame => { if (frame === session.page.mainFrame()) returnedUrls.push(frame.url()) }
  session.page.on('framenavigated', onNavigation)
  try { await returnButton.click(); await settled(session) }
  finally { session.page.off('framenavigated', onNavigation) }
  assert.ok(returnedUrls.includes(`${base}${from}`), 'Independently observe navigation to the full source URL')
  assert.equal(session.page.url(), `${base}${from}`, 'Return to the exact original URL/query; opening an Issue does not consume parameters')
  if (new URL(from, base).pathname === '/issues') {
    await dialog(session).waitFor(); await dialog(session).getByTestId('measure-decision-review').waitFor()
    const issue = await realGet(session, `/issues/${ids.issue}`)
    assert.equal(issue.id, ids.issue); assert.equal(issue.project_id, ids.project); assert.equal(issue.work_task_id, ids.work_task)
    assert.equal(session.page.url(), `${base}${from}`, 'Unknown source query parameters cannot be silently dropped')
  }
  return { destination_query: Object.fromEntries(target.searchParams), automatic_writes: 0, studies_unchanged: true, return_navigation_urls: returnedUrls, source_url_restored: true }
}
async function methodReady(session) {
  await navigate(session, methodPath); await methodPanel(session).waitFor()
  await session.page.getByRole('tab', { name: '方法对照', exact: true }).waitFor()
  assert.equal(await methodResult(session).count(), 0)
}
async function selectMethodFiles(session) {
  for (const key of ['set', 'manifest', 'results']) await methodPanel(session).locator(`#method-file-${key}`).setInputFiles(methodFiles[key].path)
}
async function inspectByUi(session, negativeName) {
  const negative = negativeName ? { name: negativeName, status: negativeCases[negativeName], requests: 0 } : null
  if (negative) { assert.ok(negative.status); session.negative = negative }
  try {
    const waiting = session.page.waitForResponse(response => {
      const url = new URL(response.url())
      return url.origin === base && url.pathname === inspectPath && url.searchParams.get('project_id') === ids.project && response.request().method() === 'POST'
    })
    await methodPanel(session).getByRole('button', { name: '核对方法结果', exact: true }).click()
    const response = await waiting, expectedStatus = negative?.status || 200
    assert.equal(response.status(), expectedStatus)
    assert.match(response.request().headers()['content-type'], /^multipart\/form-data;\s*boundary=/i)
    assert.match(response.headers()['cache-control'] || '', /private.*no-store|no-store.*private/)
    const body = await response.json(); await settled(session)
    if (negative) {
      assert.equal(negative.requests, 1)
      await session.page.getByTestId('method-comparison-error').waitFor()
      assert.equal(await methodResult(session).count(), 0, 'A rejected file cannot restore the preceding valid comparison')
      assert.equal(typeof body.detail, 'string'); assert.ok(body.detail.trim())
      const displayed = (await session.page.getByTestId('method-comparison-error').innerText()).trim()
      assert.equal(displayed, body.detail, 'Show the complete fixed server detail, not a generic HTTP status')
      if (negative.status === 413) { assert.match(body.detail, /3 MiB/); assert.match(displayed, /3 MiB/) }
      return { status: response.status(), error: safe(body.detail), complete_detail_visible: true }
    }
    assert.equal(body.code, 200); await methodResult(session).waitFor()
    return body.data
  } finally { session.negative = null }
}
function validateMethodInspection(data) {
  assert.equal(data.schema_version, 'method_comparison_inspect_v1'); assert.equal(data.project_id, ids.project)
  assert.equal(data.read_only, true); assert.equal(data.persisted, false); assert.equal(data.can_claim_real_accuracy, false)
  assert.deepEqual(data.declarations, { source_and_label_evidence_verified: false, external_execution_verified: false })
  const stripped = structuredClone(data.comparison)
  for (const detail of stripped.cases) { delete detail.context_sources; delete detail.context_source_validation }
  assert.deepEqual(stripped, expectedMethods, 'Every CLI score, queue row, unknown, cost and denominator remains exact')
  assert.equal(data.samples.length, 3); assert.equal(data.comparison.queue.length, 9); assert.equal(data.comparison.methods.length, 3)
  assert.deepEqual(data.samples, frozenSamples.map(sample => Object.fromEntries(['sample_id', 'split', 'provenance', 'labels', 'images', 'contexts', 'finding_labels'].map(key => [key, sample[key] ?? null]))))
  for (const detail of data.comparison.cases) {
    assert.equal(detail.context_source_validation, 'passed'); assert.ok(Array.isArray(detail.context_sources))
    const sample = frozenSamples.find(row => row.sample_id === detail.sample_id), context = sample.contexts[detail.method_id]
    const categories = detail.method_id === 'single_image' ? [] : detail.method_id === 'evidence_check' ? ['current_evidence'] : ['current_evidence', 'approved_history', 'p6_reference']
    const imageSources = sample.images.filter(image => context.image_ids.includes(image.image_id)).map(image => {
      const data = { byte_sha256: image.sha256 }
      return { source_kind: 'image_input', source_id: image.image_id, source_version: image.sha256, content_sha256: sha(JSON.stringify(data)), data }
    })
    assert.deepEqual(detail.context_sources, [...categories.flatMap(key => context[key]), ...imageSources], 'Both complete source extensions match the exact permitted frozen context')
    for (const source of detail.context_sources) {
      if (source.source_kind === 'image_input') {
        assert.ok(context.image_ids.includes(source.source_id))
        const image = sample.images.find(row => row.image_id === source.source_id)
        assert.ok(image); assert.equal(source.source_version, image.sha256)
      } else {
        const input = [...context.current_evidence, ...context.approved_history, ...context.p6_reference].find(row => row.source_kind === source.source_kind && row.source_id === source.source_id)
        assert.ok(input); assert.equal(source.source_version, input.source_version); assert.equal(source.content_sha256, input.content_sha256); assert.deepEqual(source.data, input.data)
      }
    }
  }
  const cross = data.comparison.methods.find(row => row.method_id === 'cross_record')
  assert.equal(cross.findings.true_positive, 1); assert.equal(cross.findings.false_positive, 1)
  assert.equal(cross.elapsed_ms, null); assert.equal(cross.known_elapsed_ms, null)
  const zero = data.comparison.queue.find(row => row.sample_id === 'r09-case-a' && row.method_id === 'single_image')
  assert.equal(zero.execution.elapsed_ms, 0)
  assert.equal(data.comparison.queue.find(row => row.sample_id === 'r09-case-a' && row.method_id === 'evidence_check').status, 'failed')
  assert.equal(data.comparison.queue.filter(row => row.sample_id === 'r09-case-c' && row.status === 'not_run').length, 3)
  assert.deepEqual(cross.costs, [{ currency: 'NGN', amount: '2' }])
  assert.deepEqual(data.comparison.methods.find(row => row.method_id === 'evidence_check').costs, [{ currency: 'USD', amount: '0' }])
}
async function inspectMethodUi(session) {
  await selectMethodFiles(session)
  const data = await inspectByUi(session); validateMethodInspection(data)
  const panel = methodPanel(session)
  assert.match(await panel.innerText(), /来源真实性、独立标签和真实模型执行尚未验证/)
  assert.match(await methodResult(session).innerText(), /来源声明.*合成对照样本/)
  for (const method of data.comparison.methods) {
    const card = panel.locator(`[data-testid="method-overview"][data-method-id="${method.method_id}"]`), value = method.findings
    const percentText = value => value == null ? '未知' : `${(value * 100).toFixed(1)}%`
    for (const expected of [`执行覆盖：${method.completed}/${method.queue_total} · ${percentText(method.coverage)}`, `疑点标签覆盖：${value.labelled}/${value.queue_total} · ${percentText(value.label_coverage)}`, `已标注评价覆盖：${value.evaluated}/${value.labelled} · ${percentText(value.coverage)}`, `全队列评价覆盖：${value.evaluated}/${value.queue_total} · ${percentText(value.queue_evaluation_coverage)}`]) await card.getByText(expected, { exact: true }).waitFor()
    assert.match(await card.innerText(), new RegExp(`完整队列 ${method.queue_total}`))
  }
  await panel.locator('[data-testid="method-overview"][data-method-id="cross_record"]').getByText('已知耗时：未知 / 未填写 · 已记录 0/3 项', { exact: true }).waitFor()
  await panel.locator('[data-testid="method-overview"][data-method-id="cross_record"]').getByText('已知费用：2 NGN · 已记录 1/3 项', { exact: true }).waitFor()
  await panel.locator('[data-testid="method-overview"][data-method-id="evidence_check"]').getByText('已知费用：0 USD · 已记录 1/3 项', { exact: true }).waitFor()
  for (const sample of data.samples) {
    await choose(session, '逐样本并列核对', `${sample.sample_id} · ${sample.split}`)
    await methodResult(session).getByText('合成对照样本', { exact: true }).waitFor()
    assert.match(await methodResult(session).innerText(), /标签声明：synthetic_counterexample/)
    const rows = data.comparison.queue.filter(row => row.sample_id === sample.sample_id)
    for (const row of rows) {
      const attempt = panel.locator(`[data-testid="method-sample-attempt"][data-method-id="${row.method_id}"]`)
      await attempt.waitFor()
      if (row.status === 'failed') assert.match(await attempt.innerText(), /失败.*controlled_provider_unavailable/s)
      if (row.status === 'not_run') assert.match(await attempt.innerText(), /未执行.*无成功输出/s)
      await attempt.getByRole('button', { name: '核对本方法冻结标签与执行声明', exact: true }).click()
      const executionPre = attempt.locator('pre').last()
      await executionPre.waitFor()
      const executionText = await executionPre.innerText()
      if (row.execution === null) assert.equal(executionText, '未知 / 未填写', 'A missing execution stays explicitly unknown, never zero or a completed run')
      else assert.deepEqual(JSON.parse(executionText), row.execution, 'Zero/unknown time, amounts/currencies and model declaration remain visible without normalization')
      for (const [index, finding] of (row.findings || []).entries()) {
        const container = attempt.locator(`[data-testid="method-finding"][data-finding-index="${index}"]`)
        assert.equal(await container.getByRole('button', { name: /^引用：/ }).count(), finding.citations.length)
        for (const [citationIndex, citation] of finding.citations.entries()) {
          await container.getByRole('button', { name: /^引用：/ }).nth(citationIndex).click()
          const sourceDialog = session.page.getByTestId('method-reference-dialog')
          await sourceDialog.getByRole('heading', { name: '核对方法引用来源', exact: true }).waitFor()
          const jsons = await sourceDialog.locator('pre').allTextContents()
          assert.equal(jsons.length, 2); assert.deepEqual(JSON.parse(jsons[0]), citation)
          const detail = data.comparison.cases.find(item => item.sample_id === sample.sample_id && item.method_id === row.method_id)
          const source = detail.context_sources.find(item => item.source_kind === citation.source_kind && item.source_id === citation.source_id)
          assert.ok(source); assert.deepEqual(JSON.parse(jsons[1]), source)
          assert.equal(source.source_version, citation.source_version); assert.equal(source.content_sha256, citation.content_sha256)
          assert.equal((await sourceDialog.getByTestId('method-reference-version-status').innerText()).trim(), '版本一致')
          assert.equal((await sourceDialog.getByTestId('method-reference-hash-status').innerText()).trim(), '摘要一致')
          proof.method_reference_checks.push({ role: session.role, sample: sample.sample_id, method: row.method_id, finding: index, citation: citationIndex, ref: citation, source })
          await sourceDialog.getByRole('button', { name: '关闭', exact: true }).click(); await sourceDialog.waitFor({ state: 'hidden' })
        }
      }
    }
  }
  await choose(session, '逐样本并列核对', 'r09-case-a · test')
  await bothScreens(session, 'method-comparison-and-citations')
  return data
}

async function inspectReferenceVariant(session, name) {
  current = session
  const variant = referenceVariants[name]
  await navigate(session, methodPath); await methodPanel(session).waitFor()
  for (const key of ['set', 'manifest', 'results']) await methodPanel(session).locator(`#method-file-${key}`).setInputFiles(variant.files[key].path)
  const data = await inspectByUi(session)
  assert.equal(data.project_id, ids.project); assert.equal(data.read_only, true); assert.equal(data.persisted, false); assert.equal(data.can_claim_real_accuracy, false)
  assert.deepEqual(data.declarations, { source_and_label_evidence_verified: false, external_execution_verified: false })
  const stripped = structuredClone(data.comparison)
  for (const detail of stripped.cases) { delete detail.context_sources; delete detail.context_source_validation }
  assert.deepEqual(stripped, variant.expected, 'Every invalid citation remains scored by the unchanged strict engine')
  assert.equal(data.comparison.queue.length, 9)
  const detail = data.comparison.cases.find(row => row.sample_id === 'r09-case-a' && row.method_id === 'cross_record')
  const row = data.comparison.queue.find(row => row.sample_id === 'r09-case-a' && row.method_id === 'cross_record')
  if (name === 'legacy-ambiguous') {
    assert.equal(detail.context_source_validation, 'legacy_unverified'); assert.equal(detail.findings.status, 'unknown'); assert.equal(detail.findings.reason, 'labels_missing')
  } else {
    assert.equal(detail.context_source_validation, 'passed')
    assert.deepEqual([detail.findings.true_positive, detail.findings.false_positive, detail.findings.false_negative], [0, 2, 1])
    assert.ok(detail.findings.details.every(row => row.outcome === 'invalid_citation_or_code'))
  }
  await choose(session, '逐样本并列核对', 'r09-case-a · test')
  const attempt = methodPanel(session).locator('[data-testid="method-sample-attempt"][data-method-id="cross_record"]')
  const finding = attempt.locator('[data-testid="method-finding"][data-finding-index="0"]')
  await finding.getByRole('button', { name: /^引用：/ }).click()
  const sourceDialog = session.page.getByTestId('method-reference-dialog')
  await sourceDialog.getByRole('heading', { name: '核对方法引用来源', exact: true }).waitFor()
  const ref = row.findings[0].citations[0]
  const candidates = detail.context_sources.filter(source => source.source_kind === ref.source_kind && source.source_id === ref.source_id)
  const jsons = (await sourceDialog.locator('pre').allTextContents()).map(value => JSON.parse(value))
  assert.deepEqual(jsons[0], ref); assert.deepEqual(jsons.slice(1), candidates, 'All candidate sources are preserved in order; no first-candidate substitution')
  if (name === 'legacy-ambiguous') {
    assert.equal(candidates.length, 2); assert.deepEqual(candidates.map(source => source.source_version), [1, 2])
    await sourceDialog.getByText(/无法唯一定位：当前类型与ID对应 2 条冻结来源候选/).waitFor()
    await sourceDialog.getByText('旧来源结构未完整核验，不能包装为已验证引用。', { exact: true }).waitFor()
    assert.equal(await sourceDialog.getByTestId('method-reference-source').count(), 2)
    assert.equal(await sourceDialog.getByTestId('method-reference-version-status').count(), 0)
    assert.equal(await sourceDialog.getByTestId('method-reference-hash-status').count(), 0)
  } else if (name === 'missing-source') {
    assert.equal(candidates.length, 0)
    await sourceDialog.getByText(/此引用未找到对应的冻结来源对象/).waitFor()
    assert.equal(await sourceDialog.getByTestId('method-reference-source').count(), 0)
  } else {
    assert.equal(candidates.length, 1)
    assert.equal(await sourceDialog.getByTestId('method-reference-version-status').count(), 1, 'Explicit version status must be shown; baseline only displayed two JSON records')
    assert.equal((await sourceDialog.getByTestId('method-reference-version-status').innerText()).trim(), name === 'wrong-hash' ? '版本一致' : '版本不匹配')
    assert.equal((await sourceDialog.getByTestId('method-reference-hash-status').innerText()).trim(), name === 'wrong-hash' ? '摘要不匹配' : '摘要一致')
    await sourceDialog.getByText(/这里只核对版本与摘要两项/).waitFor()
    if (name === 'wrong-version-type') { assert.equal(typeof ref.source_version, 'string'); assert.equal(typeof candidates[0].source_version, 'number') }
  }
  await bothScreens(session, 'reference-' + name)
  await sourceDialog.getByRole('button', { name: '关闭', exact: true }).click(); await sourceDialog.waitFor({ state: 'hidden' })
  const after = await inspectByUi(session)
  assert.deepEqual(after.comparison, data.comparison, 'Closing source inspection cannot rewrite scoring, queue or contexts')
  proof.reference_variant_checks ||= []
  const evidence = { name, candidates: candidates.length, reference: ref, sources: candidates, findings: detail.findings, queue_total: 9, persisted: false }
  proof.reference_variant_checks.push(evidence)
  return { variant: name, candidate_count: candidates.length, strict_engine_unchanged: true }
}

async function heldInspectionSwitch(session, name, switchUi) {
  await methodReady(session); await selectMethodFiles(session)
  validateMethodInspection(await inspectByUi(session))
  let release, reached
  const gate = new Promise(resolve => { release = resolve }), arrival = new Promise(resolve => { reached = resolve })
  const record = { case: name, method: 'POST', path: inspectPath, project_id: ids.project, responded: false, cancelled: false, continued: false }
  const pattern = '**/api/v1/method-comparisons/inspect?*'
  let captured = false
  const handler = async route => {
    const request = route.request(), url = new URL(request.url())
    if (!captured && request.method() === 'POST' && url.origin === base && url.pathname === inspectPath && url.searchParams.get('project_id') === ids.project) {
      captured = true; scopeRequests.set(request, record); reached()
      await gate
      try { await route.continue(); record.continued = true }
      catch (error) { record.continuation_error = safe(error.message) }
    } else await route.continue()
  }
  await session.context.route(pattern, handler)
  try {
    const request = session.page.waitForRequest(request => new URL(request.url()).pathname === inspectPath && request.method() === 'POST')
    await methodPanel(session).getByRole('button', { name: '核对方法结果', exact: true }).click()
    await request; await arrival
    assert.equal(await methodResult(session).count(), 0, 'Starting inspection immediately hides the old comparison')
    await switchUi()
    assert.equal(await methodResult(session).count(), 0)
    assert.equal(await session.page.getByTestId('method-reference-dialog').count(), 0)
    release(); await settled(session)
    if (await methodPanel(session).count()) {
      for (const key of ['set', 'manifest', 'results']) assert.equal(await methodPanel(session).locator(`#method-file-${key}`).inputValue(), '', 'The new project/session has no old files')
    }
    assert.equal(await methodResult(session).count(), 0, 'The released old request cannot restore a comparison into the new scope')
    assert.ok(record.continued || record.cancelled, 'Record a real continuation or browser abort, never a mocked response')
    if (record.responded) assert.equal(record.status, 200, 'A stale real response must still be a genuine successful owned request')
    proof.scope_checks.push(record)
    return { ...record, old_result_restored: false, mode: record.responded ? 'actual_response_discarded' : 'scope_aborted_request_no_response_claim' }
  } finally { release(); await session.context.unroute(pattern, handler) }
}
async function uiProject(session, project) {
  await session.page.locator('.MuiAppBar-root').getByRole('combobox').click()
  await session.page.getByRole('option', { name: project.name, exact: true }).click()
  await session.page.waitForFunction(id => localStorage.getItem('currentProjectId') === id, project.id)
}
async function uiRelogin(session, role) {
  await session.page.getByRole('button', { name: '打开用户菜单', exact: true }).click()
  await session.page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
  await session.page.waitForURL(`${base}/login`)
  assert.equal(await methodResult(session).count(), 0)
  const account = fixture.accounts[role]
  await session.page.getByLabel('用户名', { exact: true }).fill(account.username)
  await session.page.getByLabel('密码', { exact: true }).fill(account.password)
  const waiting = session.page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/auth/login' && response.request().method() === 'POST')
  session.role = `${role}-relogin`
  await session.page.getByRole('button', { name: '登录', exact: true }).click()
  const response = await waiting; assert.equal(response.status(), 200)
  const user = (await response.json()).data.user
  assert.equal(user.id, account.id); assert.equal(user.role, account.role)
  await session.page.waitForURL(`${base}/dashboard`); await session.page.getByRole('heading', { name: '今日工作', exact: true }).waitFor()
}

try {
  await save(); browser = await chromium.launch({ headless: true })
  const manager = await login('manager')
  if (baselineProbe) {
    await runCase('baseline wrong-version lacks explicit mismatch status', () => inspectReferenceVariant(manager, 'wrong-version'))
    throw new Error('Baseline unexpectedly satisfied the new mismatch requirement')
  } else {
  await runCase('manager explicitly chooses one frozen task and compares three actual-HTTP scenarios', async () => {
    await navigate(manager, p6Path); await manager.page.getByRole('heading', { name: 'P6 关键节点研判', exact: true }).waitFor()
    await manager.page.getByTestId('measure-decision-workspace').waitFor()
    const context = await realGet(manager, `/measure-decisions/context?${new URLSearchParams({ project_id: ids.project, import_id: ids.import, p6_task_id: ids.p6_task, as_of: fixture.as_of, fact_cutoff: fixture.fact_cutoff })}`)
    const task = context.task_options.find(task => task.id === ids.work_task)
    assert.ok(task); assert.equal(task.source_kind, 'synthetic'); assert.equal(number(task.remaining_quantity), 80); assert.equal(task.unit, 'm')
    proof.context_sha256 = context.context_sha256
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
    assert.deepEqual(fetched.reviews, []); assert.equal(await effectButton(manager).count(), 0, 'An unreviewed decision exposes no use-study handoff')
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
    assert.equal(await effectButton(owner).count(), 0, 'Submission alone is not an independent review')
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
  await runCase('manager uses the completed P6 review handoff with only task-purpose prefill and exact return', async () => {
    assert.equal(await manager.page.getByTestId('measure-decision-review').count(), 1)
    const source = new URL(manager.page.url())
    assert.equal(source.pathname, '/project-control/plan/p6')
    assert.equal(source.searchParams.get('import_id'), ids.import); assert.equal(source.searchParams.get('risk_task_id'), ids.p6_task)
    return effectsHandoff(manager, `${source.pathname}${source.search}`)
  })
  await runCase('independent reviewer uses one Issue handoff and returns to the same Issue and unchanged query', async () => {
    const from = `/issues?audit_context=owned-review&issue_id=${ids.issue}&keep=original-query`
    await navigate(reviewer, from); await dialog(reviewer).getByTestId('measure-decision-review').waitFor()
    const result = await effectsHandoff(reviewer, from)
    await dialog(reviewer).waitFor(); await dialog(reviewer).getByTestId('measure-decision-review').waitFor()
    assert.equal((await realGet(reviewer, `/issues/${ids.issue}`)).id, ids.issue)
    return result
  })
  await runCase('external slash and nonexact issues from values expose no return control or navigation', async () => {
    const malicious = ['//example.invalid/owned-test', 'https://example.invalid/owned-test', '/issues-extra?issue_id=synthetic', '/issues/extra']
    for (const from of malicious) {
      await navigate(manager, `/project-control/ledger?${new URLSearchParams({ view: 'effects', from })}`)
      assert.equal(await manager.page.getByRole('button', { name: '← 返回来源工作区', exact: true }).count(), 0)
    }
    return { rejected_from: malicious }
  })
  await runCase('manager inspects three actual multipart files and keeps the exact strict CLI queue references and coverage', async () => {
    await methodReady(manager); const data = await inspectMethodUi(manager)
    proof.method_comparison = data.comparison
    return { role: 'manager', sample_count: data.samples.length, queue_count: data.comparison.queue.length, cli_exact: true, real_accuracy_claim: false }
  })
  await runCase('responsible technician can inspect the same files without gaining approval powers', async () => {
    await methodReady(owner); const data = await inspectMethodUi(owner)
    assert.equal(await owner.page.getByRole('button', { name: '复查并销项', exact: true }).count(), 0)
    return { role: 'technician', sample_count: data.samples.length, queue_count: data.comparison.queue.length, cli_exact: true }
  })
  const documenter = await login('documenter')
  await runCase('documenter can inspect the same files with read-only method semantics', async () => {
    await issueReady(documenter, 'closed'); await dialog(documenter).getByTestId('measure-decision-review').waitFor()
    assert.equal(await effectButton(documenter).count(), 0, 'A read-only documenter can review the signed record but cannot start a use study')
    await navigate(documenter, '/project-control/ledger?view=effects')
    assert.equal(await documenter.page.getByRole('button', { name: '新建使用研究', exact: true }).count(), 0)
    await methodReady(documenter); const data = await inspectMethodUi(documenter)
    assert.equal(await documenter.page.getByRole('button', { name: '冻结协议，开始采集', exact: true }).count(), 0)
    return { role: 'documenter', sample_count: data.samples.length, queue_count: data.comparison.queue.length, cli_exact: true, persisted: data.persisted }
  })
  for (const name of Object.keys(referenceVariants)) await runCase(`reference ${name} preserves actual strict score and shows explicit source state`, () => inspectReferenceVariant(manager, name))
  for (const [name, invalid] of Object.entries(invalidFiles)) await runCase(`named ${name} fails real strict inspection and cannot show the previous comparison`, async () => {
    await methodReady(manager); await selectMethodFiles(manager)
    validateMethodInspection(await inspectByUi(manager))
    await methodPanel(manager).locator(`#method-file-${invalid.key}`).setInputFiles(invalid.path)
    assert.equal(await methodResult(manager).count(), 0, 'Changing one file immediately clears the prior result')
    const failure = await inspectByUi(manager, name)
    await bothScreens(manager, `rejected-${invalid.key}-${negativeCases[name]}`)
    return { name, expected_status: negativeCases[name], ...failure, old_result_restored: false }
  })
  await runCase('switching to the second owned project clears files while the old real inspection is held', async () => {
    const result = await heldInspectionSwitch(manager, 'project switch', async () => {
      await uiProject(manager, fixture.second_project)
      assert.equal(await methodResult(manager).count(), 0, 'Project workspace reset cannot retain the old comparison')
      assert.equal(await manager.page.getByTestId('method-reference-dialog').count(), 0)
      await manager.page.getByRole('tab', { name: '方法对照', exact: true }).click()
      await methodPanel(manager).waitFor()
      assert.equal(await manager.page.evaluate(() => localStorage.getItem('currentProjectId')), fixture.second_project.id)
    })
    await uiProject(manager, fixture.project); await settled(manager)
    return result
  })
  await runCase('real UI logout and another owned login clears inspection without injecting authentication', async () => {
    const session = await login('manager')
    const result = await heldInspectionSwitch(session, 'session switch', () => uiRelogin(session, 'owner'))
    await methodReady(session)
    for (const key of ['set', 'manifest', 'results']) assert.equal(await methodPanel(session).locator(`#method-file-${key}`).inputValue(), '')
    return { ...result, logged_in_role: 'technician', credential_injection: false }
  })
  await runCase('real integration preserves the original seven business writes and permits only the three named file failures', async () => {
    for (const session of sessions) await settled(session)
    assert.deepEqual(proof.api_errors, []); assert.deepEqual(proof.browser_errors, []); assert.deepEqual(proof.external_requests, []); assert.deepEqual(proof.unexpected_mutations, [])
    assert.equal(proof.expected_api_errors.length, 3)
    assert.deepEqual(proof.expected_api_errors.map(row => row.case).sort(), Object.keys(negativeCases).sort())
    const inspections = proof.http.filter(row => row.method === 'POST' && row.path === inspectPath)
    assert.ok(inspections.length >= 9); assert.ok(inspections.every(row => row.project_id === ids.project))
    const writes = proof.http.filter(row => row.method === 'POST' && !['/api/v1/auth/login', inspectPath].includes(row.path))
    assert.equal(writes.filter(row => row.path === '/api/v1/measure-decisions').length, 1)
    assert.equal(writes.filter(row => row.path === `/api/v1/issues/${ids.issue}/transition`).length, 3)
    assert.equal(writes.filter(row => row.path === `/api/v1/measure-decisions/${ids.decision}/reviews`).length, 1)
    assert.equal(writes.filter(row => row.path === '/api/v1/images/upload').length, 2)
    assert.equal(writes.length, 7); assert.ok(writes.every(row => row.status === 200))
    assert.equal(proof.method_reference_checks.length, 6, 'All duplicate finding refs are opened for all three authorized roles')
    assert.equal(proof.scope_checks.length, 2)
    assert.equal(proof.reference_variant_checks.length, 5)
    return { real_http_count: proof.http.length, business_mutations: writes.length, actual_inspection_posts: inspections.length, expected_named_failures: proof.expected_api_errors.length, method_model_invocations: fixture.methods.model_invocations }
  })
  }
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
  console.log(JSON.stringify({ status: proof.status, cases: proof.case_count, passed: proof.passed, failed: proof.failed, output, ids, api_errors: proof.api_errors.length, expected_api_errors: proof.expected_api_errors.length, external_requests: proof.external_requests.length }, null, 2))
}
