import assert from 'node:assert/strict'
import {chromium} from 'playwright'
import {mkdir} from 'node:fs/promises'
const browser=await chromium.launch(),out='output/mobile-nav-v3-2026-10-07'
await mkdir(out,{recursive:true})
const context=await browser.newContext({viewport:{width:390,height:844},serviceWorkers:'block'}),page=await context.newPage(),errors=[];let api=0
page.on('pageerror',e=>errors.push(e.message));await context.route('**/api/**',r=>{api++;return r.abort()})
try{
 await page.goto(`${process.env.MOBILE_TEST_BASE || 'http://127.0.0.1:3000'}/mobile/?mode=demo`);const nav=page.getByRole('navigation',{name:'手机工作导航'})
 for(const width of [320,360,390,430,520,667]){
  await page.setViewportSize({width,height:844})
  for(const label of ['首页','现场圈','采集','问题','我的']){
   await nav.getByRole('button',{name:label,exact:true}).click();await page.waitForTimeout(80)
   assert.equal(await nav.locator('[aria-current=page]').innerText(),label)
   const box=await nav.boundingBox();assert.ok(Math.abs(box.y+box.height-844)<1)
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
   for(const btn of await nav.getByRole('button').all())assert.ok((await btn.boundingBox()).height>=44)
  }
  await nav.screenshot({path:out+`/nav-${width}.png`})
  assert.equal(await nav.locator('.mw-nav-capture .mw-nav-icon').evaluate(e=>getComputedStyle(e).borderRadius),'50%')
 }
 await page.setViewportSize({width:390,height:844});await page.getByRole('button',{name:'查看办理提醒',exact:true}).click();await page.getByRole('heading',{name:'消息中心',exact:true}).waitFor();await page.screenshot({path:out+'/messages-390.png',fullPage:true})
 await page.evaluate(()=>document.documentElement.classList.add('mobile-keyboard-open'));assert.equal(await nav.isVisible(),false);await page.evaluate(()=>document.documentElement.classList.remove('mobile-keyboard-open'));assert.equal(await nav.isVisible(),true)
 assert.deepEqual(errors,[]);assert.equal(api,0);console.log('PASS five destinations / six widths / touch targets / round camera / secondary page / keyboard hide / zero API')
}finally{await browser.close()}
