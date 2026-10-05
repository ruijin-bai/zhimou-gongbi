/** Selected synthetic P6 V1 on actual isolated PG/API/UI; local synthetic HTTP model protocol. */
import assert from 'node:assert/strict'
import {chromium} from 'playwright'
import {readFile,mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {sameFactCutoff} from '../../src/utils/taskEvidenceContext.ts'
const base='http://127.0.0.1:3160',api=base+'/api/v1'
const fixture=JSON.parse(await readFile(resolve('../../.runtime/upgrade-management-p6.json'),'utf8'))
assert.equal(fixture.db_port,55439);assert.equal(fixture.synthetic,true);assert.equal(fixture.business_database_modified,false)
const output=resolve('../../output/playwright/upgrade-management-p6-real',new Date().toISOString().replace(/[:.]/g,'-'));await mkdir(output,{recursive:true})
async function call(path,token,method='GET',body){const r=await fetch(api+path,{method,headers:{'Content-Type':'application/json',...(token?{Authorization:`Bearer ${token}`}:{})},...(body?{body:JSON.stringify(body)}:{})});const value=await r.json();assert.equal(r.status,200,JSON.stringify(value));return value.data}
const login=await call('/auth/login',null,'POST',{username:'upgrade-manager',password:'isolated-test-only'}),token=login.access_token
const cutoff=new Date().toISOString(),params=new URLSearchParams({project_id:fixture.project_id,import_id:fixture.import_id,risk_task_id:fixture.p6_task_id,as_of:'2026-10-04',fact_cutoff:cutoff})
const browser=await chromium.launch(),results=[],errors=[];let root,changedPolicy
const policy=await call('/ai-runs/budget/'+fixture.project_id,token)
try{
  // Repeated protocol runs share this owned test project. Only its temporary test quota may be increased; restore afterward.
  if(policy.used_calls_or_reservations+2>policy.daily_calls)changedPolicy=await call('/ai-runs/budget/'+fixture.project_id,token,'PUT',{expected_version:policy.version,enabled:policy.enabled,daily_calls:policy.used_calls_or_reservations+4,daily_reserved_tokens:policy.daily_reserved_tokens})
  for(const width of [1440,390]){
    const context=await browser.newContext({viewport:{width,height:1000},serviceWorkers:'block'});await context.addInitScript(({login,projectId,base})=>{if(location.origin!==base||sessionStorage.getItem('init'))return;localStorage.setItem('token',login.access_token);localStorage.setItem('user',JSON.stringify(login.user));localStorage.setItem('currentProjectId',projectId);sessionStorage.setItem('init','1')},{login,projectId:fixture.project_id,base});await context.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():r.abort())
    const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message))
    try{
      await page.goto(base+'/project-control/plan/p6?'+params);await page.getByText('隔离旧版填筑作业',{exact:false}).first().waitFor()
      const panel=page.getByTestId('management-ai');await panel.waitFor();await panel.getByRole('button',{name:'按需生成解释',exact:true}).click();await panel.getByText('解释已保存，建议供管理判断',{exact:true}).waitFor()
      const saved=await page.evaluate(()=>Object.entries(localStorage).filter(([k])=>k.startsWith('zhimou:management-ai:v1:')).map(([,v])=>JSON.parse(v)))
      assert.equal(saved.length,1);assert.equal(saved[0].body.p6_import_id,fixture.import_id);assert.equal(saved[0].body.p6_task_id,fixture.p6_task_id);assert.ok(sameFactCutoff(saved[0].body.fact_cutoff,cutoff))
      const run=await call('/ai-runs/management/'+saved[0].runId,token);assert.equal(run.state,'succeeded');assert.ok(run.output.claims.some(c=>c.references.some(ref=>ref.source_kind==='p6_assessment'&&ref.field==='task_name'&&ref.value==='隔离旧版填筑作业')))
      assert.ok(run.output.unknowns.includes('已解码工作时段及例外日'));assert.ok(run.output.unknowns.includes('按作业及单位明确的权威计划曲线'));assert.ok(!run.output.claims.some(c=>/预计完工|必延误/.test(c.text)))
      if(root){assert.equal(run.reused_run_id,root.id);assert.equal(run.attempts,0)}else root=run
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);await page.screenshot({path:resolve(output,'p6-explanation-'+width+'.png'),fullPage:true});results.push({width,passed:true});console.log('PASS selected-original-plan-'+width)
    }catch(e){await page.screenshot({path:resolve(output,'failed-'+width+'.png'),fullPage:true});results.push({width,passed:false,error:e.message,visible:await page.locator('body').innerText()});console.log('FAIL '+width+': '+e.message)}finally{await context.close()}
  }
}finally{
  if(changedPolicy)await call('/ai-runs/budget/'+fixture.project_id,token,'PUT',{expected_version:changedPolicy.version,enabled:policy.enabled,daily_calls:policy.daily_calls,daily_reserved_tokens:policy.daily_reserved_tokens})
  await browser.close();await writeFile(resolve(output,'results.json'),JSON.stringify({results,pageErrors:errors,provider:'LOCAL_SYNTHETIC_HTTP_PROTOCOL_FIXTURE',isolated_fixture:fixture,temporary_owned_test_quota:!!changedPolicy,quota_restored:true,businessDatabaseModified:false,realModelAccuracyEvaluated:false},null,2));console.log(JSON.stringify({output,results,pageErrors:errors}))
}
assert.ok(results.every(r=>r.passed));assert.deepEqual(errors,[])
