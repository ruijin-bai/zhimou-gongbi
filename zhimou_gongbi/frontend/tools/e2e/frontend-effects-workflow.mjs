/** Actual App + owned synthetic HTTP/database. No original API, DB, uploads or model calls. */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { createHash } from 'node:crypto'
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const repoRoot = path.resolve(frontendRoot, '../..')
const descriptorPath = process.env.EFFECT_UI_DESCRIPTOR
if (!descriptorPath) throw new Error('EFFECT_UI_DESCRIPTOR is required; never falls back to a business API')
const descriptor = JSON.parse(fs.readFileSync(descriptorPath, 'utf8'))
const runRoot = path.resolve(descriptor.run_root)
assert.equal(path.dirname(runRoot), path.join(repoRoot, '.runtime'), 'Descriptor must refer to the owned workspace runtime')
assert.ok(path.basename(runRoot).startsWith('effect-ui-'), 'Only owned effect-ui fixture directories are permitted')
assert.equal(path.resolve(descriptorPath), path.join(runRoot, 'descriptor.json'))
assert.equal(descriptor.scope, 'owned synthetic effect workflow only')
assert.ok(Number.isInteger(descriptor.port) && descriptor.port > 1024 && descriptor.port < 65536)
assert.ok(![8001, 3174].includes(descriptor.port), 'Owned API must use an independent dynamic port')
const apiOrigin = `http://127.0.0.1:${descriptor.port}`
const base = process.env.ZHIMOU_UI_TEST_BASE || 'http://127.0.0.1:3174'
const uiOrigin = new URL(base)
assert.ok(uiOrigin.protocol === 'http:' && ['127.0.0.1', 'localhost'].includes(uiOrigin.hostname) && ['3174', '3175'].includes(uiOrigin.port) && !uiOrigin.username && !uiOrigin.password)
let nativeUploadVerified = false
const out = path.join(frontendRoot, 'output/playwright/effects-workflow', new Date().toISOString().replace(/[:.]/g, '-'))
fs.mkdirSync(out, { recursive: true })
const results = { scope: descriptor.scope, api_origin: apiOrigin, ui_origin: uiOrigin.origin, run_root: runRoot, started_at: new Date().toISOString(), cases: [], unexpected: [], page_errors: [], requests: [], api_readbacks: [], downloads: [] }
const state = { studyId: descriptor.study.id, studyTitle: descriptor.study.title, createdStudy: null, manual: null, system: null, failed: null, attachment: null, systemAttachment: null, tokens: new Map() }
const inputPath = path.join(runRoot, 'input.txt'), billPath = path.join(runRoot, 'bill.pdf')
const sha = bytes => createHash('sha256').update(bytes).digest('hex')
const inputSha = sha(fs.readFileSync(inputPath)), billBytes = fs.readFileSync(billPath), billSha = sha(billBytes)
const password = 'synthetic-effect-only-pass-20261002'
const projectA = descriptor.projects[0], projectB = descriptor.projects[1]
assert.equal(descriptor.projects.length, 2)
for (const user of Object.values(descriptor.users)) assert.ok(user.username.startsWith('synthetic_effect_'))
const pair = '合成配对·主线'
const delay = ms => new Promise(resolve => setTimeout(resolve, ms))
const gate = () => { let resolve; const promise = new Promise(done => { resolve = done }); return { promise, resolve } }
const bounded = async (promise, label, ms = 15000) => {
  let timer
  try { return await Promise.race([promise, new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(label)), ms) })]) }
  finally { clearTimeout(timer) }
}
const eventually = async (predicate, label, ms = 15000) => {
  const deadline = Date.now() + ms
  while (Date.now() < deadline) { if (await predicate()) return; await delay(100) }
  throw new Error(label)
}
const isAllowedApi = pathname => /^\/api\/v1\/auth\/(login|me)$/.test(pathname)
  || /^\/api\/v1\/projects\/?$/.test(pathname)
  || pathname === '/api/v1/ledger/tasks'
  || /^\/api\/v1\/warnings\/inbox(?:\/|$)/.test(pathname)
  || /^\/api\/v1\/effects(?:\/|$)/.test(pathname)

async function fixtureApi(role, suffix, method = 'GET', data) {
  assert.ok(/^\/(studies|attachments)(?:\/|$)/.test(suffix), 'Auxiliary/readback API may only use owned effect endpoints')
  const token = state.tokens.get(role)
  assert.ok(token, 'Synthetic token must come from actual UI login before auxiliary API use')
  const url = new URL(`/api/v1/effects${suffix}`, apiOrigin)
  if (!url.searchParams.has('project_id')) url.searchParams.set('project_id', projectA.id)
  const response = await fetch(url, { method, headers: { Authorization: `Bearer ${token}`, ...(data === undefined ? {} : { 'Content-Type': 'application/json' }) }, body: data === undefined ? undefined : JSON.stringify(data), redirect: 'error', signal: AbortSignal.timeout(15000) })
  const body = await response.json()
  assert.equal(response.status, 200, `Owned ${method} ${url.pathname} returned ${response.status}`)
  assert.equal(body.code, 200)
  return body.data
}
const readStudy = role => fixtureApi(role, `/studies/${state.studyId}`)
const readQueue = role => fixtureApi(role, `/studies/${state.studyId}/measurements`)
const readSummary = role => fixtureApi(role, `/studies/${state.studyId}/summary`)
async function concurrencyReview(role, measurement) {
  // The only auxiliary mutation: an actual independent review creates a concurrent CAS version.
  const study = await readStudy(role)
  const reviewed = await fixtureApi(role, `/studies/${state.studyId}/measurements/${measurement.id}/reviews`, 'POST', {
    expected_version: study.version, expected_measurement_sha256: measurement.measurement_sha256,
    quality_result: 'accepted', criteria_results: Object.fromEntries(study.quality_criteria.map(item => [item, true])),
    evidence_reference: 'owned synthetic CAS counterexample', note: '仅制造并发版本以检验用户旧表单不能覆盖，不作为主流程复核代替。',
  })
  results.api_readbacks.push({ kind: 'synthetic-concurrency-only', role, study_version: reviewed.study_version, measurement_id: measurement.id })
}

