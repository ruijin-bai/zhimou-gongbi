/** Real role workbench + pending mapping + independent review, dedicated PG only.
 * Run upgrade-progress-real.mjs first against a fresh upgrade_ui DB. */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { readFile, mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
const base = 'http://127.0.0.1:3160', api = `${base}/api/v1`
const fixture = JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'), 'utf8'))
assert.equal(fixture.db_port, 55439); assert.match(fixture.database, /^upgrade_ui_[a-f0-9]+$/)
const output = resolve('../../output/playwright/upgrade-workbench-real', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(output, { recursive: true })
async function call(path, token, method = 'GET', body, expected = 200) {
  const response = await fetch(api + path, { method, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, ...(body ? { body: JSON.stringify(body) } : {}) })
  const result = await response.json(); assert.equal(response.status, expected, `${path}: ${JSON.stringify(result)}`); return result.data
}
const logins = {}
for (const role of ['manager', 'technician', 'viewer']) logins[role] = await call('/auth/login', null, 'POST', { username: `upgrade-${role}`, password: 'isolated-test-only' })
const manager = logins.manager.access_token, author = logins.technician.access_token, viewer = logins.viewer.access_token
const metrics = await call(`/workbench?project_id=${fixture.project_id}&as_of=2026-10-04`, viewer)
assert.ok(Object.values(metrics.modules).every(m => m.state === 'ready'))
assert.equal(metrics.modules.summary.data.cumulative_value[0].amount, '1200.00'); assert.equal(Number(metrics.modules.progress.data.actual_percent), 64)
const label = `PRIVATE 未匹配零量填筑 ${crypto.randomUUID().slice(0, 8)}`
const record = await call('/capture-records', author, 'POST', { project_id: fixture.project_id, client_record_id: crypto.randomUUID(), occurrence_date: '2026-10-04', input_channel: 'text', raw_text: 'PRIVATE 原话：填筑量为0，任务后台关联。', items: [{ kind: 'quantity_report', quantity: '0', unit: 'm3', description: label }] })
const submitted = await call(`/capture-records/${record.id}/submit`, author, 'POST', { expected_version: record.version, request_id: crypto.randomUUID(), selected_item_ids: record.items.map(i => i.id) })
assert.equal(submitted.items[0].state, 'pending_mapping')
await call(`/workbench?project_id=${fixture.project_id}&section=association`, viewer, 'GET', null, 403)
await call(`/workbench?project_id=${crypto.randomUUID()}`, author, 'GET', null, 403)
const privateFree = await call(`/workbench?project_id=${fixture.project_id}`, viewer)
assert.ok(!JSON.stringify(privateFree).includes('PRIVATE'))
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
try {
  const leader = await pageFor('viewer', 1440); await leader.goto(`${base}/dashboard?as_of=2026-10-04`)
  await leader.getByTestId('workbench-cumulative-value').getByText('1200.00 USD', { exact: true }).waitFor()
  assert.equal(await leader.getByTestId('workbench-physical').textContent(), '64%')
  assert.equal(await leader.getByRole('button', { name: '快速填报', exact: true }).count(), 0)
  assert.equal(await leader.getByRole('button', { name: '后台待关联', exact: true }).count(), 0)
  assert.ok(!(await leader.locator('body').textContent()).includes('PRIVATE'))
  await leader.getByRole('button', { name: '查看物理进度依据', exact: true }).click()
  await leader.getByTestId('physical-actual').waitFor(); assert.equal(await leader.getByTestId('physical-actual').textContent(), '64%')
  assert.equal(await leader.getByRole('button', { name: '新建进度基准', exact: true }).count(), 0)
  await leader.getByRole('button', { name: '← 返回来源工作区', exact: true }).click()
  assert.match(leader.url(), /dashboard\?as_of=2026-10-04/)
  await leader.getByTestId('workbench-cumulative-value').getByText('1200.00 USD', { exact: true }).waitFor()
  // Network outage branch alone is injected; every business read/write below is real.
  let failures = 0
  const failureRoute = async route => {
    if (new URL(route.request().url()).searchParams.get('section') === 'progress' && failures++ === 0) return route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ message: '隔离网络故障' }) })
    return route.continue()
  }
  await leader.route('**/api/v1/workbench?**', failureRoute)
  await leader.getByRole('button', { name: '重试物理进度', exact: true }).click()
  await leader.getByTestId('workbench-progress').getByText('隔离网络故障', { exact: true }).waitFor()
  assert.ok((await leader.getByTestId('workbench-cumulative-value').textContent()).includes('1200.00'))
  await leader.getByRole('button', { name: '重试物理进度', exact: true }).click()
  await leader.getByTestId('workbench-physical').getByText('64%', { exact: true }).waitFor()
  await leader.unroute('**/api/v1/workbench?**', failureRoute)
  const delayed = await leader.context().newCDPSession(leader)
  let resolvePaused
  const paused = new Promise(resolve => { resolvePaused = resolve })
  await delayed.send('Fetch.enable', { patterns: [{ urlPattern: '*workbench?*as_of=2026-10-01*', requestStage: 'Response' }] })
  delayed.on('Fetch.requestPaused', event => resolvePaused(event))
  await leader.getByLabel('工作台发生截点', { exact: true }).fill('2026-10-01')
  await leader.getByRole('button', { name: '查询工作台', exact: true }).click()
  const pendingResponse = await Promise.race([paused, new Promise((_, reject) => setTimeout(() => reject(new Error('real date response not paused')), 10000))])
  await leader.getByLabel('工作台发生截点', { exact: true }).fill('2026-10-04')
  await leader.getByRole('button', { name: '查询工作台', exact: true }).click()
  await leader.getByTestId('workbench-cumulative-value').getByText('1200.00 USD', { exact: true }).waitFor()
  await delayed.send('Fetch.continueRequest', { requestId: pendingResponse.requestId })
  await delayed.send('Fetch.disable')
  await leader.waitForFunction(() => document.querySelector('[data-testid="workbench-cumulative-value"]')?.textContent.includes('1200.00'))
  assert.equal(new URL(leader.url()).searchParams.get('as_of'), '2026-10-04')
  await leader.screenshot({ path: resolve(output, 'viewer-1440.png'), fullPage: true })
  results.push({ name: 'viewer-readonly-real-value-physical-drill-return-independent-failure-retry-late-date-response-rejected', passed: true })
  const own = await pageFor('technician', 390); await own.goto(`${base}/dashboard?as_of=2026-10-04`)
  await own.getByTestId('workbench-todos').getByText(label, { exact: true }).waitFor()
  await own.getByTestId('workbench-todos').getByText(label, { exact: true }).locator('..').getByRole('button', { name: '后台待关联，现场可继续上报', exact: true }).click()
  await own.getByRole('heading', { name: '我的已受理记录', exact: true }).waitFor()
  await own.getByText(`${label} · 后台待关联`, { exact: true }).waitFor()
  assert.equal(await own.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false)
  await own.screenshot({ path: resolve(output, 'technician-390.png'), fullPage: true })
  const page = await pageFor('manager', 390); await page.goto(`${base}/dashboard?as_of=2026-10-04&queue=association&record_id=${record.id}`)
  const itemRow = page.getByTestId(`association-${submitted.items[0].id}`); await itemRow.waitFor()
  await itemRow.getByRole('button', { name: '查看原始记录', exact: true }).click()
  await page.getByTestId('capture-source').getByText('PRIVATE 原话：填筑量为0，任务后台关联。', { exact: true }).waitFor()
  await itemRow.getByRole('button', { name: '选择任务关联', exact: true }).click()
  await page.getByLabel('后台关联施工任务', { exact: true }).click(); await page.getByRole('option', { name: /^FILL ·/ }).click()
  // Simulate a lost receipt AFTER real native POST completed, then replay original request.
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('Fetch.enable', { patterns: [{ urlPattern: '*/capture-items/*/associate', requestStage: 'Response' }] })
  let interrupted = false, firstRequest
  cdp.on('Fetch.requestPaused', async event => {
    if (interrupted || event.responseStatusCode !== 200) { await cdp.send('Fetch.continueRequest', { requestId: event.requestId }); return }
    interrupted = true; firstRequest = JSON.parse(event.request.postData)
    await cdp.send('Fetch.failRequest', { requestId: event.requestId, errorReason: 'ConnectionClosed' })
  })
  await page.getByRole('button', { name: '关联并进入现有复核', exact: true }).click()
  await page.getByText('网络不可用，现场输入已保留', { exact: true }).waitFor()
  assert.ok(interrupted); await cdp.send('Fetch.disable')
  const [retry] = await Promise.all([page.waitForResponse(r => r.url().includes('/capture-items/') && r.url().endsWith('/associate')), page.getByRole('button', { name: '关联并进入现有复核', exact: true }).click()])
  assert.equal(retry.status(), 200, await retry.text()); assert.deepEqual(retry.request().postDataJSON(), firstRequest)
  const linked = (await retry.json()).data
  assert.equal(linked.created_by, fixture.users.technician); assert.equal(linked.items[0].quantity, '0.000')
  const logId = linked.items[0].daily_log_id; assert.ok(logId)
  await page.getByText('任务已关联，已进入原有独立复核。关联本身不批准工程量。', { exact: false }).waitFor()
  await call(`/daily-logs/${logId}/approve`, author, 'POST', {}, 403)
  await page.getByRole('button', { name: '进入现有复核', exact: true }).click()
  assert.match(page.url(), /\/review\?/)
  await page.getByRole('button', { name: '← 返回来源工作区', exact: true }).first().click()
  assert.equal(new URL(page.url()).searchParams.get('record_id'), record.id)
  assert.equal(new URL(page.url()).searchParams.get('as_of'), '2026-10-04')
  await call(`/daily-logs/${logId}/approve`, manager, 'POST', {})
  const entries = await call(`/ledger/tasks/${fixture.task_id}/entries?project_id=${fixture.project_id}`, manager)
  assert.equal(entries.items.filter(e => e.source_log_id === logId).length, 1)
  const mapping = await call(`/workbench?project_id=${fixture.project_id}&section=association`, manager)
  assert.ok(!mapping.modules.association.data.items.some(i => i.record_id === record.id))
  await page.getByRole('button', { name: '收起办理队列', exact: true }).click()
  await page.getByRole('button', { name: '刷新全部', exact: true }).click()
  await page.getByTestId('workbench-cumulative-value').getByText('1200.00 USD', { exact: true }).waitFor()
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false)
  await page.screenshot({ path: resolve(output, 'manager-390.png'), fullPage: true })
  results.push({ name: 'real-unmatched-zero-associated-receipt-replay-independent-approval-one-entry-preserved-author-return390', passed: true, capture_id: record.id, daily_log_id: logId })
  const existingReports = await call(`/reports/weekly?project_id=${fixture.project_id}`, manager)
  const previous = existingReports.filter(r => r.week_start === '2026-09-28' && r.status === 'submitted').sort((a, b) => b.revision_number - a.revision_number)[0]
  const drafts = previous ? await call(`/reports/weekly/${previous.id}/revisions`, manager, 'POST', { reason: '隔离工作台软件重复联验修订，保留原件与冻结来源' }) : await call('/reports/weekly/generate?as_of=2026-10-04', manager, 'POST', { project_id: fixture.project_id, week_start: '2026-09-28', regenerate: true })
  await call(`/reports/weekly/${drafts.id}`, viewer, 'GET', null, 403)
  await call(`/reports/weekly/${drafts.id}/sources`, viewer, 'GET', null, 403)
  await call(`/reports/weekly/${drafts.id}/submit`, viewer, 'POST', {}, 403)
  const frozenReport = await call(`/reports/weekly/${drafts.id}/submit`, manager, 'POST', {})
  assert.equal(frozenReport.status, 'submitted')
  await leader.getByRole('button', { name: '刷新全部', exact: true }).click()
  await leader.getByTestId('workbench-reports').getByRole('button', { name: '查看冻结报告', exact: true }).first().click()
  await leader.getByText('已提交 · 只读', { exact: true }).waitFor()
  assert.equal(new URL(leader.url()).searchParams.get('focus'), frozenReport.id)
  assert.equal(await leader.getByRole('button', { name: '下载 Excel', exact: true }).count(), 0)
  assert.equal(await leader.getByRole('button', { name: '创建修订', exact: true }).count(), 0)
  await leader.getByRole('button', { name: '← 返回来源工作区', exact: true }).click()
  assert.equal(new URL(leader.url()).searchParams.get('as_of'), '2026-10-04')
  results.push({ name: 'submitted-real-report-leader-readback-draft-forbidden-no-export-return', passed: true, report_id: frozenReport.id, template_scope: 'existing report; value-first upgrade follows U08' })
  // The legacy work page stays reachable without replacing its stored records.
  await page.getByRole('button', { name: '查看原岗位工作页', exact: true }).click()
  assert.equal(new URL(page.url()).searchParams.get('legacy'), '1')
  await page.getByRole('button', { name: '返回岗位工作台', exact: true }).click()
  await page.getByTestId('workbench-cumulative-value').getByText('1200.00 USD', { exact: true }).waitFor()
  assert.deepEqual(errors, [])
  await writeFile(resolve(output, 'results.json'), JSON.stringify({ database: fixture.database, results, business_database_modified: false, failure_branch: 'single injected HTTP503 only; business requests native real API/PG' }, null, 2))
  console.log(JSON.stringify({ output, passed: results.length }))
} catch (e) {
  for (const [i, context] of contexts.entries()) for (const page of context.pages()) await page.screenshot({ path: resolve(output, `failure-${i}.png`), fullPage: true }).catch(() => {})
  await writeFile(resolve(output, 'failure.json'), JSON.stringify({ error: e.message, stack: e.stack, results, errors }, null, 2)); throw e
} finally { for (const context of contexts) await context.close(); await browser.close() }
