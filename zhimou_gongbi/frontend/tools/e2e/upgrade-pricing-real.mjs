/** Pricing management→field capture→independent review→frozen ledger, real isolated PG/API. */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { readFile, mkdir, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'

const base = 'http://127.0.0.1:3160', api = `${base}/api/v1`
const fixture = JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'), 'utf8'))
assert.equal(fixture.db_port, 55439)
assert.match(fixture.database, /^upgrade_ui_[a-f0-9]+$/)
const output = resolve('../../output/playwright/upgrade-pricing-real', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(output, { recursive: true })
async function call(path, token, method = 'GET', body, status = 200) {
  const response = await fetch(api + path, { method, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, ...(body ? { body: JSON.stringify(body) } : {}) })
  const result = await response.json()
  assert.equal(response.status, status, `${path}: ${JSON.stringify(result)}`)
  return result.data
}
const manager = await call('/auth/login', null, 'POST', { username: 'upgrade-manager', password: 'isolated-test-only' })
const author = await call('/auth/login', null, 'POST', { username: 'upgrade-technician', password: 'isolated-test-only' })
const viewer = await call('/auth/login', null, 'POST', { username: 'upgrade-viewer', password: 'isolated-test-only' })
const browser = await chromium.launch(), contexts = [], errors = [], results = []
async function pageFor(login, width = 1440) {
  const context = await browser.newContext({ viewport: { width, height: 1000 }, serviceWorkers: 'block' })
  contexts.push(context)
  await context.addInitScript(({ login, projectId, base }) => {
    if (location.origin !== base || sessionStorage.getItem('isolated-init')) return
    localStorage.setItem('token', login.access_token); localStorage.setItem('user', JSON.stringify(login.user))
    localStorage.setItem('currentProjectId', projectId); sessionStorage.setItem('isolated-init', 'true')
  }, { login, projectId: fixture.project_id, base })
  await context.route('**/*', route => new URL(route.request().url()).origin === base ? route.continue() : route.abort())
  const page = await context.newPage()
  page.on('pageerror', e => errors.push(e.message))
  return page
}
try {
  const page = await pageFor(manager)
  await page.goto(`${base}/project-control/ledger?view=tasks`)
  await page.getByRole('button', { name: '配置任务', exact: true }).first().click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: /^量价版本/ }).click()
  await dialog.getByLabel('价格起始日', { exact: true }).fill('2026-10-01')
  await dialog.getByLabel('价格结束日（可留空）', { exact: true }).fill('2026-10-31')
  await dialog.getByRole('button', { name: '添加价格构成', exact: true }).click()
  for (const [index, share, rate] of [[0, '.75', '10'], [1, '.25', '12']]) {
    await dialog.getByLabel('清单编码', { exact: true }).nth(index).fill(`ISOLATED-B${index + 1}`)
    await dialog.getByLabel('清单来源（文件/单元格/认价单）', { exact: true }).nth(index).fill(`隔离软件验收输入!F${index + 1}`)
    await dialog.getByLabel('来源版本', { exact: true }).nth(index).fill('1')
    await dialog.getByLabel('互斥份额（0至1，未知留空）', { exact: true }).nth(index).fill(share)
    await dialog.getByLabel('构成单价（未知留空）', { exact: true }).nth(index).fill(rate)
    await dialog.getByLabel('构成币种（不默认）', { exact: true }).nth(index).fill('USD')
  }
  await dialog.getByLabel('本次价格依据与确认说明', { exact: true }).fill('隔离软件验收复合价格，不代表莱基认价')
  const save = page.waitForResponse(r => r.url().endsWith('/price-versions') && r.request().method() === 'POST')
  await dialog.getByRole('button', { name: '确认保存量价版本', exact: true }).click()
  const saved = await save
  assert.equal(saved.status(), 200, await saved.text())
  const v1 = (await saved.json()).data
  assert.equal(Number(v1.effective_unit_price), 10.5)
  await dialog.getByText('价格版本 1 已保存', { exact: false }).waitFor()
  await page.screenshot({ path: resolve(output, 'configured-price-1440.png'), fullPage: true })
  await dialog.getByRole('button', { name: '关闭', exact: true }).click()

  const field = await pageFor(author)
  await field.goto(`${base}/daily-logs/new`)
  await field.getByLabel('施工日期', { exact: true }).fill('2026-10-01')
  await field.waitForFunction(task => document.querySelector('[aria-label="施工任务 1"]')?.value === task, fixture.task_id)
  await field.getByLabel('现场情况 1', { exact: true }).fill('隔离软件验收：复合单价无照片填筑')
  await field.getByLabel('完成工程量 1', { exact: true }).fill('80')
  const submit = field.waitForResponse(r => r.url().endsWith('/submit') && r.request().method() === 'POST')
  await field.getByRole('button', { name: '提交', exact: true }).click()
  const submitted = await submit
  assert.equal(submitted.status(), 200)
  const record = (await submitted.json()).data, logId = record.items[0].daily_log_id
  assert.deepEqual(record.image_ids, [])
  await page.goto(`${base}/review?focus=${logId}`)
  await page.getByTestId(`review-queue-item-${logId}`).waitFor()
  await page.getByRole('button', { name: /批准/ }).last().click()
  await page.getByText('日报已批准', { exact: true }).waitFor()
  const entries = await call(`/ledger/tasks/${fixture.task_id}/entries?project_id=${fixture.project_id}`, manager.access_token)
  const entry = entries.items.find(e => e.source_log_id === logId)
  assert.ok(entry); assert.equal(Number(entry.amount_snapshot), 840)
  assert.equal(entry.pricing_basis.version_id, v1.id); assert.equal(entry.pricing_basis.components.length, 2)

  await page.goto(`${base}/project-control/ledger?view=tasks`)
  await page.getByRole('button', { name: '配置任务', exact: true }).first().click()
  await dialog.getByRole('button', { name: /^量价版本/ }).click()
  await dialog.getByLabel('保存方式', { exact: true }).click()
  await page.getByRole('option', { name: '修订版本 1 的完整期间', exact: true }).click()
  await dialog.getByLabel('构成单价（未知留空）', { exact: true }).first().fill('11.123456')
  await dialog.getByLabel('本次价格依据与确认说明', { exact: true }).fill('隔离价格修订，旧账本不重算')
  const revise = page.waitForResponse(r => r.url().endsWith('/price-versions') && r.request().method() === 'POST')
  await dialog.getByRole('button', { name: '确认保存量价版本', exact: true }).click()
  const revised = await revise
  assert.equal(revised.status(), 200, await revised.text())
  assert.equal(Number((await revised.json()).data.effective_unit_price), 11.342592)
  await dialog.getByText('价格版本 2 已保存', { exact: false }).waitFor()
  await dialog.getByLabel(/^本次修改原因/).fill('隔离改名，价格字段不经旧配置覆盖')
  await dialog.getByLabel('工序名称', { exact: true }).fill('隔离填筑任务（名称调整）')
  const edit = page.waitForResponse(r => r.url().endsWith(`/tasks/${fixture.task_id}`) && r.request().method() === 'PATCH')
  await dialog.getByRole('button', { name: '确认修改任务配置', exact: true }).click()
  const edited = await edit
  assert.equal(edited.status(), 200, await edited.text())
  await dialog.getByRole('button', { name: '关闭', exact: true }).click()
  const read = await call(`/ledger/tasks/${fixture.task_id}/entries?project_id=${fixture.project_id}`, manager.access_token)
  const unchanged = read.items.find(e => e.id === entry.id)
  assert.equal(Number(unchanged.amount_snapshot), 840); assert.equal(unchanged.pricing_basis.version_id, v1.id)
  const visible = await call(`/ledger/tasks/${fixture.task_id}/price-versions`, viewer.access_token)
  assert.equal(visible.items.length, 2)
  await call(`/ledger/tasks/${fixture.task_id}/price-versions`, viewer.access_token, 'POST', {
    request_id: 'viewer-denied', effective_from: '2027-01-01', note: 'denied', components: [{ boq_code: 'X', source_ref: 'isolated', source_version: '1', unit: 'm3' }] }, 403)
  await page.screenshot({ path: resolve(output, 'frozen-after-revision-1440.png'), fullPage: true })
  assert.deepEqual(errors, [])
  results.push({ name: 'composite-price-ui-capture-review-frozen-revision', passed: true, original_amount: '840.00', updated_price: '11.342592', viewer_write_denied: true })
} catch (e) {
  results.push({ name: 'composite-price-ui-capture-review-frozen-revision', passed: false, error: e.message })
  console.error(e)
} finally {
  await Promise.all(contexts.map(c => c.close())); await browser.close()
  await writeFile(resolve(output, 'results.json'), JSON.stringify({ database: fixture.database, business_database_modified: false, results }, null, 2))
  console.log(JSON.stringify({ output, results }))
}
if (results.some(r => !r.passed)) process.exitCode = 1