let browser
async function session(role, options = {}) {
  const context = await browser.newContext({ serviceWorkers: 'block', acceptDownloads: true, viewport: options.phone ? { width: 390, height: 844 } : { width: 1440, height: 960 }, timezoneId: 'Africa/Lagos' })
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  const s = { context, page, role, errors: [], unexpected: [], writes: [], hold: options.hold || null, arrived: gate(), release: gate(), held: 0, delivered: 0 }
  options.onCreated?.(s)
  page.on('pageerror', error => { s.errors.push(error.message); results.page_errors.push({ role, message: error.message }) })
  page.on('response', response => {
    const request = response.request(), url = new URL(response.url())
    if (nativeUploadVerified && url.origin === uiOrigin.origin && request.method() === 'POST'
      && /^\/api\/v1\/effects\/studies\/[^/]+\/measurements\/[^/]+\/attachments$/.test(url.pathname)
      && request.headers()['content-type']?.startsWith('multipart/form-data;')) {
      results.requests.push({ role, method: request.method(), path: url.pathname, project_id: url.searchParams.get('project_id'), status: response.status(), authorization_header: !!request.headers().authorization, transport: 'verified-owned-native-proxy' })
    }
  })
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url()), method = request.method()
    if (url.origin !== uiOrigin.origin) {
      const bad = { role, method, origin: url.origin, path: url.pathname, reason: 'outside isolated App origin' }
      s.unexpected.push(bad); results.unexpected.push(bad); return route.abort()
    }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    if (!isAllowedApi(url.pathname)) {
      const bad = { role, method, path: url.pathname, reason: 'API not on the owned acceptance allowlist' }
      s.unexpected.push(bad); results.unexpected.push(bad); return route.abort()
    }
    const queryProject = url.searchParams.get('project_id')
    if (queryProject) assert.ok(descriptor.projects.some(project => project.id === queryProject), 'Browser API project must be a synthetic fixture')
    if (url.pathname === '/api/v1/auth/login') {
      const credentials = request.postDataJSON()
      assert.ok(Object.values(descriptor.users).some(user => user.username === credentials.username), 'No non-fixture username may be submitted')
      assert.equal(credentials.password, password, 'Only the fixed synthetic fixture password is allowed')
    }
    if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && url.pathname.startsWith('/api/v1/effects/')) {
      let payload = null
      if (request.headers()['content-type']?.includes('application/json')) payload = request.postDataJSON()
      s.writes.push({ path: url.pathname.replace('/api/v1', ''), method, payload })
    }
    if (method === 'POST' && request.headers()['content-type']?.startsWith('multipart/form-data;')) {
      assert.ok(nativeUploadVerified, 'Multipart bytes may only travel through the marker-verified owned 3175 proxy')
      assert.ok(/^\/api\/v1\/effects\/studies\/[^/]+\/measurements\/[^/]+\/attachments$/.test(url.pathname), 'Only cost-attachment multipart POST is native-forwarded')
      assert.equal(queryProject, projectA.id)
      assert.equal(request.headers().authorization, `Bearer ${state.tokens.get(role)}`, 'Only the actual fixture UI login token may upload')
      return route.continue()
    }
    let response
    try { response = await route.fetch({ url: `${apiOrigin}${url.pathname}${url.search}`, maxRedirects: 0, timeout: 30000 }) }
    catch (error) {
      if (page.isClosed()) return
      s.errors.push(`Owned receiver request failed: ${method} ${url.pathname}: ${error.message}`)
      return route.abort()
    }
    if (response.status() >= 300 && response.status() < 400) {
      const bad = { role, method, path: url.pathname, reason: 'redirect forbidden' }
      s.unexpected.push(bad); results.unexpected.push(bad); return route.abort()
    }
    results.requests.push({ role, method, path: url.pathname, project_id: queryProject, status: response.status(), authorization_header: !!request.headers().authorization })
    if (url.pathname === '/api/v1/auth/login' && response.status() === 200) {
      const body = await response.json(), token = body.data?.access_token
      assert.ok(typeof token === 'string' && token.split('.').length === 3, 'Actual synthetic API must return a signed JWT')
      assert.equal(body.data.user.id, descriptor.users[role].id)
      state.tokens.set(role, token)
    }
    if (s.hold && method === 'GET' && s.hold(url)) {
      s.held += 1; s.arrived.resolve()
      await s.release.promise
      if (page.isClosed()) return
      await route.fulfill({ response }); s.delivered += 1
      return
    }
    return route.fulfill({ response })
  })
  const query = new URLSearchParams({ view: 'effects', ...(options.query || {}) })
  await page.goto(`${uiOrigin.origin}/project-control/ledger?${query}`)
  await page.getByRole('textbox', { name: '用户名', exact: true }).fill(descriptor.users[role].username)
  await page.getByLabel('密码', { exact: true }).fill(password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await page.getByRole('heading', { name: '使用效果与复用', exact: true }).waitFor()
  await page.getByRole('combobox').filter({ hasText: projectA.name }).waitFor()
  if (!options.deferReady) { await ready(s); await chooseStudy(s) }
  return s
}
const ready = s => eventually(() => s.page.getByRole('button', { name: '刷新', exact: true }).isEnabled(), 'Effect workspace never became ready')
async function select(s, label, option, dialog = null) {
  const root = dialog || s.page
  await root.getByRole('combobox', { name: new RegExp(`^${label}`) }).click()
  await s.page.getByRole('option', { name: option, exact: typeof option === 'string' }).click()
}
const selectedValue = locator => locator.evaluate(node => node.parentElement.querySelector('input')?.value ?? null)
async function chooseStudy(s) {
  const combo = s.page.getByRole('combobox', { name: /^选择使用研究/ })
  await combo.waitFor()
  if (!(await combo.innerText()).includes(state.studyTitle)) await select(s, '选择使用研究', new RegExp(state.studyTitle.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')))
  await ready(s)
  await s.page.getByText(state.studyTitle, { exact: true }).waitFor()
}
async function submitted(s, suffix, click, expectedStatus = 200) {
  const [response] = await Promise.all([
    s.page.waitForResponse(response => new URL(response.url()).pathname === `/api/v1/effects${suffix}` && !['GET', 'HEAD', 'OPTIONS'].includes(response.request().method()), { timeout: 15000 }),
    click(),
  ])
  assert.equal(response.status(), expectedStatus, `UI submission ${suffix} returned ${response.status()}`)
  const body = await response.json()
  if (expectedStatus === 200) { assert.equal(body.code, 200); await ready(s) }
  return body.data || body
}
const mainCard = (s, operator = 'tech_a', revision = null) => {
  const title = s.page.getByText(`${pair} · 操作人 ${descriptor.users[operator].full_name}`, { exact: true })
  const cards = s.page.locator('.MuiPaper-root').filter({ has: title })
  return revision === null ? cards.last() : cards.filter({ has: s.page.getByText(`版本 ${revision} · 当前`, { exact: true }) }).last()
}
async function setTimes(dialog, values, reference) {
  for (const [label, value] of Object.entries(values)) {
    await dialog.getByLabel(`${label}（分钟）`, { exact: true }).fill(value)
    if (value !== '') await dialog.getByLabel(`${label}实测依据`, { exact: true }).fill(`${reference} · ${label}`)
  }
}
async function openMeasurement(s, pairName, options = {}) {
  await s.page.getByRole('button', { name: '记录实际尝试', exact: true }).click()
  const dialog = s.page.getByRole('dialog')
  await dialog.getByRole('heading', { name: '记录一次实际尝试', exact: true }).waitFor()
  if (options.existingPair) await select(s, '沿用现有配对', pairName, dialog)
  else {
    await dialog.getByRole('textbox', { name: /^配对名称(?:\s*\*)?$/ }).fill(pairName)
    if (options.file) {
      await dialog.locator('input[type="file"]').setInputFiles(inputPath)
      await dialog.getByText(`SHA256：${inputSha}`, { exact: true }).waitFor()
    } else {
      await select(s, '共用资料依据', '沿用已经保存的同一资料', dialog)
      await select(s, '已保存的资料', new RegExp(inputSha.slice(0, 10)), dialog)
    }
  }
  if (options.method === 'system') await select(s, '完成方法', '使用智眸工笔', dialog)
  if (options.status) await select(s, '实际结果', { failed: '失败', refused: '拒答', not_run: '未执行' }[options.status], dialog)
  return dialog
}
async function saveAttempt(s, dialog) {
  const saved = await submitted(s, `/studies/${state.studyId}/measurements`, () => dialog.getByRole('button', { name: '保存实际尝试', exact: true }).click())
  await dialog.waitFor({ state: 'hidden' })
  assert.equal(saved.operator_id, descriptor.users[s.role].id)
  assert.equal(saved.source_kind, 'synthetic')
  assert.equal(saved.input_sha256, inputSha)
  assert.equal(saved.project_id, projectA.id)
  return saved
}
async function download(s, button, label) {
  const pending = s.page.waitForEvent('download', { timeout: 15000 })
  await button.click()
  const item = await pending
  assert.equal(await item.failure(), null)
  const target = path.join(out, `download-${results.downloads.length + 1}-${label}`)
  await item.saveAs(target)
  const bytes = fs.readFileSync(target)
  results.downloads.push({ label, bytes: bytes.length, sha256: sha(bytes), filename: path.basename(target), role: s.role })
  await ready(s)
  return bytes
}
function parseCsv(text) {
  const rows = [], current = []
  let cell = '', quoted = false
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]
    if (ch === '"') { if (quoted && text[i + 1] === '"') { cell += '"'; i++ } else quoted = !quoted }
    else if (ch === ',' && !quoted) { current.push(cell); cell = '' }
    else if (ch === '\n' && !quoted) { current.push(cell.replace(/\r$/, '')); rows.push([...current]); current.length = 0; cell = '' }
    else cell += ch
  }
  if (cell || current.length) { current.push(cell.replace(/\r$/, '')); rows.push([...current]) }
  const [header, ...records] = rows
  return records.filter(row => row.length > 1).map(row => Object.fromEntries(header.map((key, index) => [key, row[index]])))
}
async function checkNoOverflow(s) {
  const dimensions = await s.page.evaluate(() => ({ width: innerWidth, body: document.body.scrollWidth, html: document.documentElement.scrollWidth }))
  assert.ok(dimensions.body <= dimensions.width + 1 && dimensions.html <= dimensions.width + 1, `Horizontal overflow ${JSON.stringify(dimensions)}`)
}
async function run(name, role, work, options = {}) {
  const start = Date.now(); let s
  const item = { name, role, viewport: options.phone ? 390 : 1440, passed: false }
  try {
    s = await session(role, { ...options, onCreated: created => { s = created } })
    await work(s)
    await s.page.screenshot({ path: path.join(out, `${name}.png`), fullPage: true })
    assert.deepEqual(s.errors, [], 'No browser exception or owned receiver transport failure allowed')
    assert.deepEqual(s.unexpected, [], 'No non-allowlisted API or external request allowed')
    item.passed = true
  } catch (error) {
    item.error = error.stack || String(error)
    if (s) { try { await s.page.screenshot({ path: path.join(out, `${name}-FAILED.png`), fullPage: true }) } catch { /* keep the original failure */ } }
  } finally {
    if (s) { s.release.resolve(); await s.context.close() }
    item.duration_ms = Date.now() - start; results.cases.push(item)
    fs.writeFileSync(path.join(out, 'summary.json'), JSON.stringify({ ...results, passed: results.cases.filter(value => value.passed).length, total: results.cases.length }, null, 2))
    process.stdout.write(`${item.passed ? 'PASS' : 'FAIL'} ${name}${item.passed ? '' : `: ${item.error?.split('\n')[0]}`}\n`)
  }
}

