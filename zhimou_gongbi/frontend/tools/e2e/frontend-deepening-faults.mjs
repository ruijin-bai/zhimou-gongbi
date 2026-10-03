/** 真实组件浏览器故障回归。所有业务请求由合成接收器拦截，不连接业务库。 */
import fs from 'node:fs'
import path from 'node:path'
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const base = process.env.ZHIMOU_UI_TEST_BASE || 'http://127.0.0.1:3918'
const target = new URL(base)
if (!['localhost', '127.0.0.1'].includes(target.hostname) || ['3000', '8000', '8001'].includes(target.port)) {
  throw new Error('浏览器故障回归只能运行在独立本机测试端口')
}
const out = path.resolve('output/playwright/frontend-deepening/fault-regression')
fs.mkdirSync(out, { recursive: true })
const fixture = path.join(out, 'harness.html')
fs.writeFileSync(fixture, `<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><div id="root"></div>
<script type="module">
import React from 'react'; import {createRoot} from 'react-dom/client';
const kind = new URLSearchParams(location.search).get('kind') || 'weekly';
window.__saved = 0;
if (kind === 'mobile') {
  await import('/src/mobile/mobile.css');
  const {default: App} = await import('/src/mobile/MobileApp.tsx');
  createRoot(document.getElementById('root')).render(React.createElement(App));
} else {
  const {default: Editor} = await import('/src/components/report/ReportEditor.tsx');
  const report = {id:'synthetic-report',status:'draft',progress:'原草稿',week_start:'2026-06-01',
    week_end:'2026-06-07',month:'2026-06',expected_days:7,reported_days:7,missing_dates:[],
    evidence:null,plan_comparison:[],workpoint_breakdown:null,issue_stats:null};
  createRoot(document.getElementById('root')).render(React.createElement(Editor, {
    report,type:kind,onSaved:()=>{window.__saved += 1}
  }));
}
</script></html>`)

const browser = await chromium.launch()
const results = { started_at: new Date().toISOString(), mode: 'real-components-synthetic-transport', cases: [] }
const envelope = (data, message = 'ok') => JSON.stringify({ code: 200, data, message })
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jS1EAAAAASUVORK5CYII=', 'base64')

async function intercept(context, businessHandler) {
  await context.route('**/*', async (route) => {
    const url = new URL(route.request().url())
    if (url.origin !== target.origin) return route.abort()
    if (url.pathname.startsWith('/api/')) return businessHandler(route, url)
    return route.continue()
  })
}

async function reportCase(kind) {
  const context = await browser.newContext()
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  let saveFails = true
  let patches = 0
  let submissions = 0
  const order = []
  await intercept(context, async (route, url) => {
    const method = route.request().method()
    if (method === 'PATCH') {
      patches += 1; order.push('save')
      await new Promise(resolve => setTimeout(resolve, 100))
      return route.fulfill({ status: saveFails ? 500 : 200, contentType: 'application/json',
        body: saveFails ? JSON.stringify({code:500,message:'模拟保存故障'}) : envelope({id:'synthetic-report'}) })
    }
    if (url.pathname.endsWith('/submit')) { submissions += 1; order.push('submit') }
    return route.fulfill({ contentType: 'application/json', body: envelope({items:[],id:'synthetic-report'}) })
  })
  await page.goto(`${base}/output/playwright/frontend-deepening/fault-regression/harness.html?kind=${kind}`)
  const progress = page.getByRole('textbox').first()
  await progress.fill('人工修订内容必须先保存')
  await page.getByRole('button', { name: '提交', exact: true }).click()
  await page.getByRole('alert').filter({hasText:'保存失败'}).waitFor()
  assert.equal(submissions, 0, '保存失败后不允许提交旧正文')
  assert.equal(await progress.inputValue(), '人工修订内容必须先保存')
  await page.screenshot({ path: path.join(out, `${kind}-save-failure.png`), fullPage: false })
  saveFails = false
  await page.getByRole('button', { name: '提交', exact: true }).click()
  await page.waitForFunction(() => window.__saved === 1)
  assert.deepEqual(order, ['save', 'save', 'submit'])
  assert.equal(patches, 2); assert.equal(submissions, 1); assert.deepEqual(errors, [])
  results.cases.push({id:`${kind}-save-before-submit`,passed:true,patches,submissions,order})
  await context.close()
}

