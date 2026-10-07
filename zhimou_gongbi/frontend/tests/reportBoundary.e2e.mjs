import { chromium } from 'playwright'
import assert from 'node:assert/strict'
const base = process.env.ZHIMOU_REGRESSION_BASE_URL || 'http://localhost:3000'
const browser = await chromium.launch()
const page = await browser.newPage({ serviceWorkers: 'block' })
const writes = [], errors = []
page.on('pageerror', e => errors.push(e.message))
await page.addInitScript(() => {
 localStorage.setItem('token', 'synthetic-report-boundary')
 localStorage.setItem('user', JSON.stringify({ id: 'synthetic', role: 'admin', full_name: '合成验证员' }))
})
await page.route(url => url.pathname.startsWith('/api/'), async route => {
 if (route.request().method() !== 'GET') writes.push(route.request().url())
 const path = new URL(route.request().url()).pathname
 await route.fulfill({ json: { code: 200, data: path.endsWith('/projects') ? [{ id: 'synthetic', name: '合成项目', code: 'SYN' }] : {} } })
})
try {
 await page.goto(base + '/daily-logs?mode=demo')
 await page.getByText('合成项目', { exact: true }).waitFor()
 for (const [kind, edit, label] of [['施工日报','人工修改','模拟报告明日安排'], ['施工周报','人工可修改','模拟周报下周安排'], ['施工月报','人工可修改','模拟月报下月安排']]) {
  await page.getByRole('button', { name: kind, exact: true }).click()
  await page.getByRole('note', { name: '数据与保存范围' }).waitFor()
  await page.getByRole('button', { name: edit, exact: true }).click()
  await page.getByLabel(label, { exact: true }).fill('合成验证：'+kind)
  await page.getByRole('button', { name: '保存本机模拟草稿', exact: true }).click()
  await page.getByRole('button', { name: '完成编辑', exact: true }).click()
  await page.getByText('合成验证：'+kind, { exact: true }).waitFor()
 }
 await page.reload()
 for (const kind of ['施工日报','施工周报','施工月报']) {
  await page.getByRole('button', { name: kind, exact: true }).click()
  await page.getByText('合成验证：'+kind, { exact: true }).waitFor()
 }
 for (const width of [1440, 1024, 768]) {
  await page.setViewportSize({width, height:1000})
  const box = await page.getByRole('note', { name: '数据与保存范围' }).boundingBox()
  assert.ok(box && box.x >= 0 && box.x + box.width <= width + 1)
 }
 assert.deepEqual(writes, [])
 assert.deepEqual(errors, [])
 console.log('PASS three report types: explicit boundary, local save/reload, no writes, three widths')
} finally { await browser.close() }
