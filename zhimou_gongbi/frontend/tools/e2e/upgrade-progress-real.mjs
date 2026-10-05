/** Confirmed manual plan UI → real approved ledger → 64/78/-14, dedicated PG only. */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { readFile, mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
const base = 'http://127.0.0.1:3160', api = `${base}/api/v1`
const fixture = JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'), 'utf8'))
assert.equal(fixture.db_port, 55439); assert.match(fixture.database, /^upgrade_ui_[a-f0-9]+$/)
const output = resolve('../../output/playwright/upgrade-progress-real', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(output, { recursive: true })
async function call(path, token, method = 'GET', body, expected = 200) {
  const response = await fetch(api + path, { method, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, ...(body ? { body: JSON.stringify(body) } : {}) })
  const result = await response.json(); assert.equal(response.status, expected, `${path}: ${JSON.stringify(result)}`); return result.data
}
const manager = await call('/auth/login', null, 'POST', { username: 'upgrade-manager', password: 'isolated-test-only' })
const author = await call('/auth/login', null, 'POST', { username: 'upgrade-technician', password: 'isolated-test-only' })
const viewer = await call('/auth/login', null, 'POST', { username: 'upgrade-viewer', password: 'isolated-test-only' })
const listed = await call(`/ledger/tasks?project_id=${fixture.project_id}`, manager.access_token)
const t1 = listed.items.find(t => t.id === fixture.task_id)
const t2 = await call('/ledger/tasks', manager.access_token, 'POST', { project_id: fixture.project_id, workpoint_id: t1.workpoint_id,
  process_code: 'DRAIN', process_name: '隔离排水任务', unit: 'm', target_quantity: 50, unit_price: 20, currency: 'USD', price_basis: 'isolated manual test basis' })
async function capture(task, quantity, day) {
  const record = await call('/capture-records', author.access_token, 'POST', { project_id: fixture.project_id, client_record_id: crypto.randomUUID(),
    occurrence_date: day, input_channel: 'structured_form', items: [{ kind: 'quantity_report', work_task_id: task.id, unit: task.unit, quantity: String(quantity), description: 'Isolated U06 source input, no photo' }] })
  const submitted = await call(`/capture-records/${record.id}/submit`, author.access_token, 'POST', { expected_version: record.version, request_id: crypto.randomUUID(), selected_item_ids: record.items.map(i => i.id) })
  const approved = await call(`/daily-logs/${submitted.items[0].daily_log_id}/approve`, manager.access_token, 'POST', {})
  return { capture_id: record.id, capture_item_id: submitted.items[0].id, daily_log_id: submitted.items[0].daily_log_id, approved_revision: approved.version, task_id: task.id, quantity, day }
}
const captures = [await capture(t1, 80, '2026-10-01'), await capture(t2, 20, '2026-10-03')]
await writeFile(resolve('../../.runtime/upgrade-g1-lineage.json'), JSON.stringify({ database: fixture.database, project_id: fixture.project_id, captures }, null, 2))
const browser = await chromium.launch(), contexts = [], errors = [], results = []
async function pageFor(width) {
  const context = await browser.newContext({ viewport: { width, height: 1000 }, serviceWorkers: 'block' }); contexts.push(context)
  await context.addInitScript(({ login, projectId, base }) => {
    if (location.origin !== base || sessionStorage.getItem('isolated-init')) return
    localStorage.setItem('token', login.access_token); localStorage.setItem('user', JSON.stringify(login.user)); localStorage.setItem('currentProjectId', projectId); sessionStorage.setItem('isolated-init', '1')
  }, { login: manager, projectId: fixture.project_id, base })
  await context.route('**/*', route => new URL(route.request().url()).origin === base ? route.continue() : route.abort())
  const page = await context.newPage(); page.on('pageerror', e => errors.push(e.message)); return page
}
try {
  const page = await pageFor(1440); await page.goto(`${base}/project-control/plan?view=physical`)
  await page.getByRole('heading', { name: '物理进度', exact: true }).waitFor()
  await page.getByTestId('physical-actual').waitFor()
  await page.getByLabel('进度发生截点', { exact: true }).fill('2026-10-04')
  await page.getByRole('button', { name: '新建进度基准', exact: true }).click()
  await page.getByLabel('基准有效日', { exact: true }).fill('2026-10-01')
  await page.getByLabel('计划数据日期', { exact: true }).fill('2026-10-04')
  await page.getByLabel('批准基线编号').fill('PB1')
  await page.getByLabel('基准来源及确认说明').fill('隔离软件验收批准计划，工作量点60/40；非真实项目批准')
  for (const [task, label, weight, plan] of [[t1, 'FILL', '60', '90'], [t2, 'DRAIN', '40', '30']]) {
    await page.getByLabel('添加进度任务', { exact: true }).click(); await page.getByRole('option', { name: new RegExp(`^${label} ·`) }).click()
    await page.getByRole('button', { name: '加入任务', exact: true }).click()
    await page.getByLabel(`物理权重 ${label}`).fill(weight)
    await page.getByLabel(`目标与权重来源 ${label}`).fill(`PB1/${label}/isolated`)
    await page.getByRole('button', { name: `添加计划点 ${label}`, exact: true }).click()
    await page.getByLabel(`计划截止日 ${label} 1`, { exact: true }).fill('2026-10-04')
    await page.getByLabel(`累计计划量 ${label} 1`, { exact: true }).fill(plan)
    await page.getByLabel(`计划点来源 ${label} 1`, { exact: true }).fill(`PB1/${label}/Oct04/isolated`)
  }
  const [saved] = await Promise.all([page.waitForResponse(r => r.url().includes('/progress/bases?') && r.request().method() === 'POST'), page.getByRole('button', { name: '确认保存物理进度基准', exact: true }).click()])
  assert.equal(saved.status(), 200, await saved.text()); const basis = (await saved.json()).data
  await page.getByText(/物理进度基准版本 1 已保存/).waitFor()
  await page.waitForFunction(() => document.querySelector('[data-testid="physical-actual"]')?.textContent === '64%')
  assert.equal(await page.getByTestId('physical-plan').textContent(), '78%'); assert.equal(await page.getByTestId('physical-gap').textContent(), '-14个百分点')
  await page.screenshot({ path: resolve(output, 'physical-1440.png'), fullPage: true })
  await call(`/progress/bases?project_id=${fixture.project_id}`, viewer.access_token, 'POST', { ...basis, request_id: crypto.randomUUID() }, 403)
  const readable = await call(`/progress/metrics?project_id=${fixture.project_id}&as_of=2026-10-04`, viewer.access_token)
  assert.equal(Number(readable.actual_percent), 64); assert.equal(Number(readable.planned_percent), 78); assert.equal(Number(readable.gap_pp), -14)
  results.push({ name: 'confirmed-plan-real-approved-ledger-64-78-minus14', passed: true, basis_id: basis.id })
  const mobile = await pageFor(390); await mobile.goto(`${base}/project-control/plan?view=physical`)
  await mobile.getByTestId('physical-actual').waitFor(); await mobile.getByLabel('进度发生截点', { exact: true }).fill('2026-10-04')
  await mobile.getByRole('button', { name: '查询进度', exact: true }).click()
  await mobile.waitForFunction(() => document.querySelector('[data-testid="physical-actual"]')?.textContent === '64%')
  assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false)
  await mobile.evaluate(() => window.scrollTo(0, 0)); await mobile.screenshot({ path: resolve(output, 'physical-390.png'), fullPage: true })
  results.push({ name: 'persisted-physical-readback-390', passed: true })
  assert.deepEqual(errors, [])
  await writeFile(resolve(output, 'results.json'), JSON.stringify({ database: fixture.database, results, business_database_modified: false }, null, 2))
  console.log(JSON.stringify({ output, passed: results.length }))
} catch (e) {
  for (const [i, context] of contexts.entries()) for (const page of context.pages()) await page.screenshot({ path: resolve(output, `failure-${i}.png`), fullPage: true }).catch(() => {})
  await writeFile(resolve(output, 'failure.json'), JSON.stringify({ error: e.message, stack: e.stack, results, errors }, null, 2)); throw e
} finally { for (const context of contexts) await context.close(); await browser.close() }
