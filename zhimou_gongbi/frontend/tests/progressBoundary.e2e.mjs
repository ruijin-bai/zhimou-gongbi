import { chromium } from 'playwright'
import assert from 'node:assert/strict'
const base = process.env.ZHIMOU_REGRESSION_BASE_URL || 'http://localhost:3000'
const browser = await chromium.launch()
const page = await browser.newPage({ serviceWorkers: 'block' })
const errors = [], writes = []
page.on('pageerror', e => errors.push(e.message))
await page.addInitScript(() => {
  localStorage.setItem('token', 'synthetic-boundary')
  localStorage.setItem('user', JSON.stringify({ id: 'synthetic', role: 'admin', full_name: '合成验证员' }))
})
await page.route(url => url.pathname.startsWith('/api/'), async route => {
  if (route.request().method() !== 'GET') writes.push(route.request().url())
  const path = new URL(route.request().url()).pathname
  await route.fulfill({ json: { code: 200, data: path.endsWith('/projects') ? [{ id: 'synthetic-project', name: '合成项目', code: 'SYN' }] : {} } })
})
try {
  await page.goto(base + '/project-control/plan')
  await page.getByText('合成项目', { exact: true }).waitFor()
  await page.getByRole('note', { name: '数据与保存范围' }).waitFor()
  await page.getByRole('button', { name: '查看模拟分析', exact: true }).click()
  await page.getByText('AI诊断接口已预留，尚未配置服务；当前为固定示例说明，未调用模型。', { exact: false }).waitFor()
  await page.getByLabel('核查责任人').fill('合成核查人')
  await page.getByLabel('核查期限').fill('2026-10-20')
  await page.getByRole('button', { name: '保存本机模拟事项', exact: true }).click()
  await page.getByRole('button', { name: '本机模拟事项已保存', exact: true }).waitFor()
  await page.reload()
  await page.getByRole('button', { name: '本机模拟事项已保存', exact: true }).waitFor()
  for (const width of [1440, 1024, 768]) {
    await page.setViewportSize({ width, height: 1000 })
    const note = page.getByRole('note', { name: '数据与保存范围' })
    assert.equal(await note.isVisible(), true)
    const box = await note.boundingBox()
    assert.ok(box.x >= 0 && box.x + box.width <= width + 1)
  }
  await page.getByRole('button', { name: '进入正式业务 →', exact: true }).click()
  await page.waitForURL('**/project-control/plan?mode=real')
  assert.deepEqual(writes, [])
  console.log('PASS visible boundary, local persistence, no business writes, formal entry, three widths')
} finally { await browser.close() }
