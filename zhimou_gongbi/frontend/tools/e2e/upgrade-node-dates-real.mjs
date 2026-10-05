/** Actual dedicated PG/API/native browser; no model invocation or quantity release. */
import assert from 'node:assert/strict'
import {readFile,mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {chromium} from 'playwright'
const fixture=JSON.parse(await readFile('../../.runtime/upgrade-node-latest.json','utf8'))
assert.equal(fixture.db_port,55439);assert.equal(fixture.synthetic,true);assert.equal(fixture.business_database_modified,false)
const base='http://127.0.0.1:3160',api=base+'/api/v1',output=resolve('../../output/playwright/upgrade-node-dates-real',new Date().toISOString().replace(/[:.]/g,'-'))
await mkdir(output,{recursive:true})
async function call(path,token,method='GET',body){const r=await fetch(api+path,{method,headers:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{})},...(body?{body:JSON.stringify(body)}:{})});const value=await r.json();assert.equal(r.status,200,JSON.stringify(value));return value.data}
const login=await call('/auth/login',null,'POST',{username:'upgrade-manager',password:'isolated-test-only'}),token=login.access_token
const oldReports=await call('/reports/weekly?project_id='+fixture.project_id,token)
const oldActual=await call('/ledger/task-center?project_id='+fixture.project_id,token)
const cutoff=new Date().toISOString(),asOf='2026-10-04',results=[],errors=[]
const variance=await call('/p6/variance?'+new URLSearchParams({project_id:fixture.project_id,import_id:fixture.import_id,as_of:asOf,fact_cutoff:cutoff}),token)
for(const [code,days] of [['FINISH-LATE',2],['START-LATE',2],['FINISH-EARLY',-1],['FINISH-ON-DUE',0],['FINISH-UNKNOWN',null],['FINISH-FUTURE',null]]){
  const params=new URLSearchParams({project_id:fixture.project_id,p6_task_id:fixture.task_ids[code],as_of:asOf,fact_cutoff:cutoff})
  const risk=await call('/p6/imports/'+fixture.import_id+'/risk?'+params,token)
  assert.equal(risk.node_progress.calendar_day_difference,days);assert.equal(risk.node_progress.elapsed_calendar_days,null)
  assert.equal(risk.node_progress.state,days==null?'unknown':'completed');assert.equal(risk.actual.net_quantity,null)
  assert.equal(risk.authority.forecast_finish,null);assert.equal(risk.authority.impact_days,null)
  const item=variance.items.find(row=>row.p6_task_id===fixture.task_ids[code]);assert.deepEqual(item.node_progress,risk.node_progress)
  assert.equal(item.actual_quantity,null);assert.equal(item.schedule_gap_days,null);assert.equal(item.forecast_finish,null)
}
const early=await call('/p6/imports/'+fixture.import_id+'/risk?'+new URLSearchParams({project_id:fixture.project_id,p6_task_id:fixture.task_ids['FINISH-LATE'],as_of:asOf,fact_cutoff:'2026-10-04T17:00:00Z'}),token)
assert.equal(early.node_progress.actual_date,null);assert.equal(early.node_progress.calendar_day_difference,null);assert.equal(early.node_progress.state,'unknown')
results.push({name:'six-source-dates-and-earlier-knowledge-cutoff-real-api',passed:true})
const browser=await chromium.launch()
try{
  for(const width of [1440,390]){
    const context=await browser.newContext({viewport:{width,height:950},serviceWorkers:'block'})
    await context.addInitScript(({login,project,base})=>{if(location.origin!==base)return;localStorage.setItem('token',login.access_token);localStorage.setItem('user',JSON.stringify(login.user));localStorage.setItem('currentProjectId',project)},{login,project:fixture.project_id,base})
    await context.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():r.abort())
    const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message))
    for(const [code,label] of [['FINISH-LATE','已发生日期差：+2 日历日'],['START-LATE','已发生日期差：+2 日历日'],['FINISH-ON-DUE','已发生日期差：0 日历日'],['FINISH-UNKNOWN','实际事件或批准量依据不足，完成状态未知。']]){
      const params=new URLSearchParams({project_id:fixture.project_id,import_id:fixture.import_id,risk_task_id:fixture.task_ids[code],as_of:asOf,fact_cutoff:cutoff})
      await page.goto(base+'/project-control/plan/p6?'+params)
      const panel=page.getByTestId('p6-node-progress');await panel.getByText(label,{exact:true}).waitFor()
      assert.match(await panel.innerText(),/日历日差不表示工作日、预计延期或全网影响/)
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false)
      await panel.screenshot({path:resolve(output,code+'-'+width+'.png'),animations:'disabled'})
    }
    results.push({name:'source-event-dates-and-unknown-native-'+width,passed:true});await context.close()
  }
}finally{
  for(const old of oldReports)assert.deepEqual((await call('/reports/weekly/'+old.id,token)).ledger_snapshot,old.ledger_snapshot)
  assert.deepEqual(await call('/ledger/task-center?project_id='+fixture.project_id,token),oldActual)
  await browser.close();await writeFile(resolve(output,'results.json'),JSON.stringify({fixture,results,pageErrors:errors,modelCalled:false,businessDatabaseModified:false,originalReportsAndActualsUnchanged:true},null,2));console.log(JSON.stringify({output,results,pageErrors:errors}))
}
assert.equal(results.length,3);assert.deepEqual(errors,[])
