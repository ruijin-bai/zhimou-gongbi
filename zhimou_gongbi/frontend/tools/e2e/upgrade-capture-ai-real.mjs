/** Actual PG/API/native browser failure paths; explicitly no live model or accuracy claim. */
import assert from 'node:assert/strict'
import {chromium} from 'playwright'
import {readFile,mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
const base='http://127.0.0.1:3160',api=base+'/api/v1'
const fixture=JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'),'utf8'))
assert.equal(fixture.db_port,55439);assert.match(fixture.database,/^upgrade_ui_[a-f0-9]{32}$/)
const output=resolve('../../output/playwright/upgrade-capture-ai-real',new Date().toISOString().replace(/[:.]/g,'-'))
await mkdir(output,{recursive:true})
async function call(path,token,method='GET',body,status=200){
  const response=await fetch(api+path,{method,headers:{'Content-Type':'application/json',...(token?{Authorization:`Bearer ${token}`}:{})},...(body?{body:JSON.stringify(body)}:{})})
  const value=await response.json();assert.equal(response.status,status,`${path}: ${JSON.stringify(value)}`);return value.data
}
const logins={}
for(const role of ['technician','manager','viewer'])logins[role]=await call('/auth/login',null,'POST',{username:`upgrade-${role}`,password:'isolated-test-only'})
const browser=await chromium.launch(),results=[],contexts=[],errors=[]
async function session(width,role='technician'){
  const context=await browser.newContext({viewport:{width,height:900},serviceWorkers:'block'});contexts.push(context)
  await context.addInitScript(({login,projectId,base})=>{
    if(location.origin!==base||sessionStorage.getItem('isolated-init'))return
    localStorage.setItem('token',login.access_token);localStorage.setItem('user',JSON.stringify(login.user))
    localStorage.setItem('zhimou:mobile:token',login.access_token);localStorage.setItem('zhimou:mobile:user',JSON.stringify(login.user))
    localStorage.setItem('zhimou:mobile:project',projectId);sessionStorage.setItem('isolated-init','true')
  },{login:logins[role],projectId:fixture.project_id,base})
  await context.route('**/*',route=>new URL(route.request().url()).origin===base?route.continue():route.abort())
  const page=await context.newPage();page.on('pageerror',error=>errors.push(error.message));return{context,page}
}
async function caseOf(name,action){try{await action();results.push({name,passed:true});console.log('PASS '+name)}catch(error){results.push({name,passed:false,error:error.message});console.log('FAIL '+name+': '+error.message)}}
try{
  for(const width of [1440,390])await caseOf(`unconfigured-ai-lost-result-manual-once-${width}`,async()=>{
    const {context,page}=await session(width)
    await page.goto(base+(width===390?'/mobile/':'/daily-logs/new'))
    await page.getByRole('heading',{name:'现场简填',exact:true}).waitFor()
    await page.getByLabel('施工日期',{exact:true}).fill('2026-10-01')
    const raw=`未配置AI时人工记录 ${width} ${crypto.randomUUID()}`
    await page.getByLabel('现场原话',{exact:true}).fill(raw)
    assert.equal(await page.getByLabel('现场情况 1',{exact:true}).inputValue(),raw)
    const cdp=await context.newCDPSession(page),sent=[];let lost=false
    await cdp.send('Fetch.enable',{patterns:[{urlPattern:'*/ai-runs/capture',requestStage:'Response'}]})
    cdp.on('Fetch.requestPaused',async event=>{
      sent.push(JSON.parse(event.request.postData));if(!lost){lost=true;await cdp.send('Fetch.failRequest',{requestId:event.requestId,errorReason:'ConnectionClosed'})}
      else await cdp.send('Fetch.continueRequest',{requestId:event.requestId})
    })
    await page.getByRole('button',{name:'AI整理草稿',exact:true}).click()
    await page.getByText(/重试会核对同一请求/).waitFor()
    await page.reload();await page.getByRole('heading',{name:'现场简填',exact:true}).waitFor()
    assert.equal(await page.getByLabel('现场原话',{exact:true}).inputValue(),raw)
    await page.getByRole('button',{name:'回读或重试AI草稿',exact:true}).click()
    await page.getByText(/AI服务尚未配置/).waitFor()
    assert.equal(sent.length,2);assert.deepEqual(sent[0],sent[1])
    await cdp.send('Fetch.disable')
    const responsePromise=page.waitForResponse(r=>r.url().endsWith('/submit')&&r.request().method()==='POST')
    await page.getByRole('button',{name:'提交',exact:true}).click()
    const response=await responsePromise;assert.equal(response.status(),200)
    const record=(await response.json()).data
    assert.equal(record.raw_text,raw);assert.deepEqual(record.image_ids,[]);assert.equal(record.items[0].quantity,null)
    assert.equal(record.parse_run_id,null);assert.equal(record.items[0].kind,'activity_note')
    await page.getByText(/服务端已受理/).waitFor()
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false)
    await page.screenshot({path:resolve(output,`manual-after-ai-failure-${width}.png`),fullPage:true})
    const runs=await call('/ai-runs/capture',logins.technician.access_token,'POST',sent[0])
    assert.equal(runs.state,'failed');assert.equal(runs.error_code,'provider_unavailable');assert.equal(runs.attempts,0);assert.equal(runs.usage,null)
    await call(`/ai-runs/${runs.id}`,logins.viewer.access_token,'GET',undefined,403)
    await call(`/ai-runs/budget/${fixture.project_id}`,logins.technician.access_token,'PUT',{expected_version:0,enabled:false,daily_calls:0,daily_reserved_tokens:0},403)
  })
  await caseOf('manager-budget-native-and-quota-manual-fallback',async()=>{
    const {page}=await session(1440,'manager')
    await page.goto(base+'/settings/project?tab=ai-budget')
    await page.getByRole('heading',{name:'项目AI日额度',exact:true}).waitFor()
    await page.getByLabel('允许新的AI请求',{exact:true}).uncheck()
    const changed=page.waitForResponse(r=>r.url().includes('/ai-runs/budget/')&&r.request().method()==='PUT')
    await page.getByRole('button',{name:'保存AI额度',exact:true}).click();assert.equal((await changed).status(),200)
    const {page:field}=await session(390)
    await field.goto(base+'/mobile/');await field.getByRole('heading',{name:'现场简填',exact:true}).waitFor()
    const raw='额度关闭后仍可人工提交 '+crypto.randomUUID()
    await field.getByLabel('现场原话',{exact:true}).fill(raw)
    await field.getByRole('button',{name:'AI整理草稿',exact:true}).click()
    await field.getByText(/项目AI日额度已用完/).waitFor()
    const result=field.waitForResponse(r=>r.url().endsWith('/submit')&&r.request().method()==='POST')
    await field.getByRole('button',{name:'提交',exact:true}).click();assert.equal((await result).status(),200)
    await field.getByText(/服务端已受理/).waitFor()
    await field.screenshot({path:resolve(output,'quota-manual-390.png'),fullPage:true})
    await page.getByLabel('允许新的AI请求',{exact:true}).check()
    const restored=page.waitForResponse(r=>r.url().includes('/ai-runs/budget/')&&r.request().method()==='PUT')
    await page.getByRole('button',{name:'保存AI额度',exact:true}).click();assert.equal((await restored).status(),200)
    await page.screenshot({path:resolve(output,'budget-1440.png'),fullPage:true})
  })
}finally{
  await writeFile(resolve(output,'results.json'),JSON.stringify({database:fixture.database,port:55439,results,pageErrors:errors,
    liveProviderCalled:false,businessDatabaseModified:false},null,2))
  await Promise.all(contexts.map(context=>context.close()));await browser.close()
  console.log(JSON.stringify({output,results,pageErrors:errors}))
}
assert.ok(results.every(result=>result.passed));assert.deepEqual(errors,[])
