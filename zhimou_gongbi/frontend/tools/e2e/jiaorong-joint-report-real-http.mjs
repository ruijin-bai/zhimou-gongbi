/** R08: compact UX plus the accepted R07 actual UI/API and provider protocol gates.
 * No service is started, no dotenv/authentication is injected, and no business
 * response is mocked. The caller supplies the isolated App and Vite proxy.
 */
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFile, writeFile, mkdir, realpath } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const frontend = fileURLToPath(new URL('../../', import.meta.url))
const repository = path.resolve(frontend, '../..')
const base = process.env.ZHIMOU_R07_UI_BASE || ''
assert.match(base, /^http:\/\/127\.0\.0\.1:[1-9][0-9]{1,4}$/)
assert.ok(Number(new URL(base).port) <= 65535 && ![3000, 8000, 8001].includes(Number(new URL(base).port)))
const runtime = await realpath(path.join(repository, '.runtime'))
const fixturePath = await realpath(process.env.ZHIMOU_R07_FIXTURE || '__missing_owned_fixture__')
const ownedRoot = path.dirname(fixturePath)
assert.equal(path.dirname(ownedRoot), runtime)
assert.match(path.basename(ownedRoot), /^mainline-pg-[A-Za-z0-9-]+$/)
assert.equal(path.basename(fixturePath), 'r07-fixture.json')
const fixtureBytes = await readFile(fixturePath), fixture = JSON.parse(fixtureBytes)
assert.equal(fixture.schema_version, 'r07_joint_report_fixture_v1')
assert.equal(fixture.owned, true); assert.equal(fixture.synthetic, true)
assert.equal(await realpath(fixture.owned_root), ownedRoot)
assert.equal(fixture.provider.kind, 'controlled_loopback_http')
assert.equal(fixture.provider.ai_provider, 'jiaorong')
assert.equal(fixture.provider.model_protocol, 'synthetic-selected-jiaorong-model')
const ids = { project: fixture.project.id, workpoint: fixture.workpoint.id, work_task: fixture.work_task.id,
  daily_log: fixture.daily_log.id, report: fixture.weekly_report.id, image_ids: fixture.images.map(image => image.id) }
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
for (const name of ['project', 'workpoint', 'work_task', 'daily_log', 'report']) assert.match(ids[name], uuid)
assert.equal(ids.image_ids.length, 2); for (const id of ids.image_ids) assert.match(id, uuid)
assert.equal(fixture.accounts.author.role, 'technician'); assert.equal(fixture.accounts.manager.role, 'manager')
assert.notEqual(fixture.accounts.author.id, fixture.accounts.manager.id)
const sha = value => createHash('sha256').update(value).digest('hex')
const escape = value => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
const secrets = new RegExp([fixture.accounts.author.password, fixture.accounts.manager.password, fixture.provider.key].filter(Boolean).map(escape).join('|'), 'g')
const safe = value => String(value).replace(secrets, '[synthetic-secret-redacted]').replace(/eyJ[A-Za-z0-9_.-]+/g, '[token-redacted]').replace(/Bearer\s+\S+/gi, 'Bearer [redacted]').slice(0, 2200)
const output = path.join(ownedRoot, `joint-report-ux-real-ui-${new Date().toISOString().replace(/[:.]/g, '-')}`)
await mkdir(output, { recursive: false }); assert.equal(await realpath(output), output)
const proof = { kind: 'synthetic_real_joint_report_ux_ui_http', status: 'running', frontend_origin: base, fixture_sha256: sha(fixtureBytes), ids,
  cases: [], screenshots: [], http: [], api_errors: [], browser_errors: [], external_requests: [], unexpected_mutations: [],
  original_invalidation_requested: process.env.ZHIMOU_R07_INVALIDATE_ORIGINAL === 'true',
  limitations: [
    'Accounts, PostgreSQL input rows and PNG originals belong exclusively to this owned synthetic run.',
    'The actual production provider uses a controlled loopback OpenAI-protocol HTTP receiver; no real model or semantic accuracy is tested.',
    'No business endpoint is mocked; all writes come from visible App controls, and independent programmatic requests are GET-only.',
    'AI findings, suggestions, explicit adoption and saved drafts are separate states; none proves site truth, approval or business benefit.',
    'When enabled, the final original-change case explicitly asks the controller to replace an owned synthetic PNG, not a user upload or production original.',
  ] }
