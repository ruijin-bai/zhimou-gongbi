/** Real PG/API/browser value report, no optional files and no provider. Run progress fixture first. */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { readFile, mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
const base = 'http://127.0.0.1:3160', api = `${base}/api/v1`
const fixture = JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'), 'utf8'))
assert.equal(fixture.db_port, 55439); assert.match(fixture.database, /^upgrade_ui_[a-f0-9]+$/)
const output = resolve('../../output/playwright/upgrade-reports-real', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(output, { recursive: true })
async function call(path, token, method = 'GET', body, expected = 200) {
  const r = await fetch(api + path, { method, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, ...(body ? { body: JSON.stringify(body) } : {}) })
  const result = await r.json(); assert.equal(r.status, expected, `${path}: ${JSON.stringify(result)}`); return result.data
}
const logins = {}
for (const role of ['manager', 'technician', 'viewer']) logins[role] = await call('/auth/login', null, 'POST', { username: `upgrade-${role}`, password: 'isolated-test-only' })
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
  const page = await pageFor('manager', 1440)
  page.on('dialog', async dialog => { errors.push(`unexpected confirmation: ${dialog.message()}`); await dialog.dismiss() })
  await page.goto(`${base}/project-control/reports?date=2026-10-04&as_of=2026-10-04`)
  const [generated] = await Promise.all([page.waitForResponse(r => r.url().includes('/reports/weekly/generate') && r.request().method() === 'POST'), page.getByRole('button', { name: '生成本期草稿', exact: true }).click()])
  assert.equal(generated.status(), 200); let report = (await generated.json()).data
  assert.equal(new URL(generated.url()).searchParams.get('as_of'), '2026-10-04')
  assert.equal(report.value_report.period.amounts[0].amount, '1200.00')
  await page.getByTestId('value-report-main').getByText('1,200.00 USD', { exact: true }).first().waitFor()
  await page.getByLabel('管理说明（可直接编辑）', { exact: true }).fill('human unsaved explanation retained')
  await page.getByLabel('下期事项（可选）', { exact: true }).fill('human next action retained')
  const capture = await call('/capture-records', logins.technician.access_token, 'POST', { project_id: fixture.project_id, client_record_id: crypto.randomUUID(), occurrence_date: '2026-10-04', input_channel: 'text', raw_text: 'PRIVATE raw input for isolation, no image', items: [{ kind: 'quantity_report', work_task_id: fixture.task_id, unit: 'm3', quantity: '10', description: 'Isolated next approved quantity' }] })
  const submitted = await call(`/capture-records/${capture.id}/submit`, logins.technician.access_token, 'POST', { expected_version: capture.version, request_id: crypto.randomUUID(), selected_item_ids: capture.items.map(i => i.id) })
  await call(`/daily-logs/${submitted.items[0].daily_log_id}/approve`, logins.manager.access_token, 'POST', {})
  const [regenerated] = await Promise.all([page.waitForResponse(r => r.url().includes('/reports/weekly/generate') && r.request().method() === 'POST'), page.getByRole('button', { name: '按当前事实重算草稿', exact: true }).click()])
  assert.equal(regenerated.status(), 200); report = (await regenerated.json()).data
  assert.equal(report.progress, 'human unsaved explanation retained'); assert.equal(report.next_week_plan, 'human next action retained')
  assert.equal(report.value_report.period.amounts[0].amount, '1300.00')
  assert.equal(Number(report.physical_progress.actual_percent), 70)
  assert.ok(report.ledger_snapshot.value_changes.length)
  await page.getByTestId('value-report-main').getByText('1,300.00 USD', { exact: true }).first().waitFor()
  assert.equal(await page.getByLabel('管理说明（可直接编辑）', { exact: true }).inputValue(), report.progress)
  await page.getByRole('tab', { name: '工程量与管理详情', exact: true }).click()
  await page.getByRole('table', { name: '本期净工程量', exact: true }).waitFor()
  await page.getByText('项目级物理进度（独立口径）', { exact: true }).waitFor()
  await page.getByRole('tab', { name: '来源与可选附件', exact: true }).click()
  await page.getByText(/报告数字来源已核验/).waitFor()
  await page.getByTestId(`report-source-capture_revision-${report.ledger_snapshot.records.find(r => r.source_kind === 'capture_revision').source_id}`).waitFor()
  await page.getByRole('tab', { name: '报告正文', exact: true }).click()
  await page.screenshot({ path: resolve(output, 'manager-value-1440.png'), fullPage: true })
  await page.getByLabel('下期事项（可选）', { exact: true }).fill('submit directly saves latest human action')
  const [accepted] = await Promise.all([page.waitForResponse(r => r.url().endsWith(`/reports/weekly/${report.id}/submit`)), page.getByRole('button', { name: '提交', exact: true }).click()])
  assert.equal(accepted.status(), 200); report = (await accepted.json()).data
  assert.equal(report.status, 'submitted'); assert.equal(report.next_week_plan, 'submit directly saves latest human action')
  assert.equal(report.evidence.records_count, 0)
  await call(`/reports/weekly/${report.id}`, logins.viewer.access_token, 'PATCH', { progress: 'forbidden' }, 403)
  const readOnly = await call(`/reports/weekly/${report.id}`, logins.viewer.access_token)
  assert.ok(!JSON.stringify(readOnly.ledger_snapshot).includes('PRIVATE raw input'))
  results.push({ name: 'real-value-cutoff-unsaved-text-auto-save-regenerate-refresh-once-submit-no-files', passed: true, report_id: report.id })
  const mobile = await pageFor('viewer', 390)
  await mobile.goto(`${base}/project-control/reports?date=2026-10-04&focus=${report.id}`)
  await mobile.getByTestId('value-report-main').getByText('1,300.00 USD', { exact: true }).first().waitFor()
  assert.equal(await mobile.getByRole('button', { name: '提交', exact: true }).count(), 0)
  assert.equal(await mobile.getByRole('button', { name: '按当前事实重算草稿', exact: true }).count(), 0)
  assert.equal(await mobile.getByLabel('管理说明（可直接编辑）', { exact: true }).getAttribute('readonly'), '')
  assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false)
  await mobile.screenshot({ path: resolve(output, 'viewer-value-390.png'), fullPage: true })
  await mobile.getByRole('tab', { name: '来源与可选附件', exact: true }).click()
  await mobile.getByText(/报告数字来源已核验/).waitFor()
  assert.equal(await mobile.getByRole('button', { name: '打开日报', exact: true }).count(), 0)
  assert.equal(await mobile.getByRole('button', { name: '核对当前施工任务', exact: true }).count(), 0)
  assert.equal(await mobile.getByRole('button', { name: '下载完整证据包（含 manifest）', exact: true }).count(), 0)
  assert.ok(!(await mobile.locator('body').textContent()).includes('PRIVATE raw input'))
  results.push({ name: 'viewer-390-value-readonly-no-private-source-or-write', passed: true })
  // Unknown empty range is valid, not false zero and not mandatory daily/photo completeness.
  const empty = await pageFor('manager', 390)
  await empty.goto(`${base}/project-control/reports?period=monthly&date=2025-12-01`)
  await empty.getByRole('button', { name: '生成本期草稿', exact: true }).click()
  await empty.getByTestId('value-report-main').getByText('未提供已批准产值记录', { exact: true }).first().waitFor()
  const [emptySubmitted] = await Promise.all([empty.waitForResponse(r => /\/reports\/monthly\/[^/]+\/submit$/.test(new URL(r.url()).pathname)), empty.getByRole('button', { name: '提交', exact: true }).click()])
  assert.equal(emptySubmitted.status(), 200); const emptyReport = (await emptySubmitted.json()).data
  assert.equal(emptyReport.status, 'submitted'); assert.deepEqual(emptyReport.value_report.period.amounts, [])
  await empty.getByText('已提交 · 只读', { exact: true }).waitFor()
  assert.equal(await empty.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false)
  await empty.screenshot({ path: resolve(output, 'empty-unknown-390.png'), fullPage: true })
  results.push({ name: 'empty-month-unknown-direct-submit-no-daily-or-photo-gate', passed: true })
  assert.deepEqual(errors, [])
  await writeFile(resolve(output, 'results.json'), JSON.stringify({ database: fixture.database, results, business_database_modified: false, real_model_used: false }, null, 2))
  console.log(JSON.stringify({ output, passed: results.length }))
} catch (e) {
  for (const [i, context] of contexts.entries()) for (const page of context.pages()) await page.screenshot({ path: resolve(output, `failure-${i}.png`), fullPage: true }).catch(() => {})
  await writeFile(resolve(output, 'failure.json'), JSON.stringify({ message: e.message, errors, results }, null, 2)); throw e
} finally { await browser.close() }