async function mobileCase(abortStorage = false, multiBatch = false) {
  const context = await browser.newContext({ viewport:{width:390,height:844},isMobile:true,hasTouch:true,timezoneId:'Africa/Lagos' })
  await context.addInitScript(({abortStorage}) => {
    localStorage.setItem('zhimou:mobile:token','synthetic-test-token')
    localStorage.setItem('zhimou:mobile:user', JSON.stringify({id:'tech-a',username:'tech-a',full_name:'测试技术员',role:'technician'}))
    localStorage.setItem('zhimou:mobile:project','project-a')
    if (abortStorage) {
      const original = IDBObjectStore.prototype.put
      IDBObjectStore.prototype.put = function(...args) {
        const request = original.apply(this,args)
        if (this.name === 'upload-queue') request.addEventListener('success', () => this.transaction.abort())
        return request
      }
    }
  }, {abortStorage})
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  const attempts = []
  const stored = new Map()
  let loseResponse = !multiBatch
  await intercept(context, async (route, url) => {
    const reply = data => route.fulfill({contentType:'application/json',body:envelope(data)})
    if (url.pathname.endsWith('/projects')) return reply([{id:'project-a',name:'合成测试项目',code:'SYNTHETIC',status:'active',is_active:true}])
    if (url.pathname.endsWith('/workpoints/tree')) return reply([{id:'wp-a',name:'测试分项',code:'A',node_type:'subdivision',status:'active',children:[]}])
    if (url.pathname.endsWith('/daily-logs/report-candidates')) return reply({candidates:[{
      workpoint_id:'wp-a',name:'测试分项',code:'A',source_label:'合成候选',filled_today:false,reported_yesterday:false,
    }]})
    if (url.pathname.endsWith('/images/upload')) {
      const body = route.request().postDataBuffer().toString('utf8')
      const key = body.match(/name="idempotency_key"\r\n\r\n([^\r\n]+)/)?.[1]
      assert.ok(key?.startsWith('ml:'))
      assert.equal((body.match(/name="files";/g) || []).length,1,'每次请求仅一文件')
      attempts.push(key)
      if (!stored.has(key)) stored.set(key,{id:`image-${stored.size}`,project_id:'project-a',workpoint_id:'wp-a',recognition_status:'pending'})
      if (key.endsWith('#1') && loseResponse) { loseResponse=false; return route.abort('failed') }
      return reply([stored.get(key)])
    }
    return reply({items:[]})
  })
  await page.goto(`${base}/output/playwright/frontend-deepening/fault-regression/harness.html?kind=mobile`)
  await page.getByRole('button', {name:/测试分项.*合成候选/}).click()
  await page.locator('input[type=file][multiple]').setInputFiles([
    {name:'one.png',mimeType:'image/png',buffer:png},
    {name:'two.png',mimeType:'image/png',buffer:Buffer.concat([png,Buffer.from('different')])},
  ])
  await page.locator('input[type="datetime-local"]').fill('2026-10-02T00:30')
  if(multiBatch){
    await page.evaluate(()=>{Object.defineProperty(navigator,'onLine',{configurable:true,get:()=>false});window.dispatchEvent(new Event('offline'))})
    await page.getByRole('button',{name:'保存到待传队列',exact:true}).click();await page.locator('.queue-card').waitFor()
    await page.locator('.bottom-nav button').first().click();await page.locator('input[type="datetime-local"]').fill('2026-10-03T00:30')
    await page.locator('input[type=file][multiple]').setInputFiles([{name:'third.png',mimeType:'image/png',buffer:png},{name:'fourth.png',mimeType:'image/png',buffer:png}])
    await page.getByRole('button',{name:'保存到待传队列',exact:true}).click();await page.waitForFunction(()=>document.querySelectorAll('.queue-card').length===2)
    await page.evaluate(()=>{Object.defineProperty(navigator,'onLine',{configurable:true,get:()=>true});window.dispatchEvent(new Event('online'))})
    await page.getByText('没有待上传的现场数据',{exact:true}).waitFor()
    const links=await page.getByRole('link',{name:'填写本批日报（网页）',exact:true}).evaluateAll(elements=>elements.map(e=>e.getAttribute('href')))
    assert.equal(links.length,2);assert.ok(links[0].includes('date=2026-10-02'));assert.ok(links[1].includes('date=2026-10-03'));assert.ok(links[0].includes('images=image-0,image-1'));assert.ok(links[1].includes('images=image-2,image-3'));assert.equal(stored.size,4)
    results.cases.push({id:'mobile-two-batches-and-local-midnight-date',passed:true,batches:2,unique_records:4})
  }else await page.getByRole('button',{name:'提交到影像库',exact:true}).click()
  if (multiBatch) {
    // 两批独立交接已在上方验证。
  } else if (abortStorage) {
    await page.getByText(/本机暂存失败/).waitFor()
    assert.equal(attempts.length,0)
    assert.equal(await page.locator('.preview-item').count(),2,'事务回滚后保留原照片')
    results.cases.push({id:'mobile-storage-abort',passed:true,upload_requests:0,photos_retained:2})
  } else {
    await page.getByRole('heading',{name:'待上传',exact:true}).waitFor()
    assert.equal(await page.locator('.queue-card').count(),1,'未知回包必须保留本机任务')
    await page.getByRole('button',{name:'全部续传',exact:true}).click()
    await page.getByText('没有待上传的现场数据',{exact:true}).waitFor()
    const handoff=await page.getByRole('link',{name:'填写本批日报（网页）',exact:true}).getAttribute('href')
    assert.ok(handoff.includes('project_id=project-a'));assert.ok(handoff.includes('workpoint=wp-a'));assert.ok(handoff.includes('images=image-0,image-1'));assert.ok(handoff.includes('date=2026-10-02'))
    assert.equal(stored.size,2,'重试不能多创建影像')
    assert.equal(attempts.length,4)
    assert.equal(attempts[0],attempts[2]); assert.equal(attempts[1],attempts[3])
    results.cases.push({id:'mobile-multi-file-unknown-response',passed:true,upload_requests:4,unique_records:2,stable_keys:true})
  }
  assert.deepEqual(errors,[])
  await page.screenshot({path:path.join(out,multiBatch?'mobile-two-batches.png':abortStorage?'mobile-storage-abort.png':'mobile-resumed.png')})
  await context.close()
}

