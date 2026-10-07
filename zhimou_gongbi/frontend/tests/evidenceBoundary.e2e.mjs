import { chromium } from 'playwright'
import assert from 'node:assert/strict'
const base = process.env.ZHIMOU_REGRESSION_BASE_URL || 'http://localhost:3000'
const browser = await chromium.launch()
const page = await browser.newPage({ serviceWorkers: 'block' })
const writes = [], errors = [], downloads = []
page.on('pageerror', e => errors.push(e.message))
page.on('download', d => downloads.push(d.suggestedFilename()))
await page.addInitScript(() => {
 localStorage.setItem('token', 'synthetic-evidence-boundary')
 localStorage.setItem('user', JSON.stringify({ id: 'synthetic', role: 'admin', full_name: '合成验证员' }))
})
await page.route(url => url.pathname.startsWith('/api/'), async route => {
 if (route.request().method() !== 'GET') writes.push(route.request().url())
 const path = new URL(route.request().url()).pathname
 let data = {}
 if (path.endsWith('/projects')) data = [{ id: 'synthetic-project', name: '合成项目', code: 'SYN' }]
 if (path.endsWith('/workpoints')) data = []
 if (path.endsWith('/data-assets/overview')) data = { summary: {}, ledger: { amounts: [], approved_logs_without_ledger: [] }, records: [], fields: [], metrics: [], quality: {} }
 if (path.endsWith('/provenance/summary')) data = { scope: 'current_project', daily_logs: {}, site_images: {}, total: {}, real_totals: {}, caveats: [] }
 await route.fulfill({ json: { code: 200, data } })
})
try {
 await page.goto(base + '/project-control/ledger')
 await page.getByText('合成项目', { exact: true }).waitFor()
 await page.getByRole('button', { name: '创建模拟资料包', exact: true }).click()
 await page.getByRole('button', { name: '创建模拟草稿', exact: true }).click()
 await page.getByText('本次页面草稿', { exact: true }).waitFor()
 await page.reload()
 await page.getByText('示例预览', { exact: true }).waitFor()
 await page.getByRole('button', { name: '检查模拟资料包', exact: true }).click()
 assert.equal(await page.getByRole('button', { name: '人工确认冻结（缺项未处理）', exact: true }).isDisabled(), true)
 await page.getByRole('button', { name: '关闭证据详情', exact: true }).click()
 for (const width of [1440, 1024, 768]) {
  await page.setViewportSize({ width, height: 1000 })
  const box = await page.getByRole('note', { name: '数据与保存范围' }).boundingBox()
  assert.ok(box && box.x >= 0 && box.x + box.width <= width + 1)
 }
 assert.deepEqual(writes, [])
 assert.deepEqual(downloads, [])
 await page.getByRole('button', { name: '进入正式台账', exact: true }).click()
 await page.waitForURL('**/project-control/ledger?mode=real')
 await page.getByRole('button', { name: '导出证据包', exact: true }).waitFor()
 assert.deepEqual(errors, [])
 console.log('PASS session draft resets; freeze disabled; no demo writes/downloads; three widths; formal entry')
} finally { await browser.close() }
