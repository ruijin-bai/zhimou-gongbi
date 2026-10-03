/** Actual App + explicitly owned synthetic effect-reuse API. Never starts fixtures or a business API. */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { createHash } from 'node:crypto'
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const repoRoot = path.resolve(frontendRoot, '../..')
const descriptorPath = process.env.EFFECT_REUSE_UI_DESCRIPTOR
assert.ok(descriptorPath, 'Explicit EFFECT_REUSE_UI_DESCRIPTOR required; no old fixture or business fallback')
const descriptor = JSON.parse(fs.readFileSync(descriptorPath, 'utf8'))
const runRoot = path.resolve(descriptor.run_root)
assert.equal(path.dirname(runRoot), path.join(repoRoot, '.runtime'))
assert.ok(path.basename(runRoot).startsWith('effect-reuse-ui-'), 'Requires a fresh executor-owned E03 run directory')
assert.equal(path.resolve(descriptorPath), path.join(runRoot, 'descriptor.json'))
assert.equal(descriptor.scope, 'owned synthetic effect reuse only')
assert.ok(Number.isInteger(descriptor.pid) && descriptor.pid > 0)
assert.ok(Number.isInteger(descriptor.port) && descriptor.port > 1024 && descriptor.port < 65536)
assert.ok(![8001, 3000, 3174, 3175, 3176].includes(descriptor.port))
const apiOrigin = `http://127.0.0.1:${descriptor.port}`
const uiOrigin = new URL(process.env.ZHIMOU_UI_TEST_BASE || descriptor.ui_origin || 'http://127.0.0.1:3175')
assert.ok(uiOrigin.protocol === 'http:' && ['127.0.0.1', 'localhost'].includes(uiOrigin.hostname)
  && ['3174', '3175', '3176'].includes(uiOrigin.port) && !uiOrigin.username && !uiOrigin.password && uiOrigin.pathname === '/')
assert.equal(descriptor.projects.length, 2)
const [projectA, projectB] = descriptor.projects
for (const role of ['tech_a', 'manager_a', 'documenter']) {
  assert.ok(descriptor.users[role]?.id && descriptor.users[role].username.startsWith('synthetic_effect_'))
}
const password = 'synthetic-effect-only-pass-20261002'
const inputPath = path.join(runRoot, 'input.txt')
assert.ok(fs.lstatSync(inputPath).isFile() && !fs.lstatSync(inputPath).isSymbolicLink())
assert.ok(fs.statSync(inputPath).size > 0 && fs.statSync(inputPath).size <= 1024 * 1024)
const inputSha = createHash('sha256').update(fs.readFileSync(inputPath)).digest('hex')
const codes = ['dictionary', 'units', 'p6_source', 'roles', 'ai', 'report_template', 'backup', 'restore', 'trial']
const labels = { dictionary: '字典配置', units: '单位核对', p6_source: 'P6来源绑定', roles: '岗位核对', ai: 'AI使用配置', report_template: '报告模板', backup: '备份记录', restore: '恢复验证', trial: '试运行' }
const quality = [
  '本步骤配置与实际工作属于目标项目，范围及绑定正确', '本步骤输入、操作记录与输出依据可追溯',
  '本步骤冻结的配置检查要求已逐项核验', '本步骤未知时间、费用和依据保持未知，没有补造结论',
]
const sourceTitle = `合成E03·配置来源·${Date.now()}`
const targetTitle = `${sourceTitle}·目标草稿`
const conflictTitle = `${sourceTitle}·CAS保留草稿`
const state = { tokens: new Map(), source: null, target: null, recoveredCopy: null, steps: new Map(), extra: [], originalDictionary: null }
const filterValue = process.env.EFFECT_REUSE_UI_TEST_FILTER
const focused = filterValue !== undefined
if (focused) assert.equal(filterValue.split(',').map(value => value.trim()).sort().join(','), '01,17', 'Only the explicit 01,17 focused run is supported; default runs all 17 cases')
const results = { scope: descriptor.scope, run_root: runRoot, api_origin: apiOrigin, ui_origin: uiOrigin.origin, started_at: new Date().toISOString(), cases: [], requests: [], api_readbacks: [], page_errors: [], unexpected: [] }
const out = path.join(frontendRoot, 'output/playwright/effects-reuse', new Date().toISOString().replace(/[:.]/g, '-'))
fs.mkdirSync(out, { recursive: true })
const delay = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds))
const gate = () => { let resolve; const promise = new Promise(done => { resolve = done }); return { promise, resolve } }
const eventually = async (predicate, label, milliseconds = 15000) => {
  const end = Date.now() + milliseconds
  while (Date.now() < end) { if (await predicate()) return; await delay(100) }
  throw new Error(label)
}
const bounded = async (promise, label, milliseconds = 15000) => {
  let timeout
  try { return await Promise.race([promise, new Promise((_, reject) => { timeout = setTimeout(() => reject(new Error(label)), milliseconds) })]) }
  finally { clearTimeout(timeout) }
}
const escaped = text => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const uuid = '[0-9a-fA-F-]{36}'
const permittedApi = (pathname, method) => {
  if (pathname === '/api/v1/auth/login') return method === 'POST'
  if (pathname === '/api/v1/auth/me' || /^\/api\/v1\/projects\/?$/.test(pathname)
    || pathname === '/api/v1/ledger/tasks' || /^\/api\/v1\/warnings\/inbox(?:\/|$)/.test(pathname)) return method === 'GET'
  if (/^\/api\/v1\/effects\/(participants|studies)$/.test(pathname)) return method === 'GET' || pathname.endsWith('/studies') && method === 'POST'
  const study = `/api/v1/effects/studies/${uuid}`
  if (new RegExp(`^${study}$`).test(pathname)) return ['GET', 'PATCH'].includes(method)
  if (new RegExp(`^${study}/(summary|export|reuse-preview)$`).test(pathname)) return method === 'GET'
  if (new RegExp(`^${study}/(freeze|close|reuse)$`).test(pathname)) return method === 'POST'
  if (new RegExp(`^${study}/measurements$`).test(pathname)) return ['GET', 'POST'].includes(method)
  return new RegExp(`^${study}/measurements/${uuid}/(reviews|revisions)$`).test(pathname) && method === 'POST'
}
let markerVerified = false
let browser

