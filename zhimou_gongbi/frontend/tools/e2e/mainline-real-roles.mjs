/** M12: real UI + real HTTP, exclusively in the calling M11 synthetic run.
 * Run from frontend cwd after http-workflow.json says passed. No mocks, seed,
 * dotenv, injected authentication, production URLs, HAR or saved credentials.
 */
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFile, writeFile, mkdir, realpath } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { inflateRawSync } from 'node:zlib'
import { createServer as createNetServer } from 'node:net'
import { createServer } from 'vite'
import react from '@vitejs/plugin-react'
import { chromium } from 'playwright'

const frontend = fileURLToPath(new URL('../../', import.meta.url))
const repository = path.resolve(frontend, '../..')
const roles = [
  { key: 'admin', username: 'admin', password: 'admin123', role: 'admin', home: '优先处理责任、期限与尚未闭环的风险' },
  { key: 'tech', username: 'technician', password: 'tech123', role: 'technician', home: '继续未完成记录，整理影像并提交日报' },
  { key: 'pm', username: 'manager', password: 'mgr123', role: 'project_manager', home: '核对待审证据，跟进缺项与现场整改' },
  { key: 'manager', username: 'leader', password: 'leader123', role: 'manager', home: '优先处理责任、期限与尚未闭环的风险' },
  { key: 'docs', username: 'docs', password: 'docs123', role: 'documenter', home: '核对报告周期、版本与来源，再准备交付资料' },
]
const safe = value => String(value).replace(/eyJ[A-Za-z0-9_.-]+/g, '[token-redacted]')
  .replace(/Bearer\s+\S+/gi, 'Bearer [redacted]')
  .replace(new RegExp(roles.map(r => r.password).join('|'), 'g'), '[synthetic-password-redacted]')
  .slice(0, 1600)
const sha = value => createHash('sha256').update(value).digest('hex')
const num = value => { assert.notEqual(value, null, 'Known quantity must not become null'); assert.notEqual(value, undefined); assert.notEqual(value, ''); assert.ok(Number.isFinite(Number(value))); return Number(value) }
const unit = value => assert.ok(['m3', 'm³'].includes(value), 'The configured m³ unit must remain identifiable')
const today = new Date().toISOString().slice(0, 10)
const yesterday = new Date(Date.parse(`${today}T12:00:00Z`) - 86400000).toISOString().slice(0, 10)
const api = process.env.ZHIMOU_HTTP_ACCEPTANCE_URL || ''
assert.match(api, /^http:\/\/127\.0\.0\.1:[1-9][0-9]{1,4}$/, 'Only the owned loopback API is allowed')
assert.ok(Number(new URL(api).port) <= 65535)
const ownedParent = await realpath(path.join(repository, '.runtime'))
const root = await realpath(process.env.ZHIMOU_TEST_RUNTIME_ROOT || '__missing_owned_run__')
assert.equal(path.dirname(root), ownedParent, 'Run must be a direct child of repository/.runtime')
assert.match(path.basename(root), /^mainline-pg-[A-Za-z0-9-]+$/)
const workflowBytes = await readFile(path.join(root, 'http-workflow.json'))
const workflow = JSON.parse(workflowBytes)
assert.equal(workflow.kind, 'synthetic_real_http_container')
assert.equal(workflow.status, 'passed', 'Real HTTP workflow must complete before browser acceptance')
assert.notEqual(workflow.restored, true)
const ids = workflow.ids
for (const key of ['project', 'workpoint', 'task', 'plan', 'import', 'log', 'report', 'corrected_report', 'issue', 'message', 'image']) {
  assert.match(ids[key] || '', /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i, `Missing synthetic workflow ID: ${key}`)
}
assert.match(ids.image_sha256 || '', /^[0-9a-f]{64}$/)
const screensRoot = path.join(root, 'real-role-browser')
await mkdir(screensRoot, { recursive: true })
assert.equal(await realpath(screensRoot), screensRoot, 'Artifact directory must not redirect through a symlink')
const evidence = { kind: 'synthetic_real_ui_real_http', status: 'running', workflow_sha256: sha(workflowBytes),
  api_origin: api, cases: [], screens: [], downloads: [], health: [], ids, limits: [
    'All accounts, images, quantities and prices are synthetic fixtures in this owned temporary container.',
    'This proves real browser/API integration and role boundaries; it is not a real project pilot or benefit result.',
    'No AI requests or external notification channels are invoked.',
  ] }