try {
  const markerResponse = await fetch(`${apiOrigin}/_isolated/effect-workflow`, { redirect: 'error', signal: AbortSignal.timeout(10000) })
  assert.equal(markerResponse.status, 200)
  const marker = await markerResponse.json()
  assert.equal(marker.scope, descriptor.scope); assert.equal(path.resolve(marker.run_root), runRoot); assert.equal(marker.pid, descriptor.pid)
  results.marker = { scope: marker.scope, run_root: marker.run_root, pid: marker.pid }
  if (uiOrigin.port === '3175') {
    const proxyResponse = await fetch(`${uiOrigin.origin}/_isolated/ui-effect-proxy`, { redirect: 'error', signal: AbortSignal.timeout(10000) })
    assert.equal(proxyResponse.status, 200)
    const proxy = await proxyResponse.json()
    assert.equal(proxy.scope, 'owned synthetic native effect upload proxy')
    assert.equal(proxy.api_origin, apiOrigin); assert.equal(proxy.ui_origin, uiOrigin.origin)
    assert.equal(path.resolve(proxy.run_root), runRoot); assert.equal(proxy.api_pid, descriptor.pid)
    assert.ok(Number.isInteger(proxy.proxy_pid) && proxy.proxy_pid > 0)
    assert.equal(proxy.env_dir, false); assert.equal(proxy.fallback, false)
    results.proxy_marker = proxy; nativeUploadVerified = true
  }
  browser = await chromium.launch()

  await run('01-create-edit-protocol-with-authorized-context', 'tech_a', async s => {
    await s.page.getByRole('button', { name: '新建使用研究', exact: true }).click()
    const dialog = s.page.getByRole('dialog')
    assert.ok((await dialog.getByRole('combobox', { name: /^测量工作/ }).innerText()).includes('日报编制'))
    assert.ok((await dialog.getByRole('combobox', { name: /^关联施工任务/ }).innerText()).includes(descriptor.tasks[0].name))
    assert.ok((await dialog.getByRole('combobox', { name: /^资料来源性质/ }).innerText()).includes('来源未知'), 'New study must not default to real capture')
    const title = `合成UI验收·同输入日报·${Date.now()}`
    await dialog.getByRole('textbox', { name: /^研究名称(?:\s*\*)?$/ }).fill(title)
    await select(s, '资料来源性质', '合成', dialog)
    await dialog.getByRole('combobox', { name: /^实际参与人员/ }).click()
    for (const role of ['tech_a', 'tech_b']) await s.page.getByRole('option', { name: descriptor.users[role].full_name, exact: true }).click()
    await s.page.keyboard.press('Escape')
    await dialog.getByRole('textbox', { name: /^测量步骤（每行一步）(?:\s*\*)?$/ }).fill('同一份合成输入分别人工编制和系统辅助编制\n主动、等待、复核、返工分别计时\n经理逐项核对输出质量')
    await dialog.getByRole('textbox', { name: /^相同质量条件（每行一条）(?:\s*\*)?$/ }).fill('事实与输入逐项一致\n数量和部位有明确出处')
    await dialog.getByRole('checkbox', { name: '已有实际的独立操作顺序安排', exact: true }).check()
    await dialog.getByLabel('顺序与学习效应控制说明', { exact: true }).fill('两名独立技术员各完成一种方法；仅合成流程验收，不代表真实成效。')
    const created = await submitted(s, '/studies', () => dialog.getByRole('button', { name: '保存草稿', exact: true }).click())
    state.createdStudy = created; state.studyId = created.id; state.studyTitle = title
    assert.equal(created.status, 'draft'); assert.equal(created.version, 1); assert.equal(created.created_by, descriptor.users.tech_a.id)
    assert.equal(created.work_task_id, descriptor.tasks[0].id); assert.equal(created.purpose, 'daily_log'); assert.equal(created.source_kind, 'synthetic')
    assert.deepEqual(created.participant_ids.sort(), [descriptor.users.tech_a.id, descriptor.users.tech_b.id].sort())
    assert.equal(created.git_version, null); assert.equal(created.model_version, null)
    await dialog.waitFor({ state: 'hidden' })
    assert.equal(await s.page.getByRole('button', { name: '冻结协议，开始采集', exact: true }).count(), 0, 'Technician cannot freeze')
    await s.page.getByRole('button', { name: '编辑协议草稿', exact: true }).click()
    const edit = s.page.getByRole('dialog')
    await edit.getByRole('textbox', { name: /^测量步骤（每行一步）(?:\s*\*)?$/ }).fill('同一份合成输入分别人工编制和系统辅助编制\n暂停时不计入工时，四阶段分别记录\n经理逐项核对输出质量')
    const updated = await submitted(s, `/studies/${state.studyId}`, () => edit.getByRole('button', { name: '保存草稿', exact: true }).click())
    assert.equal(updated.version, 2); assert.equal(updated.status, 'draft'); assert.equal(updated.source_kind, 'synthetic')
    const stored = await readStudy(s.role)
    assert.deepEqual(stored.protocol.measurement_steps, updated.protocol.measurement_steps)
    results.api_readbacks.push({ kind: 'UI-created-and-edited-study', study: stored })
  }, { query: { purpose: 'daily_log', work_task_id: descriptor.tasks[0].id } })

  await run('02-independent-manager-freezes-protocol', 'manager_a', async s => {
    assert.ok(state.createdStudy, 'UI creation is a prerequisite for actual manager freeze')
    const frozen = await submitted(s, `/studies/${state.studyId}/freeze`, () => s.page.getByRole('button', { name: '冻结协议，开始采集', exact: true }).click())
    assert.equal(frozen.status, 'frozen'); assert.equal(frozen.frozen_by, descriptor.users.manager_a.id); assert.equal(frozen.source_kind, 'synthetic')
    assert.equal(await s.page.getByRole('button', { name: '编辑协议草稿', exact: true }).count(), 0)
    assert.ok(frozen.protocol_sha256.length === 64)
    results.api_readbacks.push({ kind: 'UI-manager-frozen-study', study: await readStudy(s.role) })
  })

  await run('03-technician-a-manual-measured-zero-and-cost-declaration', 'tech_a', async s => {
    const dialog = await openMeasurement(s, pair, { file: true })
    const before = s.writes.length
    await dialog.getByLabel('返工（分钟）', { exact: true }).fill('0')
    await dialog.getByRole('button', { name: '保存实际尝试', exact: true }).click()
    await dialog.getByText('返工需填写实测依据，实测0也需依据。', { exact: true }).waitFor()
    assert.equal(s.writes.length, before, 'Measured zero without basis must not reach HTTP')
    await setTimes(dialog, { 主动工作: '12', 被动等待: '2', 人工复核: '1', 返工: '0' }, '合成验收·实际操作记录')
    await dialog.getByLabel('实际费用声明（未知留空）', { exact: true }).fill('5')
    await dialog.getByLabel('账单币种', { exact: true }).fill('USD')
    await dialog.getByLabel('实际账单引用（可空）', { exact: true }).fill('SYNTHETIC-BILL-USD-5')
    await dialog.getByLabel('实际操作与失败说明', { exact: true }).fill('合成流程验收人工尝试；没有真实成效结论。')
    state.manual = await saveAttempt(s, dialog)
    const stored = (await readQueue(s.role)).find(row => row.id === state.manual.id)
    assert.equal(stored.rework_minutes, '0'); assert.equal(stored.human_labor_minutes, '13'); assert.equal(stored.wait_minutes, '2')
    assert.equal(stored.actual_cost, '5'); assert.equal(stored.currency, 'USD'); assert.equal(stored.verified_actual_cost, null)
    assert.equal(stored.wall_elapsed_minutes, null); assert.equal(stored.quality_review, null)
    results.api_readbacks.push({ kind: 'UI-manual-attempt', measurement: stored })
  })

  await run('04-technician-b-system-same-input-pair', 'tech_b', async s => {
    assert.ok(state.manual, 'Actual manual UI attempt is required')
    const dialog = await openMeasurement(s, pair, { existingPair: true, method: 'system' })
    await dialog.getByText(`SHA256：${inputSha}`, { exact: true }).waitFor()
    assert.ok((await dialog.getByRole('combobox', { name: /^共用资料依据/ }).innerText()).includes('沿用已经保存的同一资料'))
    await setTimes(dialog, { 主动工作: '4', 被动等待: '3', 人工复核: '1', 返工: '0' }, '合成验收·系统实际操作记录')
    state.system = await saveAttempt(s, dialog)
    const stored = (await readQueue(s.role)).find(row => row.id === state.system.id)
    assert.equal(stored.method, 'system'); assert.equal(stored.operator_id, descriptor.users.tech_b.id)
    assert.equal(stored.input_sha256, state.manual.input_sha256); assert.equal(stored.pair_id, state.manual.pair_id)
    assert.equal(stored.human_labor_minutes, '5'); assert.equal(stored.actual_cost, null); assert.equal(stored.currency, null)
    results.api_readbacks.push({ kind: 'UI-system-attempt', measurement: stored })
  })

  await run('05-manager-independently-reviews-every-quality-condition', 'manager_a', async s => {
    assert.ok(state.manual && state.system)
    for (const [role, measurement] of [['tech_a', state.manual], ['tech_b', state.system]]) {
      const card = mainCard(s, role, 1)
      await card.getByRole('button', { name: '独立质量复核', exact: true }).click()
      const dialog = s.page.getByRole('dialog')
      await select(s, '条件1结论', '通过', dialog)
      await select(s, '总体质量结论', '质量条件全部通过', dialog)
      const before = s.writes.length
      await dialog.getByRole('button', { name: '保存独立复核', exact: true }).click()
      await dialog.getByText('只有逐条确认全部冻结质量条件通过，才能记录“全部通过”。', { exact: true }).waitFor()
      assert.equal(s.writes.length, before, 'Incomplete accepted review must remain client-side')
      await select(s, '条件2结论', '通过', dialog)
      await dialog.getByLabel('复核依据引用（可空）', { exact: true }).fill(`合成输入和实际输出逐项检查·${role}`)
      const reviewed = await submitted(s, `/studies/${state.studyId}/measurements/${measurement.id}/reviews`, () => dialog.getByRole('button', { name: '保存独立复核', exact: true }).click())
      assert.equal(reviewed.reviewed_by, descriptor.users.manager_a.id); assert.equal(reviewed.measurement_sha256, measurement.measurement_sha256)
      assert.equal(reviewed.quality_result, 'accepted'); assert.ok(Object.values(reviewed.criteria_results).every(value => value === true))
      await dialog.waitFor({ state: 'hidden' })
    }
    const summary = await readSummary(s.role), comparison = summary.pairs.find(value => value.pair_id === pair)
    assert.equal(comparison.comparison_level, 'paired_recorded_unverified'); assert.equal(comparison.observed_difference_minutes, '8')
    assert.equal(comparison.strict_savings_percent, null); assert.equal(summary.strict_savings_percent, null)
    await s.page.getByText(`${pair} · 记录对照，待验证`, { exact: true }).waitFor()
    assert.equal(await s.page.getByText(/已证实.*节省/).count(), 0)
    results.api_readbacks.push({ kind: 'UI-quality-reviewed-recorded-pair', summary })
  })

  await run('06-original-operator-uploads-private-pdf', 'tech_a', async s => {
    const card = mainCard(s, 'tech_a', 1)
    await card.getByRole('button', { name: /^费用凭证与人工核对/ }).click()
    await card.getByRole('button', { name: '选择费用原件', exact: true }).waitFor()
    await card.locator('input[type="file"]').setInputFiles(billPath)
    state.attachment = await submitted(s, `/studies/${state.studyId}/measurements/${state.manual.id}/attachments`, () => card.getByRole('button', { name: '上传费用原件', exact: true }).click())
    assert.equal(state.attachment.uploaded_by, descriptor.users.tech_a.id); assert.equal(state.attachment.measurement_sha256, state.manual.measurement_sha256)
    assert.equal(state.attachment.byte_sha256, billSha); assert.equal(state.attachment.mime_type, 'application/pdf'); assert.equal(state.attachment.page_count, 1)
    assert.equal(state.attachment.certified_cost, false); assert.equal(state.attachment.verified_actual_cost, null)
    assert.equal('storage_key' in state.attachment, false)
    assert.equal(await card.getByRole('button', { name: '人工核对费用', exact: true }).count(), 0, 'Technician cannot cost-review')
  })

  await run('07-manager-downloads-actual-pdf-and-checks-declared-cost', 'manager_a', async s => {
    assert.ok(state.attachment)
    const card = mainCard(s, 'tech_a', 1)
    await card.getByRole('button', { name: /^费用凭证与人工核对/ }).click()
    await eventually(() => card.getByRole('button', { name: '鉴权下载原件', exact: true }).isEnabled(), 'Actual private PDF did not become available')
    const bytes = await download(s, card.getByRole('button', { name: '鉴权下载原件', exact: true }), 'bill.pdf')
    assert.deepEqual(bytes, billBytes)
    await card.getByRole('button', { name: '人工核对费用', exact: true }).click()
    const dialog = s.page.getByRole('dialog')
    await select(s, '人工核对结论', '原声明与凭证一致', dialog)
    await dialog.getByLabel('原件观察金额（未知留空）', { exact: true }).fill('5')
    await dialog.getByLabel('原件币种', { exact: true }).fill('USD')
    await dialog.getByLabel('实际核对页码', { exact: true }).fill('1')
    await dialog.getByRole('textbox', { name: /^人工核对依据(?:\s*\*)?$/ }).fill('合成bill.pdf第1页USD5费用条目与原声明逐项一致；仅流程验收。')
    const review = await submitted(s, `/attachments/${state.attachment.id}/reviews`, () => dialog.getByRole('button', { name: '保存人工核对', exact: true }).click())
    assert.equal(review.result, 'consistent'); assert.equal(review.observed_amount, '5'); assert.equal(review.observed_currency, 'USD')
    assert.deepEqual(review.page_numbers, [1]); assert.equal(review.reviewed_by, descriptor.users.manager_a.id)
    assert.equal(review.measurement_sha256, state.manual.measurement_sha256); assert.equal(review.byte_sha256, billSha)
    assert.equal(review.certified_cost, false); assert.equal(review.verified_actual_cost, null)
    await dialog.waitFor({ state: 'hidden' })
    await card.getByText('人工核对一致 · 非认证', { exact: true }).waitFor()
  })

  await run('08-real-authenticated-json-and-csv-exports', 'manager_a', async s => {
    const exported = JSON.parse((await download(s, s.page.getByRole('button', { name: '导出完整JSON', exact: true }), 'queue.json')).toString('utf8'))
    assert.equal(exported.strict_effectiveness_claim, false); assert.equal(exported.summary.study.id, state.studyId)
    assert.equal(exported.summary.queue_count, 2); assert.equal(exported.measurements.length, 2)
    assert.equal(exported.summary.strict_savings_percent, null); assert.equal(exported.summary.verified_actual_cost, null)
    assert.equal(exported.source_groups.synthetic.length, 2); assert.equal(exported.source_groups.real_capture.length, 0)
    const manual = exported.measurements.find(row => row.id === state.manual.id)
    assert.equal(manual.cost_attachments[0].byte_sha256, billSha); assert.equal(manual.cost_attachments[0].all_reviews[0].result, 'consistent')
    assert.equal(manual.cost_attachments[0].certified_cost, false)
    const csv = parseCsv((await download(s, s.page.getByRole('button', { name: '导出完整CSV', exact: true }), 'queue.csv')).toString('utf8'))
    assert.equal(csv.length, exported.measurements.length)
    assert.ok(csv.every(row => row.source_kind === 'synthetic'))
    assert.equal(csv.find(row => row.id === state.manual.id).rework_minutes, '0')
    assert.ok(JSON.parse(csv.find(row => row.id === state.manual.id).cost_attachments)[0].byte_sha256 === billSha)
    results.api_readbacks.push({ kind: 'UI-downloaded-complete-export', export: exported })
  })

  await run('09-failed-refused-and-not-run-preserve-unknown-queue', 'tech_a', async s => {
    for (const status of ['failed', 'refused', 'not_run']) {
      const dialog = await openMeasurement(s, `合成配对·${status}`, { method: 'system', status })
      await dialog.getByLabel('实际操作与失败说明', { exact: true }).fill(`合成${status}流程验收，四阶段未测量，保留未知。`)
      const saved = await saveAttempt(s, dialog)
      assert.equal(saved.attempt_status, status)
      for (const field of ['active_minutes', 'wait_minutes', 'review_minutes', 'rework_minutes']) assert.equal(saved[field], null)
      assert.deepEqual(saved.time_basis, {})
      if (status === 'failed') state.failed = saved
    }
    const summary = await readSummary(s.role), group = summary.source_groups.synthetic
    assert.equal(summary.queue_count, 5); assert.deepEqual(group.statuses, { completed: 2, refused: 1, failed: 1, not_run: 1 })
    results.api_readbacks.push({ kind: 'UI-complete-failure-denominator', summary })
  })

  await run('10-failed-system-manual-fallback-remains-linked', 'tech_a', async s => {
    assert.ok(state.failed)
    await s.page.getByRole('button', { name: '记录实际尝试', exact: true }).click()
    const dialog = s.page.getByRole('dialog')
    await select(s, '失败后人工回退', '合成配对·failed · 系统失败', dialog)
    assert.equal(await dialog.getByRole('textbox', { name: /^配对名称(?:\s*\*)?$/ }).inputValue(), '合成配对·failed')
    await dialog.getByText(`SHA256：${inputSha}`, { exact: true }).waitFor()
    await setTimes(dialog, { 主动工作: '1', 被动等待: '0', 人工复核: '0', 返工: '0' }, '合成人工回退实际操作依据')
    const saved = await saveAttempt(s, dialog)
    assert.equal(saved.method, 'manual'); assert.equal(saved.fallback_for_id, state.failed.id); assert.equal(saved.pair_id, state.failed.pair_id)
    assert.equal(saved.input_sha256, state.failed.input_sha256)
    const summary = await readSummary(s.role)
    assert.equal(summary.queue_count, 6); assert.equal(summary.source_groups.synthetic.statuses.failed, 1)
  })

  await run('11-monotonic-stage-timer-pauses-and-keeps-unknown-distinct', 'tech_a', async s => {
    const dialog = await openMeasurement(s, '合成配对·计时')
    await dialog.getByRole('button', { name: '开始当前阶段', exact: true }).click()
    assert.equal(await dialog.getByRole('button', { name: '保存实际尝试', exact: true }).isDisabled(), true)
    await s.page.waitForTimeout(350)
    await dialog.getByRole('button', { name: '暂停当前阶段', exact: true }).click()
    const first = await dialog.getByLabel('主动工作（分钟）', { exact: true }).inputValue()
    assert.ok(Number(first) > 0)
    await s.page.waitForTimeout(450)
    assert.equal(await dialog.getByLabel('主动工作（分钟）', { exact: true }).inputValue(), first, 'Paused time must not accrue')
    await dialog.getByRole('button', { name: '开始当前阶段', exact: true }).click()
    await s.page.waitForTimeout(250)
    await dialog.getByRole('button', { name: '暂停当前阶段', exact: true }).click()
    const second = await dialog.getByLabel('主动工作（分钟）', { exact: true }).inputValue()
    assert.ok(Number(second) > Number(first))
    await select(s, '本机计时阶段', '被动等待', dialog)
    await dialog.getByRole('button', { name: '开始当前阶段', exact: true }).click()
    await s.page.waitForTimeout(200)
    await dialog.getByRole('button', { name: '暂停当前阶段', exact: true }).click()
    await setTimes(dialog, { 人工复核: '0' }, '合成实际复核0耗时依据')
    assert.equal(await dialog.getByLabel('返工（分钟）', { exact: true }).inputValue(), '')
    const saved = await saveAttempt(s, dialog)
    assert.equal(Number(saved.active_minutes), Number(second)); assert.ok(Number(saved.wait_minutes) > 0)
    assert.equal(saved.review_minutes, '0'); assert.equal(saved.rework_minutes, null)
    assert.equal(saved.time_basis.active_minutes.kind, 'stopwatch'); assert.equal(saved.time_basis.wait_minutes.kind, 'stopwatch')
    assert.ok(saved.wall_started_at.endsWith('Z') && saved.wall_ended_at.endsWith('Z'))
    const stored = (await readQueue(s.role)).find(row => row.id === saved.id)
    assert.equal(stored.human_labor_minutes, null, 'Unknown rework must prevent an invented labor total')
    assert.ok(Number(stored.wall_elapsed_minutes) > Number(stored.active_minutes) + Number(stored.wait_minutes), 'Wall clock includes pauses and remains separate from stage work')
    results.api_readbacks.push({ kind: 'UI-paused-monotonic-timer', measurement: stored })
  })

  await run('12-revision-retains-old-review-without-inheriting-it', 'tech_a', async s => {
    const card = mainCard(s, 'tech_a', 1)
    await card.getByRole('button', { name: '追加修订', exact: true }).click()
    const dialog = s.page.getByRole('dialog')
    await setTimes(dialog, { 主动工作: '13' }, '合成修订实际操作记录')
    await dialog.getByLabel('实际操作与失败说明', { exact: true }).fill('合成修订：补记主动工作时间，旧版本与原复核保留。')
    const revised = await submitted(s, `/studies/${state.studyId}/measurements/${state.manual.id}/revisions`, () => dialog.getByRole('button', { name: '追加修订记录', exact: true }).click())
    assert.equal(revised.revision, 2); assert.equal(revised.logical_id, state.manual.logical_id); assert.notEqual(revised.id, state.manual.id)
    const queue = await readQueue(s.role), old = queue.find(row => row.id === state.manual.id), current = queue.find(row => row.id === revised.id)
    assert.equal(old.current_revision, false); assert.equal(old.quality_review.quality_result, 'accepted')
    assert.equal(current.current_revision, true); assert.equal(current.quality_review, null); assert.deepEqual(current.all_reviews, [])
    const newCard = mainCard(s, 'tech_a', 2)
    await newCard.getByText('独立复核：尚未复核', { exact: true }).waitFor()
    state.manualOriginal = state.manual; state.manual = revised
    results.api_readbacks.push({ kind: 'UI-immutable-revision', old, current })
  })

  await run('13-measurement-cas-conflict-preserves-human-draft', 'tech_a', async s => {
    const card = mainCard(s, 'tech_a', 2)
    await card.getByRole('button', { name: '追加修订', exact: true }).click()
    const dialog = s.page.getByRole('dialog')
    const text = 'CAS测量草稿必须保留·合成并发反例'
    await dialog.getByLabel('实际操作与失败说明', { exact: true }).fill(text)
    const before = await readQueue(s.role)
    await concurrencyReview('manager_a', state.system)
    await submitted(s, `/studies/${state.studyId}/measurements/${state.manual.id}/revisions`, () => dialog.getByRole('button', { name: '追加修订记录', exact: true }).click(), 409)
    await dialog.getByText(/版本已变化，本次修改未覆盖/).waitFor()
    assert.equal(await dialog.getByLabel('实际操作与失败说明', { exact: true }).inputValue(), text)
    const after = await readQueue(s.role)
    assert.equal(after.length, before.length); assert.equal(after.find(row => row.id === state.manual.id).current_revision, true)
    await s.page.screenshot({ path: path.join(out, '13-cas-measurement-draft-retained.png'), fullPage: true })
    await dialog.getByRole('button', { name: '取消', exact: true }).click()
  })

  await run('14-uploader-manager-cannot-self-check-own-attachment', 'manager_b', async s => {
    const card = mainCard(s, 'tech_b', 1)
    await card.getByRole('button', { name: /^费用凭证与人工核对/ }).click()
    await card.getByRole('button', { name: '选择费用原件', exact: true }).waitFor()
    await card.locator('input[type="file"]').setInputFiles(billPath)
    state.systemAttachment = await submitted(s, `/studies/${state.studyId}/measurements/${state.system.id}/attachments`, () => card.getByRole('button', { name: '上传费用原件', exact: true }).click())
    assert.equal(state.systemAttachment.uploaded_by, descriptor.users.manager_b.id)
    await card.getByText('上传人或原操作人不能自核，请另一位有权限的经理核对原件。', { exact: true }).waitFor()
    assert.equal(await card.getByRole('button', { name: '人工核对费用', exact: true }).isDisabled(), true)
  })

  await run('15-cost-cas-conflict-preserves-independent-check-draft', 'manager_a', async s => {
    assert.ok(state.systemAttachment)
    const card = mainCard(s, 'tech_b', 1)
    await card.getByRole('button', { name: /^费用凭证与人工核对/ }).click()
    await eventually(() => card.getByRole('button', { name: '人工核对费用', exact: true }).isEnabled(), 'Independent cost reviewer did not become enabled')
    await card.getByRole('button', { name: '人工核对费用', exact: true }).click()
    const dialog = s.page.getByRole('dialog'), text = 'CAS费用核对草稿必须保留·合成并发反例'
    await dialog.getByRole('textbox', { name: /^人工核对依据(?:\s*\*)?$/ }).fill(text)
    await concurrencyReview('manager_b', state.system)
    await submitted(s, `/attachments/${state.systemAttachment.id}/reviews`, () => dialog.getByRole('button', { name: '保存人工核对', exact: true }).click(), 409)
    await dialog.getByText(/版本或原件已变化，本次操作未覆盖/).waitFor()
    assert.equal(await dialog.getByRole('textbox', { name: /^人工核对依据(?:\s*\*)?$/ }).inputValue(), text)
    const attachments = await fixtureApi(s.role, `/studies/${state.studyId}/measurements/${state.system.id}/attachments`)
    assert.deepEqual(attachments.find(value => value.id === state.systemAttachment.id).all_reviews, [])
    await s.page.screenshot({ path: path.join(out, '15-cas-cost-draft-retained.png'), fullPage: true })
    await dialog.getByRole('button', { name: '取消', exact: true }).click()
  })

  await run('16-documenter-read-only-complete-queue-and-downloads', 'documenter', async s => {
    for (const button of ['新建使用研究', '记录实际尝试', '追加修订', '独立质量复核', '冻结协议，开始采集', '结束采集']) assert.equal(await s.page.getByRole('button', { name: button, exact: true }).count(), 0, `Documenter must not see ${button}`)
    const exported = JSON.parse((await download(s, s.page.getByRole('button', { name: '导出完整JSON', exact: true }), 'documenter-all-queue.json')).toString('utf8'))
    assert.equal(exported.summary.queue_count, 7); assert.equal(exported.summary.all_revision_count, 8); assert.equal(exported.measurements.length, 8)
    assert.deepEqual(exported.summary.source_groups.synthetic.statuses, { completed: 4, refused: 1, failed: 1, not_run: 1 })
    for (const status of ['failed', 'refused', 'not_run']) assert.ok(exported.measurements.some(row => row.attempt_status === status))
    assert.equal(exported.summary.strict_savings_percent, null); assert.equal(exported.summary.verified_actual_cost, null)
    const old = exported.measurements.find(row => row.id === state.manualOriginal.id)
    assert.equal(old.current_revision, false); assert.equal(old.cost_attachments[0].cost_evidence_status, 'superseded_revision')
    assert.equal(old.cost_attachments[0].all_reviews[0].current_match, false, 'Old attachment review cannot certify the new measurement revision')
    const current = exported.measurements.find(row => row.id === state.manual.id)
    assert.deepEqual(current.cost_attachments, [])
    const oldCard = s.page.locator('.MuiPaper-root').filter({ has: s.page.getByText(`${pair} · 操作人 ${descriptor.users.tech_a.full_name}`, { exact: true }) }).filter({ has: s.page.getByText('版本 1 · 已修订', { exact: true }) }).last()
    await oldCard.getByRole('button', { name: /^费用凭证与人工核对/ }).click()
    await eventually(() => oldCard.getByRole('button', { name: '鉴权下载原件', exact: true }).isEnabled(), 'Historical private original should remain authenticated-readable')
    assert.equal(await oldCard.getByRole('button', { name: '选择费用原件', exact: true }).count(), 0)
    assert.equal(await oldCard.getByRole('button', { name: '人工核对费用', exact: true }).count(), 0)
    assert.deepEqual(await download(s, oldCard.getByRole('button', { name: '鉴权下载原件', exact: true }), 'historical-bill.pdf'), billBytes)
    const csv = parseCsv((await download(s, s.page.getByRole('button', { name: '导出完整CSV', exact: true }), 'documenter-all-queue.csv')).toString('utf8'))
    assert.equal(csv.length, 8)
    for (const status of ['failed', 'refused', 'not_run']) assert.ok(csv.some(row => row.attempt_status === status))
    results.api_readbacks.push({ kind: 'UI-documenter-complete-queue-export', export: exported })
  })

  await run('17-mobile-390-summary-and-form-without-horizontal-overflow', 'tech_a', async s => {
    await checkNoOverflow(s)
    const dialog = await openMeasurement(s, '合成手机临时草稿')
    await dialog.getByLabel('实际操作与失败说明', { exact: true }).fill('390宽度实际表单，不保存临时记录。')
    await checkNoOverflow(s)
    await s.page.screenshot({ path: path.join(out, '17-mobile-390-measurement.png'), fullPage: true })
    await dialog.getByRole('button', { name: '取消', exact: true }).click()
    assert.equal((await readSummary(s.role)).queue_count, 7)
  }, { phone: true })

  await run('18-report-context-prefills-purpose-without-guessing-project-task', 'manager_a', async s => {
    await s.page.getByRole('button', { name: '新建使用研究', exact: true }).click()
    const dialog = s.page.getByRole('dialog')
    assert.ok((await dialog.getByRole('combobox', { name: /^测量工作/ }).innerText()).includes('报告编制'))
    assert.equal(await selectedValue(dialog.getByRole('combobox', { name: /^关联施工任务/ })), '', 'Other-project task hint must not enter the draft')
    assert.ok((await dialog.getByRole('combobox', { name: /^资料来源性质/ }).innerText()).includes('来源未知'))
    await dialog.getByRole('button', { name: '取消', exact: true }).click()
  }, { query: { purpose: 'report', work_task_id: descriptor.tasks[1].id } })

  await run('19-cancel-running-timer-then-switch-project-keeps-new-workspace-clean', 'tech_a', async s => {
    const dialog = await openMeasurement(s, '不得跨项目的计时草稿')
    await dialog.getByRole('button', { name: '开始当前阶段', exact: true }).click()
    await s.page.waitForTimeout(200)
    // A real modal blocks the top bar; cancel through UI first rather than force-click behind it.
    await dialog.getByRole('button', { name: '取消', exact: true }).click()
    await s.page.getByRole('combobox').filter({ hasText: projectA.name }).click()
    await s.page.getByRole('option', { name: projectB.name, exact: true }).click()
    await s.page.getByRole('heading', { name: '使用效果与复用', exact: true }).waitFor()
    await s.page.getByText('当前项目还没有使用研究', { exact: true }).waitFor()
    assert.equal(await s.page.getByRole('dialog').count(), 0)
    assert.equal(await s.page.getByText('不得跨项目的计时草稿', { exact: true }).count(), 0)
    assert.equal(await s.page.getByText(state.studyTitle, { exact: true }).count(), 0)
    await s.page.getByRole('button', { name: '新建使用研究', exact: true }).click()
    const clean = s.page.getByRole('dialog')
    assert.equal(await clean.getByRole('textbox', { name: /^研究名称(?:\s*\*)?$/ }).inputValue(), '')
    assert.equal(await selectedValue(clean.getByRole('combobox', { name: /^关联施工任务/ })), '', 'Project change must remove the previous task hint')
    await clean.getByRole('button', { name: '取消', exact: true }).click()
  })

  await run('20-late-real-project-a-response-cannot-enter-project-b', 'manager_a', async s => {
    await bounded(s.arrived.promise, 'Expected owned held summary GET never arrived')
    await s.page.getByRole('combobox').filter({ hasText: projectA.name }).click()
    await s.page.getByRole('option', { name: projectB.name, exact: true }).click()
    await s.page.getByRole('heading', { name: '使用效果与复用', exact: true }).waitFor()
    await s.page.getByText('当前项目还没有使用研究', { exact: true }).waitFor()
    s.release.resolve()
    await eventually(() => s.delivered === s.held && s.held > 0, 'Held owned GET did not actually return after project change')
    await s.page.waitForTimeout(150)
    assert.equal(await s.page.getByText(state.studyTitle, { exact: true }).count(), 0)
    assert.equal(await s.page.getByRole('combobox', { name: /^选择使用研究/ }).count(), 0)
    assert.equal(await s.page.getByText(/合成配对·主线.*操作人/).count(), 0)
    await checkNoOverflow(s)
  }, { deferReady: true, hold: url => url.pathname === `/api/v1/effects/studies/${state.studyId}/summary` && url.searchParams.get('project_id') === projectA.id })

  await run('21-manager-closes-study-and-retains-read-only-records', 'manager_a', async s => {
    await s.page.getByRole('button', { name: '结束采集', exact: true }).click()
    const dialog = s.page.getByRole('dialog')
    const closed = await submitted(s, `/studies/${state.studyId}/close`, () => dialog.getByRole('button', { name: '确认结束', exact: true }).click())
    assert.equal(closed.status, 'closed')
    for (const name of ['记录实际尝试', '追加修订', '独立质量复核', '结束采集']) assert.equal(await s.page.getByRole('button', { name, exact: true }).count(), 0)
    const card = mainCard(s, 'tech_b', 1)
    await card.getByRole('button', { name: /^费用凭证与人工核对/ }).click()
    await card.getByRole('button', { name: '鉴权下载原件', exact: true }).waitFor()
    assert.equal(await card.getByRole('button', { name: '选择费用原件', exact: true }).count(), 0)
    assert.equal(await card.getByRole('button', { name: '人工核对费用', exact: true }).count(), 0)
    const summary = await readSummary(s.role)
    assert.equal(summary.queue_count, 7); assert.equal(summary.all_revision_count, 8)
    results.api_readbacks.push({ kind: 'UI-closed-read-only-study', summary })
  })

  assert.deepEqual(results.unexpected, [], 'All non-allowlisted API and external attempts must fail the run')
  assert.deepEqual(results.page_errors, [], 'Real App must not throw uncaught browser exceptions')
  const privateGets = results.requests.filter(item => item.method === 'GET' && (/\/effects\/attachments\/[^/]+\/file$/.test(item.path) || /\/effects\/studies\/[^/]+\/export$/.test(item.path)))
  assert.ok(privateGets.length >= 6 && privateGets.every(item => item.authorization_header), 'Every actual file/export download must use Authorization header')
} catch (error) {
  results.fatal_error = error.stack || String(error)
  process.exitCode = 1
} finally {
  if (browser) await browser.close()
  results.finished_at = new Date().toISOString()
  results.passed = results.cases.filter(item => item.passed).length; results.total = results.cases.length
  results.out = out
  fs.writeFileSync(path.join(out, 'summary.json'), JSON.stringify(results, null, 2))
  process.stdout.write(JSON.stringify({ passed: results.passed, total: results.total, fatal: results.fatal_error?.split('\n')[0] || null, out }) + '\n')
}
if (results.cases.some(item => !item.passed) || results.fatal_error || results.unexpected.length || results.page_errors.length) process.exitCode = 1
