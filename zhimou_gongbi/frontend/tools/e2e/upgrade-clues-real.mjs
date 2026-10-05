/** Native Issue closure and human text clue registration, dedicated PG55439 only. */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { readFile, mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
const base = 'http://127.0.0.1:3160', api = `${base}/api/v1`
const fixture = JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'), 'utf8'))
assert.equal(fixture.db_port, 55439); assert.match(fixture.database, /^upgrade_ui_[a-f0-9]+$/)
const output = resolve('../../output/playwright/upgrade-clues-real', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(output, { recursive: true })
async function call(path, token, method = 'GET', body, expected = 200) {
  const response = await fetch(api + path, { method, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, ...(body ? { body: JSON.stringify(body) } : {}) })
  const result = await response.json(); assert.equal(response.status, expected, `${path}: ${JSON.stringify(result)}`); return result.data
}
const logins = {}
for (const role of ['manager', 'technician', 'viewer']) logins[role] = await call('/auth/login', null, 'POST', { username: `upgrade-${role}`, password: 'isolated-test-only' })
const author = logins.technician.access_token, manager = logins.manager.access_token, viewer = logins.viewer.access_token
const raw = `PRIVATE 文字原话：边坡裂缝，请岗位处理。${crypto.randomUUID()}`
const record = await call('/capture-records', author, 'POST', { project_id: fixture.project_id, client_record_id: crypto.randomUUID(), occurrence_date: '2026-10-04', input_channel: 'keyboard_voice', raw_text: raw, items: [{ kind: 'safety_clue', description: '现场边坡裂缝文字线索' }] })
const accepted = await call(`/capture-records/${record.id}/submit`, author, 'POST', { expected_version: record.version, request_id: crypto.randomUUID(), selected_item_ids: record.items.map(item => item.id) })
assert.equal(accepted.items[0].state, 'pending_clue')
const confirmBody = { expected_record_version: accepted.version, request_id: crypto.randomUUID(), title: 'explicit human title', risk_level: 'high' }
await call(`/capture-items/${accepted.items[0].id}/confirm-clue`, viewer, 'POST', confirmBody, 403)
const todos = await call(`/workbench?project_id=${fixture.project_id}&section=todos`, manager)
assert.ok(todos.modules.todos.data.items.find(item => item.record_id === record.id).href.includes('queue=clues'))
const browser = await chromium.launch(), contexts = [], errors = [], results = []
async function pageFor(role, width) {
  const context = await browser.newContext({ viewport: { width, height: 1000 }, serviceWorkers: 'block' }); contexts.push(context)
  await context.addInitScript(({ login, projectId, base }) => {
    if (location.origin !== base || sessionStorage.getItem('isolated-init')) return
    localStorage.setItem('token', login.access_token); localStorage.setItem('user', JSON.stringify(login.user)); localStorage.setItem('currentProjectId', projectId); sessionStorage.setItem('isolated-init', '1')
  }, { login: logins[role], projectId: fixture.project_id, base })
  await context.route('**/*', route => new URL(route.request().url()).origin === base ? route.continue() : route.abort())
  const page = await context.newPage(); page.on('pageerror', e => errors.push(e.message)); return page
}
async function clickAction(page, name, action) {
  const [response] = await Promise.all([page.waitForResponse(r => r.url().endsWith('/transition') && r.request().postDataJSON()?.action === action), page.getByRole('button', { name, exact: true }).click()])
  assert.equal(response.status(), 200, await response.text()); return (await response.json()).data
}
try {
  const page = await pageFor('manager', 1440)
  await page.goto(`${base}/dashboard?queue=clues&record_id=${record.id}&as_of=2026-10-04`)
  await page.getByTestId('capture-clue-queue').getByText(raw, { exact: true }).waitFor()
  await page.getByTestId(`clue-${accepted.items[0].id}`).getByRole('button', { name: '确认并登记问题', exact: true }).click()
  assert.equal(await page.getByRole('button', { name: '登记并保留来源', exact: true }).isEnabled(), false)
  await page.getByLabel('确认风险级别', { exact: true }).click(); await page.getByRole('option', { name: '高', exact: true }).click()
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('Fetch.enable', { patterns: [{ urlPattern: '*/capture-items/*/confirm-clue', requestStage: 'Response' }] })
  let interrupted = false, firstRequest
  cdp.on('Fetch.requestPaused', async event => {
    if (interrupted || event.responseStatusCode !== 200) return cdp.send('Fetch.continueRequest', { requestId: event.requestId })
    interrupted = true; firstRequest = JSON.parse(event.request.postData)
    await cdp.send('Fetch.failRequest', { requestId: event.requestId, errorReason: 'ConnectionClosed' })
  })
  await page.getByRole('button', { name: '登记并保留来源', exact: true }).click()
  await page.getByText('网络不可用，现场输入已保留', { exact: true }).waitFor(); assert.ok(interrupted)
  assert.equal(await page.getByLabel('问题标题', { exact: true }).isEnabled(), false)
  await cdp.send('Fetch.disable')
  const [retry] = await Promise.all([page.waitForResponse(r => r.url().endsWith('/confirm-clue')), page.getByRole('button', { name: '重试原登记请求', exact: true }).click()])
  assert.equal(retry.status(), 200); assert.deepEqual(retry.request().postDataJSON(), firstRequest)
  const linked = (await retry.json()).data, issueId = linked.items[0].issue_id
  assert.equal(linked.created_by, fixture.users.technician); assert.equal(linked.raw_text, raw); assert.equal(linked.occurrence_date, '2026-10-04')
  const initial = await call(`/issues/${issueId}`, manager)
  assert.equal(initial.status, 'open'); assert.equal(initial.owner_id, null); assert.equal(initial.discovery_image_id, null)
  assert.equal(initial.created_by, fixture.users.manager); assert.equal(initial.capture_record_id, record.id)
  await page.getByRole('button', { name: '进入问题办理', exact: true }).click()
  const dialog = page.getByTestId('issue-closure-dialog'); await dialog.waitFor()
  await page.getByRole('button', { name: '来源文字填报', exact: true }).click()
  await page.getByTestId('capture-source').getByText(raw, { exact: true }).waitFor()
  await page.getByRole('button', { name: '← 返回来源工作区', exact: true }).first().click(); await dialog.waitFor()
  await page.getByLabel('整改责任人', { exact: true }).click(); await page.getByRole('option', { name: 'Isolated technician', exact: true }).click()
  await clickAction(page, '派发整改', 'dispatch')
  await page.screenshot({ path: resolve(output, 'manager-dispatched-1440.png'), fullPage: true })
  const owner = await pageFor('technician', 390); await owner.goto(`${base}/issues?focus=${issueId}`)
  await clickAction(owner, '开始整改', 'start')
  await owner.getByLabel('整改说明', { exact: true }).fill('第一轮人工整改，无照片')
  let first = await clickAction(owner, '提交整改证据', 'submit_review'); assert.equal(first.rectification_image_id, null)
  await page.getByRole('button', { name: '刷新最新版本', exact: true }).click()
  await page.getByLabel('退回、重开或作废原因', { exact: true }).fill('需要继续处理')
  const returned = await clickAction(page, '退回整改', 'return_review'); assert.equal(returned.round, 2)
  await owner.getByRole('button', { name: '刷新最新版本', exact: true }).click()
  await owner.getByLabel('整改说明', { exact: true }).fill('第二轮人工整改完成，无照片')
  await clickAction(owner, '提交整改证据', 'submit_review')
  await page.getByRole('button', { name: '刷新最新版本', exact: true }).click()
  await page.getByLabel('复查结论', { exact: true }).fill('独立现场复查通过，无照片')
  const closed = await clickAction(page, '复查并销项', 'close')
  assert.equal(closed.status, 'closed'); assert.equal(closed.round, 2); assert.equal(closed.reviewed_by, fixture.users.manager)
  assert.equal(closed.review_submitted_by, fixture.users.technician)
  for (const key of ['discovery_image_id', 'rectification_image_id', 'review_image_id']) assert.equal(closed[key], null)
  const all = await call(`/issues?project_id=${fixture.project_id}`, manager)
  assert.equal(all.filter(issue => issue.id === issueId).length, 1)
  const history = await call(`/issues/${issueId}/history`, manager)
  assert.ok(history.some(event => event.action === 'return')); assert.ok(history.some(event => event.detail.after?.rectification_note === '第一轮人工整改，无照片'))
  await page.screenshot({ path: resolve(output, 'manager-closed-1440.png'), fullPage: true })
  results.push({ name: 'real-human-clue-explicit-risk-lost-receipt-single-Issue-source-drill-return-no-photo-second-round-independent-closure', passed: true })
  const mobile = await pageFor('manager', 390); await mobile.goto(`${base}/issues?focus=${issueId}`)
  await mobile.getByTestId('issue-closure-dialog').getByText('已销项', { exact: true }).waitFor()
  assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false)
  await mobile.screenshot({ path: resolve(output, 'manager-closed-390.png'), fullPage: true })
  const leader = await pageFor('viewer', 390); await leader.goto(`${base}/dashboard?queue=clues`)
  await leader.getByText('当前岗位没有此办理入口', { exact: true }).waitFor()
  assert.ok(!(await leader.locator('body').textContent()).includes('PRIVATE'))
  assert.equal(await leader.getByRole('button', { name: '文字线索待处理', exact: true }).count(), 0)
  const readonly = await call(`/issues/${issueId}`, viewer); assert.equal(readonly.capture_record_id, undefined)
  const summary = await call(`/capture-records/${record.id}`, viewer)
  assert.equal(summary.raw_text, undefined); assert.equal(summary.image_ids, undefined)
  assert.ok(!JSON.stringify(summary).includes('PRIVATE'))
  assert.equal(summary.items[0].confirmation_snapshot, undefined)
  await leader.screenshot({ path: resolve(output, 'viewer-390.png'), fullPage: true })
  results.push({ name: '390-closed-detail-no-overflow-and-viewer-no-raw-clue-no-write', passed: true })
  const ownRecord = await call('/capture-records', author, 'POST', { project_id: fixture.project_id, client_record_id: crypto.randomUUID(), occurrence_date: '2026-10-04', input_channel: 'text', raw_text: '本人的质量文字线索', items: [{ kind: 'quality_clue', description: '人工记录质量待检查' }] })
  const ownAccepted = await call(`/capture-records/${ownRecord.id}/submit`, author, 'POST', { expected_version: ownRecord.version, request_id: crypto.randomUUID(), selected_item_ids: ownRecord.items.map(item => item.id) })
  await owner.goto(`${base}/dashboard?queue=clues&record_id=${ownRecord.id}`)
  await owner.getByTestId(`clue-${ownAccepted.items[0].id}`).getByRole('button', { name: '确认并登记问题', exact: true }).click()
  await owner.getByLabel('确认风险级别', { exact: true }).click(); await owner.getByRole('option', { name: '中', exact: true }).click()
  const [ownResponse] = await Promise.all([owner.waitForResponse(r => r.url().endsWith('/confirm-clue')), owner.getByRole('button', { name: '登记并保留来源', exact: true }).click()])
  assert.equal(ownResponse.status(), 200)
  const ownLinked = (await ownResponse.json()).data
  const ownIssue = await call(`/issues/${ownLinked.items[0].issue_id}`, author)
  assert.equal(ownIssue.created_by, fixture.users.technician); assert.equal(ownIssue.category, '质量'); assert.equal(ownIssue.owner_id, null)
  assert.equal(await owner.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false)
  await owner.screenshot({ path: resolve(output, 'own-clue-390.png'), fullPage: true })
  results.push({ name: 'existing-discover-permission-author-can-register-own-clue-without-new-review-gate', passed: true })
  assert.deepEqual(errors, [])
} finally {
  await writeFile(resolve(output, 'results.json'), JSON.stringify({ fixture: { database: fixture.database, port: 55439 }, results, pageErrors: errors, businessDatabaseModified: false }, null, 2))
  await Promise.all(contexts.map(context => context.close())); await browser.close()
  console.log(JSON.stringify({ output, results, pageErrors: errors }))
}