let server, browser, origin
const sessions = new Set()
const save = () => writeFile(path.join(root, 'real-role-browser.json'), JSON.stringify(evidence, null, 2), 'utf8')
const waitUntil = async (predicate, message, ms = 35000) => {
  const end = Date.now() + ms
  while (!predicate()) { if (Date.now() >= end) throw new Error(message); await new Promise(resolve => setTimeout(resolve, 40)) }
}
async function screenshot(s, name, width = 1440) {
  await s.page.setViewportSize({ width, height: width === 390 ? 844 : 1000 })
  await s.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  const layout = await s.page.evaluate(() => ({ viewport: document.documentElement.clientWidth,
    document: document.documentElement.scrollWidth, body: document.body.scrollWidth }))
  assert.ok(Math.max(layout.document, layout.body) <= layout.viewport + 1, `Horizontal page overflow at ${width}px: ${JSON.stringify(layout)}`)
  const filename = `${s.role.key}-${name}-${width}.png`
  await s.page.screenshot({ path: path.join(screensRoot, filename), fullPage: true, animations: 'disabled' })
  evidence.screens.push({ role: s.role.key, name, width, path: `real-role-browser/${filename}`, layout })
}
async function bothScreens(s, name) { await screenshot(s, name); await screenshot(s, name, 390); await s.page.setViewportSize({ width: 1440, height: 1000 }) }
async function runCase(s, name, fn) {
  const started = Date.now()
  try { const details = await fn(); evidence.cases.push({ ...(details || {}), role: s.role.key, name, status: 'passed', elapsed_ms: Date.now() - started }); console.log(`PASS ${s.role.key}: ${name}`); return true }
  catch (error) {
    const record = { role: s.role.key, name, status: 'failed', error: safe(error.message), elapsed_ms: Date.now() - started }
    evidence.cases.push(record)
    const filename = `${s.role.key}-failure-${evidence.cases.length}.png`
    await s.page.screenshot({ path: path.join(screensRoot, filename), fullPage: true, animations: 'disabled' }).then(() => { record.screen = `real-role-browser/${filename}` }).catch(() => {})
    console.log(`FAIL ${s.role.key}: ${name}: ${safe(error.message)}`)
    return false
  } finally { await save() }
}
async function session(role) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'zh-CN', timezoneId: 'UTC', acceptDownloads: true, serviceWorkers: 'block' })
  const s = { role, context, page: await context.newPage(), responses: [], requestSequence: 0, expectedDenials: new Set(), errors: [], inspectionErrors: [], external: [], failures: [], pending: new Set(), console: [] }
  sessions.add(s)
  s.page.setDefaultTimeout(35000)
  await context.route('**/*', async route => {
    const url = new URL(route.request().url())
    if (url.origin !== origin) { s.external.push({ origin: url.origin, path: url.pathname }); return route.abort('blockedbyclient') }
    if (/[?&](token|access_token|password|secret)=/i.test(url.search)) { s.errors.push('Credential in request URL'); return route.abort('blockedbyclient') }
    // Every allowed request continues to Vite or its one guarded real API proxy.
    await route.continue()
  })
  s.page.on('pageerror', error => s.errors.push(safe(error.message)))
  s.page.on('request', () => { s.requestSequence++ })
  s.page.on('console', event => { if (event.type() === 'error') s.console.push(safe(event.text())) })
  s.page.on('requestfailed', request => {
    const failure = request.failure()?.errorText || 'unknown request failure'
    if (!failure.includes('ERR_ABORTED')) s.failures.push({ path: new URL(request.url()).pathname, failure: safe(failure) })
  })
  s.page.on('response', response => {
    const url = new URL(response.url())
    if (!url.pathname.startsWith('/api/')) return
    const method = response.request().method(), endpoint = url.pathname.replace(/^\/api\/v1/, '')
    const record = { method, path: endpoint, query: url.search, status: response.status(), expected_denial: s.expectedDenials.has(`${method} ${endpoint}`) }
    s.responses.push(record)
    // Binary status is still audited. The actual UI Blob is hashed in the
    // gallery case; reading it again through DevTools can leave drain pending.
    if (endpoint === '/auth/login' || !response.headers()['content-type']?.includes('json')) return
    const promise = (async () => {
      let deadline
      record.inspection = 'pending'
      try {
        const body = await Promise.race([
          response.json(),
          new Promise((_, reject) => { deadline = setTimeout(() => reject(new Error('JSON response inspection exceeded 15000ms')), 15000) }),
        ])
        record.data = body.data
        record.inspection = 'passed'
        if (response.ok() && body.code != null && body.code !== 200) s.errors.push(`Application rejection ${body.code}: ${method} ${endpoint}`)
      } finally { clearTimeout(deadline) }
    })().catch(error => {
      record.inspection = 'failed'
      s.inspectionErrors.push(safe(`Response inspection: ${method} ${endpoint}: ${error.message}`))
    }).finally(() => s.pending.delete(promise))
    s.pending.add(promise)
  })
  return s
}
async function apiRow(s, endpoint, predicate = () => true, since = 0) {
  let found
  await waitUntil(() => { found = s.responses.slice(since).findLast(row => row.path === endpoint && row.status === 200 && row.data !== undefined && predicate(row.data, row)); return !!found }, `No successful real response for ${endpoint}`)
  return found.data
}
async function settleResponses(s, label) {
  // A fresh about:blank page has no document or API body to preserve yet.
  if (s.page.url() === 'about:blank') { assert.equal(s.pending.size, 0); return }
  const end = Date.now() + 30000
  const remaining = () => {
    const ms = end - Date.now()
    assert.ok(ms > 0, `Response settling exceeded 30000ms: ${label}`)
    return ms
  }
  while (true) {
    await s.page.waitForLoadState('networkidle', { timeout: remaining() })
    let deadline
    try {
      await Promise.race([
        Promise.allSettled([...s.pending]),
        new Promise((_, reject) => { deadline = setTimeout(() => reject(new Error(`Response drain exceeded 30000ms: ${label}`)), remaining()) }),
      ])
    } finally { clearTimeout(deadline) }
    await s.page.waitForLoadState('networkidle', { timeout: remaining() })
    const sequence = s.requestSequence
    assert.ok(remaining() >= 500, `Response stability exceeded 30000ms: ${label}`)
    await s.page.waitForTimeout(500)
    if (sequence === s.requestSequence && s.pending.size === 0) return
  }
}
async function navigate(s, url) {
  await settleResponses(s, `before ${new URL(url, origin).pathname}`)
  s.since = s.responses.length
  await s.page.goto(`${origin}${url}`, { waitUntil: 'domcontentloaded' })
  await settleResponses(s, `after ${new URL(url, origin).pathname}`)
}
async function go(s, url, ready) {
  await navigate(s, url)
  assert.equal(new URL(s.page.url()).pathname, new URL(url, origin).pathname, 'Authorized page must not silently fall back to another route')
  await ready.waitFor({ state: 'visible' })
  assert.equal(new URL(s.page.url()).pathname, new URL(url, origin).pathname, 'Ready page must remain on the authorized route')
}
async function realRequest(s, method, endpoint, { body, expected = 200 } = {}) {
  if (expected === 403) s.expectedDenials.add(`${method} ${endpoint.split('?')[0]}`)
  const response = await s.page.evaluate(async ({ method, endpoint, body }) => {
    const token = localStorage.getItem('token')
    const response = await fetch(`/api/v1${endpoint}`, { method,
      headers: { Authorization: `Bearer ${token}`, ...(body ? { 'Content-Type': 'application/json' } : {}) },
      ...(body ? { body: JSON.stringify(body) } : {}) })
    const json = response.headers.get('content-type')?.includes('json') ? await response.json() : null
    return { status: response.status, data: json?.data, code: json?.code }
  }, { method, endpoint, body })
  assert.equal(response.status, expected, `${method} ${endpoint} must return ${expected}, never 404 or an HTML fallback`)
  return response.data
}
async function deniedRoute(s, pathname) {
  await navigate(s, pathname)
  await s.page.waitForURL(`${origin}/dashboard`)
  await s.page.getByRole('heading', { name: '今日工作', exact: true }).waitFor()
  await settleResponses(s, `after guarded redirect ${pathname}`)
  assert.equal(new URL(s.page.url()).pathname, '/dashboard')
}
function unzip(buffer) {
  assert.ok(buffer.length < 40 * 1024 * 1024)
  let end = buffer.length - 22
  while (end >= Math.max(0, buffer.length - 65557) && buffer.readUInt32LE(end) !== 0x06054b50) end--
  assert.ok(end >= 0 && buffer.readUInt32LE(end) === 0x06054b50, 'Download must be a ZIP archive')
  const count = buffer.readUInt16LE(end + 10); assert.ok(count > 0 && count <= 1000)
  let cursor = buffer.readUInt32LE(end + 16)
  const files = new Map()
  for (let i = 0; i < count; i++) {
    assert.equal(buffer.readUInt32LE(cursor), 0x02014b50)
    const method = buffer.readUInt16LE(cursor + 10), compressed = buffer.readUInt32LE(cursor + 20), size = buffer.readUInt32LE(cursor + 24)
    const nameSize = buffer.readUInt16LE(cursor + 28), extra = buffer.readUInt16LE(cursor + 30), comment = buffer.readUInt16LE(cursor + 32)
    const offset = buffer.readUInt32LE(cursor + 42), name = buffer.subarray(cursor + 46, cursor + 46 + nameSize).toString('utf8')
    assert.ok(!name.startsWith('/') && !name.includes('..') && !name.includes('\\'), 'Archive paths must stay relative')
    assert.ok(size < 40 * 1024 * 1024 && [0, 8].includes(method)); assert.equal(buffer.readUInt32LE(offset), 0x04034b50)
    const start = offset + 30 + buffer.readUInt16LE(offset + 26) + buffer.readUInt16LE(offset + 28)
    const data = buffer.subarray(start, start + compressed), plain = method === 0 ? data : inflateRawSync(data, { maxOutputLength: 40 * 1024 * 1024 })
    assert.equal(plain.length, size); assert.ok(!files.has(name)); files.set(name, plain)
    cursor += 46 + nameSize + extra + comment
  }
  return files
}
async function checkReport(s, id, revision, quantity, amount) {
  const report = await realRequest(s, 'GET', `/reports/weekly/${id}`)
  assert.equal(report.id, id); assert.equal(report.project_id, ids.project); assert.equal(report.workpoint_id, ids.workpoint)
  assert.equal(report.revision_number, revision); assert.equal(num(report.total_quantity), quantity); assert.equal(num(report.total_output_value), amount)
  assert.ok(report.progress.includes('合成填筑'), 'Report prose must identify the synthetic engineering task by name')
  assert.ok(!report.progress.includes(ids.task), 'Internal task UUID belongs in traceability, not report prose')
  if (revision === 2) assert.equal(report.revision_of_id, ids.report)
  const url = `/project-control/reports?period=weekly&date=${report.week_start}&workpoint_id=${ids.workpoint}&focus=${id}`
  // MUI TextField's accessible select name also contains its selected version.
  // This is the same label locator used by reportLedger.e2e.mjs.
  const reportVersion = s.page.getByLabel('报告版本')
  await go(s, url, reportVersion)
  assert.match(await reportVersion.innerText(), new RegExp(`v${revision}`))
  const listed = await apiRow(s, '/reports/weekly', rows => Array.isArray(rows) && rows.some(row => row.id === id), s.since)
  const selected = listed.find(row => row.id === id)
  assert.equal(num(selected.total_quantity), quantity); assert.equal(num(selected.total_output_value), amount)
  await s.page.getByRole('tab', { name: '报告正文', exact: true }).click()
  assert.equal(await s.page.getByLabel('进展摘要', { exact: true }).inputValue(), report.progress)
  await bothScreens(s, `report-v${revision}-body`)
  await s.page.getByRole('tab', { name: '汇总核对', exact: true }).click()
  const panel = s.page.getByTestId('report-ledger-snapshot')
  await panel.waitFor(); assert.ok((await panel.innerText()).includes(ids.task)); assert.ok((await panel.innerText()).includes('NGN'))
  const group = panel.getByRole('table', { name: '本期工程量分组', exact: true }).getByRole('row').filter({ hasText: ids.task })
  assert.equal(await group.count(), 1)
  assert.equal(num(await group.getByRole('cell').nth(2).innerText()), quantity)
  unit((await group.getByRole('cell').nth(3).innerText()).trim())
  assert.ok((await panel.innerText()).includes(`${amount} NGN`))
  await s.page.getByRole('tab', { name: '来源与影像', exact: true }).click()
  await s.page.getByText('数据来源与完整性', { exact: true }).waitFor()
  const sources = await apiRow(s, `/reports/weekly/${id}/sources`, value => value.items?.length > 0)
  const integrity = await apiRow(s, `/reports/weekly/${id}/integrity`)
  const expectedVerdict = revision === 1 ? 'changed' : 'intact'
  assert.equal(integrity.verdict, expectedVerdict)
  assert.ok(sources.items.some(item => item.source_kind === 'actual_entry' && item.source_id === ids.entry))
  const packageButtons = s.page.getByRole('button', { name: '下载完整证据包（含 manifest）', exact: true })
  if (revision === 1) {
    const originalLog = sources.items.find(item => item.source_kind === 'daily_log' && item.source_id === ids.log)
    assert.ok(originalLog); assert.equal(originalLog.source_version, 1)
    assert.ok(integrity.changed.some(item => item.source_id === ids.log), 'Withdrawal must expose the changed original daily-log source')
    const currentLog = await realRequest(s, 'GET', `/daily-logs/${ids.log}`)
    assert.equal(currentLog.version, 2, 'Original report source v1 must be distinguished from the withdrawn daily record v2')
    await s.page.getByText('该版本受实绩更正影响，原数字与来源保留。', { exact: true }).waitFor()
    await s.page.getByText('来源已变化（报告数字待重新核验）', { exact: true }).waitFor()
  }
  assert.equal(await packageButtons.first().isEnabled(), true, 'Historical audit export retains its verdict; source changes do not silently replace the frozen report')
  const frozen = s.page.locator('details').filter({ has: s.page.locator('summary').getByText('查看完整冻结记录', { exact: true }) }).first()
  await frozen.locator('summary').click(); const frozenJson = JSON.parse(await frozen.locator('pre').innerText())
  assert.ok(frozenJson && typeof frozenJson === 'object' && Object.keys(frozenJson).length > 0)
  await bothScreens(s, `report-v${revision}`)
  if (s.role.key === 'docs') {
    const [download] = await Promise.all([s.page.waitForEvent('download'), s.page.getByRole('button', { name: '下载完整证据包（含 manifest）', exact: true }).first().click()])
    const target = path.join(screensRoot, `docs-report-v${revision}.zip`)
    await download.saveAs(target); assert.equal(await download.failure(), null)
    const bytes = await readFile(target), files = unzip(bytes), manifest = JSON.parse(files.get('manifest.json'))
    assert.equal(manifest.schema_version, 2); assert.equal(manifest.integrity.verdict, expectedVerdict)
    assert.equal(manifest.report_id, id); assert.equal(manifest.revision_number, revision)
    assert.ok(manifest.sources.some(row => row.source_kind === 'actual_entry'))
    if (revision === 1) assert.ok(manifest.integrity.changed.some(row => row.source_id === ids.log), 'Historical audit package must retain changed-source evidence')
    const reportEnvelope = JSON.parse(files.get('report.json')), packedLedger = JSON.parse(files.get('ledger.json'))
    assert.deepEqual(reportEnvelope, manifest.report, 'Report data and declared content digest must match the manifest envelope')
    assert.match(reportEnvelope.content_sha256, /^[0-9a-f]{64}$/)
    const packedReport = reportEnvelope.data
    assert.equal(packedReport.id, id); assert.equal(packedReport.revision_number, revision)
    assert.equal(packedReport.project_id, ids.project); assert.equal(packedReport.workpoint_id, ids.workpoint)
    assert.equal(num(packedReport.total_quantity), quantity); assert.equal(num(packedReport.total_output_value), amount)
    assert.equal(packedReport.progress, report.progress)
    if (revision === 2) { assert.equal(packedReport.revision_of_id, ids.report); assert.equal(manifest.revision_of_id, ids.report) }
    assert.match(packedLedger.content_sha256, /^[0-9a-f]{64}$/)
    const packedActual = packedLedger.period.actuals.find(row => row.work_task_id === ids.task)
    assert.ok(packedActual); assert.equal(num(packedActual.net_quantity), quantity); unit(packedActual.unit)
    const packedAmount = packedLedger.period.amounts.find(row => row.currency === 'NGN')
    assert.ok(packedAmount); assert.equal(num(packedAmount.amount), amount)
    assert.deepEqual(packedLedger, manifest.ledger_snapshot)
    for (const file of manifest.file_mapping.filter(row => row.packaged)) { assert.ok(files.has(file.archive_path)); assert.equal(sha(files.get(file.archive_path)), file.sha256) }
    evidence.downloads.push({ role: s.role.key, report_id: id, revision, path: `real-role-browser/docs-report-v${revision}.zip`, sha256: sha(bytes), source_count: manifest.sources.length, packaged_count: manifest.file_mapping.filter(row => row.packaged).length, manifest_schema: 2, integrity: expectedVerdict, frozen_quantity: quantity, frozen_amount: amount, currency: 'NGN' })
  }
  return { report_id: id, revision, quantity, amount, currency: 'NGN', integrity: expectedVerdict,
    package_download: 'audit_export_with_actual_verdict', full_json_visible: true, source_count: sources.items.length }
}
async function freeLoopbackPort() {
  const reservation = createNetServer()
  try {
    await new Promise((resolve, reject) => {
      reservation.once('error', reject)
      reservation.listen(0, '127.0.0.1', resolve)
    })
    const address = reservation.address()
    assert.ok(address && typeof address !== 'string' && address.port > 0)
    assert.notEqual(address.port, 5173, 'Never use the default development-server port')
    return address.port
  } finally {
    if (reservation.listening) await new Promise((resolve, reject) => reservation.close(error => error ? reject(error) : resolve()))
  }
}
try {
  // Vite treats port:0 as its default. Obtain the OS-assigned port explicitly;
  // strictPort makes any intervening collision fail instead of scanning ports.
  const frontendPort = await freeLoopbackPort()
  server = await createServer({ root: frontend, configFile: false, envFile: false, cacheDir: path.join(screensRoot, 'vite-cache'), plugins: [react()], clearScreen: false,
    logLevel: 'error', define: { 'import.meta.env.VITE_API_BASE_URL': JSON.stringify('/api/v1') },
    server: { host: '127.0.0.1', port: frontendPort, strictPort: true, hmr: false,
      proxy: { '/api': { target: api, changeOrigin: false } } } })
  await server.listen()
  const address = server.httpServer.address(); assert.ok(address && typeof address !== 'string')
  assert.equal(address.port, frontendPort, 'Vite must bind the exact OS-assigned loopback port')
  origin = `http://127.0.0.1:${address.port}`
  assert.notEqual(origin, api)
  evidence.frontend_origin = origin
  browser = await chromium.launch({ headless: true })
  for (const role of roles) {
    const s = await session(role)
    const loggedIn = await runCase(s, 'real login and role home', async () => {
      await navigate(s, '/login')
      await s.page.getByLabel('用户名', { exact: true }).fill(role.username)
      await s.page.getByLabel('密码', { exact: true }).fill(role.password)
      await settleResponses(s, 'before login redirect')
      const [loginResponse] = await Promise.all([s.page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/auth/login' && response.request().method() === 'POST'), s.page.getByRole('button', { name: '登录', exact: true }).click()])
      assert.equal(loginResponse.status(), 200)
      const loginData = (await loginResponse.json()).data
      s.user = loginData.user; assert.equal(s.user.role, role.role); assert.equal(s.user.username, role.username)
      await s.page.waitForURL(`${origin}/dashboard`)
      await s.page.getByRole('heading', { name: '今日工作', exact: true }).waitFor()
      await settleResponses(s, 'after login redirect')
      const projects = await apiRow(s, '/projects', data => Array.isArray(data) && data.some(project => project.id === ids.project))
      const project = projects.find(project => project.id === ids.project)
      if (await s.page.evaluate(() => localStorage.getItem('currentProjectId')) !== ids.project) {
        await s.page.locator('.MuiAppBar-root').getByRole('combobox').click()
        await s.page.getByRole('option', { name: project.name, exact: true }).click()
      }
      await s.page.getByText(new RegExp(role.home)).waitFor()
      assert.equal(await s.page.evaluate(() => localStorage.getItem('currentProjectId')), ids.project)
      await settleResponses(s, 'after selecting synthetic project')
      await bothScreens(s, 'home')
      return { actual_role: s.user.role, project_id: ids.project, login_http: 200 }
    })
    if (!loggedIn) { await s.context.close(); sessions.delete(s); continue }
    await runCase(s, 'gallery original image and engineering context', async () => {
      await go(s, `/images?workpoint_id=${ids.workpoint}&focus=${ids.image}`, s.page.getByRole('heading', { name: '影像详情', exact: true }))
      const image = await apiRow(s, `/images/${ids.image}`, data => data.id === ids.image, s.since)
      assert.equal(image.project_id, ids.project); assert.equal(image.workpoint_id, ids.workpoint)
      const [originalResponse, popup] = await Promise.all([
        s.page.waitForResponse(response => new URL(response.url()).pathname === `/api/v1/images/${ids.image}/file` && response.request().method() === 'GET'),
        s.page.waitForEvent('popup'),
        s.page.getByRole('button', { name: '查看原图', exact: true }).click(),
      ])
      let originalHash
      try {
        assert.equal(originalResponse.status(), 200, 'Actual original-image UI action must read the real file API')
        await popup.waitForLoadState('domcontentloaded')
        const blobUrl = popup.url()
        assert.ok(blobUrl.startsWith(`blob:${origin}/`), 'Original image must use the current frontend authenticated Blob URL')
        // Hash the actual HTTP bytes retained by getImageObjectUrl, independent
        // of DevTools response-body eviction and thumbnail/image recompression.
        originalHash = await s.page.evaluate(async blobUrl => {
          const bytes = await (await fetch(blobUrl)).arrayBuffer()
          const digest = await crypto.subtle.digest('SHA-256', bytes)
          return [...new Uint8Array(digest)].map(value => value.toString(16).padStart(2, '0')).join('')
        }, blobUrl)
        assert.equal(originalHash, ids.image_sha256, 'Real original-image bytes must match the HTTP workflow source hash')
      } finally { await popup.close() }
      const photo = s.page.getByAltText(image.original_filename, { exact: true }).last()
      await photo.waitFor()
      await s.page.waitForFunction(name => [...document.querySelectorAll('img')].some(node => node.alt === name && node.complete && node.naturalWidth > 0), image.original_filename)
      await bothScreens(s, 'image-detail')
      return { image_id: ids.image, original_file_http: originalResponse.status(), original_sha256: originalHash }
    })
    await runCase(s, 'daily record current task quantity and version history', async () => {
      await go(s, '/daily-logs', s.page.getByRole('heading', { name: '施工日报', exact: true }))
      const list = await apiRow(s, '/daily-logs', data => data.items?.some(log => log.id === ids.log), s.since)
      assert.ok(list.items.some(log => log.id === ids.log))
      await go(s, `/daily-logs/${ids.log}`, s.page.getByTestId('daily-workbench'))
      const log = await apiRow(s, `/daily-logs/${ids.log}`, data => data.id === ids.log, s.since)
      assert.equal(log.work_task_id, ids.task); assert.equal(log.workpoint_id, ids.workpoint); assert.equal(log.project_id, ids.project)
      assert.equal(num(log.quantity_done), 10); unit(log.quantity_unit)
      const tasks = await apiRow(s, '/ledger/tasks', data => data.items?.some(task => task.id === ids.task) || Array.isArray(data) && data.some(task => task.id === ids.task))
      assert.ok(tasks)
      await s.page.getByRole('button', { name: '记录操作', exact: true }).click()
      await s.page.getByRole('menuitem', { name: '历史版本', exact: false }).click()
      const versions = await apiRow(s, `/daily-logs/${ids.log}/versions`)
      assert.ok(Array.isArray(versions))
      const historyDialog = s.page.getByRole('dialog').last()
      await historyDialog.waitFor()
      if (versions.length === 0) await historyDialog.getByText('暂无历史版本', { exact: true }).waitFor()
      else await historyDialog.getByText(`v${versions[0].version}`, { exact: false }).first().waitFor()
      await bothScreens(s, 'daily-history')
      return { log_id: ids.log, quantity: 10, work_task_id: ids.task, version_count: versions.length, current_status: log.status }
    })
    await runCase(s, 'Issue current round and retained independent review history', async () => {
      await go(s, `/issues?issue_id=${ids.issue}`, s.page.getByTestId('issue-closure-dialog'))
      const issue = await apiRow(s, `/issues/${ids.issue}`, data => data.id === ids.issue, s.since)
      assert.equal(issue.project_id, ids.project); assert.equal(issue.work_task_id, ids.task); assert.equal(issue.round, 2)
      assert.equal(issue.status, 'rectifying'); assert.ok(issue.owner_id)
      if (role.key === 'tech') assert.equal(issue.owner_id, s.user.id)
      const history = await apiRow(s, `/issues/${ids.issue}/history`, data => Array.isArray(data) && data.some(event => event.action === 'reopen'), s.since)
      const reopen = history.find(event => event.action === 'reopen'), close = history.find(event => event.action === 'close')
      assert.ok(close && close.actor_id !== issue.owner_id)
      assert.equal(reopen.detail.round, 2); assert.ok(reopen.detail.before.review_image_id)
      const dialog = s.page.getByTestId('issue-closure-dialog')
      await dialog.getByText(`第 2 轮 · 版本 ${issue.version}`, { exact: true }).waitFor()
      await dialog.getByText('逐轮处理记录', { exact: true }).waitFor()
      await dialog.getByRole('button', { name: '留存复查影像', exact: true }).first().waitFor()
      if (role.key === 'docs') assert.equal(await dialog.getByRole('button', { name: '提交整改证据', exact: true }).count(), 0)
      await bothScreens(s, 'issue-round2-history')
      return { issue_id: ids.issue, round: issue.round, business_status: issue.status, version: issue.version, history_count: history.length }
    })
    if (role.key === 'tech') await runCase(s, 'own inbox reads real workflow notification and marks own unread message', async () => {
      await go(s, '/dashboard', s.page.getByRole('heading', { name: '今日工作', exact: true }))
      await s.page.getByRole('button', { name: '本人站内信', exact: true }).click()
      const dialog = s.page.getByRole('dialog').filter({ has: s.page.getByRole('heading', { name: '本人站内信', exact: true }) })
      await dialog.waitFor()
      const before = await apiRow(s, '/warnings/inbox/messages', data => data.items?.some(message => message.id === ids.message))
      const original = before.items.find(message => message.id === ids.message)
      assert.ok(original.read_at); assert.equal(original.payload.issue_id, ids.issue)
      const unread = before.items.filter(message => !message.read_at)
      assert.ok(unread.length > 0, 'Real workflow should leave further owner notifications unread')
      const [response] = await Promise.all([s.page.waitForResponse(response => /\/warnings\/inbox\/messages\/[^/]+\/read$/.test(new URL(response.url()).pathname) && response.request().method() === 'POST'), dialog.getByRole('button', { name: '标为已读', exact: true }).first().click()])
      assert.equal(response.status(), 200)
      const read = (await response.json()).data
      assert.ok(unread.some(message => message.id === read.id)); assert.ok(read.read_at); assert.equal(read.project_id, ids.project)
      await apiRow(s, '/warnings/inbox/messages', data => data.unread === before.unread - 1 && data.items?.some(message => message.id === read.id && message.read_at))
      await bothScreens(s, 'inbox-read')
      return { workflow_message_id: ids.message, marked_read_id: read.id, unread_before: before.unread, unread_after: before.unread - 1 }
    })
    if (role.key !== 'tech') {
      await runCase(s, 'task ledger real mapping pricing zero net and occurrence cutoff', async () => {
        await go(s, '/project-control/ledger?view=tasks', s.page.getByLabel('搜索工序或任务编号', { exact: true }))
        const center = await apiRow(s, '/ledger/task-center', data => data.items?.some(row => row.work_task_id === ids.task), s.since)
        const row = center.items.find(row => row.work_task_id === ids.task)
        assert.equal(num(row.target_quantity), 100); assert.equal(num(row.actual_total), 0); unit(row.unit)
        assert.equal(num(row.pricing.unit_price), 2.5); assert.equal(row.pricing.currency, 'NGN')
        assert.ok(row.plans.some(plan => plan.import_id === ids.import && plan.p6_task_id === ids.plan))
        await s.page.getByLabel('搜索工序或任务编号', { exact: true }).fill(row.process_code)
        await s.page.getByRole('button', { name: '核对任务', exact: true }).click()
        const dialog = s.page.getByRole('dialog').filter({ has: s.page.getByRole('heading', { name: '施工任务核对', exact: true }) })
        await dialog.waitFor(); await dialog.getByText('计价依据', { exact: true }).waitFor()
        assert.match(await dialog.innerText(), /2\.5 NGN/)
        await dialog.getByRole('button', { name: '任务标识', exact: true }).click()
        assert.ok((await dialog.innerText()).includes(ids.task))
        await bothScreens(s, 'task-zero-net-price')
        await dialog.getByRole('button', { name: '返回清单', exact: true }).click()
        if (['pm', 'docs'].includes(role.key)) assert.equal(await s.page.getByRole('button', { name: '创建施工任务', exact: true }).count(), 0)
        else assert.equal(await s.page.getByRole('button', { name: '创建施工任务', exact: true }).isEnabled(), true)
        const after = s.responses.length
        await s.page.getByLabel('施工实绩截至', { exact: true }).fill(yesterday)
        const earlier = await apiRow(s, '/ledger/task-center', (data, response) => response.query.includes(`as_of=${yesterday}`), after)
        const earlierRow = earlier.items.find(item => item.work_task_id === ids.task)
        assert.ok(earlierRow); assert.equal(earlierRow.actual_total, null); assert.deepEqual(earlierRow.actuals, [])
        await s.page.getByLabel('施工实绩截至', { exact: true }).fill(today)
        const cutoffIndex = s.responses.length
        await s.page.getByLabel('已知事实截至（UTC）', { exact: true }).fill(yesterday)
        const cutoff = await apiRow(s, '/ledger/task-center', (_, response) => decodeURIComponent(response.query).includes(`fact_cutoff=${yesterday}`), cutoffIndex)
        assert.ok(!cutoff.items.some(item => item.work_task_id === ids.task), 'Task configuration created today must not appear before it was known')
        return { task_id: ids.task, target_quantity: 100, current_net_quantity: 0, unit_price: 2.5, currency: 'NGN', before_occurrence: 'unknown', before_configuration: 'absent' }
      })
      await runCase(s, 'original v1 audit package retains 10m³/25NGN frozen JSON and changed-source verdict', () => checkReport(s, ids.report, 1, 10, 25))
      await runCase(s, 'corrected frozen report v2 has zero net and original ancestry', () => checkReport(s, ids.corrected_report, 2, 0, 0))
    }
    if (['admin', 'manager', 'pm'].includes(role.key)) {
      await runCase(s, 'P6 chosen import real task bridge and source calendar', async () => {
        await go(s, `/project-control/plan/p6?import_id=${ids.import}`, s.page.getByRole('heading', { name: 'P6 进度偏差', exact: true }))
        const variance = await apiRow(s, '/p6/variance', data => data.import?.id === ids.import && data.items?.some(item => item.p6_task_id === ids.plan), s.since)
        const row = variance.items.find(item => item.p6_task_id === ids.plan)
        assert.equal(num(row.planned_quantity), 100); assert.equal(num(row.actual_quantity), 0); assert.equal(num(row.actual_value), 0); assert.equal(row.currency, 'NGN')
        assert.equal(row.percent_gap, null); assert.equal(row.planned_percent_basis, 'date_linear_reference')
        assert.ok(row.mappings.some(mapping => mapping.work_task_id === ids.task))
        await s.page.getByRole('button', { name: '查看基线关联', exact: true }).click()
        await s.page.getByRole('combobox', { name: '查看基线版本', exact: true }).waitFor()
        const detail = await apiRow(s, `/p6/imports/${ids.import}`, data => data.id === ids.import)
        assert.ok((await s.page.getByRole('combobox', { name: '查看基线版本', exact: true }).innerText()).includes(detail.file_name))
        if (role.key === 'pm') assert.equal(await s.page.getByRole('button', { name: '导入 .xer', exact: true }).isVisible(), false)
        else assert.equal(await s.page.getByRole('button', { name: '导入 .xer', exact: true }).isVisible(), true)
        await s.page.getByRole('button', { name: '版本关系与日历出处', exact: true }).click()
        await s.page.getByRole('heading', { name: '计划来源核对', exact: true }).waitFor()
        const network = await apiRow(s, `/p6/imports/${ids.import}/network`, data => data.import_id === ids.import)
        assert.equal(network.project_id, ids.project)
        assert.ok(JSON.stringify(network).includes('Synthetic calendar'))
        await bothScreens(s, 'p6-source-calendar')
        return { import_id: ids.import, p6_task_id: ids.plan, target_quantity: 100, actual_quantity: 0, actual_value: 0, currency: 'NGN', formal_percent_gap: null }
      })
      await runCase(s, 'source governance real record and management boundary', async () => {
        await go(s, '/settings/project?tab=sources', s.page.getByRole('heading', { name: '来源关联', exact: true }))
        const data = await apiRow(s, '/provenance/sources', data => data.items?.some(row => row.target_id === ids.task), s.since)
        const row = data.items.find(row => row.target_id === ids.task)
        assert.equal(row.governance_revision, 1); assert.equal(row.source_version, 'synthetic-v1')
        const list = s.page.getByRole('list', { name: '来源关联列表', exact: true })
        const item = list.getByRole('listitem').filter({ hasText: row.external_id })
        await item.getByRole('button', { name: '核对记录', exact: true }).click()
        const dialog = s.page.getByRole('dialog').filter({ has: s.page.getByRole('heading', { name: '来源关联记录', exact: true }) })
        await dialog.waitFor(); assert.ok((await dialog.innerText()).includes(ids.task)); assert.ok((await dialog.innerText()).includes(row.confirmed_by))
        await bothScreens(s, 'source-record')
        await dialog.getByRole('button', { name: '关闭记录', exact: true }).click()
        if (role.key === 'pm') assert.equal(await s.page.getByRole('button', { name: '登记来源关联', exact: true }).count(), 0)
        else assert.equal(await s.page.getByRole('button', { name: '登记来源关联', exact: true }).isEnabled(), true)
        return { target_id: ids.task, source_version: row.source_version, governance_revision: 1, can_manage: role.key !== 'pm' }
      })
    }
    if (role.key === 'admin') {
      await runCase(s, 'admin dictionary categories and three flat administration entrances', async () => {
        await go(s, '/settings/project?tab=dictionaries', s.page.getByRole('heading', { name: '数据字典', exact: true }))
        const config = await apiRow(s, `/projects/${ids.project}/dictionaries/config-view`, data => data.project_id === ids.project, s.since)
        assert.ok(config.categories)
        for (const name of ['分包队伍', '工程量单位', '工序名称']) { await s.page.getByRole('tab', { name, exact: true }).click(); await s.page.getByLabel(`搜索${name}词条`, { exact: true }).waitFor() }
        assert.equal(await s.page.getByRole('button', { name: '新增词条', exact: true }).isEnabled(), true)
        for (const name of ['项目配置', '用户管理', '模型配置']) assert.ok(await s.page.getByRole('button', { name, exact: true }).last().isVisible(), `${name} must be a flat visible entrance`)
        assert.equal(await s.page.getByRole('button', { name: '系统管理', exact: true }).count(), 0)
        await bothScreens(s, 'admin-dictionary-flat-navigation')
        return { categories: ['crew', 'unit', 'process'], navigation: ['项目配置', '用户管理', '模型配置'] }
      })
    } else {
      await runCase(s, 'known forbidden UI route and actual backend 403', async () => {
        await deniedRoute(s, '/settings/users')
        await realRequest(s, 'GET', '/users', { expected: 403 })
        const before = await realRequest(s, 'GET', `/projects/${ids.project}/dictionaries/config-view`)
        await realRequest(s, 'PUT', `/projects/${ids.project}/dictionaries/crew`, { expected: 403, body: { values: ['SYNTHETIC-UNAUTHORIZED-TEST'], expected_revision: before.categories.crew.revision } })
        const after = await realRequest(s, 'GET', `/projects/${ids.project}/dictionaries/config-view`)
        assert.deepEqual(after.categories, before.categories)
        if (['tech', 'docs'].includes(role.key)) { await deniedRoute(s, '/review'); await deniedRoute(s, '/settings/project') }
        if (role.key === 'tech') { await deniedRoute(s, '/project-control/ledger'); await deniedRoute(s, '/project-control/reports') }
        if (role.key === 'docs') await deniedRoute(s, '/project-control/plan/p6')
        return { ui_guard: '/settings/users -> /dashboard', users_http: 403, dictionary_write_http: 403, dictionary_unchanged: true }
      })
    }
    await settleResponses(s, 'role health gate').catch(error => s.inspectionErrors.push(safe(`Response settling: ${error.message}`)))
    const unexpected = s.responses.filter(row => row.status >= 400 && !row.expected_denial).map(({ method, path, status }) => ({ method, path, status }))
    const consoleErrors = s.console.filter(message => !/^Failed to load resource: the server responded with a status of (403|404|500)/i.test(message))
    const health = { role: role.key, page_errors: s.errors, response_inspection_errors: s.inspectionErrors, api_failures: unexpected, request_failures: s.failures, console_errors: consoleErrors, blocked_external: s.external, real_api_responses: s.responses.length }
    evidence.health.push(health)
    await runCase(s, 'no JS errors unexpected API failures or external access', async () => {
      assert.deepEqual(s.errors, []); assert.deepEqual(s.inspectionErrors, []); assert.deepEqual(unexpected, []); assert.deepEqual(s.failures, []); assert.deepEqual(consoleErrors, []); assert.deepEqual(s.external, [])
      return { real_api_responses: s.responses.length, unexpected_api_failures: 0, page_errors: 0, blocked_external: 0 }
    })
    await s.context.close(); sessions.delete(s)
  }
  assert.equal(sha(await readFile(path.join(root, 'http-workflow.json'))), evidence.workflow_sha256, 'Parent workflow checkpoint changed during acceptance')
  assert.equal(evidence.cases.filter(row => row.name === 'real login and role home' && row.status === 'passed').length, 5)
  evidence.status = evidence.cases.some(row => row.status !== 'passed') ? 'failed' : 'passed'
  if (evidence.status !== 'passed') process.exitCode = 1
} catch (error) {
  evidence.status = 'failed'; evidence.fatal = safe(error.message); process.exitCode = 1
  console.error(`Real role browser acceptance failed: ${safe(error.message)}`)
} finally {
  for (const s of sessions) await s.context.close().catch(() => {})
  await browser?.close().catch(() => {})
  await server?.close().catch(() => {})
  evidence.finished_at = new Date().toISOString()
  await save()
  console.log(JSON.stringify({ status: evidence.status, cases: evidence.cases.length, passed: evidence.cases.filter(row => row.status === 'passed').length, screens: evidence.screens.length, result: path.join(root, 'real-role-browser.json') }))
}