async function mobileIdentityCase() {
  const context = await browser.newContext({viewport:{width:390,height:844},timezoneId:'Africa/Lagos'})
  await context.addInitScript(() => {
    localStorage.setItem('zhimou:mobile:token','synthetic-token-a')
    localStorage.setItem('zhimou:mobile:user',JSON.stringify({id:'tech-a',username:'tech-a',full_name:'Tech A',role:'technician'}))
    localStorage.setItem('zhimou:mobile:project','project-a')
    Object.defineProperty(navigator,'onLine',{configurable:true,get:()=>false})
  })
  const page = await context.newPage()
  const errors=[]
  page.on('pageerror',error=>errors.push(error.message))
  await intercept(context,async(route,url)=>{
    const reply=data=>route.fulfill({contentType:'application/json',body:envelope(data)})
    if(url.pathname.endsWith('/auth/login')){
      const {username}=route.request().postDataJSON()
      const suffix=username==='tech-b'?'b':'a'
      return reply({access_token:`synthetic-token-${suffix}`,user:{id:`tech-${suffix}`,username,full_name:`Tech ${suffix.toUpperCase()}`,role:'technician'}})
    }
    if(url.pathname.endsWith('/projects')) return reply(['a','b'].map(s=>({id:`project-${s}`,name:`Project ${s.toUpperCase()}`,code:s,status:'active',is_active:true})))
    if(url.pathname.endsWith('/workpoints/tree')) return reply([{id:'wp-a',name:'测试分项',code:'A',node_type:'subdivision',status:'active',children:[]}])
    if(url.pathname.endsWith('/daily-logs/report-candidates')) return reply({candidates:[{workpoint_id:'wp-a',name:'测试分项',code:'A',source_label:'合成候选',filled_today:false}]})
    assert.equal(route.request().method(),'GET','身份回归不得发送上传或业务修改请求')
    return reply({items:[]})
  })
  await page.goto(`${base}/output/playwright/frontend-deepening/fault-regression/harness.html?kind=mobile`)
  const pick=()=>page.getByRole('button',{name:/测试分项.*合成候选/}).click()
  const loginAs=async(name)=>{
    await page.locator('input[autocomplete=username]').fill(name)
    await page.locator('input[autocomplete=current-password]').fill('synthetic-password')
    await page.getByRole('button',{name:'登录并进入采集',exact:true}).click()
    await page.getByRole('button',{name:`Tech ${name==='tech-b'?'B':'A'} · 退出`,exact:true}).waitFor()
  }
  await pick()
  await page.locator('input[type=file][multiple]').setInputFiles({name:'a-original.png',mimeType:'image/png',buffer:png})
  await page.locator('input[type=datetime-local]').fill('2026-10-02T00:30')
  await page.getByText('补充现场备注与位置',{exact:true}).click();await page.locator('textarea').fill('A 原始现场说明')
  await page.getByRole('button',{name:'Tech A · 退出',exact:true}).click()
  await loginAs('tech-b')
  assert.equal(await page.locator('.preview-item').count(),0,'B 不得看到或采用 A 未提交照片')
  assert.equal(await page.locator('textarea').inputValue(),'')
  await pick()
  await page.locator('input[type=file][multiple]').setInputFiles({name:'b-own.png',mimeType:'image/png',buffer:png})
  await page.getByRole('button',{name:'保存到待传队列',exact:true}).click()
  await page.locator('.queue-card').waitFor()
  await page.getByRole('button',{name:'Tech B · 退出',exact:true}).click()
  await loginAs('tech-a')
  await page.locator('.bottom-nav button').first().click()
  assert.equal(await page.locator('.preview-item').count(),1,'A 切回须恢复原照片')
  assert.equal(await page.locator('input[type=datetime-local]').inputValue(),'2026-10-02T00:30')
  assert.equal(await page.locator('textarea').inputValue(),'A 原始现场说明')
  await page.locator('.context-bar select').selectOption('project-b')
  assert.equal(await page.locator('.preview-item').count(),0,'另一项目表单独立')
  await page.locator('.context-bar select').selectOption('project-a')
  assert.equal(await page.locator('.preview-item').count(),1)
  await page.evaluate(async()=>{
    const {offlineQueue}=await import('/src/mobile/offlineQueue.ts')
    const original=offlineQueue.put
    offlineQueue.put=async item=>{
      window.__savingLocal=true
      await new Promise(resolve=>{window.__finishLocal=resolve})
      offlineQueue.put=original
      return original(item)
    }
  })
  await page.getByRole('button',{name:'保存到待传队列',exact:true}).click()
  await page.waitForFunction(()=>window.__savingLocal)
  assert.equal(await page.getByRole('button',{name:'从相册选择',exact:true}).isDisabled(),true)
  assert.equal(await page.locator('textarea').isDisabled(),true)
  assert.equal(await page.getByRole('button',{name:'Tech A · 退出',exact:true}).isDisabled(),true)
  await page.locator('input[type=file][multiple]').setInputFiles({name:'late-selection.png',mimeType:'image/png',buffer:png})
  assert.equal(await page.locator('.preview-item').count(),1,'等待本机提交时不能追加未纳入快照的图片')
  await page.evaluate(()=>window.__finishLocal())
  await page.waitForFunction(()=>document.querySelectorAll('.queue-card').length===2)
  results.cases.push({id:'mobile-local-save-lock',passed:true,formLocked:true,snapshotFiles:1})
  const otherCard=page.locator('.queue-card').filter({hasText:'Tech B'})
  assert.equal(await otherCard.getByRole('button',{name:'移除本机数据',exact:true}).isDisabled(),true)
  const checks=await page.evaluate(async()=>{
    const {offlineQueue}=await import('/src/mobile/offlineQueue.ts')
    const items=await offlineQueue.list()
    const b=items.find(item=>item.ownerId==='tech-b')
    const a=items.find(item=>item.ownerId==='tech-a')
    let deleteBlocked=false,claimBlocked=false,wrongProjectBlocked=false
    try{await offlineQueue.removeOwned(b.id,{ownerId:'tech-a',projectId:'project-a'})}catch{deleteBlocked=true}
    try{await offlineQueue.assignOwner(b.id,{id:'tech-a',name:'Tech A'},'project-a')}catch{claimBlocked=true}
    try{await offlineQueue.removeOwned(a.id,{ownerId:'tech-a',projectId:'project-b'})}catch{wrongProjectBlocked=true}
    const legacy={...b,id:'legacy-test',ownerId:'',ownerName:'',clientRecordId:'legacy-stable-key'}
    await offlineQueue.put(legacy)
    const claimed=await offlineQueue.assignOwner(legacy.id,{id:'tech-a',name:'Tech A'},'project-a')
    await offlineQueue.removeOwned(legacy.id,{ownerId:'tech-a',projectId:'project-a'})
    return {deleteBlocked,claimBlocked,wrongProjectBlocked,count:(await offlineQueue.list()).length,
      owners:items.map(item=>({owner:item.ownerId,name:item.files[0].name})),stableClaim:claimed.clientRecordId==='legacy-stable-key'}
  })
  assert.equal(checks.deleteBlocked,true);assert.equal(checks.claimBlocked,true);assert.equal(checks.wrongProjectBlocked,true)
  assert.equal(checks.count,2);assert.equal(checks.stableClaim,true)
  assert.deepEqual(checks.owners.map(item=>`${item.owner}:${item.name}`).sort(),['tech-a:a-original.png','tech-b:b-own.png'])
  await page.locator('.queue-card').filter({hasText:'Tech A'}).getByRole('button',{name:'移除本机数据',exact:true}).click()
  await page.waitForFunction(()=>document.querySelectorAll('.queue-card').length===1)
  assert.deepEqual(errors,[])
  results.cases.push({id:'mobile-draft-and-queue-identity',passed:true,accountSwitchRestored:true,projectSwitchRestored:true,foreignDeleteBlocked:true,foreignClaimBlocked:true})
  await page.screenshot({path:path.join(out,'mobile-identity-isolation.png')})
  await context.close()
}

