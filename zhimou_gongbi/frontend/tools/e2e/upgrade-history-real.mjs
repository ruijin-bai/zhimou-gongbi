/** Original workbook management UI, durable lost response, permission and activation-off. */
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { readFile, mkdir, writeFile } from 'node:fs/promises'
import { createHash } from 'node:crypto'
import { resolve } from 'node:path'
const base = 'http://127.0.0.1:3160', api = `${base}/api/v1`
const fixture = JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'), 'utf8'))
assert.equal(fixture.db_port, 55439); assert.match(fixture.database, /^upgrade_ui_[a-f0-9]+$/)
const source = 'D:/桌面/CHEC/P00-莱基疏港路★/产值计算/产值计算表更正7.20/产值计算表7.22.xlsx'
const digest = createHash('sha256').update(await readFile(source)).digest('hex')
const output = resolve('../../output/playwright/upgrade-history-real', new Date().toISOString().replace(/[:.]/g, '-'))
await mkdir(output, { recursive: true })
async function call(path, token, method = 'GET', body, expected = 200) {
  const response = await fetch(api + path, { method, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, ...(body ? { body: JSON.stringify(body) } : {}) })
  const result = await response.json(); assert.equal(response.status, expected, JSON.stringify(result)); return result.data
}
const manager = await call('/auth/login', null, 'POST', { username: 'upgrade-manager', password: 'isolated-test-only' })
const viewer = await call('/auth/login', null, 'POST', { username: 'upgrade-viewer', password: 'isolated-test-only' })
const before = await call(`/ledger/tasks/${fixture.task_id}/entries?project_id=${fixture.project_id}`, manager.access_token)
const browser = await chromium.launch(), errors = [], contexts = [], results = []
async function pageFor(width, login = manager) {
  const context = await browser.newContext({ viewport: { width, height: 1000 }, serviceWorkers: 'block' }); contexts.push(context)
  await context.addInitScript(({ login, projectId, base }) => {
    if (location.origin !== base || sessionStorage.getItem('isolated-init')) return
    localStorage.setItem('token', login.access_token); localStorage.setItem('user', JSON.stringify(login.user)); localStorage.setItem('currentProjectId', projectId)
    sessionStorage.setItem('isolated-init', '1')
  }, { login, projectId: fixture.project_id, base })
  await context.route('**/*', route => new URL(route.request().url()).origin === base ? route.continue() : route.abort())
  const page = await context.newPage(); page.on('pageerror', e => errors.push(e.message)); return page
}
try {
  const page = await pageFor(1440)
  await page.goto(`${base}/settings/project?tab=history`)
  await page.getByRole('heading', { name: '历史产值与开累期初', exact: true }).waitFor()
  await page.waitForFunction(() => !document.querySelector('[data-testid="history-file"]')?.disabled)
  await page.getByTestId('history-file').setInputFiles(source)
  const [response] = await Promise.all([page.waitForResponse(r => r.url().endsWith('/historical-values/preview')), page.getByRole('button', { name: '解析预览', exact: true }).click()])
  assert.equal(response.status(), 200); const preview = (await response.json()).data
  await page.getByText('13221832.95', { exact: false }).waitFor()
  await page.getByLabel('币种（三字母）').fill('USD')
  await page.getByLabel('原表工作表').click(); await page.getByRole('option', { name: 'LOT2', exact: true }).click()
  await page.getByLabel('币种（三字母）').fill('USD')
  await page.getByRole('button', { name: /后台任务关联/ }).click()
  const sourceItem = preview.sheets.find(s => s.sheet === 'LOT2').opening_preview.quantity_items.find(q => q.unit.toLowerCase().replace('³', '3') === 'm3')
  assert.ok(sourceItem)
  await page.getByLabel('查找原表清单', { exact: true }).fill(sourceItem.boq_code)
  await page.getByLabel(`原表${sourceItem.source_row}对应任务`, { exact: true }).click()
  await page.getByRole('option', { name: /隔离填筑任务/ }).click()
  await page.getByRole('button', { name: /后台任务关联/ }).click()
  let lost = false, committedId
  // Pause the native response after actual binary upload. route.fetch cannot replay
  // Chromium's file-backed multipart body, so it cannot simulate this boundary.
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('Fetch.enable', { patterns: [{ urlPattern: '*/historical-values/batches', requestStage: 'Response' }] })
  cdp.on('Fetch.requestPaused', async event => {
    try {
      if (event.request.method !== 'POST' || lost) { await cdp.send('Fetch.continueResponse', { requestId: event.requestId }); return }
      lost = true
      const body = await cdp.send('Fetch.getResponseBody', { requestId: event.requestId })
      const result = JSON.parse(body.base64Encoded ? Buffer.from(body.body, 'base64').toString('utf8') : body.body)
      assert.equal(event.responseStatusCode, 200, JSON.stringify(result)); committedId = result.data.id
      await cdp.send('Fetch.failRequest', { requestId: event.requestId, errorReason: 'Failed' })
    } catch (e) { errors.push(e.message); await cdp.send('Fetch.continueResponse', { requestId: event.requestId }).catch(() => {}) }
  })
  await page.getByRole('button', { name: '保存映射批次', exact: true }).click()
  await page.getByText(/重试保留同一请求编号/).waitFor()
  const retried = page.waitForResponse(r => r.url().endsWith('/historical-values/batches') && r.request().method() === 'POST')
  await page.getByRole('button', { name: '保存映射批次', exact: true }).click()
  const saved = await retried; assert.equal(saved.status(), 200); const batch = (await saved.json()).data
  assert.equal(batch.id, committedId); assert.equal(batch.state, 'staged'); assert.equal(batch.reconciliation.activation_blockers.length, 1)
  await page.getByText(/历史映射批次已保存/).waitFor()
  assert.equal(await page.getByRole('button', { name: /启用本批期初/ }).count(), 0)
  await page.screenshot({ path: resolve(output, 'saved-batch-1440.png'), fullPage: true })
  const listed = await call(`/historical-values/batches?project_id=${fixture.project_id}`, manager.access_token)
  assert.equal(listed.activation_enabled, false); assert.equal(listed.items.length, 1)
  const retained = await call(`/historical-values/batches/${batch.id}`, manager.access_token)
  assert.equal(retained.mapping.scopes[1].task_links[0].work_task_id, fixture.task_id)
  assert.equal(retained.preview.sheets[0].periods.at(-1).cumulative_vs_period_cent_delta, '-321562.50')
  await call(`/historical-values/batches/${batch.id}/activate`, manager.access_token, 'POST', {}, 403)
  const openings = await call(`/historical-values/opening/versions?project_id=${fixture.project_id}`, viewer.access_token)
  assert.equal(openings.items.length, 0)
  await call(`/historical-values/batches/${batch.id}`, viewer.access_token, 'GET', null, 403)
  assert.deepEqual(await call(`/ledger/tasks/${fixture.task_id}/entries?project_id=${fixture.project_id}`, manager.access_token), before)
  results.push({ name: 'original-preview-map-lost-response-retry', passed: true, batch_id: batch.id, activation_off: true })
  const mobile = await pageFor(390)
  await mobile.goto(`${base}/settings/project?tab=history`)
  await mobile.getByRole('button', { name: '回看批次', exact: true }).click()
  await mobile.getByText(/正在回看已保存/).waitFor()
  await mobile.getByRole('button', { name: '原始期间与对账出处', exact: true }).click()
  await mobile.getByRole('table', { name: 'LOT1原表行差异', exact: true }).waitFor()
  await mobile.waitForFunction(() => document.querySelector('table[aria-label="LOT1原始期间"]')?.closest('.MuiCollapse-root')?.classList.contains('MuiCollapse-entered'))
  assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false)
  await mobile.evaluate(() => window.scrollTo(0, 0))
  await mobile.screenshot({ path: resolve(output, 'readback-390.png'), fullPage: true })
  results.push({ name: 'persisted-original-readback-390', passed: true, grain_preserved: true })
  assert.deepEqual(errors, []); assert.equal(createHash('sha256').update(await readFile(source)).digest('hex'), digest)
  await writeFile(resolve(output, 'results.json'), JSON.stringify({ database: fixture.database, results, source_unchanged: true, business_database_modified: false }, null, 2))
  console.log(JSON.stringify({ output, passed: results.length }))
} catch (e) {
  for (const [i, context] of contexts.entries()) for (const page of context.pages()) await page.screenshot({ path: resolve(output, `failure-${i}.png`), fullPage: true }).catch(() => {})
  await writeFile(resolve(output, 'failure.json'), JSON.stringify({ error: e.message, stack: e.stack, results, errors }, null, 2)); throw e
} finally { for (const context of contexts) await context.close(); await browser.close() }
