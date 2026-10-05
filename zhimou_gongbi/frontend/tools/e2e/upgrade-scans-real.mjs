/** Actual isolated PG/API/UI scans; only plan inputs and trigger injection explicitly synthetic. */
import assert from 'node:assert/strict'
import {chromium} from 'playwright'
import {readFile,mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {execFileSync} from 'node:child_process'
const base='http://127.0.0.1:3160',api=base+'/api/v1',fixture=JSON.parse(await readFile(resolve('../../.runtime/upgrade-ui.json'),'utf8'))
assert.equal(fixture.db_port,55439);assert.match(fixture.database,/^upgrade_ui_[a-f0-9]{32}$/)
// Each execution owns a new synthetic plan basis; old warnings and runs remain intact.
const source=JSON.parse(execFileSync(resolve('../backend/.venv/Scripts/python.exe'),['tools/upgrade_ui_scan_fixture.py','prepare'],{cwd:resolve('../backend'),encoding:'utf8',env:{...process.env,PYTHONIOENCODING:'utf-8'}}).trim().split(/\r?\n/).at(-1));assert.equal(source.database,fixture.database)
const out=resolve('../../output/playwright/upgrade-scans-real',new Date().toISOString().replace(/[:.]/g,'-'));await mkdir(out,{recursive:true})
await writeFile(resolve(out,'synthetic-plan-fixture.json'),JSON.stringify(source,null,2))
async function call(path,token,method='GET',body,status=200){const r=await fetch(api+path,{method,headers:{'Content-Type':'application/json',...(token?{Authorization:`Bearer ${token}`}:{})},...(body?{body:JSON.stringify(body)}:{})});const v=await r.json();assert.equal(r.status,status,JSON.stringify(v));return v.data}
const logins={};for(const role of ['manager','technician','viewer','admin'])logins[role]=await call('/auth/login',null,'POST',{username:`upgrade-${role}`,password:'isolated-test-only'})
const token=logins.manager.access_token,admin=logins.admin.access_token,originalPolicy=await call('/scans/policy/'+fixture.project_id,token)
const originalReports=await call('/reports/weekly?project_id='+fixture.project_id,token),originalActual=await call('/ledger/task-center?project_id='+fixture.project_id,token)
const browser=await chromium.launch(),contexts=[],results=[],errors=[];let first,warning,originalWarning
function inject(kind='event'){const raw=execFileSync(resolve('../backend/.venv/Scripts/python.exe'),['tools/upgrade_ui_scan_fixture.py',kind],{cwd:resolve('../backend'),encoding:'utf8',env:{...process.env,PYTHONIOENCODING:'utf-8'}});return JSON.parse(raw.trim().split(/\r?\n/).at(-1))}
async function pageFor(role,width){const context=await browser.newContext({viewport:{width,height:1000},serviceWorkers:'block'});contexts.push(context);await context.addInitScript(({login,projectId,base})=>{if(location.origin!==base||sessionStorage.getItem('init'))return;localStorage.setItem('token',login.access_token);localStorage.setItem('user',JSON.stringify(login.user));localStorage.setItem('currentProjectId',projectId);sessionStorage.setItem('init','1')},{login:logins[role],projectId:fixture.project_id,base});await context.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():r.abort());const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));await page.goto(base+'/settings/project?tab=scans');await page.getByTestId('scan-policy-panel').getByText('扫描运行记录',{exact:true}).waitFor();return {page,context,panel:page.getByTestId('scan-policy-panel')}}
async function choose(page,label,value){await page.getByLabel(label,{exact:true}).click();await page.getByRole('option',{name:value,exact:false}).click()}
async function check(name,action){try{await action();results.push({name,passed:true});console.log('PASS '+name)}catch(e){const page=contexts.at(-1)?.pages()[0];if(page)await page.screenshot({path:resolve(out,name+'-failed.png'),fullPage:true});results.push({name,passed:false,error:e.message,visible:page?await page.locator('body').innerText():null});console.log('FAIL '+name+': '+e.message)}}
try{
 await check('default-off-local-policy-save-loss-reconcile-1440',async()=>{
  assert.equal(originalPolicy.scheduler_enabled,false);const {page,context,panel}=await pageFor('manager',1440)
  await choose(page,'扫描依据的P6版本',source.file_name);await page.getByLabel('该计划适用截止日').fill('2030-01-01');await page.getByLabel('允许本项目自动扫描').check()
  const cdp=await context.newCDPSession(page);let dropped=false
  await cdp.send('Fetch.enable',{patterns:[{urlPattern:'*/scans/policy/*',requestStage:'Response'}]});cdp.on('Fetch.requestPaused',async e=>{if(!dropped&&e.request.method==='PUT'&&e.responseStatusCode===200){dropped=true;await cdp.send('Fetch.failRequest',{requestId:e.requestId,errorReason:'ConnectionClosed'})}else await cdp.send('Fetch.continueRequest',{requestId:e.requestId})})
  await panel.getByRole('button',{name:'保存扫描配置',exact:true}).click();await panel.getByText('网络错误，请检查连接',{exact:true}).waitFor();await cdp.send('Fetch.disable');assert.equal(dropped,true)
  await panel.getByRole('button',{name:'核对保存结果'}).click();await panel.getByText('已核对服务器保存结果',{exact:true}).waitFor()
  const saved=await call('/scans/policy/'+fixture.project_id,token);assert.equal(saved.enabled,true);assert.equal(saved.import_id,source.plan_id);assert.equal(saved.owner_id,null);assert.equal(saved.scheduler_enabled,false)
  await page.screenshot({path:resolve(out,'config-1440.png'),fullPage:true})
 })
 await check('merged-events-one-episode-no-owner-actual-dispatch',async()=>{
  first=inject();const {page,panel}=await pageFor('admin',1440);await panel.getByRole('button',{name:'执行到期扫描',exact:true}).click();await panel.getByText('已处理到期扫描；通知投递单独监测',{exact:true}).waitFor()
  const run=await call('/scans/'+first.run_id,token);assert.equal(run.state,'succeeded');assert.deepEqual(new Set(run.input_snapshot.trigger_ids),new Set(first.events));assert.equal(run.input_snapshot.cutoff_mode,'strict');assert.equal(run.result.created,1);assert.equal(run.result.owner_configuration_queue.length,1)
  assert.equal(run.result.evaluation_schema,'scan-conditions-v1');assert.ok(run.result.conditions.length>0);assert.ok(run.result.conditions.every(c=>c.subject_id&&c.rule_code&&c.rule_version&&['violating','normal','unknown'].includes(c.state)));first.conditions=run.result.conditions
  warning=run.result.owner_configuration_queue[0];originalWarning=await call('/warnings/'+warning+'?project_id='+fixture.project_id,token)
  assert.equal(originalWarning.owner_id,null);assert.equal(originalWarning.rule_code,'P6_FLOAT_EXHAUSTED');assert.equal(originalWarning.evidence_refs.scan_run_id,first.run_id)
  const row=panel.getByTestId('scan-run-row').filter({hasText:run.as_of}).filter({hasText:'新预警 1'}).first();await row.getByRole('button',{name:'查看本次冻结出处'}).click()
  await page.getByRole('dialog').getByText(new RegExp(first.events[0])).waitFor();assert.match(await page.getByRole('dialog').innerText(),/strict/)
  await page.getByRole('dialog').screenshot({path:resolve(out,'merged-frozen-source-1440.png'),animations:'disabled'})
 })
 await check('continued-390-original-warning-retained-no-photo-gate',async()=>{
  const next=inject();await call('/scans/dispatch',admin,'POST');const run=await call('/scans/'+next.run_id,token);assert.equal(run.state,'succeeded');assert.equal(run.result.created,0);assert.equal(run.result.continued,1)
  assert.deepEqual(run.result.conditions,first.conditions)
  const current=await call('/warnings/'+warning+'?project_id='+fixture.project_id,token);for(const key of ['id','detail','fact_cutoff','as_of','evidence_refs','plan_version','version'])assert.deepEqual(current[key],originalWarning[key],key)
  const {page,panel}=await pageFor('manager',390);assert.equal(await panel.evaluate(e=>e.scrollWidth<=e.clientWidth),true);assert.match(await panel.innerText(),/条扫描预警尚无责任人/)
  const row=panel.getByTestId('scan-run-row').filter({hasText:'持续命中 1'}).first();await row.getByRole('button',{name:'查看本次冻结出处'}).click();await page.getByRole('dialog').getByText(/事实截点/).waitFor();await page.getByRole('dialog').screenshot({path:resolve(out,'continued-source-390.png'),animations:'disabled'})
  await call('/scans/'+next.run_id+'/retry',token,'POST',null,403);await call('/scans/policy/'+fixture.project_id,logins.technician.access_token,'GET',null,403);await call('/scans?project_id='+fixture.project_id,logins.viewer.access_token,'GET',null,403);await call('/scans?project_id='+crypto.randomUUID(),token,'GET',null,403)
 })
 await check('expired-plan-unknown-does-not-recover-original-episode',async()=>{
  const saved=await call('/scans/policy/'+fixture.project_id,token);await call('/scans/policy/'+fixture.project_id,token,'PUT',{expected_version:saved.version,enabled:true,import_id:source.plan_id,plan_valid_until:'2026-10-01',owner_id:null})
  const event=inject();await call('/scans/dispatch',admin,'POST');const run=await call('/scans/'+event.run_id,token);assert.equal(run.state,'succeeded');assert.equal(run.result.created,0);assert.deepEqual(run.result.data_gaps,['plan_source_expired']);assert.ok(run.result.unknown_conditions>0)
  assert.ok(run.result.conditions.length>0);assert.ok(run.result.conditions.every(c=>c.state==='unknown'))
  const current=await call('/warnings/'+warning+'?project_id='+fixture.project_id,token);assert.deepEqual(current.evidence_refs,originalWarning.evidence_refs);assert.equal(current.status,originalWarning.status)
  const {page,panel}=await pageFor('manager',390);await panel.getByText(/计划适用期已过/).first().waitFor();await panel.screenshot({path:resolve(out,'expired-unknown-390.png')})
 })
 await check('actual-three-worker-failures-admin-requeues-original',async()=>{
  const saved=await call('/scans/policy/'+fixture.project_id,token);await call('/scans/policy/'+fixture.project_id,token,'PUT',{expected_version:saved.version,enabled:true,import_id:source.plan_id,plan_valid_until:'2030-01-01',owner_id:null})
  const failed=inject('failed');assert.equal(failed.attempts,3);const {page,panel}=await pageFor('admin',390),row=panel.locator(`[data-scan-id="${failed.run_id}"]`)
  await row.getByText(/三次失败/).waitFor();await row.getByRole('button',{name:'重排原扫描',exact:true}).click();await panel.getByText('原扫描已重排，冻结依据保留',{exact:true}).waitFor()
  const retried=await call('/scans/'+failed.run_id,token);assert.equal(retried.id,failed.run_id);assert.equal(retried.state,'queued');assert.equal(retried.attempts,0);assert.equal(retried.retry_audit.length,1);assert.equal(retried.retry_audit[0].attempts,3);assert.equal(retried.retry_audit[0].actor_id,source.admin_id)
  await row.getByRole('button',{name:'查看本次冻结出处'}).click();await page.getByRole('dialog').getByText(/已由管理员重排1次/).waitFor();await page.getByRole('dialog').screenshot({path:resolve(out,'failed-retry-source-390.png'),animations:'disabled'})
 })
 await check('restart-recovery-resumes-original-run-and-disabled-cancels',async()=>{
  let saved=await call('/scans/policy/'+fixture.project_id,token);await call('/scans/policy/'+fixture.project_id,token,'PUT',{expected_version:saved.version,enabled:true,import_id:source.plan_id,plan_valid_until:'2030-01-01',owner_id:null})
  const interrupted=inject('interrupted'),dispatch=await call('/scans/dispatch',admin,'POST');assert.equal(dispatch.recovered,1);const resumed=await call('/scans/'+interrupted.run_id,token);assert.equal(resumed.state,'succeeded');assert.equal(resumed.attempts,2)
  const event=inject();saved=await call('/scans/policy/'+fixture.project_id,token);await call('/scans/policy/'+fixture.project_id,token,'PUT',{expected_version:saved.version,enabled:false,import_id:source.plan_id,plan_valid_until:'2030-01-01',owner_id:null});await call('/scans/dispatch',admin,'POST');const cancelled=await call('/scans/'+event.run_id,token);assert.equal(cancelled.state,'cancelled');assert.equal(cancelled.attempts,0)
  assert.deepEqual(await call('/reports/weekly?project_id='+fixture.project_id,token),originalReports);assert.deepEqual(await call('/ledger/task-center?project_id='+fixture.project_id,token),originalActual)
 })
}finally{
 const current=await call('/scans/policy/'+fixture.project_id,token);await call('/scans/policy/'+fixture.project_id,token,'PUT',{expected_version:current.version,enabled:originalPolicy.enabled,import_id:originalPolicy.import_id,plan_valid_until:originalPolicy.plan_valid_until,owner_id:originalPolicy.owner_id})
 await writeFile(resolve(out,'results.json'),JSON.stringify({fixture:fixture.database,provider_called:false,synthetic_trigger_injection:true,results,pageErrors:errors,policy_restored:true},null,2));for(const c of contexts)await c.close();await browser.close()
}
assert.ok(results.every(r=>r.passed),JSON.stringify(results));assert.deepEqual(errors,[]);console.log(JSON.stringify({output:out,results,pageErrors:errors}))
