/** Real native App/API/PG with local synthetic HTTP provider. Not model accuracy/business evidence. */
import assert from 'node:assert/strict'
import {chromium} from 'playwright'
import {readFile,mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
const base='http://127.0.0.1:3160',api=base+'/api/v1'
const fixture=JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'),'utf8'))
assert.equal(fixture.db_port,55439);assert.equal(fixture.text_conformance_fixture,true)
const output=resolve('../../output/playwright/upgrade-capture-ai-conformance',new Date().toISOString().replace(/[:.]/g,'-'))
await mkdir(output,{recursive:true})
async function call(path,token,method='GET',body,status=200){
  const response=await fetch(api+path,{method,headers:{'Content-Type':'application/json',...(token?{Authorization:`Bearer ${token}`}:{})},...(body?{body:JSON.stringify(body)}:{})})
  const value=await response.json();assert.equal(response.status,status,`${path}: ${JSON.stringify(value)}`);return value.data
}
const logins={};for(const role of ['technician','manager','viewer'])logins[role]=await call('/auth/login',null,'POST',{username:`upgrade-${role}`,password:'isolated-test-only'})
const browser=await chromium.launch(),results=[],contexts=[],errors=[]
async function session(width){
  const context=await browser.newContext({viewport:{width,height:900},serviceWorkers:'block'});contexts.push(context)
  await context.addInitScript(({login,projectId,base})=>{
    if(location.origin!==base||sessionStorage.getItem('isolated-init'))return
    localStorage.setItem('token',login.access_token);localStorage.setItem('user',JSON.stringify(login.user))
    localStorage.setItem('zhimou:mobile:token',login.access_token);localStorage.setItem('zhimou:mobile:user',JSON.stringify(login.user))
    localStorage.setItem('zhimou:mobile:project',projectId);sessionStorage.setItem('isolated-init','true')
  },{login:logins.technician,projectId:fixture.project_id,base})
  await context.route('**/*',route=>new URL(route.request().url()).origin===base?route.continue():route.abort())
  const page=await context.newPage();page.on('pageerror',error=>errors.push(error.message));return{context,page}
}
async function caseOf(name,action){try{await action();results.push({name,passed:true});console.log('PASS '+name)}catch(error){results.push({name,passed:false,error:error.message});console.log('FAIL '+name+': '+error.message)}}
try{
  for(const width of [1440,390])await caseOf(`protocol-draft-human-edit-once-independent-review-${width}`,async()=>{
    const {page}=await session(width);await page.goto(base+(width===390?'/mobile/':'/daily-logs/new'))
    await page.getByRole('heading',{name:'现场简填',exact:true}).waitFor()
    await page.getByLabel('施工日期',{exact:true}).fill('2026-10-01')
    const raw=`测试${width} K1+200 隔离填筑任务80方，边坡有裂缝`
    await page.getByLabel('现场原话',{exact:true}).fill(raw)
    await page.getByRole('button',{name:'AI整理草稿',exact:true}).click()
    await page.getByText('AI草稿已整理，可直接更正或提交',{exact:true}).waitFor()
    assert.equal(await page.getByLabel('完成工程量 1',{exact:true}).inputValue(),'80')
    assert.equal(await page.getByLabel('施工任务 1',{exact:true}).inputValue(),fixture.task_id)
    assert.equal(await page.getByLabel('记录类型 2',{exact:true}).inputValue(),'safety_clue')
    await page.getByLabel('完成工程量 1',{exact:true}).fill('70')
    const submitted=page.waitForResponse(r=>r.url().endsWith('/submit')&&r.request().method()==='POST')
    await page.getByRole('button',{name:'提交',exact:true}).click()
    const response=await submitted;assert.equal(response.status(),200)
    const record=(await response.json()).data
    assert.equal(record.raw_text,raw);assert.equal(Number(record.items[0].quantity),70);assert.equal(record.items[0].state,'pending_review')
    assert.equal(record.items[1].state,'pending_clue');assert.equal(record.items[1].issue_id,null);assert.deepEqual(record.image_ids,[])
    const run=await call('/ai-runs/'+record.parse_run_id,logins.technician.access_token)
    assert.equal(run.state,'succeeded');assert.equal(run.model,'isolated-text-transport-conformance');assert.deepEqual(run.usage,{prompt_tokens:123,completion_tokens:45,total_tokens:168})
    assert.equal(run.output.items[0].quantity,'80');assert.equal(run.output.items[0].reliability,'high')
    assert.equal(record.items[0].field_origins.fields.quantity.origin,'human_edit')
    assert.equal(record.items[0].field_origins.fields.quantity.proposed,'80')
    const log=await call('/daily-logs/'+record.items[0].daily_log_id,logins.manager.access_token)
    assert.equal(log.quantity_done,70);assert.equal(log.status,'pending_review')
    const beforeEntries=await call(`/ledger/tasks/${fixture.task_id}/entries?project_id=${fixture.project_id}`,logins.manager.access_token)
    assert.ok(beforeEntries.items.every(entry=>entry.source_log_id!==log.id))
    const approved=await call('/daily-logs/'+log.id+'/approve',logins.manager.access_token,'POST',{expected_version:log.version})
    assert.equal(approved.actual_state,'published')
    const entries=await call(`/ledger/tasks/${fixture.task_id}/entries?project_id=${fixture.project_id}`,logins.manager.access_token)
    const source=entries.items.find(entry=>entry.source_log_id===log.id)
    assert.ok(source);assert.equal(Number(source.quantity),70)
    await page.getByText(/服务端已受理/).waitFor()
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false)
    await page.screenshot({path:resolve(output,`accepted-${width}.png`),fullPage:true})
  })
  await caseOf('delayed-protocol-result-preserves-manual-edit',async()=>{
    const {page}=await session(390);await page.goto(base+'/mobile/');await page.getByRole('heading',{name:'现场简填',exact:true}).waitFor()
    await page.getByLabel('现场原话',{exact:true}).fill('[slow] K1+200 隔离填筑任务80方')
    await page.getByRole('button',{name:'AI整理草稿',exact:true}).click()
    await page.getByLabel('现场情况 1',{exact:true}).fill('等待期间的人工修改')
    await page.getByText('等待期间输入已修改，AI结果未覆盖当前草稿',{exact:true}).waitFor()
    assert.equal(await page.getByLabel('现场情况 1',{exact:true}).inputValue(),'等待期间的人工修改')
    await page.screenshot({path:resolve(output,'manual-edit-preserved-390.png'),fullPage:true})
  })
}finally{
  await writeFile(resolve(output,'results.json'),JSON.stringify({database:fixture.database,port:55439,results,pageErrors:errors,
    provider:'LOCAL_SYNTHETIC_HTTP_PROTOCOL_FIXTURE',realModelAccuracyEvaluated:false,businessDatabaseModified:false},null,2))
  await Promise.all(contexts.map(context=>context.close()));await browser.close();console.log(JSON.stringify({output,results,pageErrors:errors}))
}
assert.ok(results.every(result=>result.passed));assert.deepEqual(errors,[])
