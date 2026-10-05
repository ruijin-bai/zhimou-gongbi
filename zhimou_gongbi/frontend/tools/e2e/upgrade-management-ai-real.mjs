/** Actual isolated App/API/PG. Provider is explicitly synthetic local HTTP protocol fixture. */
import assert from 'node:assert/strict'
import {chromium} from 'playwright'
import {readFile,mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {sameFactCutoff} from '../../src/utils/taskEvidenceContext.ts'
const base='http://127.0.0.1:3160',api=base+'/api/v1'
const fixture=JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'),'utf8'))
assert.equal(fixture.db_port,55439);assert.equal(fixture.text_conformance_fixture,true)
const output=resolve('../../output/playwright/upgrade-management-ai-real',new Date().toISOString().replace(/[:.]/g,'-'));await mkdir(output,{recursive:true})
async function call(path,token,method='GET',body,status=200){const response=await fetch(api+path,{method,headers:{'Content-Type':'application/json',...(token?{Authorization:`Bearer ${token}`}:{})},...(body?{body:JSON.stringify(body)}:{})});const value=await response.json();assert.equal(response.status,status,`${path}: ${JSON.stringify(value)}`);return value.data}
const logins={};for(const role of ['manager','technician','viewer'])logins[role]=await call('/auth/login',null,'POST',{username:`upgrade-${role}`,password:'isolated-test-only'})
const token=logins.manager.access_token,cutoff=new Date().toISOString(),query=new URLSearchParams({project_id:fixture.project_id,as_of:'2026-10-04',fact_cutoff:cutoff})
const original=await call('/workbench?'+query,token)
const reports=await call('/reports/weekly?project_id='+fixture.project_id,token)
const issues=await call('/issues?project_id='+fixture.project_id,token)
const browser=await chromium.launch(),contexts=[],results=[],errors=[];let savedAttempt,rootRun
async function pageFor(role,width){const context=await browser.newContext({viewport:{width,height:1000},serviceWorkers:'block'});contexts.push(context);await context.addInitScript(({login,projectId,base})=>{if(location.origin!==base||sessionStorage.getItem('isolated-init'))return;localStorage.setItem('token',login.access_token);localStorage.setItem('user',JSON.stringify(login.user));localStorage.setItem('currentProjectId',projectId);sessionStorage.setItem('isolated-init','1')},{login:logins[role],projectId:fixture.project_id,base});await context.route('**/*',route=>new URL(route.request().url()).origin===base?route.continue():route.abort());const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));return{context,page}}
async function caseOf(name,action){try{await action();results.push({name,passed:true});console.log('PASS '+name)}catch(error){const page=contexts.at(-1)?.pages()[0],visible=page?await page.locator('body').innerText().catch(()=>null):null;if(page)await page.screenshot({path:resolve(output,name+'-failed.png'),fullPage:true}).catch(()=>{});results.push({name,passed:false,error:error.message,visible});console.log('FAIL '+name+': '+error.message+' '+(visible||'').slice(-1500))}}
try{
for(const width of [1440,390])await caseOf('durable-readonly-management-'+width,async()=>{
  const {context,page}=await pageFor('manager',width);let posts=0;page.on('request',request=>{if(request.method()==='POST'&&request.url().endsWith('/ai-runs/management'))posts++})
  await page.goto(base+'/dashboard?'+query);const panel=page.getByTestId('management-ai');await panel.waitFor();assert.equal(posts,0)
  const cdp=await context.newCDPSession(page);let droppedId=null,dropped=false
  if(width===1440){await cdp.send('Fetch.enable',{patterns:[{urlPattern:'*/ai-runs/management',requestStage:'Response'}]});cdp.on('Fetch.requestPaused',async event=>{if(!dropped&&event.request.method==='POST'&&event.responseStatusCode===200){dropped=true;const raw=await cdp.send('Fetch.getResponseBody',{requestId:event.requestId});droppedId=JSON.parse(raw.base64Encoded?Buffer.from(raw.body,'base64').toString():raw.body).data.id;await cdp.send('Fetch.failRequest',{requestId:event.requestId,errorReason:'ConnectionReset'})}else await cdp.send('Fetch.continueRequest',{requestId:event.requestId})})}
  await panel.getByRole('button',{name:'按需生成解释',exact:true}).click()
  if(width===1440){await panel.getByRole('alert').filter({hasText:/网络|连接/}).waitFor();assert.ok(droppedId);await cdp.send('Fetch.disable');await page.reload();await page.getByTestId('management-ai').getByRole('button',{name:'回读原解释请求',exact:true}).click()}
  await page.getByText('解释已保存，建议供管理判断',{exact:true}).waitFor()
  const metadata=await page.evaluate(()=>Object.entries(localStorage).filter(([key])=>key.startsWith('zhimou:management-ai:v1:')).map(([,value])=>JSON.parse(value)))
  assert.equal(metadata.length,1);const attempt=metadata[0];assert.ok(!JSON.stringify(attempt).includes(token));assert.ok(sameFactCutoff(attempt.body.fact_cutoff,cutoff))
  const same=await call('/ai-runs/management',token,'POST',attempt.body);assert.equal(same.id,attempt.runId);if(droppedId)assert.equal(same.id,droppedId)
  assert.equal(same.state,'succeeded');assert.ok(same.output.claims.every(c=>c.references.length));assert.equal(same.source_trace.model,'isolated-text-transport-conformance');assert.equal(same.output.grounding.advisory_only,true)
  assert.ok(same.output.unknowns.length,'missing physical basis remains unknown while value explanation works')
  if(width===1440){savedAttempt=attempt;rootRun=same}else{assert.equal(same.reused_run_id,rootRun.id);assert.equal(same.attempts,0);assert.equal(same.source_trace.run_id,rootRun.id)}
  const current=await call('/workbench?'+query,token);assert.deepEqual(current.modules.summary.data,original.modules.summary.data)
  assert.deepEqual(await call('/reports/weekly?project_id='+fixture.project_id,token),reports);assert.deepEqual(await call('/issues?project_id='+fixture.project_id,token),issues)
  await panel.getByRole('button',{name:/依据：/}).first().click();await page.getByRole('dialog').getByText(/管理解释冻结的依据/).waitFor();await page.getByRole('button',{name:'返回建议',exact:true}).click()
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);await page.screenshot({path:resolve(output,'management-'+width+'.png'),fullPage:true})
})
await caseOf('viewer-saved-only-and-technical-refusal',async()=>{
  assert.ok(savedAttempt);const read=await call('/ai-runs/management/'+rootRun.id,logins.viewer.access_token)
  assert.equal(read.input_snapshot,undefined);assert.equal(read.output.raw_model_output,null);assert.ok(read.output.claims.every(c=>c.references.every(ref=>!Object.hasOwn(ref,'value'))))
  await call('/ai-runs/management',logins.viewer.access_token,'POST',savedAttempt.body,403);await call('/ai-runs/management',logins.technician.access_token,'POST',savedAttempt.body,403)
  const {page}=await pageFor('viewer',390);let writes=0;page.on('request',r=>{if(r.url().includes('/ai-runs/management')&&r.method()!=='GET')writes++});await page.goto(base+'/dashboard?'+query)
  const panel=page.getByTestId('management-ai');await panel.getByTestId('narrative-measurement').first().waitFor();assert.equal(await panel.getByRole('button',{name:'按需生成解释',exact:true}).count(),0);assert.equal(writes,0);await page.screenshot({path:resolve(output,'management-viewer.png'),fullPage:true})
})
await caseOf('selected-issue-keeps-human-workflow-and-no-mutations',async()=>{
  const title='隔离管理解释原事项 '+crypto.randomUUID().slice(0,8)
  const issue=await call('/issues',token,'POST',{project_id:fixture.project_id,title,risk_level:'medium',control_measures:'仅为隔离协议验证记录'})
  const initialDetail=await call('/issues/'+issue.id,token)
  const dayQuery=new URLSearchParams({project_id:fixture.project_id,as_of:'2026-10-05',fact_cutoff:new Date().toISOString()})
  const {page}=await pageFor('manager',390);await page.goto(base+'/dashboard?'+dayQuery)
  const row=page.getByTestId('workbench-attention').locator('div').filter({has:page.getByText(title,{exact:true})}).filter({has:page.getByRole('button',{name:'解释此事项',exact:true})}).last()
  await row.getByRole('button',{name:'解释此事项',exact:true}).click();const panel=page.getByTestId('management-ai');await panel.getByText(title,{exact:true}).waitFor()
  await panel.getByRole('button',{name:'按需生成解释',exact:true}).click();await page.getByText('解释已保存，建议供管理判断',{exact:true}).waitFor()
  const attempts=await page.evaluate(()=>Object.entries(localStorage).filter(([key])=>key.startsWith('zhimou:management-ai:v1:')).map(([,value])=>JSON.parse(value)))
  assert.equal(attempts[0].body.issue_id,issue.id);assert.deepEqual(await call('/issues/'+issue.id,token),initialDetail)
  await panel.getByRole('button',{name:'核对并办理原事项',exact:true}).click();await page.waitForURL(/\/issues\?/);assert.equal(new URL(page.url()).searchParams.get('focus'),issue.id);assert.ok(new URL(page.url()).searchParams.get('from')?.startsWith('/dashboard?'))
  await page.getByText(title,{exact:true}).first().waitFor()
  await page.screenshot({path:resolve(output,'management-original-issue.png'),fullPage:true})
})
await caseOf('budget-off-preserves-saved-explanation-and-manual-entry',async()=>{
  const policy=await call('/ai-runs/budget/'+fixture.project_id,token)
  const {page}=await pageFor('manager',390);await page.goto(base+'/dashboard?as_of=2026-10-04')
  const panel=page.getByTestId('management-ai');await panel.getByTestId('narrative-measurement').first().waitFor()
  const measurements=await panel.getByTestId('narrative-measurement').allTextContents()
  let disabled
  try{
    disabled=await call('/ai-runs/budget/'+fixture.project_id,token,'PUT',{expected_version:policy.version,enabled:false,daily_calls:policy.daily_calls,daily_reserved_tokens:policy.daily_reserved_tokens})
    await panel.getByRole('button',{name:'按需生成解释',exact:true}).click();await panel.getByRole('alert').filter({hasText:/额度|预算/}).waitFor()
    assert.deepEqual(await panel.getByTestId('narrative-measurement').allTextContents(),measurements)
    assert.equal((await call('/ai-runs/budget/'+fixture.project_id,token)).used_calls_or_reservations,policy.used_calls_or_reservations)
    await page.getByRole('button',{name:'快速填报',exact:true}).click();await page.waitForURL(/\/daily-logs\/new/)
  }finally{if(disabled)await call('/ai-runs/budget/'+fixture.project_id,token,'PUT',{expected_version:disabled.version,enabled:policy.enabled,daily_calls:policy.daily_calls,daily_reserved_tokens:policy.daily_reserved_tokens})}
})
}finally{await writeFile(resolve(output,'results.json'),JSON.stringify({database:fixture.database,port:55439,results,pageErrors:errors,provider:'LOCAL_SYNTHETIC_HTTP_PROTOCOL_FIXTURE',realModelAccuracyEvaluated:false,businessDatabaseModified:false},null,2));await Promise.all(contexts.map(c=>c.close()));await browser.close();console.log(JSON.stringify({output,results,pageErrors:errors}))}
assert.ok(results.every(r=>r.passed));assert.deepEqual(errors,[])
