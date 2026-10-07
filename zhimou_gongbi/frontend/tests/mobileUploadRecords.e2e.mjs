import {chromium} from 'playwright'
import assert from 'node:assert/strict'
import {mkdir} from 'node:fs/promises'
const browser=await chromium.launch(),page=await browser.newPage({viewport:{width:390,height:900},serviceWorkers:'block'})
await page.route('**/api/**',r=>r.abort())
try {
await page.goto(`${process.env.MOBILE_TEST_BASE || 'http://127.0.0.1:3000'}/mobile/?mode=demo`);await page.getByRole('button',{name:'我的',exact:true}).click();await page.getByRole('button',{name:/上传记录/}).click();await page.getByRole('heading',{name:'上传记录',exact:true}).waitFor();assert.equal(await page.locator('.ur-card').count(),2);await page.getByRole('heading',{name:/今天/}).waitFor();await page.getByRole('heading',{name:/昨天/}).waitFor();assert.equal(await page.locator('.ur-card .ur-icon').count(),4)
for(const width of [320,375,390,430,520,667]){await page.setViewportSize({width,height:900});assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),`overflow ${width}`)}
await page.setViewportSize({width:390,height:900});await mkdir('output/mobile-upload-records',{recursive:true});await page.screenshot({path:'output/mobile-upload-records/reference-390.png',fullPage:true})
await page.getByLabel('搜索上传记录').fill('整改');assert.equal(await page.locator('.ur-card').count(),1);await page.getByLabel('搜索上传记录').fill('');await page.getByRole('button',{name:'日报材料',exact:true}).click();assert.equal(await page.locator('.ur-card').count(),0);await page.getByRole('button',{name:'清除筛选'}).click();assert.equal(await page.locator('.ur-card').count(),2)
await page.getByRole('button',{name:/放大照片：/}).first().click();await page.getByRole('heading',{name:'影像预览'}).waitFor();await page.getByRole('button',{name:'关闭弹窗'}).click();await page.getByRole('button',{name:/查看上传详情：/}).first().click();await page.getByText(/上传时间：/).waitFor();await page.getByRole('button',{name:'引用到日报',exact:true}).click();await page.locator('.ur-page').waitFor({state:'detached'});await page.getByRole('button',{name:'我的',exact:true}).click();await page.getByRole('button',{name:/上传记录/}).click();await page.getByRole('button',{name:'继续采集',exact:true}).click();await page.locator('.ur-page').waitFor({state:'detached'});console.log('PASS: demo two records, six widths, search, category, reset, photo, details, diary and capture navigation')
}finally{await browser.close()}
