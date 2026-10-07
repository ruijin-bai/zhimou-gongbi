import { chromium } from 'playwright'
import assert from 'node:assert/strict'
const base = process.env.ZHIMOU_REGRESSION_BASE_URL || 'http://localhost:3000'
const browser = await chromium.launch()
const page = await browser.newPage({ serviceWorkers: 'block' })
const writes = [], errors = []
page.on('pageerror', e => errors.push(e.message))
await page.addInitScript(() => {
 localStorage.setItem('token', 'synthetic-field-boundary')
 localStorage.setItem('user', JSON.stringify({ id: 'synthetic', role: 'admin', full_name: '合成验证员' }))
})
await page.route(url => url.pathname.startsWith('/api/'), async route => {
 if (route.request().method() !== 'GET') writes.push(route.request().url())
 const path = new URL(route.request().url()).pathname
 await route.fulfill({ json: { code: 200, data: path.endsWith('/projects') ? [{ id: 'synthetic', name: '合成项目', code: 'SYN' }] : {} } })
})
try {
 for (const [path, tabs] of [['/images?mode=demo', ['现场影像','采集上传','AI观察']], ['/issues?mode=demo', ['问题研判','整改跟踪','独立复查']]]) {
  await page.goto(base + path)
  await page.getByText('合成项目', {exact:true}).waitFor()
  for (const tab of tabs) {
   await page.getByRole('button', {name:tab,exact:true}).click()
   await page.getByRole('note', {name:'数据与保存范围'}).waitFor()
  }
  await page.getByRole('button', {name:tabs[0],exact:true}).click()
  const save = page.getByRole('button', {name:path.startsWith('/images') ? '保存本机模拟草稿' : '保存本机研判草稿',exact:true})
  await save.click()
  assert.ok(await page.evaluate(() => Object.keys(localStorage).some(k => k.startsWith('gongbi:'))))
  for (const width of [1440,1024,768]) {
   await page.setViewportSize({width,height:1000})
   const box = await page.getByRole('note', {name:'数据与保存范围'}).boundingBox()
   assert.ok(box && box.x >= 0 && box.x + box.width <= width + 1)
  }
 }
 assert.deepEqual(writes,[])
 assert.deepEqual(errors,[])
 console.log('PASS both workspaces, six tabs, local-save actions, three widths, zero business writes')
} finally {await browser.close()}