async function ownedApi(role, projectId, suffix, method = 'GET', data) {
  assert.ok(markerVerified && state.tokens.has(role), 'Only a marker-verified API and actual UI-login fixture token are allowed')
  assert.ok(descriptor.projects.some(project => project.id === projectId))
  const url = new URL(`/api/v1/effects${suffix}`, apiOrigin)
  url.searchParams.set('project_id', projectId)
  assert.ok(permittedApi(url.pathname, method))
  const response = await fetch(url, { method, redirect: 'error', signal: AbortSignal.timeout(15000), headers: {
    Authorization: `Bearer ${state.tokens.get(role)}`, ...(data === undefined ? {} : { 'Content-Type': 'application/json' }),
  }, body: data === undefined ? undefined : JSON.stringify(data) })
  assert.equal(response.status, 200, `Owned ${method} ${url.pathname} must succeed`)
  const body = await response.json()
  assert.equal(body.code, 200)
  return body.data
}
const readStudy = (role, projectId, studyId) => ownedApi(role, projectId, `/studies/${studyId}`)
const readQueue = (role, projectId, studyId) => ownedApi(role, projectId, `/studies/${studyId}/measurements`)
const readSummary = (role, projectId, studyId) => ownedApi(role, projectId, `/studies/${studyId}/summary`)
async function concurrentReview(measurement) {
  // One explicit real synthetic review is used only to create a CAS/late-response counterexample.
  const study = await readStudy('manager_a', projectB.id, state.target.id)
  return ownedApi('manager_a', projectB.id, `/studies/${state.target.id}/measurements/${measurement.id}/reviews`, 'POST', {
    expected_version: study.version, expected_measurement_sha256: measurement.measurement_sha256,
    quality_result: 'accepted', criteria_results: Object.fromEntries(study.quality_criteria.map(item => [item, true])),
    evidence_reference: 'owned synthetic account-change concurrency only', note: '仅制造独立验收的并发版本，不冒充主流程用户复核。',
  })
}
async function login(s, role) {
  s.role = role
  await s.page.getByRole('textbox', { name: '用户名', exact: true }).fill(descriptor.users[role].username)
  await s.page.getByLabel('密码', { exact: true }).fill(password)
  await s.page.getByRole('button', { name: '登录', exact: true }).click()
  await s.page.getByRole('heading', { name: '使用效果与复用', exact: true }).waitFor()
}
async function session(role, options = {}) {
  const context = await browser.newContext({ serviceWorkers: 'block', viewport: { width: options.phone ? 390 : 1440, height: options.phone ? 844 : 960 }, timezoneId: 'Africa/Lagos' })
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  const s = { context, page, role, writes: [], errors: [], unexpected: [], hold: options.hold || null, held: 0, delivered: 0, arrived: gate(), release: gate(), documentLoads: 0 }
  options.onCreated?.(s)
  page.on('pageerror', error => { s.errors.push(error.message); results.page_errors.push({ role: s.role, message: error.message }) })
  page.on('domcontentloaded', () => { s.documentLoads += 1 })
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url()), method = request.method()
    if (url.origin !== uiOrigin.origin || url.pathname.startsWith('/api/') && !permittedApi(url.pathname, method)) {
      const problem = { role: s.role, method, origin: url.origin, path: url.pathname, reason: 'outside owned App/API allowlist' }
      s.unexpected.push(problem); results.unexpected.push(problem); return route.abort()
    }
    if (!url.pathname.startsWith('/api/')) return route.continue()
    for (const name of ['project_id', 'source_project_id']) if (url.searchParams.has(name)) {
      assert.ok(descriptor.projects.some(project => project.id === url.searchParams.get(name)), 'Both API project parameters must be owned synthetic IDs')
    }
    if (url.pathname === '/api/v1/auth/login') {
      const credentials = request.postDataJSON()
      assert.equal(credentials.username, descriptor.users[s.role].username)
      assert.equal(credentials.password, password)
    }
    if (url.pathname.startsWith('/api/v1/effects/')) {
      assert.ok(url.searchParams.has('project_id'), 'All effect requests must carry explicit project scope')
      assert.equal(request.headers().authorization, `Bearer ${state.tokens.get(s.role)}`, 'Only actual UI-login synthetic identity may authorize effect requests')
      if (url.pathname.endsWith('/reuse') || url.pathname.endsWith('/reuse-preview')) {
        assert.equal(url.searchParams.get('source_project_id'), projectA.id)
        assert.equal(url.searchParams.get('project_id'), projectB.id)
        assert.notEqual(url.searchParams.get('project_id'), url.searchParams.get('source_project_id'))
      }
      if (method !== 'GET') {
        assert.ok(request.headers()['content-type']?.includes('application/json'), 'This script has no original/image/upload transport')
        const payload = request.postDataJSON()
        s.writes.push({ path: url.pathname.replace('/api/v1', ''), project_id: url.searchParams.get('project_id'), method, payload })
        if (url.pathname.endsWith('/reuse')) assert.deepEqual(Object.keys(payload).sort(), ['expected_source_protocol_sha256', 'expected_source_version', 'expected_template_sha256', 'source_kind', 'title'].sort())
      }
    }
    let response
    try { response = await route.fetch({ url: `${apiOrigin}${url.pathname}${url.search}`, maxRedirects: 0, timeout: 30000 }) }
    catch (error) { if (!page.isClosed()) { s.errors.push(`Owned receiver failed: ${method} ${url.pathname}: ${error.message}`); await route.abort() }; return }
    assert.ok(response.status() < 300 || response.status() >= 400, 'Owned receiver redirects are forbidden')
    results.requests.push({ role: s.role, path: url.pathname, method, project_id: url.searchParams.get('project_id'), source_project_id: url.searchParams.get('source_project_id'), status: response.status(), authenticated: !!request.headers().authorization })
    if (url.pathname === '/api/v1/auth/login' && response.status() === 200) {
      const body = await response.json()
      assert.equal(body.data.user.id, descriptor.users[s.role].id)
      assert.ok(typeof body.data.access_token === 'string' && body.data.access_token.split('.').length === 3)
      state.tokens.set(s.role, body.data.access_token)
    }
    if (s.hold && s.held === 0 && method === 'GET' && s.hold(url)) {
      s.held += 1; s.arrived.resolve(); await s.release.promise
      if (page.isClosed()) return
      await route.fulfill({ response }); s.delivered += 1; return
    }
    return route.fulfill({ response })
  })
  await page.goto(`${uiOrigin.origin}/project-control/ledger?view=effects`)
  await login(s, role)
  if (!options.deferReady) await ready(s)
  return s
}
const ready = s => eventually(() => s.page.getByRole('button', { name: '刷新', exact: true }).isEnabled(), 'Effect workspace failed to become ready')
async function select(s, label, option, root = s.page) {
  await root.getByRole('combobox', { name: new RegExp(`^${escaped(label)}`) }).click()
  await s.page.getByRole('option', { name: option, exact: typeof option === 'string' }).click()
}
async function portable(s, dialog, code, value) {
  await dialog.locator(`#portable-${code}`).click()
  await s.page.locator(`[role="option"][data-value="${value}"]`).click()
}
const selectedValue = locator => locator.evaluate(node => node.parentElement.querySelector('input')?.value ?? null)
async function switchProject(s, target, waitReady = true) {
  const current = target.id === projectA.id ? projectB : projectA
  const combo = s.page.getByRole('combobox').filter({ hasText: current.name })
  if (await combo.count()) { await combo.click(); await s.page.getByRole('option', { name: target.name, exact: true }).click() }
  await s.page.getByRole('combobox').filter({ hasText: target.name }).waitFor()
  if (waitReady) await ready(s)
}
async function chooseStudy(s, study) {
  assert.ok(study)
  const combo = s.page.getByRole('combobox', { name: /^选择使用研究/ })
  await combo.waitFor()
  if (await selectedValue(combo) !== study.id) await select(s, '选择使用研究', new RegExp(`^${escaped(study.title)} ·`))
  await ready(s)
  await s.page.getByText(study.title, { exact: true }).waitFor()
}
async function targetWorkspace(s) { await switchProject(s, projectB); await chooseStudy(s, state.target) }
async function sourceWorkspace(s) { await switchProject(s, projectA); await chooseStudy(s, state.source) }
async function submitted(s, suffix, click, status = 200) {
  const [response] = await Promise.all([
    s.page.waitForResponse(item => new URL(item.url()).pathname === `/api/v1/effects${suffix}` && item.request().method() !== 'GET'), click(),
  ])
  assert.equal(response.status(), status, `Actual UI ${suffix}`)
  const body = await response.json()
  if (status === 200) assert.equal(body.code, 200)
  return body.data || body
}
async function openReuse(s, study = state.source) {
  await chooseStudy(s, study)
  await s.page.getByRole('button', { name: '复用到其他项目', exact: true }).click()
  const dialog = s.page.getByRole('dialog')
  await dialog.getByRole('heading', { name: '复用配置到其他项目', exact: true }).waitFor()
  const response = s.page.waitForResponse(item => new URL(item.url()).pathname === `/api/v1/effects/studies/${study.id}/reuse-preview`)
  await select(s, '目标项目', projectB.name, dialog)
  const previewResponse = await response
  assert.equal(previewResponse.status(), 200)
  const preview = (await previewResponse.json()).data
  await eventually(async () => !(await s.page.getByText('正在核对双项目权限与来源模板…', { exact: true }).isVisible()), 'Reuse preview remained loading')
  return { dialog, preview }
}
function assertReset(target, preview) {
  assert.equal(target.project_id, projectB.id); assert.equal(target.purpose, 'configuration'); assert.equal(target.status, 'draft')
  assert.equal(target.source_kind, 'synthetic'); assert.equal(target.version, 1)
  assert.deepEqual(target.participant_ids, [])
  for (const field of ['work_task_id', 'period_start', 'period_end', 'git_version', 'migration_version', 'model_version', 'prompt_version']) assert.equal(target[field], null, `${field} must be selected anew`)
  assert.equal(target.protocol.independent_order_control, false)
  assert.deepEqual(target.protocol.portable_template, preview.portable_template)
  assert.equal(target.protocol.implementation_steps.length, 9)
  assert.deepEqual(target.protocol.implementation_steps.map(step => step.step_code), codes)
  assert.equal(target.configuration_applied, false); assert.equal(target.measurements_copied, 0); assert.equal(target.reviews_copied, 0); assert.equal(target.attachments_copied, 0)
}
const phase = (s, code) => s.page.getByText(labels[code], { exact: true }).locator('..').locator('..')
const card = (s, measurement) => s.page.locator('.MuiPaper-root').filter({ has: s.page.getByText(`${measurement.pair_id} · 操作人 ${descriptor.users.tech_a.full_name}`, { exact: true }) }).filter({ has: s.page.getByText(`版本 ${measurement.revision} · 当前`, { exact: true }) }).last()
async function times(dialog, values, reference) {
  for (const [label, value] of Object.entries(values)) {
    await dialog.getByLabel(`${label}（分钟）`, { exact: true }).fill(value)
    if (value !== '') await dialog.getByLabel(`${label}实测依据`, { exact: true }).fill(`${reference} · ${label}`)
  }
}
async function stepAttempt(s, code, options = {}) {
  await phase(s, code).getByRole('button', { name: '登记本步工作', exact: true }).click()
  const dialog = s.page.getByRole('dialog')
  await dialog.getByRole('heading', { name: '记录一次实际尝试', exact: true }).waitFor()
  assert.equal(await dialog.getByRole('textbox', { name: /^配对名称/ }).inputValue(), `configuration:${code}`)
  if (options.suffix) await dialog.getByRole('textbox', { name: /^配对名称/ }).fill(`configuration:${code}:${options.suffix}`)
  const inputMode = dialog.getByRole('combobox', { name: /^共用资料依据/ })
  if (!(await inputMode.innerText()).includes('选择本机资料计算摘要')) await select(s, '共用资料依据', '选择本机资料计算摘要', dialog)
  await dialog.locator('input[type="file"]').setInputFiles(inputPath)
  await dialog.getByText(`SHA256：${inputSha}`, { exact: true }).waitFor()
  if (options.status) await select(s, '实际结果', { failed: '失败', refused: '拒答', not_run: '未执行' }[options.status], dialog)
  if (options.status === 'failed') await select(s, '完成方法', '使用智眸工笔', dialog)
  if (!options.unknown) await times(dialog, { 主动工作: '1', 被动等待: '0', 人工复核: '0', 返工: '0', ...(options.times || {}) }, `合成E03 ${code}实际记录`)
  if (options.cost !== undefined) {
    await dialog.getByLabel('实际费用声明（未知留空）', { exact: true }).fill(options.cost)
    await dialog.getByLabel('账单币种', { exact: true }).fill(options.currency)
    await dialog.getByLabel('实际账单引用（可空）', { exact: true }).fill(`SYNTHETIC-E03-${code}-${options.suffix || 'first'}`)
  }
  await dialog.getByLabel('实际操作与失败说明', { exact: true }).fill(`合成E03九阶段验收：${labels[code]}；此记录不证明真实实施成效。`)
  const saved = await submitted(s, `/studies/${state.target.id}/measurements`, () => dialog.getByRole('button', { name: '保存实际尝试', exact: true }).click())
  await dialog.waitFor({ state: 'hidden' }); await ready(s)
  assert.equal(saved.project_id, projectB.id); assert.equal(saved.study_id, state.target.id)
  assert.equal(saved.operator_id, descriptor.users.tech_a.id); assert.equal(saved.source_kind, 'synthetic')
  assert.equal(saved.pair_id, `configuration:${code}${options.suffix ? `:${options.suffix}` : ''}`)
  assert.equal(saved.input_sha256, inputSha)
  if (options.unknown) for (const field of ['active_minutes', 'wait_minutes', 'review_minutes', 'rework_minutes', 'actual_cost']) assert.equal(saved[field], null)
  return saved
}
async function noOverflow(s) {
  const size = await s.page.evaluate(() => ({ width: innerWidth, body: document.body.scrollWidth, html: document.documentElement.scrollWidth }))
  assert.ok(size.body <= size.width + 1 && size.html <= size.width + 1, `390/App overflow: ${JSON.stringify(size)}`)
}
async function logout(s) {
  const documents = s.documentLoads
  await s.page.getByRole('button', { name: '打开用户菜单', exact: true }).click()
  await s.page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
  await s.page.getByRole('textbox', { name: '用户名', exact: true }).waitFor()
  // Browser Back uses the real SPA history. The auth guard records the effects
  // route for LoginPage; no full navigation destroys the held old JS request.
  await s.page.goBack()
  await s.page.getByRole('textbox', { name: '用户名', exact: true }).waitFor()
  assert.equal(s.documentLoads, documents, 'Account counterexample must preserve the original App document')
}
async function run(name, role, work, options = {}) {
  if (focused && !['01', '17'].includes(name.slice(0, 2))) return
  let s
  const started = Date.now(), item = { name, role, width: options.phone ? 390 : 1440, passed: false }
  try {
    s = await session(role, { ...options, onCreated: value => { s = value } })
    await work(s)
    assert.deepEqual(s.errors, []); assert.deepEqual(s.unexpected, [])
    await s.page.screenshot({ path: path.join(out, `${name}.png`), fullPage: true })
    item.passed = true
  } catch (error) {
    item.error = error.stack || String(error)
    if (s) try { await s.page.screenshot({ path: path.join(out, `${name}-FAILED.png`), fullPage: true }) } catch { /* preserve real failure */ }
  } finally {
    if (s) { s.release.resolve(); await s.context.close() }
    item.duration_ms = Date.now() - started; results.cases.push(item)
    fs.writeFileSync(path.join(out, 'summary.json'), JSON.stringify(results, null, 2))
    process.stdout.write(`${item.passed ? 'PASS' : 'FAIL'} ${name}${item.error ? `: ${item.error.split('\n')[0]}` : ''}\n`)
  }
}

