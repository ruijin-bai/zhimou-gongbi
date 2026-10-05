/** Native App/API/PG with explicitly synthetic local HTTP protocol response. */
import assert from 'node:assert/strict'
import {chromium} from 'playwright'
import {readFile,mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
const base='http://127.0.0.1:3160',api=base+'/api/v1'
const fixture=JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'),'utf8'))
assert.equal(fixture.db_port,55439);assert.equal(fixture.text_conformance_fixture,true)
const output=resolve('../../output/playwright/upgrade-report-ai-real',new Date().toISOString().replace(/[:.]/g,'-'))
await mkdir(output,{recursive:true})
async function call(path,token,method='GET',body,status=200){
  const response=await fetch(api+path,{method,headers:{'Content-Type':'application/json',...(token?{Authorization:`Bearer ${token}`}:{})},...(body?{body:JSON.stringify(body)}:{})})
  const value=await response.json();assert.equal(response.status,status,`${path}: ${JSON.stringify(value)}`);return value.data
}
const logins={};for(const role of ['manager','technician','viewer'])logins[role]=await call('/auth/login',null,'POST',{username:`upgrade-${role}`,password:'isolated-test-only'})
const token=logins.manager.access_token
const history=await call(`/reports/weekly?project_id=${fixture.project_id}`,token)
const oldSubmitted=history.filter(r=>r.status==='submitted')
const previous=history.filter(r=>r.week_start==='2026-09-28').sort((a,b)=>b.revision_number-a.revision_number)[0]
if(previous?.status==='submitted')await call(`/reports/weekly/${previous.id}/revisions`,token,'POST',{reason:'隔离报告AI协议联验，保留旧定稿'})
let report=await call('/reports/weekly/generate?as_of=2026-10-04',token,'POST',{project_id:fixture.project_id,week_start:'2026-09-28',regenerate:true})
report=await call('/reports/weekly/'+report.id,token,'PATCH',{progress:'人工正文仍保留',next_week_plan:'原人工计划'})
const frozen=JSON.stringify(report.ledger_snapshot)
const browser=await chromium.launch(),contexts=[],results=[],errors=[]
async function pageFor(width){
  const context=await browser.newContext({viewport:{width,height:1000},serviceWorkers:'block'});contexts.push(context)
  await context.addInitScript(({login,projectId,base})=>{
    if(location.origin!==base||sessionStorage.getItem('isolated-init'))return
    localStorage.setItem('token',login.access_token);localStorage.setItem('user',JSON.stringify(login.user));localStorage.setItem('currentProjectId',projectId);sessionStorage.setItem('isolated-init','1')
  },{login:logins.manager,projectId:fixture.project_id,base})
  await context.route('**/*',route=>new URL(route.request().url()).origin===base?route.continue():route.abort())
  const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));return{context,page}
}
async function caseOf(name,action){try{await action();results.push({name,passed:true});console.log('PASS '+name)}catch(error){const page=contexts.at(-1)?.pages()[0];const visible=page?await page.locator('body').innerText().catch(()=>null):null;if(page)await page.screenshot({path:resolve(output,`${name}-failed.png`),fullPage:true}).catch(()=>{});results.push({name,passed:false,error:error.message,visible});console.log('FAIL '+name+': '+error.message+' '+(visible||'').slice(-2000))}}
try{
  for(const width of [1440,390])await caseOf(`durable-value-ai-manual-preservation-${width}`,async()=>{
    const {context,page}=await pageFor(width)
    await page.goto(`${base}/project-control/reports?date=2026-10-04&focus=${report.id}`)
    await page.getByRole('button',{name:'AI 综述与计划建议',exact:true}).click()
    let droppedId=null, dropped=false
    const cdp=await context.newCDPSession(page)
    if(width===1440){
      await cdp.send('Fetch.enable',{patterns:[{urlPattern:'*/ai-runs/report-narrative',requestStage:'Response'}]})
      cdp.on('Fetch.requestPaused',async event=>{
        if(!dropped&&event.request.method==='POST'&&event.responseStatusCode===200){
          dropped=true;const raw=await cdp.send('Fetch.getResponseBody',{requestId:event.requestId})
          droppedId=JSON.parse(raw.base64Encoded?Buffer.from(raw.body,'base64').toString():raw.body).data.id
          await cdp.send('Fetch.failRequest',{requestId:event.requestId,errorReason:'ConnectionReset'})
        }else await cdp.send('Fetch.continueRequest',{requestId:event.requestId})
      })
    }
    await page.getByRole('button',{name:/用 AI 写本周综述|重新生成/}).click()
    if(width===1440){
      await page.getByRole('alert').filter({hasText:/网络|失败|Network|连接/}).first().waitFor()
      assert.ok(droppedId);await cdp.send('Fetch.disable');await page.reload()
      await page.getByRole('button',{name:'AI 综述与计划建议',exact:true}).click()
      await page.getByRole('button',{name:'回读AI请求',exact:true}).click()
    }
    await page.getByText('AI建议已生成，正文仍由你选择采纳',{exact:true}).waitFor()
    assert.equal(await page.getByLabel('管理说明（可直接编辑）',{exact:true}).inputValue(),'人工正文仍保留')
    const latest=await call('/reports/weekly/'+report.id,token)
    assert.equal(latest.progress,'人工正文仍保留');assert.equal(latest.next_week_plan,'原人工计划')
    assert.equal(JSON.stringify(latest.ledger_snapshot),frozen)
    assert.ok(latest.ai_narrative.claims.every(c=>c.references.length))
    assert.ok(latest.ai_narrative.claims[0].measurements.every(m=>m.role.startsWith('internal_value')))
    const metadata=await page.evaluate(()=>Object.entries(localStorage).filter(([key])=>key.startsWith('zhimou:report-ai:v1:')).map(([,value])=>JSON.parse(value)))
    assert.equal(metadata.length,1);const attempt=metadata[0]
    assert.equal(attempt.ownerId,logins.manager.user.id);assert.ok(!JSON.stringify(attempt).includes(logins.manager.access_token))
    const same=await call('/ai-runs/report-narrative',token,'POST',attempt.body)
    assert.equal(same.id,attempt.runId);if(droppedId)assert.equal(same.id,droppedId)
    const attached=await call(`/ai-runs/report-narrative/${same.id}/attach`,token,'POST',{expected_version:attempt.body.expected_version})
    assert.equal(attached.report_version,latest.version)
    assert.equal(attached.narrative.model,'isolated-text-transport-conformance')
    await call('/ai-runs/'+same.id,logins.viewer.access_token,'GET',undefined,403)
    await call('/ai-runs/report-narrative',logins.technician.access_token,'POST',attempt.body,403)
    // No extra declaration or report review; only explicit optional adoption changes body.
    await page.getByRole('button',{name:'采纳到计划草稿',exact:true}).click()
    await page.waitForFunction(()=>Array.from(document.querySelectorAll('textarea')).some(element=>element.value.includes('待确认措施')))
    assert.match(await page.getByLabel('下期事项（可选）',{exact:true}).inputValue(),/待确认措施/)
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false)
    await page.screenshot({path:resolve(output,`value-ai-${width}.png`),fullPage:true})
  })
  await caseOf('submitted-freeze-and-viewer-read-only',async()=>{
    const submitted=await call('/reports/weekly/'+report.id+'/submit',token,'POST')
    assert.equal(submitted.status,'submitted')
    const read=await call('/reports/weekly/'+report.id,logins.viewer.access_token)
    assert.ok(read.ai_narrative.summary.includes('内部产值'))
    await call('/ai-runs/report-narrative',token,'POST',{project_id:fixture.project_id,report_id:report.id,report_kind:'weekly',expected_version:submitted.version,request_id:crypto.randomUUID()},409)
    assert.equal((await call('/reports/weekly/'+report.id,token)).ai_narrative.run_id,submitted.ai_narrative.run_id)
  })
}finally{
  for(const old of oldSubmitted)assert.deepEqual((await call('/reports/weekly/'+old.id,token)).ledger_snapshot,old.ledger_snapshot)
  await writeFile(resolve(output,'results.json'),JSON.stringify({database:fixture.database,port:55439,results,pageErrors:errors,provider:'LOCAL_SYNTHETIC_HTTP_PROTOCOL_FIXTURE',realModelAccuracyEvaluated:false,businessDatabaseModified:false},null,2))
  await Promise.all(contexts.map(c=>c.close()));await browser.close();console.log(JSON.stringify({output,results,pageErrors:errors}))
}
assert.ok(results.every(r=>r.passed));assert.deepEqual(errors,[])