const save = () => writeFile(path.join(output, 'result.json'), JSON.stringify(proof, null, 2) + '\n', 'utf8')
const sessions = []
let browser, current, joint, narrative, reportBefore
const labelValues = async (session, labels) => Object.fromEntries(await Promise.all(labels.map(async label => [label, await session.page.getByLabel(label, { exact: true }).inputValue()])))
let reportLabels = ['进展摘要', '人员投入', '机械投入', '材料使用', '问题汇总', '下周计划']
const field = (object, dotted) => dotted.split('.').reduce((value, key) => value == null ? undefined : value[key], object)
async function screenshot(session, name, width = 1440) {
  await session.page.setViewportSize({ width, height: width === 390 ? 844 : 1000 })
  await session.page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  const layout = await session.page.evaluate(() => ({ width: document.documentElement.clientWidth, document: document.documentElement.scrollWidth, body: document.body.scrollWidth, dialog: document.querySelector('[role="dialog"]')?.getBoundingClientRect().width || null }))
  const filename = `${session.role}-${name}-${width}.png`
  await session.page.screenshot({ path: path.join(output, filename), fullPage: true, animations: 'disabled' })
  proof.screenshots.push({ role: session.role, name, filename, layout })
  assert.ok(Math.max(layout.document, layout.body) <= layout.width + 1, `Horizontal page overflow: ${JSON.stringify(layout)}`)
  if (layout.dialog) assert.ok(layout.dialog <= layout.width + 1)
}
async function bothScreens(session, name) {
  await screenshot(session, name); await screenshot(session, name, 390)
  await session.page.setViewportSize({ width: 1440, height: 1000 })
}
async function runCase(name, task) {
  const start = Date.now()
  try { const details = await task(); proof.cases.push({ name, status: 'passed', elapsed_ms: Date.now() - start, ...(details || {}) }); console.log(`PASS ${name}`) }
  catch (error) {
    const record = { name, status: 'failed', error: safe(error.message), elapsed_ms: Date.now() - start }
    if (current) {
      const filename = `failure-${proof.cases.length + 1}-${current.role}.png`
      await current.page.screenshot({ path: path.join(output, filename), fullPage: true, animations: 'disabled' }).then(() => { record.screenshot = filename }).catch(() => {})
      record.page_text = safe(await current.page.locator('body').innerText().catch(() => ''))
    }
    proof.cases.push(record); console.error(`FAIL ${name}: ${safe(error.message).split('\n')[0]}`); throw error
  } finally { await save() }
}
async function session(role) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'zh-CN', timezoneId: 'UTC', serviceWorkers: 'block' })
  const value = { role, context, page: await context.newPage() }; sessions.push(value); current = value
  value.page.setDefaultTimeout(35000)
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url())
    if (url.origin !== base || /[?&](token|access_token|password|secret)=/i.test(url.search)) {
      proof.external_requests.push({ role, origin: url.origin, path: url.pathname, method: request.method() }); return route.abort('blockedbyclient')
    }
    await route.continue()
  })
  await context.routeWebSocket('**/*', socket => {
    const url = new URL(socket.url()), origin = new URL(base)
    if (url.protocol !== 'ws:' || url.hostname !== origin.hostname || url.port !== origin.port) {
      proof.external_requests.push({ role, origin: url.origin, path: url.pathname, method: 'WEBSOCKET' }); socket.close({ code: 1008, reason: 'Owned loopback only' }); return
    }
    socket.connectToServer()
  })
  value.page.on('pageerror', error => proof.browser_errors.push({ role, error: safe(error.message) }))
  value.page.on('requestfailed', request => {
    const url = new URL(request.url()), failure = request.failure()?.errorText || 'unknown'
    if (url.origin === base && url.pathname.startsWith('/api/') && !failure.includes('ERR_ABORTED')) proof.api_errors.push({ role, path: url.pathname, failure: safe(failure) })
  })
  value.page.on('response', response => {
    const request = response.request(), url = new URL(response.url())
    if (!url.pathname.startsWith('/api/')) return
    const record = { role, path: url.pathname, method: request.method(), status: response.status() }; proof.http.push(record)
    if (record.status >= 400) proof.api_errors.push(record)
    if (!['GET', 'HEAD', 'OPTIONS'].includes(record.method) && !(record.method === 'POST' && [
      '/api/v1/auth/login', `/api/v1/daily-logs/${ids.daily_log}/evidence-reviews`, `/api/v1/reports/weekly/${ids.report}/ai-narrative`,
    ].includes(record.path)) && !(record.method === 'PATCH' && [`/api/v1/daily-logs/${ids.daily_log}`, `/api/v1/reports/weekly/${ids.report}`].includes(record.path))) proof.unexpected_mutations.push(record)
  })
  return value
}
async function settled(value) { await value.page.waitForLoadState('networkidle', { timeout: 45000 }) }
async function navigate(value, pathname) {
  current = value; await value.page.goto(`${base}${pathname}`, { waitUntil: 'domcontentloaded' }); await settled(value)
  assert.equal(new URL(value.page.url()).pathname, new URL(pathname, base).pathname)
}
async function realGet(value, endpoint) {
  assert.ok(endpoint.startsWith('/') && !endpoint.startsWith('//') && !/[?&](token|password|secret)=/i.test(endpoint))
  const response = await value.page.evaluate(async endpoint => {
    const token = localStorage.getItem('token')
    const result = await fetch(`/api/v1${endpoint}`, { method: 'GET', headers: token ? { Authorization: `Bearer ${token}` } : {} })
    return { status: result.status, body: result.headers.get('content-type')?.includes('json') ? await result.json() : null }
  }, endpoint)
  assert.equal(response.status, 200, `Real GET ${endpoint}`); assert.equal(response.body?.code, 200)
  return response.body.data
}
async function uiWrite(value, method, endpoint, action) {
  const waiting = value.page.waitForResponse(response => response.request().method() === method && new URL(response.url()).pathname === `/api/v1${endpoint}`)
  await action(); const response = await waiting
  assert.equal(response.status(), 200, `Actual UI ${method} ${endpoint}`)
  const body = await response.json(); assert.equal(body.code, 200)
  await settled(value)
  return { data: body.data, input: response.request().postData() ? response.request().postDataJSON() : null }
}
async function login(role) {
  const value = await session(role), account = fixture.accounts[role]
  await navigate(value, '/login'); await value.page.getByLabel('用户名', { exact: true }).fill(account.username); await value.page.getByLabel('密码', { exact: true }).fill(account.password)
  const waiting = value.page.waitForResponse(response => response.request().method() === 'POST' && new URL(response.url()).pathname === '/api/v1/auth/login')
  await value.page.getByRole('button', { name: '登录', exact: true }).click()
  const response = await waiting; assert.equal(response.status(), 200)
  const actual = (await response.json()).data.user; assert.equal(actual.id, account.id); assert.equal(actual.role, account.role)
  await value.page.waitForURL(`${base}/dashboard`); await settled(value)
  const projects = await realGet(value, '/projects'); assert.ok(projects.some(project => project.id === ids.project))
  if (await value.page.evaluate(() => localStorage.getItem('currentProjectId')) !== ids.project) {
    await value.page.locator('.MuiAppBar-root').getByRole('combobox').click(); await value.page.getByRole('option', { name: fixture.project.name, exact: true }).click(); await settled(value)
  }
  assert.equal(await value.page.evaluate(() => localStorage.getItem('currentProjectId')), ids.project)
  return value
}
const jointPanel = value => value.page.getByTestId('evidence-review-panel')
const jointFinding = value => jointPanel(value).getByText(fixture.joint_expected.title, { exact: true }).locator('xpath=ancestor::div[2]')
function validateJoint(review, version) {
  assert.equal(review.daily_log_id, ids.daily_log); assert.equal(review.work_task_id, ids.work_task); assert.equal(review.log_version, version)
  assert.equal(review.review_mode, 'joint_images'); assert.equal(review.model_status, 'completed'); assert.equal(review.current_match, true)
  const sources = review.context_snapshot.sources, inputs = sources.filter(source => source.source_kind === 'image_input')
  assert.equal(inputs.length, fixture.expected.joint_image_count)
  assert.deepEqual(inputs.map(source => source.source_id).sort(), [...ids.image_ids].sort())
  for (const input of inputs) {
    const original = fixture.images.find(image => image.id === input.source_id)
    assert.equal(input.data.byte_sha256, original.sha256); assert.match(input.content_sha256, /^[a-f0-9]{64}$/)
  }
  const finding = review.findings.find(finding => finding.origin === 'ai' && finding.title === fixture.joint_expected.title)
  assert.ok(finding); assert.equal(finding.evidence_basis, 'mixed'); assert.equal(finding.suggestion.field, 'next_day_plan')
  assert.equal(finding.suggestion.text, fixture.joint_expected.suggestion_text)
  assert.ok(finding.citations.some(ref => ref.source_kind === 'daily_log' && ref.source_id === ids.daily_log && ref.field_path === fixture.joint_expected.daily_log_field))
  assert.deepEqual(finding.citations.filter(ref => ref.source_kind === 'image_input').map(ref => ref.source_id).sort(), [...fixture.joint_expected.cited_image_ids].sort())
  for (const ref of finding.citations) {
    const original = sources.find(source => source.source_kind === ref.source_kind && source.source_id === ref.source_id)
    assert.ok(original); assert.equal(ref.content_sha256, original.content_sha256); assert.equal(ref.source_version, original.source_version)
    assert.deepEqual(ref.value, field(original.data, ref.field_path))
  }
  return finding
}
async function generateJoint(value, version) {
  const result = await uiWrite(value, 'POST', `/daily-logs/${ids.daily_log}/evidence-reviews`, () => jointPanel(value).getByRole('button', { name: '联合核查现场影像', exact: true }).click())
  assert.deepEqual(result.input, { expected_version: version, use_ai: true, review_mode: 'joint_images' })
  validateJoint(result.data, version); await jointPanel(value).getByText(fixture.joint_expected.title, { exact: true }).waitFor()
  return result.data
}
async function closeDialog(dialog, buttonName, accessibleBackground) {
  await dialog.getByRole('button', { name: buttonName, exact: true }).click()
  await dialog.waitFor({ state: 'detached' })
  await accessibleBackground.waitFor({ state: 'visible' })
}
async function inspectRuleHierarchy(value, review, historical = false, providerUnavailable = false) {
  const rules = review.findings.filter(finding => finding.origin !== 'ai')
  assert.ok(rules.length, 'The owned fixture must exercise the actual rule details')
  const panel = jointPanel(value), ai = panel.getByTestId('evidence-ai-findings'), ruleGroup = panel.getByTestId('evidence-rule-findings')
  const toggle = panel.getByTestId('evidence-rules-toggle'), details = panel.getByTestId('evidence-rules-details')
  const writesBefore = proof.http.filter(row => !['GET', 'HEAD', 'OPTIONS'].includes(row.method)).length
  await value.page.setViewportSize({ width: 390, height: 844 })
  assert.equal(await ruleGroup.isVisible(), true)
  if (providerUnavailable) assert.equal(await ai.count(), 0)
  else {
    assert.equal(await ai.isVisible(), true)
    assert.equal(await ai.evaluate((element, ruleElement) => !!(element.compareDocumentPosition(ruleElement) & Node.DOCUMENT_POSITION_FOLLOWING), await ruleGroup.elementHandle()), true)
  }
  assert.equal(await ruleGroup.getByText(`规则检查 · ${rules.length} 项待核`, { exact: true }).isVisible(), true)
  assert.equal(await toggle.getAttribute('aria-expanded'), providerUnavailable ? 'true' : 'false'); assert.equal(await details.isVisible(), providerUnavailable)
  const summary = panel.getByTestId('evidence-rules-summary')
  if (providerUnavailable) assert.equal(await summary.count(), 0)
  else {
    assert.equal(await summary.isVisible(), true)
    const summaryText = await summary.innerText()
    for (const finding of rules) assert.ok(summaryText.includes(finding.title))
    await screenshot(value, historical ? 'historical-ai-and-rule-summary' : 'ai-before-visible-rule-summary', 390)
    assert.equal((await toggle.innerText()).trim(), '展开规则详情')
    await toggle.click(); await details.waitFor({ state: 'visible' })
  }
  assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
  assert.equal(await toggle.getAttribute('aria-controls'), await details.getAttribute('id'))
  const ruleBoxes = details.locator(':scope > div')
  assert.equal(await ruleBoxes.count(), rules.length)
  let citations = 0, suggestions = 0
  for (const [ruleIndex, finding] of rules.entries()) {
    const box = ruleBoxes.nth(ruleIndex)
    assert.equal(await box.count(), 1); assert.equal(await box.isVisible(), true)
    assert.equal(await box.getByText(finding.title, { exact: true }).count(), 1)
    assert.ok((await box.innerText()).includes(finding.detail))
    const hasSuggestion = finding.suggestion?.field === 'next_day_plan'
    assert.equal(await box.getByRole('button').count(), finding.citations.length + (hasSuggestion ? 1 : 0))
    if (hasSuggestion) {
      const adopt = box.getByRole('button', { name: '加入次日计划草稿', exact: true })
      assert.equal(await adopt.isVisible(), true); assert.equal(await adopt.isDisabled(), historical); suggestions += 1
    }
    for (let index = 0; index < finding.citations.length; index += 1) {
      const ref = finding.citations[index]
      const frozen = review.context_snapshot.sources.find(source => source.source_kind === ref.source_kind && source.source_id === ref.source_id)
      assert.ok(frozen); assert.equal(ref.content_sha256, frozen.content_sha256); assert.equal(ref.source_version, frozen.source_version)
      assert.deepEqual(ref.value, field(frozen.data, ref.field_path))
      await box.getByRole('button').nth(index).click()
      const dialog = value.page.getByRole('dialog', { name: '定位引用来源', exact: true })
      await dialog.waitFor(); const text = await dialog.innerText()
      assert.ok(text.includes(ref.source_id) && text.includes(ref.content_sha256))
      const rendered = ref.value == null ? '未知/未填写' : typeof ref.value === 'object' ? JSON.stringify(ref.value) : String(ref.value)
      assert.ok(text.includes(rendered))
      if (ref.source_version != null) assert.ok(text.includes(`版本 ${ref.source_version}`))
      await closeDialog(dialog, '关闭', panel.getByRole('button', { name: '联合核查现场影像', exact: true })); citations += 1
    }
  }
  await screenshot(value, providerUnavailable ? 'provider-unavailable-rules-default-open' : historical ? 'historical-expanded-rules-disabled' : 'all-rule-details-remain-available', 390)
  assert.equal(proof.http.filter(row => !['GET', 'HEAD', 'OPTIONS'].includes(row.method)).length, writesBefore)
  if (!historical && !providerUnavailable) { assert.equal((await toggle.innerText()).trim(), '收起规则详情'); await toggle.click(); await details.waitFor({ state: 'hidden' }) }
  await value.page.setViewportSize({ width: 1440, height: 1000 })
  return { rule_count: rules.length, citations_opened: citations, rule_suggestions_preserved: suggestions, ai_before_rules: !providerUnavailable, default_expanded: providerUnavailable,
    error_findings: rules.filter(finding => finding.severity === 'error').length,
    error_validation: rules.some(finding => finding.severity === 'error') ? 'present_in_actual_response_and_inspected' : 'not_exercised_owned_fixture_has_no_error_finding' }
}
async function switchOwnedProvider(sequence, mode) {
  assert.ok(['http_error', 'valid'].includes(mode))
  const port = fixture.provider.port
  assert.ok(Number.isInteger(port) && port > 0 && port <= 65535 && ![3000, 8000, 8001].includes(port))
  const request = { kind: 'switch_owned_synthetic_provider', port, mode }
  await writeFile(path.join(output, `provider-control-request-${sequence}.json`), JSON.stringify(request, null, 2) + '\n', { encoding: 'utf8', flag: 'wx' })
  const deadline = Date.now() + 45000
  let done
  while (Date.now() < deadline) {
    try { done = JSON.parse(await readFile(path.join(output, `provider-control-done-${sequence}.json`), 'utf8')); break } catch (error) { if (error.code !== 'ENOENT') throw error }
    await new Promise(resolve => setTimeout(resolve, 100))
  }
  assert.ok(done, 'Provider controller acknowledgement did not arrive within 45 seconds')
  assert.equal(done.kind, 'owned_synthetic_provider_switched'); assert.equal(done.mode, mode)
  return { request, done, author: 'root_test_controller', limits: 'Only the owned synthetic loopback model receiver changes mode; no business endpoint is mocked.' }
}
function validateNarrative(value, report) {
  const grounding = value.grounding
  assert.equal(grounding.schema_version, 2); assert.equal(grounding.claim_rendering, 'frozen_facts_v2'); assert.equal(grounding.quantitative_validation, 'passed')
  assert.equal(grounding.reference_validation, 'passed'); assert.equal(grounding.can_apply, true); assert.equal(grounding.status, 'current'); assert.equal(grounding.source_verdict, 'intact')
  assert.equal(grounding.report_id, ids.report); assert.equal(grounding.ledger_sha256, report.ledger_snapshot.content_sha256)
  assert.ok(value.claims.length); const allMeasures = value.claims.flatMap(claim => claim.measurements || [])
  assert.ok(allMeasures.some(row => row.role === 'approved_net_quantity' && row.work_task_id === ids.work_task && row.unit === fixture.expected.unit && row.source_kind === 'synthetic' && Number(row.value) === Number(fixture.expected.net_quantity)))
  for (const [currency, amount] of Object.entries(fixture.expected.amounts)) assert.ok(allMeasures.some(row => row.role === 'priced_amount' && row.currency === currency && row.source_kind === 'synthetic' && Number(row.value) === Number(amount)))
  assert.ok(allMeasures.some(row => row.role === 'entries_without_price' && Number(row.value) === fixture.expected.entries_without_price))
  for (const claim of value.claims) {
    assert.ok(claim.references.length)
    for (const reference of claim.references) {
      let sourceData
      if (reference.source_kind === 'ledger_snapshot') {
        assert.equal(reference.source_id, report.ledger_snapshot.content_sha256); assert.equal(reference.source_sha256, report.ledger_snapshot.content_sha256); sourceData = report.ledger_snapshot
      } else {
        const source = report.ledger_snapshot.records.find(source => source.source_kind === reference.source_kind && source.source_id === reference.source_id)
        assert.ok(source); assert.equal(reference.source_sha256, source.content_sha256); sourceData = source.data
      }
      assert.deepEqual(reference.value, field(sourceData, reference.field)); assert.equal(reference.fact_id, `${reference.source_kind}:${reference.source_id}#${reference.field}`)
    }
  }
  assert.ok(value.claims.some(claim => claim.section === 'next_plan' && claim.kind === 'proposal' && claim.explanation === fixture.report_expected.next_plan_explanation))
  assert.match(value.next_plan, /待确认措施/)
}