try {
  const receiver = await fetch(`${apiOrigin}/_isolated/effect-reuse`, { redirect: 'error', signal: AbortSignal.timeout(10000) })
  assert.equal(receiver.status, 200)
  const marker = await receiver.json()
  assert.equal(marker.scope, descriptor.scope); assert.equal(marker.pid, descriptor.pid); assert.equal(path.resolve(marker.run_root), runRoot)
  const proxyResponse = await fetch(`${uiOrigin.origin}/_isolated/ui-effect-proxy`, { redirect: 'error', signal: AbortSignal.timeout(10000) })
  assert.equal(proxyResponse.status, 200)
  const proxy = await proxyResponse.json()
  assert.equal(proxy.scope, 'owned synthetic native effect upload proxy')
  assert.equal(proxy.api_origin, apiOrigin); assert.equal(proxy.ui_origin, uiOrigin.origin); assert.equal(proxy.api_pid, descriptor.pid)
  assert.equal(path.resolve(proxy.run_root), runRoot); assert.equal(proxy.env_dir, false); assert.equal(proxy.fallback, false)
  assert.ok(Number.isInteger(proxy.proxy_pid) && proxy.proxy_pid > 0)
  markerVerified = true; results.marker = marker; results.proxy_marker = proxy
  browser = await chromium.launch()

  await run('01-source-controlled-template-created-and-edited-through-ui', 'tech_a', async s => {
    await s.page.getByRole('button', { name: '新建使用研究', exact: true }).click()
    const dialog = s.page.getByRole('dialog')
    await dialog.getByRole('textbox', { name: /^研究名称/ }).fill(sourceTitle)
    await select(s, '测量工作', '项目配置', dialog)
    await select(s, '资料来源性质', '合成', dialog)
    await dialog.getByRole('combobox', { name: /^实际参与人员/ }).click()
    for (const role of ['tech_a', 'manager_a']) await s.page.getByRole('option', { name: descriptor.users[role].full_name, exact: true }).click()
    await s.page.keyboard.press('Escape')
    await dialog.getByRole('textbox', { name: /^测量步骤（每行一步）/ }).fill(codes.map(code => `${labels[code]}：实际操作、计时与独立检查`).join('\n'))
    await dialog.getByRole('textbox', { name: /^相同质量条件（每行一条）/ }).fill(quality.join('\n'))
    await dialog.getByRole('checkbox', { name: '建立可复用配置模板', exact: true }).check()
    await portable(s, dialog, 'dictionary', 'empty')
    for (const [code, value] of [['p6_source', 'xer'], ['ai', 'joint_image_p6_review'], ['report_template', 'weekly'], ['backup', 'manual_private_backup'], ['restore', 'isolated_validation'], ['trial', 'paired_observation']]) await portable(s, dialog, code, value)
    await dialog.getByLabel('测量开始日期（可不填）', { exact: true }).fill('2026-10-01')
    await dialog.getByLabel('测量结束日期（可不填）', { exact: true }).fill('2026-10-31')
    for (const [label, value] of [['软件版本（未知可空）', 'synthetic-source-git'], ['数据库版本（未知可空）', 'synthetic-source-044'], ['实际模型版本（未知可空）', 'synthetic-no-model-call'], ['提示版本（未知可空）', 'synthetic-source-prompt']]) await dialog.getByLabel(label, { exact: true }).fill(value)
    state.source = await submitted(s, '/studies', () => dialog.getByRole('button', { name: '保存草稿', exact: true }).click())
    await dialog.waitFor({ state: 'hidden' }); await ready(s)
    assert.equal(state.source.purpose, 'configuration'); assert.equal(state.source.source_kind, 'synthetic')
    assert.equal(state.source.protocol.portable_template.schema_version, 1)
    assert.equal(state.source.protocol.portable_template.configuration.dictionary, 'empty')
    await s.page.getByRole('button', { name: '编辑协议草稿', exact: true }).click()
    const edit = s.page.getByRole('dialog')
    await portable(s, edit, 'dictionary', 'civil_basics'); await portable(s, edit, 'p6_source', 'xlsx')
    // Exercise the finite unit multiselect through actual options, not protocol JSON injection.
    await edit.locator('#portable-units').click(); await s.page.locator('[role="option"][data-value="kg"]').click(); await s.page.keyboard.press('Escape')
    state.source = await submitted(s, `/studies/${state.source.id}`, () => edit.getByRole('button', { name: '保存草稿', exact: true }).click())
    await edit.waitFor({ state: 'hidden' }); await ready(s)
    assert.equal(state.source.protocol.portable_template.configuration.dictionary, 'civil_basics')
    assert.equal(state.source.protocol.portable_template.configuration.p6_source, 'xlsx')
    assert.ok(state.source.protocol.portable_template.configuration.units.includes('kg'))
    assert.equal(state.source.status, 'draft')
    results.api_readbacks.push({ kind: 'actual-ui-created-edited-controlled-source', study: await readStudy(s.role, projectA.id, state.source.id) })
  })
  await run('02-source-manager-freezes-actual-controlled-protocol', 'manager_a', async s => {
    await sourceWorkspace(s)
    state.source = await submitted(s, `/studies/${state.source.id}/freeze`, () => s.page.getByRole('button', { name: '冻结协议，开始采集', exact: true }).click())
    await ready(s)
    assert.equal(state.source.status, 'frozen'); assert.equal(state.source.frozen_by, descriptor.users.manager_a.id)
    assert.equal(state.source.protocol.portable_template.configuration.ai, 'joint_image_p6_review')
  })
  await run('03-real-preview-explicit-kind-copy-reset-and-no-automatic-switch', 'tech_a', async s => {
    await sourceWorkspace(s)
    const { dialog, preview } = await openReuse(s)
    assert.equal(preview.available, true); assert.equal(preview.implementation_steps.length, 9)
    assert.equal(preview.configuration_applied, false); assert.equal(preview.records_copied, false)
    for (const code of codes) await dialog.getByText(labels[code], { exact: true }).waitFor()
    assert.equal(await selectedValue(dialog.getByRole('combobox', { name: /^目标资料来源性质/ })), '')
    await dialog.getByLabel('目标研究名称', { exact: false }).fill(targetTitle)
    assert.equal(await dialog.getByRole('button', { name: '创建目标项目草稿', exact: true }).isEnabled(), false)
    await select(s, '目标资料来源性质', '合成', dialog)
    const before = s.writes.filter(write => write.path.endsWith('/reuse')).length
    const studiesBefore = await ownedApi(s.role, projectB.id, '/studies')
    state.target = await submitted(s, `/studies/${state.source.id}/reuse`, () => dialog.getByRole('button', { name: '创建目标项目草稿', exact: true }).dblclick())
    assertReset(state.target, preview)
    await dialog.waitFor({ state: 'hidden' }); await ready(s)
    assert.equal(s.writes.filter(write => write.path.endsWith('/reuse')).length, before + 1)
    assert.equal((await ownedApi(s.role, projectB.id, '/studies')).length, studiesBefore.length + 1, 'Actual adjacent UI clicks must create only one target')
    await s.page.getByRole('combobox').filter({ hasText: projectA.name }).waitFor()
    await s.page.getByRole('button', { name: '前往目标项目完善协议', exact: true }).waitFor()
    assert.deepEqual(await readQueue(s.role, projectB.id, state.target.id), [])
    await s.page.getByRole('button', { name: '前往目标项目完善协议', exact: true }).click()
    await ready(s); await chooseStudy(s, state.target)
    await s.page.getByRole('combobox').filter({ hasText: projectB.name }).waitFor()
    results.api_readbacks.push({ kind: 'actual-ui-copy-is-reset-draft-only', preview, created: state.target })
  })
  await run('04-actual-source-cas-conflict-preserves-draft-and-repreview-recovers', 'tech_a', async s => {
    await sourceWorkspace(s)
    const { dialog, preview } = await openReuse(s)
    await dialog.getByLabel('目标研究名称', { exact: false }).fill(conflictTitle)
    await select(s, '目标资料来源性质', '合成', dialog)
    const before = await ownedApi(s.role, projectB.id, '/studies')
    const other = await session('manager_a')
    try {
      await sourceWorkspace(other)
      state.source = await submitted(other, `/studies/${state.source.id}/close`, () => other.page.getByRole('button', { name: '结束采集', exact: true }).click().then(async () => {
        await other.page.getByRole('dialog').getByRole('button', { name: '确认结束', exact: true }).click()
      }))
      await ready(other)
      assert.equal(state.source.status, 'closed'); assert.equal(state.source.version, preview.source_version + 1)
      assert.deepEqual(other.errors, []); assert.deepEqual(other.unexpected, [])
    } finally { other.release.resolve(); await other.context.close() }
    await submitted(s, `/studies/${state.source.id}/reuse`, () => dialog.getByRole('button', { name: '创建目标项目草稿', exact: true }).click(), 409)
    await dialog.getByText(/来源版本或模板已变化/).waitFor()
    assert.equal(await dialog.getByLabel('目标研究名称', { exact: false }).inputValue(), conflictTitle)
    assert.equal(await selectedValue(dialog.getByRole('combobox', { name: /^目标资料来源性质/ })), 'synthetic')
    assert.equal((await ownedApi(s.role, projectB.id, '/studies')).length, before.length)
    const pending = s.page.waitForResponse(response => new URL(response.url()).pathname.endsWith('/reuse-preview'))
    await dialog.getByRole('button', { name: '重新预览来源模板', exact: true }).click()
    const refreshed = (await (await pending).json()).data
    assert.equal(refreshed.source_version, state.source.version)
    await eventually(() => dialog.getByRole('button', { name: '创建目标项目草稿', exact: true }).isEnabled(), 'Repreview must reenable valid preserved draft')
    state.recoveredCopy = await submitted(s, `/studies/${state.source.id}/reuse`, () => dialog.getByRole('button', { name: '创建目标项目草稿', exact: true }).click())
    assertReset(state.recoveredCopy, refreshed)
    await dialog.waitFor({ state: 'hidden' })
    results.api_readbacks.push({ kind: 'real-source-version-conflict-and-ui-recovery', old_source_version: preview.source_version, created: state.recoveredCopy })
  })
  await run('05-explicit-target-navigation-and-target-only-people-task-versions', 'tech_a', async s => {
    await sourceWorkspace(s)
    // The prior case exercised the explicit success navigation; now choose that target through the actual project UI.
    await targetWorkspace(s)
    await s.page.getByRole('button', { name: '编辑协议草稿', exact: true }).click()
    const dialog = s.page.getByRole('dialog')
    assert.equal(await selectedValue(dialog.getByRole('combobox', { name: /^关联施工任务/ })), '')
    assert.equal(await selectedValue(dialog.getByRole('combobox', { name: /^实际参与人员/ })), '')
    assert.equal(await dialog.getByLabel('软件版本（未知可空）', { exact: true }).inputValue(), '')
    await dialog.getByRole('combobox', { name: /^实际参与人员/ }).click()
    for (const role of ['tech_a', 'manager_a']) await s.page.getByRole('option', { name: descriptor.users[role].full_name, exact: true }).click()
    await s.page.keyboard.press('Escape')
    const targetTask = descriptor.tasks?.find(task => task.project_id === projectB.id) || descriptor.tasks?.[1]
    if (targetTask) await select(s, '关联施工任务', new RegExp(escaped(targetTask.name)), dialog)
    for (const [label, value] of [['软件版本（未知可空）', 'synthetic-target-git'], ['数据库版本（未知可空）', 'synthetic-target-044'], ['实际模型版本（未知可空）', 'synthetic-target-no-model'], ['提示版本（未知可空）', 'synthetic-target-prompt']]) await dialog.getByLabel(label, { exact: true }).fill(value)
    const saved = await submitted(s, `/studies/${state.target.id}`, () => dialog.getByRole('button', { name: '保存草稿', exact: true }).click())
    await dialog.waitFor({ state: 'hidden' }); await ready(s)
    assert.deepEqual(saved.participant_ids.sort(), [descriptor.users.tech_a.id, descriptor.users.manager_a.id].sort())
    assert.equal(saved.git_version, 'synthetic-target-git'); assert.equal(saved.model_version, 'synthetic-target-no-model')
    if (targetTask) assert.equal(saved.work_task_id, targetTask.id)
    assert.deepEqual(saved.protocol.portable_template, state.target.protocol.portable_template)
    assert.equal(saved.protocol.independent_order_control, false)
    state.target = saved
  })
  await run('06-target-manager-freezes-and-all-nine-plan-rows-remain-unrecorded', 'manager_a', async s => {
    await targetWorkspace(s)
    state.target = await submitted(s, `/studies/${state.target.id}/freeze`, () => s.page.getByRole('button', { name: '冻结协议，开始采集', exact: true }).click())
    await ready(s)
    assert.equal(state.target.status, 'frozen'); assert.equal(state.target.source_kind, 'synthetic')
    for (const code of codes) {
      assert.ok((await phase(s, code).innerText()).includes('全部尝试 0'))
      assert.ok((await phase(s, code).innerText()).includes('尚无记录'))
    }
  })
  await run('07-all-nine-step-ui-attempts-retain-zero-unknown-and-currencies', 'tech_a', async s => {
    await targetWorkspace(s)
    const options = {
      dictionary: { cost: '0', currency: 'USD', times: { 主动工作: '0' } }, units: { cost: '12.345678', currency: 'NGN' },
      p6_source: { unknown: true }, roles: {}, ai: { status: 'failed', unknown: true },
      report_template: { cost: '2', currency: 'USD' }, backup: {}, restore: { cost: '0', currency: 'NGN' }, trial: { status: 'not_run', unknown: true },
    }
    for (const code of codes) state.steps.set(code, await stepAttempt(s, code, options[code]))
    const queue = await readQueue(s.role, projectB.id, state.target.id)
    assert.equal(queue.length, 9); assert.ok(codes.every(code => queue.some(row => row.pair_id === `configuration:${code}`)))
    assert.equal(state.steps.get('dictionary').active_minutes, '0'); assert.equal(state.steps.get('dictionary').actual_cost, '0')
    assert.equal(state.steps.get('p6_source').active_minutes, null); assert.equal(state.steps.get('p6_source').actual_cost, null)
    assert.ok((await phase(s, 'dictionary').innerText()).includes('USD 0'))
    assert.ok((await phase(s, 'p6_source').innerText()).includes('全部 1 条未知'))
    results.api_readbacks.push({ kind: 'actual-ui-nine-stage-full-queue', queue })
  })
  await run('08-retry-refusal-and-not-run-stay-in-the-phase-denominator', 'tech_a', async s => {
    await targetWorkspace(s)
    for (const options of [{ suffix: 'retry-refused', status: 'refused', unknown: true }, { suffix: 'retry-not-run', status: 'not_run', unknown: true }, { suffix: 'retry-completed', cost: '3', currency: 'NGN' }]) state.extra.push(await stepAttempt(s, 'ai', options))
    const text = await phase(s, 'ai').innerText()
    assert.ok(text.includes('全部尝试 4')); assert.ok(text.includes('失败 1 · 拒答 1 · 未执行 1'))
    const summary = await readSummary(s.role, projectB.id, state.target.id)
    assert.equal(summary.queue_count, 12); assert.equal(summary.all_revision_count, 12)
    assert.equal(summary.source_groups.synthetic.statuses.failed, 1); assert.equal(summary.source_groups.synthetic.statuses.refused, 1); assert.equal(summary.source_groups.synthetic.statuses.not_run, 2)
    assert.deepEqual(summary.declared_amounts_by_currency, { NGN: '15.345678', USD: '2' })
    assert.equal(summary.strict_savings_percent, null); assert.equal(summary.verified_actual_cost, null)
    results.api_readbacks.push({ kind: 'full-failure-denominator-and-decimal-currencies', summary })
  })
  await run('09-independent-manager-reviews-every-frozen-condition', 'manager_a', async s => {
    await targetWorkspace(s)
    const measurement = state.steps.get('dictionary')
    await card(s, measurement).getByRole('button', { name: '独立质量复核', exact: true }).click()
    const dialog = s.page.getByRole('dialog')
    await select(s, '总体质量结论', '质量条件全部通过', dialog)
    const before = s.writes.length
    await dialog.getByRole('button', { name: '保存独立复核', exact: true }).click()
    await dialog.getByText('只有逐条确认全部冻结质量条件通过，才能记录“全部通过”。', { exact: true }).waitFor()
    assert.equal(s.writes.length, before)
    for (let index = 0; index < state.target.quality_criteria.length; index++) await select(s, `条件${index + 1}结论`, '通过', dialog)
    await dialog.getByLabel('复核依据引用（可空）', { exact: true }).fill('合成E03字典步骤实际输入与检查记录')
    const saved = await submitted(s, `/studies/${state.target.id}/measurements/${measurement.id}/reviews`, () => dialog.getByRole('button', { name: '保存独立复核', exact: true }).click())
    await dialog.waitFor({ state: 'hidden' }); await ready(s)
    assert.equal(saved.reviewed_by, descriptor.users.manager_a.id); assert.equal(saved.measurement_sha256, measurement.measurement_sha256)
    assert.notEqual(saved.reviewed_by, measurement.operator_id)
    assert.ok((await phase(s, 'dictionary').innerText()).includes('独立通过 1'))
  })
  await run('10-append-revision-keeps-old-review-without-inheriting-it', 'tech_a', async s => {
    await targetWorkspace(s)
    const old = state.steps.get('dictionary')
    await card(s, old).getByRole('button', { name: '追加修订', exact: true }).click()
    const dialog = s.page.getByRole('dialog')
    await times(dialog, { 主动工作: '2' }, '合成E03修订依据')
    const revised = await submitted(s, `/studies/${state.target.id}/measurements/${old.id}/revisions`, () => dialog.getByRole('button', { name: '追加修订记录', exact: true }).click())
    await dialog.waitFor({ state: 'hidden' }); await ready(s)
    const queue = await readQueue(s.role, projectB.id, state.target.id)
    const storedOld = queue.find(row => row.id === old.id), storedNew = queue.find(row => row.id === revised.id)
    assert.equal(storedOld.current_revision, false); assert.equal(storedOld.quality_review.quality_result, 'accepted')
    assert.equal(storedNew.current_revision, true); assert.equal(storedNew.quality_review, null); assert.deepEqual(storedNew.all_reviews, [])
    assert.equal(queue.length, 13); assert.equal(queue.filter(row => row.current_revision).length, 12)
    assert.ok((await phase(s, 'dictionary').innerText()).includes('全部尝试 1 · 含修订 2'))
    assert.ok((await phase(s, 'dictionary').innerText()).includes('独立通过 0'))
    await phase(s, 'dictionary').getByText('查看本步全部记录（含修订 2 条）', { exact: true }).click()
    await phase(s, 'dictionary').getByText(/历史，不沿用通过结论/).waitFor()
    state.originalDictionary = old; state.steps.set('dictionary', revised)
    results.api_readbacks.push({ kind: 'exact-revision-old-quality-not-inherited', old: storedOld, current: storedNew })
  })
  await run('11-documenter-sees-complete-nine-stage-records-and-disabled-write-controls', 'documenter', async s => {
    await targetWorkspace(s)
    for (const code of codes) assert.equal(await phase(s, code).getByRole('button', { name: '登记本步工作', exact: true }).isEnabled(), false)
    for (const name of ['新建使用研究', '记录实际尝试', '追加修订', '独立质量复核']) assert.equal(await s.page.getByRole('button', { name, exact: true }).count(), 0)
    assert.ok((await phase(s, 'ai').innerText()).includes('全部尝试 4'))
    assert.ok((await phase(s, 'ai').innerText()).includes('失败 1 · 拒答 1 · 未执行 1'))
    const queue = await readQueue(s.role, projectB.id, state.target.id)
    assert.equal(queue.length, 13); assert.ok(queue.some(row => row.attempt_status === 'failed'))
  })
  await run('12-mobile-390-nine-stage-form-and-reuse-preview-have-no-overflow', 'tech_a', async s => {
    await targetWorkspace(s); await noOverflow(s)
    await phase(s, 'dictionary').scrollIntoViewIfNeeded()
    await s.page.screenshot({ path: path.join(out, '12-mobile-390-phases-top-viewport.png'), fullPage: false })
    await phase(s, 'ai').scrollIntoViewIfNeeded()
    await s.page.screenshot({ path: path.join(out, '12-mobile-390-phases-middle-viewport.png'), fullPage: false })
    await phase(s, 'trial').getByRole('button', { name: '登记本步工作', exact: true }).click()
    const dialog = s.page.getByRole('dialog')
    assert.equal(await dialog.getByRole('textbox', { name: /^配对名称/ }).inputValue(), 'configuration:trial')
    await noOverflow(s); await dialog.getByRole('button', { name: '取消', exact: true }).click()
    await sourceWorkspace(s)
    const reuse = await openReuse(s)
    for (const code of codes) await reuse.dialog.getByText(labels[code], { exact: true }).waitFor()
    await noOverflow(s); await reuse.dialog.getByRole('button', { name: '取消', exact: true }).click()
  }, { phone: true })
  await run('13-cancel-copy-draft-then-switch-project-clears-it', 'tech_a', async s => {
    await sourceWorkspace(s)
    const { dialog } = await openReuse(s)
    const title = '不可跨项目残留的复用草稿'
    await dialog.getByLabel('目标研究名称', { exact: false }).fill(title)
    await dialog.getByRole('button', { name: '取消', exact: true }).click()
    await targetWorkspace(s)
    assert.equal(await s.page.getByRole('dialog').count(), 0); assert.equal(await s.page.getByText(title, { exact: true }).count(), 0)
    await sourceWorkspace(s)
    const fresh = await openReuse(s)
    assert.equal(await fresh.dialog.getByLabel('目标研究名称', { exact: false }).inputValue(), '')
    assert.equal(await selectedValue(fresh.dialog.getByRole('combobox', { name: /^目标资料来源性质/ })), '')
    await fresh.dialog.getByRole('button', { name: '取消', exact: true }).click()
  })
  await run('14-real-late-source-response-cannot-enter-target-project', 'manager_a', async s => {
    await bounded(s.arrived.promise, 'Source owned summary was not actually held')
    await s.page.getByRole('combobox').filter({ hasText: projectA.name }).click()
    await s.page.getByRole('option', { name: projectB.name, exact: true }).click()
    await ready(s); await chooseStudy(s, state.target)
    s.release.resolve()
    await eventually(() => s.delivered === 1, 'Real old project response was not released')
    await delay(150)
    assert.equal(await s.page.getByText(sourceTitle, { exact: true }).count(), 0)
    await s.page.getByText(targetTitle, { exact: true }).waitFor()
    assert.ok((await phase(s, 'ai').innerText()).includes('全部尝试 4'))
  }, { deferReady: true, hold: url => url.pathname === `/api/v1/effects/studies/${state.source?.id}/summary` && url.searchParams.get('project_id') === projectA.id })
  await run('15-real-account-switch-rejects-old-held-target-snapshot', 'tech_a', async s => {
    // Hold only the older target summary; rows are returned by the actual API before the new review.
    await switchProject(s, projectB, false)
    const selection = chooseStudy(s, state.target).catch(() => undefined)
    await bounded(s.arrived.promise, 'Target owned summary was not actually held')
    const reviewed = await concurrentReview(state.steps.get('units'))
    results.api_readbacks.push({ kind: 'explicit-synthetic-late-account-counterexample-only', study_version: reviewed.study_version })
    await logout(s); await login(s, 'documenter'); await ready(s)
    await targetWorkspace(s)
    assert.ok((await phase(s, 'units').innerText()).includes('独立通过 1'))
    s.release.resolve(); await eventually(() => s.delivered === 1, 'Old authenticated real snapshot was not returned after logout/login')
    await selection; await delay(150)
    assert.ok((await phase(s, 'units').innerText()).includes('独立通过 1'))
    assert.equal(await s.page.getByRole('button', { name: '记录实际尝试', exact: true }).count(), 0)
    for (const code of codes) assert.equal(await phase(s, code).getByRole('button', { name: '登记本步工作', exact: true }).isEnabled(), false)
    assert.equal(await s.page.getByRole('dialog').count(), 0)
  }, { hold: url => url.pathname === `/api/v1/effects/studies/${state.target?.id}/summary` && url.searchParams.get('project_id') === projectB.id })
  await run('16-no-portable-template-explains-unavailable-and-never-copies-legacy-json', 'manager_a', async s => {
    await switchProject(s, projectA)
    await s.page.getByRole('button', { name: '新建使用研究', exact: true }).click()
    const dialog = s.page.getByRole('dialog')
    await dialog.getByRole('textbox', { name: /^研究名称/ }).fill(`${sourceTitle}·无便携模板`)
    await select(s, '测量工作', '日报编制', dialog); await select(s, '资料来源性质', '合成', dialog)
    await dialog.getByRole('combobox', { name: /^实际参与人员/ }).click()
    await s.page.getByRole('option', { name: descriptor.users.manager_a.full_name, exact: true }).click(); await s.page.keyboard.press('Escape')
    await dialog.getByRole('textbox', { name: /^测量步骤（每行一步）/ }).fill('合成旧协议，不含便携配置模板')
    await dialog.getByRole('textbox', { name: /^相同质量条件（每行一条）/ }).fill('输入出处可核对')
    let legacy = await submitted(s, '/studies', () => dialog.getByRole('button', { name: '保存草稿', exact: true }).click())
    await dialog.waitFor({ state: 'hidden' }); await ready(s)
    legacy = await submitted(s, `/studies/${legacy.id}/freeze`, () => s.page.getByRole('button', { name: '冻结协议，开始采集', exact: true }).click())
    await ready(s)
    const { dialog: reuse, preview } = await openReuse(s, legacy)
    assert.equal(preview.available, false); assert.equal(preview.portable_template, null); assert.deepEqual(preview.implementation_steps, [])
    await reuse.getByText(/来源没有有效的受控便携模板/).waitFor()
    assert.equal(await reuse.getByRole('button', { name: '创建目标项目草稿', exact: true }).isEnabled(), false)
    assert.equal(s.writes.filter(write => write.path.endsWith('/reuse')).length, 0)
    await reuse.getByRole('button', { name: '取消', exact: true }).click()
  })
  await run('17-edited-copied-template-derived-steps-and-json-export-stay-consistent', 'tech_a', async s => {
    await sourceWorkspace(s)
    const currentSource = await readStudy(s.role, projectA.id, state.source.id)
    if (currentSource.status === 'draft') {
      // Focused 01,17 still freezes the source through a real independent manager UI.
      const manager = await session('manager_a')
      try {
        await sourceWorkspace(manager)
        state.source = await submitted(manager, `/studies/${state.source.id}/freeze`, () => manager.page.getByRole('button', { name: '冻结协议，开始采集', exact: true }).click())
        await ready(manager)
        assert.equal(state.source.status, 'frozen'); assert.equal(state.source.frozen_by, descriptor.users.manager_a.id)
        assert.deepEqual(manager.errors, []); assert.deepEqual(manager.unexpected, [])
      } finally { manager.release.resolve(); await manager.context.close() }
      await s.page.getByRole('button', { name: '刷新', exact: true }).click(); await ready(s)
      await chooseStudy(s, state.source)
    }
    const { dialog: reuse, preview } = await openReuse(s)
    assert.equal(preview.portable_template.configuration.dictionary, 'civil_basics')
    assert.equal(preview.portable_template.configuration.p6_source, 'xlsx')
    const title = `${sourceTitle}·目标编辑衍生一致性`
    await reuse.getByLabel('目标研究名称', { exact: false }).fill(title)
    await select(s, '目标资料来源性质', '合成', reuse)
    const copied = await submitted(s, `/studies/${state.source.id}/reuse`, () => reuse.getByRole('button', { name: '创建目标项目草稿', exact: true }).click())
    assertReset(copied, preview)
    await reuse.waitFor({ state: 'hidden' }); await ready(s)
    await s.page.getByRole('combobox').filter({ hasText: projectA.name }).waitFor()
    await s.page.getByRole('button', { name: '前往目标项目完善协议', exact: true }).click()
    await ready(s); await chooseStudy(s, copied)
    await s.page.getByRole('button', { name: '编辑协议草稿', exact: true }).click()
    const edit = s.page.getByRole('dialog')
    await portable(s, edit, 'dictionary', 'empty')
    await portable(s, edit, 'p6_source', 'xer')
    await portable(s, edit, 'time_basis', 'activity_log')
    const edited = await submitted(s, `/studies/${copied.id}`, () => edit.getByRole('button', { name: '保存草稿', exact: true }).click())
    await edit.waitFor({ state: 'hidden' }); await ready(s)
    const stored = await readStudy(s.role, projectB.id, copied.id)
    assert.equal(stored.status, 'draft'); assert.equal(stored.version, copied.version + 1)
    assert.equal(stored.protocol.portable_template.configuration.dictionary, 'empty')
    assert.equal(stored.protocol.portable_template.configuration.p6_source, 'xer')
    assert.equal(stored.protocol.portable_template.time_basis, 'activity_log')
    assert.equal(stored.protocol.implementation_steps.length, 9)
    assert.deepEqual(stored.protocol.implementation_steps.map(step => step.step_code), codes)
    for (const step of stored.protocol.implementation_steps) {
      assert.equal(step.pair_id, `configuration:${step.step_code}`)
      assert.deepEqual(step.planned_option, stored.protocol.portable_template.configuration[step.step_code], `${step.step_code} must derive from the edited target choices`)
      assert.deepEqual(step.quality_codes, stored.protocol.portable_template.quality_codes)
      assert.equal(step.initial_state, 'unrecorded')
    }
    assert.equal(stored.protocol.measurement_contract.preferred_time_basis, 'activity_log')
    assert.equal(stored.protocol.measurement_contract.configuration_applied, false)
    assert.deepEqual(edited.protocol, stored.protocol)
    assert.deepEqual(await readQueue(s.role, projectB.id, copied.id), [], 'Editing a plan does not create actual implementation attempts')
    const downloadPromise = s.page.waitForEvent('download')
    await s.page.getByRole('button', { name: '导出完整JSON', exact: true }).click()
    const downloaded = await downloadPromise
    assert.equal(await downloaded.failure(), null)
    const jsonPath = path.join(out, '17-edited-configuration-study.json')
    await downloaded.saveAs(jsonPath)
    const exported = JSON.parse(fs.readFileSync(jsonPath, 'utf8'))
    assert.deepEqual(exported.summary.study.protocol, stored.protocol, 'Actual authenticated UI JSON export must agree with API readback')
    assert.equal(exported.summary.study.version, stored.version)
    assert.equal(exported.strict_effectiveness_claim, false); assert.deepEqual(exported.measurements, [])
    results.api_readbacks.push({ kind: 'actual-ui-edited-target-derived-plan-and-authenticated-json-export', study: stored, exported })
    await s.page.getByRole('button', { name: '编辑协议草稿', exact: true }).click()
    const disable = s.page.getByRole('dialog')
    await disable.getByRole('checkbox', { name: '建立可复用配置模板', exact: true }).uncheck()
    const removed = await submitted(s, `/studies/${copied.id}`, () => disable.getByRole('button', { name: '保存草稿', exact: true }).click())
    await disable.waitFor({ state: 'hidden' }); await ready(s)
    const noTemplate = await readStudy(s.role, projectB.id, copied.id)
    for (const field of ['portable_template', 'implementation_steps', 'measurement_contract']) {
      assert.equal(Object.hasOwn(removed.protocol, field), false, `Disabled template must remove ${field}`)
      assert.equal(Object.hasOwn(noTemplate.protocol, field), false, `Readback must not retain ${field}`)
    }
    assert.equal(noTemplate.status, 'draft')
    await s.page.getByText(/本研究没有有效的受控配置模板/).waitFor()
    assert.equal(await s.page.getByRole('button', { name: '登记本步工作', exact: true }).count(), 0)
    results.api_readbacks.push({ kind: 'actual-ui-disabled-template-removes-derived-plan', study: noTemplate })
  })
  assert.deepEqual(results.unexpected, []); assert.deepEqual(results.page_errors, [])
  assert.ok(results.requests.some(request => request.path.endsWith('/reuse-preview') && request.status === 200))
  if (!focused) assert.ok(results.requests.some(request => request.path.endsWith('/reuse') && request.status === 409))
  assert.equal(results.requests.filter(request => request.path.endsWith('/reuse') && request.status === 200).length, focused ? 1 : 3)
  assert.equal(results.cases.length, focused ? 2 : 17, 'Default acceptance must execute all 17 cases')
} catch (error) {
  results.fatal_error = error.stack || String(error); process.exitCode = 1
} finally {
  if (browser) await browser.close()
  results.finished_at = new Date().toISOString(); results.out = out
  results.passed = results.cases.filter(item => item.passed).length; results.total = results.cases.length
  fs.writeFileSync(path.join(out, 'summary.json'), JSON.stringify(results, null, 2))
  process.stdout.write(JSON.stringify({ passed: results.passed, total: results.total, fatal: results.fatal_error?.split('\n')[0] || null, out }) + '\n')
}
if (results.fatal_error || results.cases.some(item => !item.passed) || results.unexpected.length || results.page_errors.length) process.exitCode = 1
