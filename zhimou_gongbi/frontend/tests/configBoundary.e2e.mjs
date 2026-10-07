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
 await page.goto(base + '/settings/project')
 await page.getByText('合成项目', {exact:true}).waitFor()
 for (const category of ['配置概览','项目与工程结构','采集与报告规则','AI与自动化','进度与预警规则','权限与审批','模板与推广']) {
  await page.getByRole('button', {name:category,exact:true}).click()
  const note=page.getByRole('note', {name:'配置生效范围'})
  await note.waitFor()
  assert.ok((await note.innerText()).includes(category==='配置概览'?'本次页面有效':'当前浏览器'))
  if (!['配置概览','项目与工程结构'].includes(category)) {
   const text = await note.innerText()
   assert.ok(text.includes('正式入口：'))
   assert.ok(text.includes('独立审批才生效'))
   assert.ok(!text.includes('页面中的启用、发布与审批均为模拟状态'))
  }
  await page.getByRole('button', {name:category==='配置概览'?'保留本次页面草稿':'保存本机模拟草稿',exact:true}).click()
  for (const width of [1440,1024,768]) {
   await page.setViewportSize({width,height:1000})
   const box=await note.boundingBox()
   assert.ok(box && box.x>=0 && box.x+box.width<=width+1)
  }
 }
 assert.deepEqual(writes,[])
 assert.deepEqual(errors,[])
 console.log('PASS seven configuration pages: accurate scope, save actions, three widths, zero writes')
} finally {await browser.close()}