async function mobileStaleAuthCase() {
  const context=await browser.newContext({viewport:{width:390,height:844}})
  await context.addInitScript(()=>{
    localStorage.setItem('zhimou:mobile:token','synthetic-token-a')
    localStorage.setItem('zhimou:mobile:user',JSON.stringify({id:'tech-a',username:'tech-a',full_name:'Tech A',role:'technician'}))
    localStorage.setItem('zhimou:mobile:project','project-a')
  })
  const page=await context.newPage()
  const held=[]
  await intercept(context,async(route,url)=>{
    const reply=data=>route.fulfill({contentType:'application/json',body:envelope(data)})
    if(url.pathname.endsWith('/auth/login')) return reply({access_token:'synthetic-token-b',user:{id:'tech-b',username:'tech-b',full_name:'Tech B',role:'technician'}})
    if(route.request().headers().authorization==='Bearer synthetic-token-a' && ['/api/v1/projects','/api/v1/images'].includes(url.pathname)){
      await new Promise(resolve=>held.push(resolve))
      return route.fulfill({status:401,contentType:'application/json',body:JSON.stringify({code:401,message:'late synthetic unauthorized'})})
    }
    if(url.pathname.endsWith('/projects')) return reply([{id:'project-a',name:'Project A',code:'A',status:'active',is_active:true}])
    return reply(url.pathname.endsWith('/workpoints/tree')?[]:{items:[],candidates:[]})
  })
  await page.goto(`${base}/output/playwright/frontend-deepening/fault-regression/harness.html?kind=mobile`)
  const deadline=Date.now()+5000
  while(held.length<2 && Date.now()<deadline) await new Promise(resolve=>setTimeout(resolve,20))
  assert.equal(held.length,2)
  await page.getByRole('button',{name:'Tech A · 退出',exact:true}).click()
  await page.locator('input[autocomplete=username]').fill('tech-b')
  await page.locator('input[autocomplete=current-password]').fill('synthetic-password')
  await page.getByRole('button',{name:'登录并进入采集',exact:true}).click()
  await page.getByRole('button',{name:'Tech B · 退出',exact:true}).waitFor()
  held.forEach(resolve=>resolve())
  await page.waitForLoadState('networkidle')
  assert.equal(await page.getByRole('button',{name:'Tech B · 退出',exact:true}).isVisible(),true,'旧账号迟到401不得清除新账号登录')
  results.cases.push({id:'mobile-stale-auth-responses',passed:true,late401s:2,newLoginPreserved:true})
  await context.close()
}

try {
  await reportCase('weekly')
  await reportCase('monthly')
  await mobileCase()
  await mobileCase(true)
  await mobileCase(false, true)
  await mobileIdentityCase()
  await mobileStaleAuthCase()
} catch (error) {
  results.failure = error.stack
  process.exitCode = 1
} finally {
  results.finished_at = new Date().toISOString()
  fs.writeFileSync(path.join(out,'result.json'),JSON.stringify(results,null,2))
  console.log(JSON.stringify(results,null,2))
  await browser.close()
}