try {
  await save(); browser = await chromium.launch({ headless: true })
  const author = await login('author')
  await runCase('actual joint-image mode reaches the production provider protocol with frozen original and same-task record citations', async () => {
    await navigate(author, `/daily-logs/${ids.daily_log}`); await author.page.getByTestId('daily-workbench').waitFor(); await jointPanel(author).waitFor()
    const log = await realGet(author, `/daily-logs/${ids.daily_log}`)
    assert.equal(log.status, 'draft'); assert.equal(log.work_task_id, ids.work_task); assert.equal(log.quantity_done, null)
    joint = await generateJoint(author, log.version); ids.first_joint_review = joint.id
    proof.first_joint_review = joint
    const fetched = await realGet(author, `/daily-logs/${ids.daily_log}/evidence-reviews`)
    const stored = fetched.find(row => row.id === joint.id); validateJoint(stored, log.version)
    await jointPanel(author).getByText('AI综合疑点 · 待核对', { exact: true }).waitFor()
    await bothScreens(author, 'joint-frozen-citations')
    return { review_id: joint.id, mode: joint.review_mode, model_status: joint.model_status, image_count: ids.image_ids.length }
  })
  await runCase('390px joint results place AI before visible rule counts and titles, with every rule citation and suggestion available on expansion', async () => {
    return inspectRuleHierarchy(author, joint)
  })
  await runCase('actual citation dialogs identify saved record versions and exact original bytes', async () => {
    const finding = jointFinding(author)
    for (const [name, ref] of [
      ['施工日报 · 完成情况', joint.findings.find(row => row.origin === 'ai').citations.find(ref => ref.source_kind === 'daily_log')],
      ['本次原图 · 核查时原件摘要', joint.findings.find(row => row.origin === 'ai').citations.find(ref => ref.source_kind === 'image_input')],
    ]) {
      await finding.getByRole('button', { name, exact: true }).first().click()
      const sourceDialog = author.page.getByRole('dialog', { name: '定位引用来源', exact: true })
      await sourceDialog.waitFor(); const text = await sourceDialog.innerText()
      assert.ok(text.includes(ref.source_id) && text.includes(ref.content_sha256) && text.includes(String(ref.value)))
      await bothScreens(author, ref.source_kind === 'daily_log' ? 'record-citation' : 'original-citation')
      await closeDialog(sourceDialog, '关闭', jointPanel(author).getByRole('button', { name: '联合核查现场影像', exact: true }))
    }
    const imageRef = joint.findings.find(row => row.origin === 'ai').citations.find(ref => ref.source_kind === 'image_input')
    await finding.getByRole('button', { name: '本次原图 · 核查时原件摘要', exact: true }).first().click()
    await author.page.getByRole('dialog').getByRole('button', { name: '打开原记录', exact: true }).click()
    await author.page.getByRole('heading', { name: '影像详情', exact: true }).waitFor()
    assert.equal(new URL(author.page.url()).searchParams.get('focus'), imageRef.source_id)
    const imageWaiting = author.page.waitForResponse(response => response.request().method() === 'GET' && response.status() === 200 && new URL(response.url()).pathname === `/api/v1/images/${imageRef.source_id}/file`)
    const popupWaiting = author.page.waitForEvent('popup')
    const [imageResponse, popup] = await Promise.all([imageWaiting, popupWaiting, author.page.getByRole('button', { name: '查看原图', exact: true }).click()])
    assert.equal(imageResponse.status(), 200)
    await popup.waitForURL(url => url.href.startsWith(`blob:${base}/`))
    const displayed = await popup.evaluate(async () => {
      const response = await fetch(window.location.href, { method: 'GET' })
      return { status: response.status, type: response.headers.get('content-type'), bytes: Array.from(new Uint8Array(await response.arrayBuffer())) }
    })
    const actualSha = sha(Buffer.from(displayed.bytes)), expectedSha = fixture.images.find(image => image.id === imageRef.source_id).sha256
    const independent = await author.page.evaluate(async id => {
      const token = localStorage.getItem('token')
      const response = await fetch(`/api/v1/images/${id}/file`, { method: 'GET', headers: token ? { Authorization: `Bearer ${token}` } : {} })
      return { status: response.status, type: response.headers.get('content-type'), bytes: Array.from(new Uint8Array(await response.arrayBuffer())) }
    }, imageRef.source_id)
    const independentSha = sha(Buffer.from(independent.bytes))
    proof.original_file_readback = { image_id: imageRef.source_id, expected_sha256: expectedSha,
      popup: { status: displayed.status, content_type: displayed.type, size: displayed.bytes.length, sha256: actualSha },
      independent_authenticated_get: { status: independent.status, content_type: independent.type, size: independent.bytes.length, sha256: independentSha } }
    assert.equal(displayed.status, 200); assert.ok(displayed.bytes.length > 8); assert.equal(actualSha, expectedSha)
    assert.equal(independent.status, 200); assert.ok(independent.bytes.length > 8); assert.equal(independentSha, expectedSha)
    await popup.close()
    await bothScreens(author, 'original-byte-source')
    await navigate(author, `/daily-logs/${ids.daily_log}`); await jointPanel(author).getByText(fixture.joint_expected.title, { exact: true }).waitFor()
    return { verified_image_id: imageRef.source_id, displayed_original_sha256: actualSha, independent_file_sha256: independentSha }
  })
  await runCase('joint suggestion only appends an unconfirmed daily draft before explicit UI save', async () => {
    const before = await realGet(author, `/daily-logs/${ids.daily_log}`)
    const prefix = `${before.next_day_plan}\n【待确认的补证建议】${fixture.joint_expected.suggestion_text}`
    const patchesBefore = proof.http.filter(row => row.method === 'PATCH').length
    const suggestion = jointFinding(author).getByRole('button', { name: '加入次日计划草稿', exact: true })
    assert.equal(await suggestion.count(), 1)
    await suggestion.click()
    assert.equal(await author.page.getByLabel('次日计划', { exact: true }).inputValue(), prefix)
    assert.equal(await author.page.getByRole('spinbutton', { name: '完成工程量', exact: true }).inputValue(), '')
    const beforeSave = await realGet(author, `/daily-logs/${ids.daily_log}`)
    assert.equal(beforeSave.next_day_plan, before.next_day_plan); assert.equal(beforeSave.quantity_done, null)
    assert.equal(proof.http.filter(row => row.method === 'PATCH').length, patchesBefore)
    await bothScreens(author, 'unconfirmed-daily-draft')
    const result = await uiWrite(author, 'PATCH', `/daily-logs/${ids.daily_log}`, () => author.page.getByRole('button', { name: '保存草稿', exact: true }).click())
    assert.equal(result.input.next_day_plan, prefix); assert.equal(result.input.quantity_done, null)
    const saved = await realGet(author, `/daily-logs/${ids.daily_log}`)
    assert.equal(saved.status, 'draft'); assert.equal(saved.next_day_plan, prefix); assert.equal(saved.quantity_done, null)
    assert.equal(saved.completion, before.completion); assert.equal(saved.process, before.process); assert.equal(saved.work_task_id, ids.work_task)
    proof.saved_daily_log = { id: saved.id, version: saved.version, status: saved.status, next_day_plan: saved.next_day_plan, quantity_done: saved.quantity_done, completion: saved.completion }
    await author.page.reload(); await settled(author); assert.equal(await author.page.getByLabel('次日计划', { exact: true }).inputValue(), prefix)
    return { persisted_status: saved.status, quantity_unknown_preserved: true, saved_version: saved.version }
  })
  const manager = await login('manager')
  const reportPath = `/project-control/reports?${new URLSearchParams({ period: 'weekly', date: fixture.weekly_report.week_start, focus: ids.report })}`
  await runCase('actual cited report AI generation preserves saved and unsaved manual body fields', async () => {
    await navigate(manager, reportPath); await manager.page.getByLabel('进展摘要', { exact: true }).waitFor()
    reportBefore = await realGet(manager, `/reports/weekly/${ids.report}`)
    reportLabels = ['进展摘要', '人员投入', '机械投入', reportBefore.materials_kind === 'quantity' ? '工程量（日报「材料使用」栏填报值）' : reportBefore.materials_kind === 'mixed' ? '材料使用 / 工程量（混合填报）' : '材料使用', '问题汇总', '下周计划']
    assert.equal(reportBefore.status, 'draft'); assert.equal(reportBefore.project_id, ids.project)
    assert.equal(reportBefore.progress, fixture.weekly_report.progress); assert.equal(reportBefore.next_week_plan, fixture.weekly_report.next_week_plan)
    await manager.page.getByLabel('进展摘要', { exact: true }).fill(`${reportBefore.progress}\n未保存人工核定：请保留此段。`)
    await manager.page.getByLabel('下周计划', { exact: true }).fill(`${reportBefore.next_week_plan}\n未保存人工安排：待岗位确认。`)
    const manual = await labelValues(manager, reportLabels); proof.manual_before_generation = manual
    await manager.page.getByRole('button', { name: 'AI 综述与计划建议', exact: true }).click()
    const result = await uiWrite(manager, 'POST', `/reports/weekly/${ids.report}/ai-narrative`, () => manager.page.getByRole('button', { name: '用 AI 写本周综述', exact: true }).click())
    narrative = result.data; validateNarrative(narrative, reportBefore); proof.narrative = narrative
    assert.deepEqual(await labelValues(manager, reportLabels), manual)
    const fetched = await realGet(manager, `/reports/weekly/${ids.report}`)
    assert.equal(fetched.progress, reportBefore.progress); assert.equal(fetched.next_week_plan, reportBefore.next_week_plan); validateNarrative(fetched.ai_narrative, fetched)
    await manager.page.getByText(`待确认措施：${fixture.report_expected.next_plan_explanation}`, { exact: true }).waitFor()
    await bothScreens(manager, 'cited-ai-and-manual-body')
    return { schema: narrative.grounding.schema_version, can_apply: narrative.grounding.can_apply, unchanged_manual_fields: reportLabels }
  })
  await runCase('390px compact report facts retain separate values, source nature and full-scope missing prices, with unchanged frozen dialogs', async () => {
    await manager.page.setViewportSize({ width: 390, height: 844 })
    const measurements = narrative.claims.flatMap(claim => claim.measurements || [])
    assert.equal(await manager.page.getByTestId('narrative-measurement').count(), measurements.length)
    const scope = manager.page.getByText(`本期报告全范围缺价 ${fixture.expected.entries_without_price} 条；各币种仅列已计价金额，不代表支付或结算。`, { exact: true })
    assert.equal(await scope.count(), 1); assert.equal(await scope.isVisible(), true)
    const writesBefore = proof.http.filter(row => !['GET', 'HEAD', 'OPTIONS'].includes(row.method)).length
    const inspected = []
    for (const row of measurements) {
      const box = manager.page.locator(`[data-testid="narrative-measurement"][data-measurement-id="${row.measurement_id}"]`)
      assert.equal(await box.count(), 1); assert.equal(await box.isVisible(), true)
      const value = `${row.value} ${row.currency || row.unit || ''}`.trim(), text = await box.innerText()
      assert.ok(text.includes(value))
      const source = row.source_kind === 'synthetic' ? '合成测试' : row.source_kind == null && row.role === 'entries_without_price' ? '全来源范围' : '来源待核'
      assert.ok(text.includes(`资料来源：${source}`))
      if (row.work_task_id) assert.ok(text.includes(row.object_name || '任务名称待核'))
      else assert.ok(text.includes(row.workpoint_id ? '当前报告部位范围' : '当前报告项目范围'))
      const button = box.getByRole('button'); assert.equal(await button.count(), 1); assert.equal(await button.isVisible(), true)
      await button.click()
      const dialog = manager.page.getByRole('dialog', { name: '核对这条建议的依据', exact: true })
      await dialog.waitFor(); let details = await dialog.innerText(); assert.ok(details.includes(value))
      if (row.source_kind === 'synthetic') assert.ok(details.includes('资料来源：合成测试'))
      if (row.role === 'approved_net_quantity') assert.ok(details.includes('不等于业主计量认证'))
      if (row.role === 'priced_amount') assert.ok(details.includes('不换汇、不合计不同币种') && details.includes(`本期报告全范围有${fixture.expected.entries_without_price}条`) && details.includes('不归属于单一任务、来源或币种'))
      if (row.role === 'entries_without_price') assert.ok(details.includes('报告全范围缺单价或币种的记录条数') && details.includes('不归属于单一任务、来源或币种'))
      await dialog.getByRole('button', { name: '查看追溯信息', exact: true }).click(); details = await dialog.innerText()
      assert.ok(details.includes(row.measurement_id) && details.includes(row.project_id) && details.includes(row.as_of) && details.includes(row.fact_cutoff))
      const claim = narrative.claims.find(claim => claim.measurements?.some(measurement => measurement.measurement_id === row.measurement_id))
      const references = claim.references.filter(ref => row.fact_ids.includes(ref.fact_id)); assert.ok(references.length)
      for (const ref of references) assert.ok(details.includes(ref.source_id) && details.includes(ref.fact_id) && details.includes(ref.source_sha256))
      inspected.push({ measurement_id: row.measurement_id, role: row.role, value, source_kind: row.source_kind, referenced_fact_ids: references.map(ref => ref.fact_id) })
      await screenshot(manager, `compact-${row.role}-${row.currency || 'quantity'}-full-dialog`, 390)
      await closeDialog(dialog, '返回建议', button)
    }
    await screenshot(manager, 'compact-facts-and-scope', 390); await manager.page.setViewportSize({ width: 1440, height: 1000 })
    assert.equal(proof.http.filter(row => !['GET', 'HEAD', 'OPTIONS'].includes(row.method)).length, writesBefore)
    return { measurements: inspected, shared_known_scope_count: 1, full_dialogs_preserved: true }
  })
  await runCase('report measurements and reference dialogs match the exact frozen ledger, task and currencies', async () => {
    await manager.page.getByRole('button', { name: '依据：本期批准净量', exact: true }).first().click()
    const sourceDialog = manager.page.getByRole('dialog', { name: '核对这条建议的依据', exact: true })
    await sourceDialog.waitFor(); assert.ok((await sourceDialog.innerText()).includes(`${fixture.expected.net_quantity} ${fixture.expected.unit}`))
    await sourceDialog.getByRole('button', { name: '查看追溯信息', exact: true }).click()
    const text = await sourceDialog.innerText(); assert.ok(text.includes(ids.work_task)); assert.ok(text.includes(reportBefore.ledger_snapshot.content_sha256))
    await bothScreens(manager, 'report-measurement-citation'); await closeDialog(sourceDialog, '返回建议', manager.page.getByRole('button', { name: '采纳到进展草稿', exact: true }))
    return { work_task_id: ids.work_task, ledger_sha256: reportBefore.ledger_snapshot.content_sha256, separate_amounts: fixture.expected.amounts, entries_without_price: fixture.expected.entries_without_price }
  })
  await runCase('explicit report adoption rechecks latest context, confirms summary and saves only on the UI save action', async () => {
    const manual = await labelValues(manager, reportLabels)
    proof.ui_context_rechecks = []
    const assertLatestRead = (start, action) => {
      const http = proof.http.slice(start)
      proof.ui_context_rechecks.push({ action, http })
      assert.ok(http.some(row => row.role === 'manager' && row.method === 'GET' && row.path === `/api/v1/reports/weekly/${ids.report}` && row.status === 200), `UI ${action} must independently GET the current report before draft adoption`)
    }
    const latestReportResponse = () => manager.page.waitForResponse(response => response.request().method() === 'GET' && response.status() === 200 && new URL(response.url()).pathname === `/api/v1/reports/weekly/${ids.report}`)
    const waitDraftValue = (label, value) => manager.page.waitForFunction(({ label, value }) => Array.from(document.querySelectorAll('textarea,input')).some(element => element.getAttribute('aria-label') === label && element.value === value), { label, value })
    let start = proof.http.length
    let latestRead = latestReportResponse()
    const cancelDialog = manager.page.waitForEvent('dialog')
    let click = manager.page.getByRole('button', { name: '采纳到进展草稿', exact: true }).click()
    const cancelled = await cancelDialog; assert.match(cancelled.message(), /替换现有进展摘要/); await cancelled.dismiss()
    await Promise.all([click, latestRead]); await settled(manager); assertLatestRead(start, 'cancel_summary_adoption')
    assert.deepEqual(await labelValues(manager, reportLabels), manual)
    start = proof.http.length
    latestRead = latestReportResponse()
    const confirmDialog = manager.page.waitForEvent('dialog')
    click = manager.page.getByRole('button', { name: '采纳到进展草稿', exact: true }).click()
    const confirmed = await confirmDialog; assert.match(confirmed.message(), /替换现有进展摘要/); await confirmed.accept()
    await Promise.all([click, latestRead]); await waitDraftValue('进展摘要', narrative.summary); await settled(manager); assertLatestRead(start, 'confirm_summary_adoption')
    assert.equal(await manager.page.getByLabel('进展摘要', { exact: true }).inputValue(), narrative.summary)
    const patchesBefore = proof.http.filter(row => row.method === 'PATCH' && row.path.endsWith(`/weekly/${ids.report}`)).length
    start = proof.http.length
    await manager.page.waitForFunction(() => Array.from(document.querySelectorAll('button')).find(button => button.textContent.trim() === '采纳到计划草稿')?.disabled === false)
    await Promise.all([latestReportResponse(), manager.page.getByRole('button', { name: '采纳到计划草稿', exact: true }).click()])
    await waitDraftValue('下周计划', narrative.next_plan); await settled(manager)
    assertLatestRead(start, 'adopt_plan_draft')
    assert.equal(await manager.page.getByLabel('下周计划', { exact: true }).inputValue(), narrative.next_plan)
    const beforeSave = await realGet(manager, `/reports/weekly/${ids.report}`)
    assert.equal(beforeSave.progress, reportBefore.progress); assert.equal(beforeSave.next_week_plan, reportBefore.next_week_plan)
    assert.equal(proof.http.filter(row => row.method === 'PATCH' && row.path.endsWith(`/weekly/${ids.report}`)).length, patchesBefore)
    for (const label of reportLabels.filter(label => !['进展摘要', '下周计划'].includes(label))) assert.equal(await manager.page.getByLabel(label, { exact: true }).inputValue(), manual[label])
    await bothScreens(manager, 'explicitly-adopted-unsaved-report')
    const saved = await uiWrite(manager, 'PATCH', `/reports/weekly/${ids.report}`, () => manager.page.getByRole('button', { name: '保存草稿', exact: true }).click())
    assert.equal(saved.input.progress, narrative.summary); assert.equal(saved.input.next_week_plan, narrative.next_plan)
    const fetched = await realGet(manager, `/reports/weekly/${ids.report}`)
    assert.equal(fetched.status, 'draft'); assert.equal(fetched.progress, narrative.summary); assert.equal(fetched.next_week_plan, narrative.next_plan)
    assert.equal(fetched.ledger_snapshot.content_sha256, reportBefore.ledger_snapshot.content_sha256)
    proof.saved_report = { id: fetched.id, status: fetched.status, progress: fetched.progress, next_week_plan: fetched.next_week_plan, ledger_sha256: fetched.ledger_snapshot.content_sha256 }
    await manager.page.reload(); await settled(manager)
    assert.equal(await manager.page.getByLabel('进展摘要', { exact: true }).inputValue(), narrative.summary); assert.equal(await manager.page.getByLabel('下周计划', { exact: true }).inputValue(), narrative.next_plan)
    return { saved_status: fetched.status, automatic_submit: false, explicit_summary_confirmation: true }
  })
  await runCase('saved report source list and integrity remain independently readable through actual HTTP and UI', async () => {
    await manager.page.getByRole('tab', { name: '来源与影像', exact: true }).click()
    await manager.page.getByText('数据来源与完整性', { exact: true }).waitFor()
    const sources = await realGet(manager, `/reports/weekly/${ids.report}/sources`), integrity = await realGet(manager, `/reports/weekly/${ids.report}/integrity`)
    assert.equal(sources.report_id, ids.report); assert.ok(sources.items.length); assert.equal(integrity.verdict, 'intact')
    assert.equal(integrity.changed.length, 0); assert.equal(integrity.unverifiable.length, 0)
    for (const id of fixture.ledger_ids) assert.ok(sources.items.some(source => source.source_kind === 'actual_entry' && source.source_id === id))
    proof.report_sources = sources; proof.report_integrity = integrity
    await bothScreens(manager, 'saved-report-source-readback')
    return { source_count: sources.items.length, source_verdict: integrity.verdict }
  })
  await runCase('actual loopback provider failure shows only valid frozen rules with details open, without claiming an AI result', async () => {
    await navigate(author, `/daily-logs/${ids.daily_log}`); await jointPanel(author).waitFor()
    const log = await realGet(author, `/daily-logs/${ids.daily_log}`)
    proof.provider_controls = [await switchOwnedProvider(1, 'http_error')]
    const failed = await uiWrite(author, 'POST', `/daily-logs/${ids.daily_log}/evidence-reviews`, () => jointPanel(author).getByRole('button', { name: '联合核查现场影像', exact: true }).click())
    assert.deepEqual(failed.input, { expected_version: log.version, use_ai: true, review_mode: 'joint_images' })
    const review = failed.data
    assert.equal(review.daily_log_id, ids.daily_log); assert.equal(review.work_task_id, ids.work_task); assert.equal(review.log_version, log.version)
    assert.equal(review.review_mode, 'joint_images'); assert.equal(review.current_match, true); assert.notEqual(review.model_status, 'completed')
    assert.ok(['failed', 'unavailable'].includes(review.model_status)); assert.ok(review.model_note)
    assert.ok(review.findings.length); assert.ok(review.findings.every(finding => finding.origin === 'rule'))
    await jointPanel(author).getByText(review.model_note, { exact: true }).waitFor()
    const fetched = await realGet(author, `/daily-logs/${ids.daily_log}/evidence-reviews`), stored = fetched.find(row => row.id === review.id)
    assert.ok(stored); assert.equal(stored.model_status, review.model_status); assert.deepEqual(stored.findings, review.findings)
    proof.provider_unavailable_review = review
    const ux = await inspectRuleHierarchy(author, review, false, true)
    const after = await realGet(author, `/daily-logs/${ids.daily_log}`)
    assert.equal(after.version, log.version); assert.equal(after.next_day_plan, log.next_day_plan); assert.equal(after.quantity_done, null)
    proof.provider_controls.push(await switchOwnedProvider(2, 'valid'))
    return { review_id: review.id, model_status: review.model_status, no_ai_findings: true, unchanged_log_version: log.version, ...ux }
  })
  if (proof.original_invalidation_requested) await runCase('controller replacement of an owned synthetic original invalidates a current joint review and disables adoption', async () => {
    await navigate(author, `/daily-logs/${ids.daily_log}`); await jointPanel(author).waitFor()
    const log = await realGet(author, `/daily-logs/${ids.daily_log}`), fresh = await generateJoint(author, log.version)
    ids.current_joint_before_change = fresh.id; proof.joint_before_controlled_change = fresh
    const declaration = fixture.invalidation, original = fixture.images.find(image => image.id === declaration.image_id)
    assert.ok(original); assert.equal(declaration.path, original.path); assert.equal(declaration.original_sha256, original.sha256)
    const originalPath = await realpath(declaration.path), replacementPath = await realpath(declaration.replacement_path)
    for (const candidate of [originalPath, replacementPath]) { const relative = path.relative(ownedRoot, candidate); assert.ok(relative && !relative.startsWith('..') && !path.isAbsolute(relative)) }
    assert.equal(sha(await readFile(originalPath)), declaration.original_sha256); assert.equal(sha(await readFile(replacementPath)), declaration.replacement_sha256)
    assert.notEqual(declaration.original_sha256, declaration.replacement_sha256)
    const request = { ...declaration, kind: 'replace_owned_synthetic_original', review_id: fresh.id, log_version: log.version, written_at: new Date().toISOString() }
    await writeFile(path.join(output, 'control-request.json'), JSON.stringify(request, null, 2) + '\n', { encoding: 'utf8', flag: 'wx' })
    proof.controlled_change = { request, author: 'root_test_controller', limits: 'Only this owned synthetic PNG is replaced; no UI upload or production mutation is claimed.' }; await save()
    const deadline = Date.now() + 45000
    let done
    while (Date.now() < deadline) {
      try { done = JSON.parse(await readFile(path.join(output, 'control-done.json'), 'utf8')); break } catch (error) { if (error.code !== 'ENOENT') throw error }
      await new Promise(resolve => setTimeout(resolve, 100))
    }
    assert.ok(done, 'Controller acknowledgement did not arrive within 45 seconds')
    assert.equal(done.kind, 'owned_synthetic_original_replaced'); assert.equal(done.image_id, declaration.image_id); assert.equal(done.sha256, declaration.replacement_sha256)
    assert.equal(sha(await readFile(originalPath)), declaration.replacement_sha256)
    await author.page.reload(); await settled(author); await jointPanel(author).getByText(/上下文已变化/).waitFor()
    const history = await realGet(author, `/daily-logs/${ids.daily_log}/evidence-reviews`), stale = history.find(row => row.id === fresh.id)
    assert.ok(stale); assert.equal(stale.current_match, false); assert.equal(stale.log_version, log.version)
    assert.equal(stale.context_sha256, fresh.context_sha256)
    assert.equal(stale.context_snapshot.sources.find(source => source.source_kind === 'image_input' && source.source_id === declaration.image_id).data.byte_sha256, declaration.original_sha256)
    const staleSuggestion = jointFinding(author).getByRole('button', { name: '加入次日计划草稿', exact: true })
    assert.equal(await staleSuggestion.count(), 1); assert.equal(await staleSuggestion.isDisabled(), true)
    const after = await realGet(author, `/daily-logs/${ids.daily_log}`); assert.equal(after.version, log.version); assert.equal(after.next_day_plan, log.next_day_plan)
    proof.historical_rule_ux = await inspectRuleHierarchy(author, stale, true)
    const allAdoptions = jointPanel(author).getByRole('button', { name: '加入次日计划草稿', exact: true })
    assert.equal(await allAdoptions.count(), stale.findings.filter(finding => finding.suggestion?.field === 'next_day_plan').length)
    for (let index = 0; index < await allAdoptions.count(); index += 1) assert.equal(await allAdoptions.nth(index).isDisabled(), true)
    proof.controlled_change.done = done; proof.controlled_change.stale_review = { id: stale.id, log_version: stale.log_version, context_sha256: stale.context_sha256, current_match: stale.current_match }
    await bothScreens(author, 'changed-owned-original-blocks-adoption')
    return { current_match: false, adoption_disabled: true, unchanged_log_version: log.version, original_byte_change_by: 'root_test_controller' }
  })
  await runCase('integration has only explicit joint/report draft writes and no external browser or failing business HTTP requests', async () => {
    for (const value of sessions) await settled(value)
    assert.deepEqual(proof.api_errors, []); assert.deepEqual(proof.browser_errors, []); assert.deepEqual(proof.external_requests, []); assert.deepEqual(proof.unexpected_mutations, [])
    const writes = proof.http.filter(row => !['GET', 'HEAD', 'OPTIONS'].includes(row.method) && row.path !== '/api/v1/auth/login')
    assert.equal(writes.filter(row => row.path.endsWith('/evidence-reviews')).length, proof.original_invalidation_requested ? 3 : 2)
    assert.equal(writes.filter(row => row.path.endsWith('/ai-narrative')).length, 1)
    assert.equal(writes.filter(row => row.method === 'PATCH' && row.path.endsWith(`/daily-logs/${ids.daily_log}`)).length, 1)
    assert.equal(writes.filter(row => row.method === 'PATCH' && row.path.endsWith(`/weekly/${ids.report}`)).length, 1)
    assert.ok(writes.every(row => row.status === 200)); assert.equal(writes.filter(row => /submit|approve|recognize|generate$/.test(row.path)).length, 0)
    return { explicit_business_write_count: writes.length, real_http_count: proof.http.length }
  })
  proof.status = 'passed'
} catch (error) {
  proof.status = 'failed'; proof.error = safe(error.message); process.exitCode = 1
  if (current && !proof.cases.some(row => row.status === 'failed')) await current.page.screenshot({ path: path.join(output, `failure-outside-case-${current.role}.png`), fullPage: true }).catch(() => {})
} finally {
  proof.completed_at = new Date().toISOString(); proof.case_count = proof.cases.length; proof.passed = proof.cases.filter(row => row.status === 'passed').length; proof.failed = proof.cases.filter(row => row.status === 'failed').length
  await save(); for (const value of sessions) await value.context.close().catch(() => {}); if (browser) await browser.close()
  console.log(JSON.stringify({ status: proof.status, cases: proof.case_count, passed: proof.passed, failed: proof.failed, output, ids,
    original_invalidation_requested: proof.original_invalidation_requested, api_errors: proof.api_errors.length, external_requests: proof.external_requests.length }, null, 2))
}
