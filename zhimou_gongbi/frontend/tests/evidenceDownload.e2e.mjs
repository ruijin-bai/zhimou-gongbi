import { chromium } from 'playwright'
import assert from 'node:assert/strict'

const base = process.env.ZHIMOU_REGRESSION_BASE_URL || 'http://localhost:3000'
const browser = await chromium.launch()
const page = await browser.newPage({ serviceWorkers: 'block' })
const errors = [], downloads = [], exports = []
let mode = 'valid', release
page.on('pageerror', e => errors.push(e.message))
page.on('download', d => downloads.push(d.suggestedFilename()))
await page.addInitScript(() => {
  localStorage.setItem('token', 'synthetic-export-only')
  localStorage.setItem('user', JSON.stringify({ id: 'actor', role: 'admin', full_name: '合成验证员' }))
})
await page.route(url => url.pathname.startsWith('/api/'), async route => {
  const url = new URL(route.request().url()), path = url.pathname.replace('/api/v1', '')
  assert.equal(route.request().method(), 'GET')
  if (path === '/export/evidence-package') {
    exports.push(url)
    if (mode === 'deferred') await new Promise(resolve => { release = resolve })
    return route.fulfill(mode === 'invalid'
      ? { contentType: 'application/json', body: '{"error":"not an archive"}' }
      : { contentType: 'application/zip', body: Buffer.from('504b0506000000000000000000000000000000000000', 'hex') })
  }
  let data = {}
  if (path === '/projects') data = [{ id: 'a1000000-0000-4000-8000-000000000001', name: '合成项目', code: 'TEST' }]
  if (path === '/workpoints') data = []
  if (path === '/provenance/summary') data = { scope: 'current_project', daily_logs: {}, site_images: {}, total: { daily_logs: 0, site_images: 0 }, real_totals: { daily_logs: 0, site_images: 0 }, caveats: [] }
  if (path === '/data-assets/overview') data = { summary: { approved_log_count: 0, workpoint_count: 0 }, ledger: { amounts: [], approved_logs_without_ledger: [] }, records: [], fields: [], metrics: [], quality: {} }
  await route.fulfill({ json: { code: 200, data } })
})
try {
  await page.goto(`${base}/project-control/ledger?mode=real`)
  await page.getByLabel('开始日期', { exact: true }).fill('2026-10-01')
  await page.getByLabel('结束日期', { exact: true }).fill('2026-10-07')
  await page.getByLabel('已知事实截至（UTC）', { exact: true }).fill('2026-10-06')
  const button = page.getByRole('button', { name: '导出证据包', exact: true })
  await Promise.all([page.waitForEvent('download'), button.click()])
  assert.equal(exports[0].searchParams.get('record_scope'), 'approved_records')
  assert.equal(exports[0].searchParams.get('fact_cutoff'), '2026-10-06')
  assert.equal(exports[0].searchParams.get('date_from'), '2026-10-01')
  assert.equal(exports[0].searchParams.get('date_to'), '2026-10-07')
  mode = 'deferred'
  await button.click()
  await page.waitForFunction(() => document.body.textContent.includes('打包中'))
  while (!release) await new Promise(r => setTimeout(r, 20))
  await page.getByLabel('已知事实截至（UTC）', { exact: true }).fill('2026-10-07')
  release()
  await button.waitFor()
  assert.equal(downloads.length, 1)
  mode = 'invalid'
  await button.click()
  await page.getByText('服务返回了提示内容而非资料文件，请重试或联系管理员。', { exact: true }).waitFor()
  assert.equal(downloads.length, 1)
  assert.deepEqual(errors, [])
  console.log('PASS approved scope/cutoff; changed filters discard download; JSON response blocked; GET-only')
} catch (e) { console.log(await page.locator('body').innerText()); console.log(errors); throw e } finally { await browser.close() }
