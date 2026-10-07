import assert from 'node:assert/strict'
import {chromium} from 'playwright'
const browser=await chromium.launch()
try {
 const context=await browser.newContext({viewport:{width:390,height:844}})
 const page=await context.newPage()
 await context.addInitScript(()=>{
   const viewport=new EventTarget();viewport.height=844
   Object.defineProperty(window,'visualViewport',{value:viewport})
 })
 await page.goto(process.env.P2_URL||'http://127.0.0.1:4317/mobile/?mode=demo')
 await page.getByRole('button',{name:'采集',exact:true}).click()
 await page.getByRole('button',{name:'选用示例照片',exact:true}).click()
 await page.getByLabel('现场备注',{exact:true}).fill('键盘核对保留文字')
 await page.evaluate(()=>{visualViewport.height=480;visualViewport.dispatchEvent(new Event('resize'))})
 assert.equal(await page.locator('.mc-upload-dock').isVisible(),false)
 assert.equal(await page.locator('.mw-bottom-nav').isVisible(),false)
 await page.evaluate(()=>{visualViewport.height=844;visualViewport.dispatchEvent(new Event('resize'))})
 assert.equal(await page.locator('.mc-upload-dock').isVisible(),true)
 assert.equal(await page.getByLabel('现场备注',{exact:true}).inputValue(),'键盘核对保留文字')
 await page.locator('.mc-save-state.saved').waitFor()
 await page.evaluate(async()=>{await navigator.serviceWorker.ready})
 await page.reload()
 await page.getByRole('button',{name:'采集',exact:true}).waitFor()
 await context.setOffline(true)
 await page.reload()
 await page.getByRole('button',{name:'采集',exact:true}).click()
 await page.waitForFunction(()=>document.querySelector('.mc-note textarea')?.value==='键盘核对保留文字')
 await context.setOffline(false)
 await page.reload()
 await page.getByRole('button',{name:'采集',exact:true}).waitFor()
 console.log('PASS: simulated keyboard avoidance/restoration, production offline reload, draft persistence and online recovery')
 await context.close()
} finally {await browser.close()}
